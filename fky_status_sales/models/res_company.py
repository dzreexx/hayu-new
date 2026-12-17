from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    fky_status_layout = fields.Selection([
        ('warehouse', 'Warehouse Columns (TOKO/GDADR/GDSM)'),
        ('other', 'Other Warehouse Summary'),
    ], string='Status Sales Stock Layout',
        help='Determines the stock columns shown on quotation lines for this company.\n'
             'warehouse = selected warehouse + named TOKO/GDADR/GDSM columns.\n'
             'other = selected warehouse + total of all other warehouses.\n'
             'Empty = auto-detect from warehouse codes (GDADR/GDSM -> warehouse, '
             'otherwise other).')
    fky_status_wh_toko_id = fields.Many2one(
        'stock.warehouse', string='Status Sales TOKO Warehouse',
        ondelete='set null')
    fky_status_wh_gudang_id = fields.Many2one(
        'stock.warehouse', string='Status Sales Gudang Warehouse',
        ondelete='set null')
    fky_status_wh_gdsm_id = fields.Many2one(
        'stock.warehouse', string='Status Sales GDSM Warehouse',
        ondelete='set null')

    def _fky_status_effective_layout(self):
        """Return configured layout, or auto-detect it from warehouse codes.

        This keeps direct module upgrades working even without a migration:
        existing companies have fky_status_layout empty until configured, so
        companies owning GDADR/GDSM automatically use the named warehouse
        layout while others use the generic 'other' layout.
        """
        self.ensure_one()
        if self.fky_status_layout:
            return self.fky_status_layout
        Warehouse = self.env['stock.warehouse'].sudo().with_context(active_test=False)
        whs = Warehouse.search([('company_id', '=', self.id)])
        if any(w.code in ('GDADR', 'GDSM') for w in whs):
            return 'warehouse'
        return 'other'
