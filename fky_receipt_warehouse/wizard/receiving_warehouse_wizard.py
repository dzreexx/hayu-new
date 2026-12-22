# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class ReceivingWarehouseWizard(models.TransientModel):
    _name = 'fky.receiving.warehouse.wizard'
    _description = 'Ubah Gudang Penerimaan Receipt'

    picking_id = fields.Many2one(
        'stock.picking',
        string='Receipt',
        required=True,
        readonly=True,
        ondelete='cascade',
    )
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        related='picking_id.company_id',
        readonly=True,
    )
    current_picking_type_id = fields.Many2one(
        'stock.picking.type',
        string='Operation Type Saat Ini',
        related='picking_id.picking_type_id',
        readonly=True,
    )
    current_warehouse_id = fields.Many2one(
        'stock.warehouse',
        string='Gudang Saat Ini',
        related='picking_id.picking_type_id.warehouse_id',
        readonly=True,
    )
    current_destination_id = fields.Many2one(
        'stock.location',
        string='Tujuan Saat Ini',
        related='picking_id.location_dest_id',
        readonly=True,
    )
    warehouse_id = fields.Many2one(
        'stock.warehouse',
        string='Gudang Penerimaan Tujuan',
        required=True,
        ondelete='restrict',
    )

    def action_apply(self):
        self.ensure_one()
        picking = self.picking_id
        if not picking:
            raise UserError(_('Receipt tidak ditemukan.'))
        picking._fky_change_receiving_warehouse(self.warehouse_id)
        return {
            'type': 'ir.actions.act_window',
            'name': _('Receipt'),
            'res_model': 'stock.picking',
            'res_id': picking.id,
            'view_mode': 'form',
            'views': [[False, 'form']],
            'target': 'current',
        }
