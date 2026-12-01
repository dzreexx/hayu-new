# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class StockAnalysisLine(models.Model):
    """Persistent rows of a saved stock purchase analysis run.

    Rows belong to :model:`fky.stock.analysis.report` so a generated report
    can be reopened later with its manual MoQ / Final Qty / coverage edits
    still in place.
    """

    _name = 'fky.stock.analysis.line'
    _description = 'Stock Purchase Analysis Result Line'
    _order = 'final_qty desc, months_of_stock asc, average_monthly_sales desc'

    report_id = fields.Many2one(
        'fky.stock.analysis.report', string='Report', ondelete='cascade')

    company_id = fields.Many2one(
        'res.company', string='Perusahaan', readonly=True)
    product_id = fields.Many2one(
        'product.product', string='Product Name', required=True, readonly=True)

    default_code = fields.Char(
        string='Code', related='product_id.default_code',
        search='_search_default_code')
    product_name = fields.Char(string='Product Name', related='product_id.display_name')

    def _search_default_code(self, operator, value):
        return [('product_id.default_code', operator, value)]

    internal_category_id = fields.Many2one(
        'internal.category', string='Internal Category', readonly=True,
        compute='_compute_internal_category', store=True,
        help='Kategori internal produk (mis. carburator, CDI, as gear depan).')

    product_brand_id = fields.Many2one(
        'product.brand', string='Brand', readonly=True,
        compute='_compute_product_brand', store=True,
        help='Brand produk dari master produk.')

    on_hand_qty = fields.Float(
        string='Stok Saat Ini', readonly=True,
        help='Total stok fisik produk di semua lokasi internal perusahaan.')
    incoming_qty = fields.Float(
        string='Incoming (PO)', readonly=True,
        help='Pembelian Barang yang belum diterima')
    sales_order_qty = fields.Float(
        string='Backorder', readonly=True,
        help='Penjualan yang belum terkirim.')
    average_monthly_sales = fields.Float(
        string='Average Month', readonly=True,
        help='Rata-rata penjualan per bulan.')
    target_stock_qty = fields.Float(
        string='Target Stok', readonly=True,
        help='average month * ketahanan bulan')
    recommended_purchase_qty = fields.Float(
        string='Planning Pembelian', readonly=True,
        help='Jumlah yang perlu dibeli = target stok dikurangi proyeksi stok '
             '(stok saat ini + incoming - sisa permintaan), lalu dibulatkan '
             'ke kelipatan Isi Per Dus. 0 bila sudah cukup.')
    months_of_stock = fields.Float(
        string='Ketahanan Stok', readonly=True,
        help='Berapa bulan stok saat ini bertahan terhadap penjualan, '
             'tanpa memperhitungkan incoming.')
    future_months_of_stock = fields.Float(
        string='Ketahanan Stok + PO', readonly=True,
        help='Berapa bulan stok bertahan setelah memperhitungkan incoming (PO).')
    vendor_id = fields.Many2one(
        'res.partner', string='Vendor Pilihan', readonly=True,
        help='Vendor prioritas (sequence terendah) untuk produk ini.')

    coverage_months = fields.Integer(
        string='Ketahanan Bulan', readonly=True,
        help='Target ketahanan stok (dalam bulan) yang dipakai untuk produk '
             'ini. Bersumber dari pengaturan per produk / per kategori '
             'internal, atau nilai default report.')

    isi_perdus = fields.Float(
        string='Isi Per Dus', readonly=True,
        compute='_compute_isi_perdus', store=True,
        help='Jumlah unit per dus dari master produk. Planning Pembelian '
             'dibulatkan ke kelipatan angka ini.')

    has_components = fields.Boolean(
        string='Punya Komponen', readonly=True,
        help='Technical: dipakai tombol Components supaya tidak perlu '
             'menghitung jumlah komponen. True bila produk punya BoM aktif.')

    component_plan_data = fields.Char(
        string='Component Plan Data', copy=False,
        help='Technical (JSON): Plan Qty komponen yang terakhir diinput di '
             'popup Components, supaya popup bisa menampilkan angka yang '
             'sama saat dibuka lagi.')

    moq_qty = fields.Float(
        string='MoQ',
        help='Minimum order quantity (input manual). Kosongkan bila produk '
             'tidak memiliki MoQ.')
    final_qty = fields.Float(
        string='Final Quantity',
        tracking=True,
        help='Jumlah akhir yang ingin dibeli. Purchase order akan dibuat '
             'berdasarkan angka ini. Baris dengan Final Quantity > 0 yang '
             'ikut dibuatkan purchase order. Perubahan dicatat otomatis di '
             'chatter saved report (log Odoo standar).')

    # ------------------------------------------------------------------ #
    # Computed helpers
    # ------------------------------------------------------------------ #

    def write(self, vals):
        """Log Final Quantity changes and push them to draft Final Reports.

        Riwayat perubahan dicatat di chatter saved report dengan label ASAL:
        - ``diubah langsung dari Purchase Analysis Report`` bila user mengedit
          baris report/saved report.
        - ``diubah dari Final Report <nama>`` bila perubahan datang dari
          dokumen Final Report.

        Perubahan dari saved report langsung diteruskan ke baris Final Report
        (kecuali Final Report yang sudah APPROVED), sehingga tombol
        "Refresh from Source" TIDAK perlu dipakai hanya untuk Final Quantity.
        """
        if 'final_qty' not in vals:
            return super().write(vals)
        origin = self.env.context.get('fky_final_qty_sync')
        new_qty = vals['final_qty'] or 0.0
        before = {line.id: (line.final_qty or 0.0) for line in self}
        res = super().write(vals)
        changed = [
            line for line in self
            if abs(before[line.id] - new_qty) > 1e-9 and line.report_id
        ]
        for line in changed:
            label = (
                _('diubah langsung dari Final Report Qty') if origin
                else _('diubah langsung dari Purchase Analysis Report'))
            line.report_id.sudo().message_post(
                body=_(
                    'Final Quantity <b>%(product)s</b>: '
                    '%(old)s &rarr; %(new)s <i>(%(origin)s)</i>',
                ) % {
                    'product': line.product_id.display_name,
                    'old': before[line.id],
                    'new': new_qty,
                    'origin': label,
                },
                subtype_xmlid='mail.mt_note',
            )
        if not origin:
            self._fky_sync_finals()
        return res

    def _fky_sync_finals(self):
        """Samakan baris Final Report draft dengan baris report ini.

        - ``final_qty > 0``: baris dibuat bila belum ada, atau angkanya diubah.
        - ``final_qty <= 0``: baris finalnya DIHAPUS (baris tanpa qty tidak
          perlu tampil di Final Report).

        Final Report yang sudah APPROVED tidak pernah disentuh.
        """
        Final = self.env['fky.stock.analysis.final.report']
        FinalLine = self.env['fky.stock.analysis.final.line']
        for line in self:
            if not line.report_id:
                continue
            qty = line.final_qty or 0.0
            finals = Final.search([
                ('source_report_id', '=', line.report_id.id),
            ])
            for final in finals:
                if final.state == 'approved':
                    continue
                existing = final.line_ids.filtered(
                    lambda l: l.product_id == line.product_id)
                if qty <= 0.0:
                    if existing:
                        existing.with_context(
                            fky_skip_final_sync=True).unlink()
                        final.sudo().message_post(
                            body=_(
                                'Baris <b>%s</b> dihapus otomatis dari Final '
                                'Report karena Final Quantity-nya 0.',
                                line.product_id.display_name),
                            subtype_xmlid='mail.mt_note',
                        )
                    continue
                if existing:
                    if abs((existing[:1].final_qty or 0.0) - qty) > 1e-9:
                        existing[:1].with_context(
                            fky_final_qty_sync='report').write(
                                {'final_qty': qty})
                    continue
                vals = Final._snapshot_vals(line, line.company_id)
                vals['final_id'] = final.id
                FinalLine.create(vals)
                final.sudo().message_post(
                    body=_(
                        'Baris baru <b>%s</b> ditambahkan otomatis dari '
                        'Purchase Analysis Report.',
                        line.product_id.display_name),
                    subtype_xmlid='mail.mt_note',
                )

    @api.model_create_multi
    def create(self, vals_list):
        """Baris baru otomatis ikut masuk ke Final Report yang sudah ada.

        Satu saved report hanya punya satu Final Report; bila user menambah
        baris (mis. dari Components ▸ Add to Report) setelah final dibuat,
        baris itu disalin ke final tersebut — kecuali final yang APPROVED.
        Baris dengan Final Quantity 0 tidak dimasukkan.
        """
        lines = super().create(vals_list)
        if not self.env.context.get('fky_skip_final_sync'):
            lines._fky_sync_finals()
        return lines

    def _fky_remove_from_finals(self):
        """Hapus baris final yang produknya dihapus dari saved report."""
        Final = self.env['fky.stock.analysis.final.report']
        for line in self:
            if not line.report_id:
                continue
            finals = Final.search([
                ('source_report_id', '=', line.report_id.id),
            ])
            for final in finals:
                if final.state == 'approved':
                    continue
                victims = final.line_ids.filtered(
                    lambda l: l.product_id == line.product_id)
                if victims:
                    victims.with_context(
                        fky_skip_final_sync=True).unlink()

    def unlink(self):
        """Hapus baris (checkbox + Action ▸ Delete) lalu catat di chatter.

        Satu pesan ringkas per report: jauh lebih ringan daripada tombol hapus
        per baris (satu klik = satu RPC + reload seluruh list).
        """
        skip_sync = self.env.context.get('fky_skip_final_sync')
        if not skip_sync:
            self._fky_remove_from_finals()
        per_report = {}
        for line in self:
            if not line.report_id:
                continue
            per_report.setdefault(
                line.report_id.id, (line.report_id, []))[1].append(
                    line.product_id.display_name)
        res = super().unlink()
        for report, names in per_report.values():
            shown = ', '.join(names[:5])
            if len(names) > 5:
                shown += _(' … (+%s lainnya)', len(names) - 5)
            report.sudo().message_post(
                body=_(
                    '<b>%(count)s baris dihapus</b> dari report: %(names)s',
                ) % {'count': len(names), 'names': shown},
                subtype_xmlid='mail.mt_note',
            )
        return res

    @api.depends('product_id')
    def _compute_internal_category(self):
        has_field = 'internal_category' in self.env['product.product']._fields
        for rec in self:
            if has_field and rec.product_id:
                rec.internal_category_id = rec.product_id.internal_category
            else:
                rec.internal_category_id = False

    @api.depends('product_id')
    def _compute_product_brand(self):
        has_field = 'product_brand' in self.env['product.product']._fields
        for rec in self:
            if has_field and rec.product_id:
                rec.product_brand_id = rec.product_id.product_brand
            else:
                rec.product_brand_id = False

    @api.depends('product_id')
    def _compute_isi_perdus(self):
        has_field = 'isi_perdus' in self.env['product.product']._fields
        for rec in self:
            rec.isi_perdus = rec.product_id.isi_perdus if has_field and rec.product_id else 0.0

    def action_view_components(self):
        """Open the plannable BOM popup for this report line.

        Plan quantities default to zero and can be added back into the
        report via Add to Report (reports are reused again and again).
        """
        self.ensure_one()
        bom = self.env['fky.stock.analysis.service'].get_first_bom(
            self.product_id)
        wizard = self.env['fky.stock.bom.wizard'].create({
            'product_id': self.product_id.id,
            'company_id': self.company_id.id,
            'bom_id': bom.display_name if bom else '',
            'final_qty': self.final_qty or 0.0,
            'report_line_id': self.id,
            'line_ids': self.env['fky.stock.bom.wizard']._component_line_vals(
                bom, self.company_id),
        })
        # Tampilkan kembali Plan Qty yang terakhir diinput untuk baris ini.
        wizard._fky_load_saved_plans(self)
        return {
            'name': 'Product Components',
            'type': 'ir.actions.act_window',
            'res_model': 'fky.stock.bom.wizard',
            'view_mode': 'form',
            'views': [(self.env.ref(
                'fky_stock_management.view_fky_stock_bom_wizard_form'
            ).id, 'form')],
            'res_id': wizard.id,
            'target': 'new',
            'context': {'form_view_initial_mode': 'edit'},
        }

    # ------------------------------------------------------------------ #
    # Purchase order generation
    # ------------------------------------------------------------------ #

    def action_create_purchase_order(self):
        """Create a single draft Purchase Order from the selected lines.

        Only lines with a ``final_qty`` greater than zero are considered;
        MoQ is informational only.
        """
        lines = self.filtered(lambda line: line.final_qty > 0.0)
        return self._create_purchase_order_from_lines(lines)

    @api.model
    def _create_purchase_order_from_lines(self, lines):
        """Build a draft PO from any recordset exposing the line contract.

        ``lines`` may be persistent :model:`fky.stock.analysis.line` records
        or transient preview rows: only ``product_id``, ``final_qty``,
        ``vendor_id`` and ``company_id`` are read.
        """
        Purchase = self.env.get('purchase.order')
        if Purchase is None:
            raise UserError(
                _('The Purchase module is not installed, cannot create a '
                  'purchase order.'))

        if not lines:
            raise UserError(
                _('No lines with a final quantity greater than zero. '
                  'Set a Final Quantity on at least one row.'))

        company = lines[0].company_id
        vendor = lines.mapped('vendor_id').filtered('id')[:1]
        if not vendor:
            raise UserError(
                _('None of the selected lines has a preferred vendor. '
                  'Set a supplier for the product(s) (Vendor Pilihan) before '
                  'generating a purchase order.'))

        order = Purchase.with_company(company.id).create({
            'partner_id': vendor.id,
            'company_id': company.id if company else False,
            'origin': 'Stock Purchase Analysis',
        })

        date_planned = fields.Datetime.now()
        OrderLine = self.env['purchase.order.line'].with_company(company.id)
        line_vals_list = []
        for line in lines:
            product = line.product_id.with_company(company.id)
            qty = line.final_qty
            # Jalankan onchange standar Purchase supaya hasilnya SAMA dengan
            # membuat PO lewat menu Purchase: UoM PO, deskripsi, taxes,
            # harga dari supplierinfo, PACKAGING + packaging quantity.
            new_line = OrderLine.new({
                'order_id': order.id,
                'product_id': product.id,
                'product_qty': qty,
                'date_planned': date_planned,
            })
            new_line.onchange_product_id()
            # onchange mereset qty ke saran MoQ seller; kembalikan ke Final
            # Quantity lalu hitung ulang harga & packaging untuk qty itu.
            new_line.product_qty = qty
            new_line._onchange_quantity()
            new_line._onchange_suggest_packaging()
            new_line._onchange_update_product_packaging_qty()
            vals = new_line._convert_to_write(new_line._cache)
            vals['order_id'] = order.id
            # Harga tidak boleh 0 bila supplierinfo punya harga.
            if not vals.get('price_unit'):
                seller = product._select_seller(
                    partner_id=vendor, quantity=qty,
                    date=date_planned.date())
                vals['price_unit'] = seller.price if seller else 0.0
            line_vals_list.append(vals)
        OrderLine.create(line_vals_list)

        return {
            'name': _('Request for Quotation (Draft)'),
            'type': 'ir.actions.act_window',
            'res_model': 'purchase.order',
            'view_mode': 'form',
            'res_id': order.id,
        }
