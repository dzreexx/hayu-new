# -*- coding: utf-8 -*-
from odoo import api, fields, models


class StockPickingType(models.Model):
    _inherit = 'stock.picking.type'

    fky_is_active_receipt_type = fields.Boolean(
        string='Active Warehouse Receipt Type',
        compute='_compute_fky_is_active_receipt_type',
        search='_search_fky_is_active_receipt_type',
        help='True untuk Operation Type incoming yang menjadi in_type_id aktif '
             'dari warehouse aktif (bukan tipe retur atau toko yang receipt '
             'type-nya nonaktif).',
    )

    @api.model
    def _fky_active_receipt_type_ids(self):
        warehouses = self.env['stock.warehouse'].sudo().search([
            ('active', '=', True),
        ])
        types = warehouses.filtered(
            lambda w: w.active
            and w.in_type_id
            and w.in_type_id.active
            and w.in_type_id.code == 'incoming'
        ).mapped('in_type_id')
        return types.ids

    def _compute_fky_is_active_receipt_type(self):
        active_ids = set(self._fky_active_receipt_type_ids())
        for rec in self:
            rec.fky_is_active_receipt_type = rec.id in active_ids

    @api.model
    def _search_fky_is_active_receipt_type(self, operator, value):
        active_ids = self._fky_active_receipt_type_ids()
        if (operator == '=' and value) or (operator == '!=' and not value):
            return [('id', 'in', active_ids)]
        if (operator == '=' and not value) or (operator == '!=' and value):
            return [('id', 'not in', active_ids)]
        if operator in ('in', 'not in'):
            values = value if isinstance(value, (list, tuple, set)) else [value]
            if operator == 'in':
                return [('id', 'in', [i for i in active_ids if i in values])]
            return [('id', 'in', [i for i in active_ids if i not in values])]
        return [('id', 'in', active_ids)]
