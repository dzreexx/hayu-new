from odoo import fields, models, api


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    # On-hand & available untuk warehouse yang dipilih di SO
    on_hand_qty = fields.Integer(
        string='On-Hand Qty',
        compute='_compute_quantities',
        store=False,
        help='Physical quantity on hand in the selected warehouse Stock location'
    )

    available_qty = fields.Integer(
        string='Available Qty',
        compute='_compute_quantities',
        store=False,
        help='Available quantity in the selected warehouse Stock location'
    )

    # Layout generik untuk company dengan layout 'other' (mis. Annapurna):
    # stok gudang lain dalam company yang sama (hanya lokasi Stock masing-masing).
    other_on_hand_qty = fields.Integer(
        string='Other On-Hand Qty',
        compute='_compute_quantities',
        store=False,
        help='Total on-hand of the other warehouses of the order company '
             '(only their Stock locations, excluding quarantine/transit etc).'
    )
    other_available_qty = fields.Integer(
        string='Other Available Qty',
        compute='_compute_quantities',
        store=False,
        help='Total available of the other warehouses of the order company '
             '(only their Stock locations).'
    )

    # Status field for visual indicator: 'available' (green) or 'unavailable' (red)
    availability_status = fields.Selection([
        ('available', 'Available'),
        ('unavailable', 'Unavailable')
    ], compute='_compute_quantities', store=False)

    # Technical field used by attrs on the order line form view
    fky_warehouse_code = fields.Char(
        string='Warehouse Code',
        related='order_id.warehouse_id.code',
        readonly=True,
        store=False,
    )
    fky_use_other_fields = fields.Boolean(
        string='Other Warehouse Layout',
        related='order_id.fky_use_other_fields',
        readonly=True,
        store=False,
    )

    # Stok gudang lain: TOKO, GDADR dan GDSM (kode warehouse)
    on_hand_tkadr = fields.Integer(
        string='On Hand TOKO', compute='_compute_quantities', store=False,
        help='On-hand in the TOKO Stock location of the order company only'
    )
    available_tkadr = fields.Integer(
        string='Available TOKO', compute='_compute_quantities', store=False,
        help='Available in the TOKO Stock location of the order company only'
    )
    on_hand_gdadr = fields.Integer(
        string='On Hand GDADR', compute='_compute_quantities', store=False,
        help='On-hand in GUDANG ADIREKSA Stock location only'
    )
    available_gdadr = fields.Integer(
        string='Available GDADR', compute='_compute_quantities', store=False,
        help='Available in GUDANG ADIREKSA Stock location only'
    )
    on_hand_gdsm = fields.Integer(
        string='On Hand GDSM', compute='_compute_quantities', store=False,
        help='On-hand in GUDANG SEMENTARA Stock location only'
    )
    available_gdsm = fields.Integer(
        string='Available GDSM', compute='_compute_quantities', store=False,
        help='Available in GUDANG SEMENTARA Stock location only'
    )

    def _fky_company_warehouses(self, company, cache):
        """Resolve layout + warehouses from company configuration."""
        if company.id not in cache:
            WH = self.env['stock.warehouse'].sudo().with_context(active_test=False)
            all_wh = WH.search([('company_id', '=', company.id)])
            layout = company._fky_status_effective_layout()
            if layout == 'other':
                data = {
                    'layout': 'other',
                    'all': all_wh,
                    'toko': all_wh.browse(),
                    'gudang': all_wh.browse(),
                    'gdsm': all_wh.browse(),
                }
            else:
                toko = company.fky_status_wh_toko_id
                gudang = company.fky_status_wh_gudang_id
                gdsm = company.fky_status_wh_gdsm_id
                # Fallback only if config is empty (e.g. newly created company
                # before configuration is filled): match by warehouse role code.
                if not toko:
                    toko = all_wh.filtered(
                        lambda w: w.code in ('TKADR', 'TKANA'))[:1]
                if not gudang:
                    gudang = all_wh.filtered(
                        lambda w: w.code == 'GDADR')[:1]
                if not gdsm:
                    gdsm = all_wh.filtered(
                        lambda w: w.code == 'GDSM')[:1]
                data = {
                    'layout': 'warehouse',
                    'all': all_wh,
                    'toko': toko,
                    'gudang': gudang,
                    'gdsm': gdsm,
                }
            cache[company.id] = data
        return cache[company.id]

    @api.depends('product_id', 'order_id.warehouse_id', 'order_id.company_id',
                 'order_id.state', 'product_uom_qty',
                 'order_id.order_line.product_uom_qty',
                 'order_id.order_line.product_id')
    def _compute_quantities(self):
        """On-hand/available for all lines in ONE batched read_group.

        - Exact warehouse Stock location (lot_stock_id) only.
        - Selected warehouse Available = raw available (quantity - reserved)
          MINUS draft qty when the order state is draft/sent. Other warehouse
          Available columns stay raw (goods leave from the selected warehouse).
          Cancel/sale/done do NOT subtract manually: cancel returns the qty,
          while sale/done stock is already reserved by Odoo.
        - All stock fields + availability_status are computed together so the
          status never needs a second quant query and can never disagree with
          the displayed available value.
        """
        # Defaults (also handles product-less lines)
        for line in self:
            line.on_hand_qty = 0
            line.available_qty = 0
            line.other_on_hand_qty = 0
            line.other_available_qty = 0
            line.on_hand_tkadr = 0
            line.available_tkadr = 0
            line.on_hand_gdadr = 0
            line.available_gdadr = 0
            line.on_hand_gdsm = 0
            line.available_gdsm = 0
            line.availability_status = 'unavailable'

        lines = self.filtered(lambda l: l.product_id)
        if not lines:
            return

        wh_cache = {}
        orders = lines.order_id
        companies = self.env['res.company']
        for order in orders:
            companies |= (order.company_id or self.env.company).sudo()

        # Resolve config once + collect all products & exact stock locations
        product_ids = set()
        location_ids = set()
        wh_info = {}
        for company in companies:
            data = self._fky_company_warehouses(company, wh_cache)
            wh_info[company.id] = data
            if data['layout'] == 'other':
                whs = data['all']
            else:
                whs = data['toko'] | data['gudang'] | data['gdsm']
            for wh in whs:
                if wh.lot_stock_id:
                    location_ids.add(wh.lot_stock_id.id)

        for order in orders:
            target = order.warehouse_id
            if target and target.lot_stock_id:
                location_ids.add(target.lot_stock_id.id)
            for line in lines:
                if line.order_id == order:
                    product_ids.add(line.product_id.id)

        quant_map = {}
        if product_ids and location_ids:
            groups = self.env['stock.quant'].sudo().read_group(
                [('product_id', 'in', list(product_ids)),
                 ('location_id', 'in', list(location_ids))],
                ['product_id', 'location_id', 'quantity:sum',
                 'reserved_quantity:sum'],
                ['product_id', 'location_id'], lazy=False)
            for g in groups:
                if not g.get('product_id') or not g.get('location_id'):
                    continue
                qty = g.get('quantity') or 0.0
                reserved = g.get('reserved_quantity') or 0.0
                quant_map[(g['product_id'][0], g['location_id'][0])] = (
                    qty, qty - reserved)

        def qty_vals(pid, wh):
            if not wh or not wh.lot_stock_id:
                return 0.0, 0.0
            return quant_map.get(
                (pid, wh.lot_stock_id.id), (0.0, 0.0))

        def avail_val(a):
            return int(max(a, -999))

        for order in orders:
            company = (order.company_id or self.env.company).sudo()
            data = wh_info[company.id]
            target_wh = order.warehouse_id
            deduct_draft = order.state in ('draft', 'sent')
            draft_by_product = {}
            if deduct_draft:
                for ol in order.order_line:
                    if ol.product_id:
                        pid = ol.product_id.id
                        draft_by_product[pid] = (
                            draft_by_product.get(pid, 0.0)
                            + (ol.product_uom_qty or 0.0))
            for line in lines:
                if line.order_id != order:
                    continue
                pid = line.product_id.id
                draft_qty = draft_by_product.get(pid, 0.0) if deduct_draft else 0.0

                # Selected warehouse (status still uses raw available)
                q, a = qty_vals(pid, target_wh)
                line.on_hand_qty = int(q)
                # Draft qty hanya memotong warehouse yang DIPILIH di SO;
                # gudang lain menampilkan raw available (barang keluar dari
                # gudang terpilih, bukan dari gudang lain).
                line.available_qty = int(max(a - draft_qty, -999))

                # Status: enough if raw available > 0 and line qty <= available
                if a > 0 and (line.product_uom_qty or 0.0) <= a:
                    line.availability_status = 'available'
                else:
                    line.availability_status = 'unavailable'

                if data['layout'] == 'other':
                    # Annapurna-style generic layout: sum all OTHER warehouses
                    other_qty = 0.0
                    other_avail = 0.0
                    if target_wh:
                        for wh in data['all']:
                            if wh.id == target_wh.id:
                                continue
                            qq, aa = qty_vals(pid, wh)
                            other_qty += qq
                            other_avail += aa
                    line.other_on_hand_qty = int(other_qty)
                    line.other_available_qty = avail_val(other_avail)
                else:
                    # Adireksa-style named columns (from company config)
                    q, a = qty_vals(pid, data['toko'])
                    line.on_hand_tkadr = int(q)
                    line.available_tkadr = avail_val(a)

                    q, a = qty_vals(pid, data['gudang'])
                    line.on_hand_gdadr = int(q)
                    line.available_gdadr = avail_val(a)

                    q, a = qty_vals(pid, data['gdsm'])
                    line.on_hand_gdsm = int(q)
                    line.available_gdsm = avail_val(a)
