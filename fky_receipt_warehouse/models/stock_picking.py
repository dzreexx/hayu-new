# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    fky_receiving_warehouse_id = fields.Many2one(
        'stock.warehouse',
        string='Gudang Penerimaan',
        compute='_compute_fky_receiving_warehouse',
        store=False,
        help='Warehouse tujuan receipt saat ini (mengikuti Operation Type). '
             'Nomor receipt mengikuti sequence warehouse tujuan; nomor lama '
             'dikembalikan ke sequence warehouse asal bila masih memungkinkan '
             '(no gap).',
    )
    fky_can_change_receiving_warehouse = fields.Boolean(
        string='Dapat Mengubah Gudang Penerimaan',
        compute='_compute_fky_can_change_receiving_warehouse',
        store=False,
        help='True bila company receipt ini memiliki minimal satu gudang lain '
             'dengan Operation Type incoming/receipt aktif.',
    )

    @api.depends('picking_type_id')
    def _compute_fky_receiving_warehouse(self):
        for picking in self:
            picking.fky_receiving_warehouse_id = (
                picking.picking_type_id.warehouse_id)

    @api.depends('company_id', 'picking_type_id')
    def _compute_fky_can_change_receiving_warehouse(self):
        Warehouse = self.env['stock.warehouse']
        cache = {}
        for picking in self:
            current_type = picking.picking_type_id
            company = picking.company_id
            key = (company.id, current_type.id)
            if key not in cache:
                warehouses = Warehouse.search([
                    ('company_id', '=', company.id),
                    ('active', '=', True),
                ])
                cache[key] = any(
                    wh.in_type_id
                    and wh.in_type_id.active
                    and wh.in_type_id.code == 'incoming'
                    and wh.in_type_id.id != current_type.id
                    for wh in warehouses
                )
            picking.fky_can_change_receiving_warehouse = cache[key]

    def write(self, vals):
        # Odoo blocks changing picking_type_id once a picking is not draft.
        # Our controlled receiving-warehouse switch explicitly allows it
        # before validation via the context flag below.
        if (vals.get('picking_type_id')
                and self.env.context.get('fky_allow_picking_type_change')):
            vals = dict(vals)
            picking_type_id = vals.pop('picking_type_id')
            res = super().write(vals)
            self.flush(['picking_type_id'])
            self.env.cr.execute(
                'UPDATE stock_picking SET picking_type_id = %s '
                'WHERE id IN %s',
                (picking_type_id, tuple(self.ids)),
            )
            self.invalidate_cache(['picking_type_id'], self.ids)
            return res
        return super().write(vals)

    @api.model
    def _fky_parse_sequence_name(self, name, sequence):
        """Return the numeric part of ``name`` when it matches ``sequence``.

        The name is formatted by Odoo as interpolated prefix + padded number
        + suffix.  This helper is used only for no-gap sequence release, so
        returning None for any mismatch is the safe default.
        """
        if not name or not sequence:
            return None
        sequence = sequence.sudo()
        try:
            prefix, suffix = sequence._get_prefix_suffix()
        except Exception:
            return None
        if not prefix and not suffix:
            return None
        if suffix and not name.endswith(suffix):
            return None
        if prefix and not name.startswith(prefix):
            return None
        end = len(name) - len(suffix) if suffix else len(name)
        middle = name[len(prefix):end]
        if not middle.isdigit():
            return None
        try:
            return int(middle)
        except (TypeError, ValueError):
            return None

    @api.model
    def _fky_sequence_name_matches(self, name, sequence):
        return self._fky_parse_sequence_name(name, sequence) is not None

    def _fky_release_name_sequence(self, name, sequence):
        """Return the last unused number of ``sequence`` back to its pool.

        Works only for ``no_gap`` sequences without date ranges, and only when
        the number is still the latest allocated number.  In that state no
        other document can own it, so decrementing ``number_next`` is safe and
        leaves no gap.  Returns True when the number was returned.
        """
        self.ensure_one()
        sequence = sequence.sudo()
        if (not sequence or sequence.implementation != 'no_gap'
                or sequence.use_date_range):
            return False
        number = self._fky_parse_sequence_name(name, sequence)
        if number is None:
            return False
        increment = sequence.number_increment or 1
        self.env.cr.execute(
            "SELECT number_next FROM ir_sequence WHERE id = %s FOR UPDATE",
            (sequence.id,),
        )
        row = self.env.cr.fetchone()
        if not row or row[0] != number + increment:
            return False
        self.env.cr.execute(
            "UPDATE ir_sequence SET number_next = %s WHERE id = %s",
            (number, sequence.id),
        )
        sequence.invalidate_cache(['number_next'], [sequence.id])
        return True

    def _fky_linked_purchase_orders(self):
        self.ensure_one()
        orders = self.env['purchase.order']
        for move in self.move_lines:
            if move.purchase_line_id:
                orders |= move.purchase_line_id.order_id
        return orders

    def action_open_fky_receiving_warehouse_wizard(self):
        self.ensure_one()
        if self.picking_type_id.code != 'incoming':
            raise UserError(_(
                'Gudang penerimaan hanya dapat diubah untuk receipt incoming.'))
        if self.state in ('done', 'cancel'):
            raise UserError(_(
                'Gudang penerimaan tidak dapat diubah karena receipt sudah '
                'selesai atau dibatalkan.'))
        if not self.fky_can_change_receiving_warehouse:
            raise UserError(_(
                'Gudang penerimaan tidak dapat diubah karena company ini '
                'tidak memiliki gudang lain dengan Operation Type incoming '
                'yang aktif.'))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Ubah Gudang Penerimaan'),
            'res_model': 'fky.receiving.warehouse.wizard',
            'view_mode': 'form',
            'views': [[False, 'form']],
            'target': 'new',
            'context': {
                'default_picking_id': self.id,
                'default_warehouse_id': self.picking_type_id.warehouse_id.id,
            },
        }

    def _fky_change_receiving_warehouse(self, warehouse):
        """Move an unvalidated incoming receipt to another warehouse.

        Updates the receipt operation type, destination location, all moves
        and move lines, and the linked purchase order's receiving operation
        type when no other open receipt exists.  Does not create an internal
        transfer; goods enter the selected warehouse Stock location directly.

        Receipt number follows the destination warehouse incoming sequence.
        For a ``no_gap`` sequence, the old number is returned to its source
        sequence when it is still the last allocated number, so switching
        warehouses (or switching back) does not leave unused gaps.
        """
        self.ensure_one()
        picking = self
        if not warehouse:
            raise UserError(_('Pilih gudang penerimaan tujuan terlebih dahulu.'))
        if picking.picking_type_id.code != 'incoming':
            raise UserError(_(
                'Gudang penerimaan hanya dapat diubah untuk receipt incoming.'))
        if picking.state in ('done', 'cancel'):
            raise UserError(_(
                'Gudang penerimaan tidak dapat diubah karena receipt sudah '
                'selesai atau dibatalkan.'))
        if warehouse.company_id != picking.company_id:
            raise UserError(_(
                'Gudang %(warehouse)s milik perusahaan lain dari receipt ini.',
                warehouse=warehouse.display_name,
            ))
        if not warehouse.active:
            raise UserError(_(
                'Gudang %s tidak aktif.', warehouse.display_name))

        done_qty = sum(
            move.quantity_done for move in picking.move_lines
        ) + sum(
            line.qty_done for line in picking.move_line_ids
        )
        if done_qty > 0:
            raise UserError(_(
                'Gudang penerimaan tidak dapat diubah karena sudah ada '
                'quantity yang diinput/divalidasi pada receipt ini.'))

        target_type = warehouse.in_type_id
        if (not target_type or target_type.code != 'incoming'
                or not target_type.active
                or target_type.company_id != picking.company_id):
            raise UserError(_(
                'Gudang %s tidak memiliki Operation Type incoming yang aktif.',
                warehouse.display_name))

        dest_location = (target_type.default_location_dest_id
                         or warehouse.lot_stock_id)
        if not dest_location:
            raise UserError(_(
                'Lokasi tujuan gudang %s tidak ditemukan.',
                warehouse.display_name))

        old_picking_type = picking.picking_type_id
        old_warehouse = old_picking_type.warehouse_id
        old_dest = picking.location_dest_id
        old_name = picking.name
        old_sequence = old_picking_type.sequence_id.sudo()
        target_sequence = target_type.sequence_id.sudo()
        name_matches = self._fky_sequence_name_matches(
            old_name, target_sequence)
        if (old_picking_type == target_type
                and picking.location_dest_id == dest_location
                and name_matches):
            return True

        # Picking name follows the destination operation type sequence
        # (e.g. GDADR/IN/01348 -> GDSM/IN/00001).  Also repair an older
        # receipt whose name still carries the previous warehouse prefix.
        # Before taking a number from the target sequence, return the old
        # number to its source sequence when it is still the latest allocated
        # number (no_gap).  This prevents unused gaps on warehouse switches
        # and lets a switch back reuse the same receipt number.
        new_name = old_name
        released_old_number = False
        if target_sequence and (old_picking_type != target_type
                                or not name_matches):
            if (old_sequence and old_sequence != target_sequence
                    and self._fky_sequence_name_matches(
                        old_name, old_sequence)):
                released_old_number = picking._fky_release_name_sequence(
                    old_name, old_sequence)
            new_name = target_sequence.with_company(
                picking.company_id
            ).next_by_id()

        # Update picking first (picking_type_id is normally blocked by Odoo
        # outside draft; our write override allows it only with this flag),
        # then all moves/move lines so no stale destination remains.
        vals = {
            'picking_type_id': target_type.id,
            'location_dest_id': dest_location.id,
        }
        if new_name and new_name != old_name:
            vals['name'] = new_name
        picking.with_context(fky_allow_picking_type_change=True).write(vals)
        if new_name and new_name != old_name:
            # stock.move.reference is a stored computed field depending on
            # picking_id + name (NOT picking_id.name), so renaming the picking
            # does not refresh it automatically.  Journal/valuation item
            # descriptions use move.reference, so force the recompute here.
            picking.move_lines._compute_reference()
        picking.move_lines.invalidate_cache(
            ['picking_type_id', 'location_dest_id', 'warehouse_id'],
            picking.move_lines.ids,
        )
        picking.move_lines._compute_picking_type_id()
        picking.move_lines.write({
            'location_dest_id': dest_location.id,
            'warehouse_id': warehouse.id,
        })
        picking.move_line_ids.write({
            'location_dest_id': dest_location.id,
        })

        # Explain whether the old number could be returned to its source
        # sequence (no gap) or had to stay consumed because the sequence has
        # already advanced past it (used by another receipt).
        release_note = ''
        if new_name and new_name != old_name:
            if released_old_number:
                release_note = _(
                    ' Nomor lama %s dikembalikan ke sequence gudang asal '
                    '(tanpa gap).') % old_name
            elif (old_sequence and target_sequence
                  and old_sequence != target_sequence):
                release_note = _(
                    ' Nomor lama %s tidak dapat dikembalikan karena sequence '
                    'gudang asal sudah maju (dipakai dokumen lain).') % old_name

        # Keep the linked PO consistent for backorders/receipts created later.
        linked_pos = picking._fky_linked_purchase_orders()
        for po in linked_pos:
            if po.state in ('cancel',):
                continue
            other_open = po.picking_ids.filtered(
                lambda p: p.id != picking.id and p.state not in ('done', 'cancel'))
            if not other_open:
                po.sudo().write({'picking_type_id': target_type.id})
            po.message_post(body=_(
                'Receipt %(old_name)s (%(picking)s) dipindah ke gudang '
                '%(new_wh)s (%(new_dest)s): gudang penerimaan diubah dari '
                '%(old_wh)s (%(old_dest)s), nomor receipt menjadi '
                '%(new_name)s.%(release_note)s',
                old_name=old_name,
                picking=picking.display_name,
                old_wh=old_warehouse.display_name or '-',
                old_dest=old_dest.display_name or '-',
                new_wh=warehouse.display_name,
                new_dest=dest_location.display_name,
                new_name=picking.name,
                release_note=release_note,
            ))

        picking.message_post(body=_(
            'Gudang penerimaan diubah dari %(old_wh)s (%(old_dest)s) ke '
            '%(new_wh)s (%(new_dest)s). Nomor receipt berubah dari '
            '%(old_name)s menjadi %(new_name)s.%(release_note)s Receipt akan '
            'masuk langsung ke %(new_dest)s tanpa mutasi internal.',
            old_wh=old_warehouse.display_name or '-',
            old_dest=old_dest.display_name or '-',
            new_wh=warehouse.display_name,
            new_dest=dest_location.display_name,
            old_name=old_name,
            new_name=picking.name,
            release_note=release_note,
        ))
        return True
