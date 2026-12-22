# -*- coding: utf-8 -*-
from odoo import api, fields, models


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    fky_destination_documents = fields.Char(
        string='Destination Documents',
        compute='_compute_fky_destination_documents',
        help='Dokumen lanjutan yang terbentuk dari picking ini. Berguna saat '
             'beberapa transfer bergabung ke satu dokumen tujuan, karena '
             'dokumen tujuan hanya muncul satu.',
    )

    @api.depends('move_lines.move_dest_ids.picking_id.name')
    def _compute_fky_destination_documents(self):
        for picking in self:
            names = []
            for move in picking.move_lines:
                for dest in move.move_dest_ids.picking_id:
                    if dest.name and dest.name not in names:
                        names.append(dest.name)
            picking.fky_destination_documents = ', '.join(names)
