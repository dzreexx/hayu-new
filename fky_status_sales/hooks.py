# -*- coding: utf-8 -*-
"""Seed the per-company Status Sales stock layout configuration.

Runs automatically on fresh install through post_init_hook so a new database
gets the correct layout without relying on a migration script:

- Companies that own GDADR/GDSM warehouses use the named layout and their
  warehouse ids are stored (so later code renames/archiving do not change
  the displayed values).
- Other companies use the generic 'other' layout (sum of other warehouses).
"""

from odoo import api, SUPERUSER_ID


def seed_company_layout(env):
    """Fill fky_status_* fields on every company that has no layout yet."""
    Company = env['res.company'].sudo()
    Warehouse = env['stock.warehouse'].sudo().with_context(active_test=False)

    for company in Company.search([]):
        whs = Warehouse.search([('company_id', '=', company.id)])
        by_code = {w.code: w for w in whs}
        if 'GDADR' in by_code or 'GDSM' in by_code:
            toko = by_code.get('TKADR') or by_code.get('TKANA') \
                or whs.filtered(lambda w: w.code in ('TKADR', 'TKANA'))[:1]
            company.write({
                'fky_status_layout': 'warehouse',
                'fky_status_wh_toko_id': toko.id if toko else False,
                'fky_status_wh_gudang_id':
                    by_code['GDADR'].id if by_code.get('GDADR') else False,
                'fky_status_wh_gdsm_id':
                    by_code['GDSM'].id if by_code.get('GDSM') else False,
            })
        else:
            company.write({
                'fky_status_layout': 'other',
                'fky_status_wh_toko_id': False,
                'fky_status_wh_gudang_id': False,
                'fky_status_wh_gdsm_id': False,
            })


def post_init_hook(cr, registry):
    env = api.Environment(cr, SUPERUSER_ID, {})
    seed_company_layout(env)
