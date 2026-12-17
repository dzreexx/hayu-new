from odoo import fields, models, api


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    fky_warehouse_code = fields.Char(
        string='Warehouse Code',
        related='warehouse_id.code',
        readonly=True,
        store=False,
        help='Technical field used to show/hide warehouse stock columns on order lines.',
    )
    fky_use_other_fields = fields.Boolean(
        string='Other Warehouse Layout',
        compute='_compute_fky_use_other_fields',
        store=False,
        help='Technical: True when the company layout is "other" '
             '(generic On-Hand / Available / Other On-Hand / Other Available columns).',
    )

    @api.depends('company_id.fky_status_layout')
    def _compute_fky_use_other_fields(self):
        for order in self:
            company = (order.company_id or self.env.company).sudo()
            order.fky_use_other_fields = (
                company._fky_status_effective_layout() == 'other')
