# -*- coding: utf-8 -*-
from odoo import _, api, fields, models


class ProductPricelist(models.Model):
    _inherit = 'product.pricelist'

    customer_ids = fields.Many2many(
        'res.partner',
        'fky_pricelist_customer_rel',
        'pricelist_id',
        'partner_id',
        string='Specific Customer',
        domain=[('customer_rank', '>', 0)],
        help='Customers allowed to use this pricelist.\n'
             'Empty = this pricelist applies to ALL customers (standard '
             'Odoo behaviour).\n'
             'Filled = only the listed customers see this pricelist in '
             'quotations.',
    )

    def _fky_is_restricted(self):
        """True when this pricelist is limited to specific customers."""
        self.ensure_one()
        return bool(self.customer_ids)

    @api.model
    def _fky_available_for_partner(self, partner, company=None):
        """Return pricelists the given partner is allowed to use IN company.

        A pricelist is allowed when:
        * it belongs to ``company`` (or is shared, ``company_id = False``),
        * AND it has no ``customer_ids`` (unrestricted), or lists the partner.

        The company filter is NOT optional in practice: pricelists are
        company-specific master data, and returning the other company's
        pricelists here would let a user pick one that does not belong to the
        order being edited.
        """
        domain = [('active', '=', True)]
        if company:
            domain += ['|', ('company_id', '=', False),
                       ('company_id', '=', company.id)]
        if not partner:
            # No partner chosen yet: only unrestricted pricelists are safe.
            return self.search(domain + [('customer_ids', '=', False)])
        return self.search(domain + [
            '|', ('customer_ids', '=', False),
            ('customer_ids', 'in', partner.ids),
        ])

    @api.model
    def _fky_check_partner_pricelist(self, partner, pricelist, company=None):
        """Raise when ``pricelist`` cannot be used for this partner/company.

        Returns True when the combination is allowed.
        """
        if not pricelist or not partner:
            return True
        # Company isolation first: a pricelist of the other company must
        # never be used on this order, whatever its customer list says.
        if company and pricelist.company_id \
                and pricelist.company_id != company:
            raise models.ValidationError(_(
                'Pricelist "%(pricelist)s" belongs to %(own)s and cannot be '
                'used on an order of %(target)s.',
                pricelist=pricelist.display_name,
                own=pricelist.company_id.display_name,
                target=company.display_name,
            ))
        if not pricelist.customer_ids:
            return True
        if partner in pricelist.customer_ids:
            return True
        raise models.ValidationError(_(
            'Pricelist "%(pricelist)s" is restricted to: %(customers)s.\n'
            'Customer "%(partner)s" is not allowed to use it.',
            pricelist=pricelist.display_name,
            customers=', '.join(pricelist.customer_ids.mapped('display_name')),
            partner=partner.display_name,
        ))
