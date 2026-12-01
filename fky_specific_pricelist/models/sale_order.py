# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    # ------------------------------------------------------------------ #
    # Per-document bypass for the cost rule
    # ------------------------------------------------------------------ #
    # Kept as plain fields on an EXISTING model (no new model class) so the
    # module stays safe to uninstall: Odoo drops the columns cleanly.
    #
    # ``readonly=True`` is essential, not cosmetic: if the client is allowed
    # to write this field it will send back its cached value (False) on the
    # next save and silently undo the allowance. Same bug that broke the
    # 2026-11-03 version of this feature.
    fky_allow_below_cost = fields.Boolean(
        string='Below Cost Allowed', readonly=True, copy=False,
        help='Set by the "Allow Below Cost" button (Sales Manager only). '
             'While enabled, this order may be sold at or below the '
             'product cost price, including products with Cost = 0.\n'
             'Cleared by "Revoke". Never copied to duplicated orders.',
    )

    def action_fky_allow_below_cost(self):
        """Exempt THIS order from the cost-price rule (Sales Manager only)."""
        self.ensure_one()
        if not self.env.user.has_group('sales_team.group_sale_manager'):
            raise UserError(_(
                'Only a Sales Manager can allow selling below cost.'))
        if self.state not in ('draft', 'sent'):
            raise UserError(_(
                'The below-cost allowance can only be set on a draft or '
                'sent quotation.'))
        self.write({'fky_allow_below_cost': True})
        self._fky_log_bypass(True)
        return True

    def action_fky_revoke_below_cost(self):
        """Remove the exemption so the cost rule applies again."""
        self.ensure_one()
        if not self.env.user.has_group('sales_team.group_sale_manager'):
            raise UserError(_(
                'Only a Sales Manager can revoke the below-cost allowance.'))
        self.write({'fky_allow_below_cost': False})
        self._fky_log_bypass(False)
        return True

    def _fky_log_bypass(self, allowed):
        """Leave an audit trail in the order chatter."""
        if allowed:
            body = _('Below-cost selling ALLOWED by %s.',
                     self.env.user.name)
        else:
            body = _('Below-cost allowance REVOKED by %s.',
                     self.env.user.name)
        self.message_post(body=body)

    # ------------------------------------------------------------------ #
    # Pricelist terbatas per customer — SELALU dalam company order
    # ------------------------------------------------------------------ #

    @api.onchange('partner_id')
    def _onchange_partner_id_specific_pricelist(self):
        """Jaga pricelist tetap sesuai hak customer + domain dropdown.

        Semua pencarian memakai ``self.company_id`` (company ORDER), bukan
        ``env.company`` (company user aktif). Keduanya bisa berbeda untuk
        user multi-company, dan mencampurnya membuat pricelist company lain
        muncul di dropdown.
        """
        result = {}
        company = self.company_id or self.env.company
        pricelist_obj = self.env['product.pricelist']
        group_class_id = self.partner_id.group_class_id.id or False
        if self.partner_id:
            pricelist = self.pricelist_id
            # Group Class milik aos_cashback dan Specific Customer milik modul
            # ini harus DUA-DUANYA cocok. Kalau salah satu tidak cocok,
            # pricelist dikosongkan supaya user memilih ulang dari dropdown
            # yang sudah tersaring.
            if pricelist and pricelist.group_class_id.id != group_class_id:
                self.pricelist_id = False
                pricelist = self.pricelist_id
            if pricelist and pricelist.customer_ids \
                    and self.partner_id not in pricelist.customer_ids:
                self.pricelist_id = False
            if not self.pricelist_id:
                allowed = pricelist_obj._fky_available_for_partner(
                    self.partner_id, company)
                if len(allowed) == 1:
                    self.pricelist_id = allowed.id
        # Batasi isi dropdown: company order + group class customer.
        domain = [('active', '=', True),
                  '|', ('company_id', '=', False),
                  ('company_id', '=', company.id),
                  ('group_class_id', '=', group_class_id)]
        if self.partner_id:
            domain = domain + ['|', ('customer_ids', '=', False),
                               ('customer_ids', 'in', self.partner_id.ids)]
        else:
            domain = domain + [('customer_ids', '=', False)]
        result['domain'] = {'pricelist_id': domain}
        return result

    @api.constrains('partner_id', 'pricelist_id')
    def _check_pricelist_matches_partner(self):
        for order in self:
            order.env['product.pricelist']._fky_check_partner_pricelist(
                order.partner_id, order.pricelist_id,
                order.company_id or order.env.company)

    # ------------------------------------------------------------------ #
    # Cost rule: price_unit < cost -> block at Confirm; cost = 0 -> block
    # ------------------------------------------------------------------ #

    def _fky_product_costs(self):
        """``standard_price`` per product, read for THIS ORDER's company.

        ``standard_price`` is ``company_dependent`` (stored in ir_property).
        Reading it through ``env.company`` returns the cost of the company
        the USER is currently logged into, which for a multi-company user is
        not necessarily the company of the order. That made a company-2
        order look like it had cost 0 while the order was opened from
        company 1 — and vice versa.

        Returns {product_id: cost}.
        """
        self.ensure_one()
        products = self.order_line.filtered(
            lambda l: not l.display_type and l.product_id).product_id
        if not products:
            return {}
        company = self.company_id or self.env.company
        return dict(zip(
            products.ids,
            products.with_company(company).mapped('standard_price'),
        ))

    def _fky_below_cost_lines(self):
        """Lines whose unit price is under the product cost of this company."""
        self.ensure_one()
        lines = self.order_line.filtered(
            lambda l: not l.display_type and l.product_id)
        if not lines:
            return lines.browse()
        costs = self._fky_product_costs()
        return lines.filtered(
            lambda l: (costs.get(l.product_id.id) or 0.0) > 0.0
            and l.price_unit < costs[l.product_id.id])

    def _fky_zero_cost_lines(self):
        """Lines whose product has no cost price yet (cost <= 0) in this company."""
        self.ensure_one()
        lines = self.order_line.filtered(
            lambda l: not l.display_type and l.product_id)
        if not lines:
            return lines.browse()
        costs = self._fky_product_costs()
        return lines.filtered(
            lambda l: (costs.get(l.product_id.id) or 0.0) <= 0.0)

    def _fky_check_below_cost(self):
        """Reject below-cost sales unless this order carries the allowance.

        Two distinct messages so the user knows the next step: fill in the
        product Cost, or raise the price. Skipped entirely while
        ``fky_allow_below_cost`` is enabled.

        Cost dibaca dari company ORDER (lihat :meth:`_fky_product_costs`),
        jadi aturan di satu company tidak pernah memakai cost company lain.
        """
        for order in self:
            if order.fky_allow_below_cost:
                continue
            zero = order._fky_zero_cost_lines()
            if zero:
                raise ValidationError(_(
                    'These products have no cost price (Cost = 0) and cannot '
                    'be sold:\n%s\n\n'
                    'Set "Cost" on the product master first, or use '
                    '"Allow Below Cost" on this order for a special case.',
                    ', '.join(zero.mapped('product_id.display_name')),
                ))
            below = order._fky_below_cost_lines()
            if below:
                costs = order._fky_product_costs()
                details = ', '.join(
                    '%s (%s < %s)' % (
                        l.product_id.display_name,
                        l.price_unit,
                        costs.get(l.product_id.id),
                    ) for l in below[:5])
                raise ValidationError(_(
                    'Unit price is below the cost price.\n'
                    'Products: %s\n\n'
                    'Raise the price to at least the product Cost, or use '
                    '"Allow Below Cost" on this order for a special case.',
                    details,
                ))

    def _fky_uniform_discount(self):
        """Nilai diskon yang berlaku untuk order ini, atau None bila campur.

        Satu quotation selalu memakai SATU diskon seragam. Nilai acuan diambil
        dari yang paling banyak dipakai (mode); kalau semua baris berbeda,
        dipakai nilai pada baris pertama agar pesan error tetap masuk akal.
        """
        self.ensure_one()
        lines = self.order_line.filtered(
            lambda l: not l.display_type and l.product_id)
        if not lines:
            return 0.0
        counts = {}
        for line in lines:
            value = round(line.discount or 0.0, 6)
            counts[value] = counts.get(value, 0) + 1
        if len(counts) == 1:
            return list(counts)[0]
        # Acuan: nilai yang paling banyak dipakai; bila SERI (mis. 1 baris 0%
        # vs 1 baris 29,46%) pilih yang BUKAN nol, karena yang salah adalah
        # baris yang jatuh ke 0%. Terakhir, pilih nilai terbesar.
        return max(counts, key=lambda v: (counts[v], v != 0.0, v))

    def _fky_discount_outlier_lines(self):
        """Baris yang diskonnya berbeda dari diskon seragam order ini."""
        self.ensure_one()
        lines = self.order_line.filtered(
            lambda l: not l.display_type and l.product_id)
        if len(lines) < 2:
            return lines.browse()
        reference = self._fky_uniform_discount()
        if reference is None:
            return lines.browse()
        return lines.filtered(
            lambda l: round(l.discount or 0.0, 6) != reference)

    def _fky_check_uniform_discount(self):
        """Reject orders whose lines carry different discounts.

        Aturan user 2026-12-01: dalam satu quotation diskon SELALU seragam.
        Baris yang diskonnya jatuh ke 0% (bug input/pricelist) harus
        menghentikan Confirm. Dilewati seluruhnya saat
        ``fky_allow_below_cost`` aktif — satu tombol bypass untuk cek harga
        DAN cek diskon.
        """
        for order in self:
            if order.fky_allow_below_cost:
                continue
            outliers = order._fky_discount_outlier_lines()
            if not outliers:
                continue
            reference = order._fky_uniform_discount()
            details = ', '.join(
                '%s (%s%%)' % (
                    line.product_id.display_name,
                    ('%g' % (line.discount or 0.0)),
                ) for line in outliers[:5])
            if len(outliers) > 5:
                details += _(' ... and %s more line(s)', len(outliers) - 5)
            raise ValidationError(_(
                'Discount must be the same on every line of one order.\n'
                'Reference discount: %(ref)s%%\n'
                'Different: %(details)s\n\n'
                'Fix the discount on the lines above, or use '
                '"Allow Below Cost" on this order for a special case.',
                ref=('%g' % (reference or 0.0)),
                details=details,
            ))

    def action_confirm(self):
        """Validasi ulang tepat sebelum konfirmasi."""
        for order in self:
            self.env['product.pricelist']._fky_check_partner_pricelist(
                order.partner_id, order.pricelist_id,
                order.company_id or order.env.company)
        self._fky_check_below_cost()
        self._fky_check_uniform_discount()
        return super().action_confirm()

    def _action_confirm(self, *args, **kwargs):
        """Titik penegakan utama aturan cost (satu-satunya).

        Dipasang juga di ``_action_confirm`` karena beberapa jalur memanggil
        metode itu langsung, melewati ``action_confirm``.

        Sejak 15.0.1.6.0 tidak ada pemeriksaan sama sekali saat
        menyimpan/mengedit baris — tidak ada error dan tidak ada warning.
        Pemeriksaan HANYA terjadi di sini, saat Confirm:

        * alasan 1 — web client menyimpan form sebelum menjalankan tombol
          header, jadi blokir saat simpan membuat tombol "Allow Below Cost"
          mustahil diklik (bug 15.0.1.4.0);
        * alasan 2 — aturan ini mengatur "boleh dijual atau tidak", bukan
          "boleh diketik atau tidak"; pengecekan di titik penjualan lebih
          tepat dan tidak mengganggu pengeditan draft.

        Urutan MRO: metode ini milik ``fky_specific_pricelist`` yang berada
        paling atas, sehingga pemeriksaan berjalan SEBELUM ``sale_stock``
        membuat picking dan sebelum ``sale`` mengubah state.
        """
        self._fky_check_below_cost()
        self._fky_check_uniform_discount()
        return super()._action_confirm(*args, **kwargs)
