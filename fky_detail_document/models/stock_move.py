# -*- coding: utf-8 -*-
from odoo import models

SEPARATOR = ', '
MAX_LEN = 255


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _assign_picking(self):
        """Isi Source Document dengan SEMUA dokumen sumber.

        Saat beberapa move bergabung ke satu picking, Odoo mengosongkan field
        `origin` (lihat `_assign_picking`: ``vals['origin'] = False`` ketika
        origin move berbeda). Akibatnya dokumen sumber kedua dan seterusnya
        tidak terbaca.

        Method ini menulis ulang `origin` dari relasi `move_orig_ids`, yang
        menyimpan seluruh move asal, sehingga semua dokumen sumber tampil.
        """
        res = super()._assign_picking()

        for picking in self.mapped('picking_id'):
            names = []
            for move in picking.move_lines:
                for source_move in move.move_orig_ids:
                    source_name = source_move.picking_id.name
                    if source_name and source_name not in names:
                        names.append(source_name)
            if not names:
                continue
            origin = SEPARATOR.join(names)
            if picking.origin != origin:
                picking.sudo().write({'origin': origin[:MAX_LEN]})

        return res
