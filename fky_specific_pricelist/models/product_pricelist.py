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

        Three restrictions are COMBINED here — none of them may overwrite
        another one:

        * **Group Class** (owned by ``aos_cashback``) — the partner's
          ``group_class_id`` must match the pricelist's ``group_class_id``,
          with exactly the same strictness as the domain that module puts on
          ``sale.order.pricelist_id``:
          ``[('group_class_id', '=', group_class_id)]``.  A partner with no
          class therefore only matches pricelists with no class; the rule is
          NOT relaxed here, because the class rule belongs to
          ``aos_cashback``.
        * **Company** — pricelists are company-specific master data; the
          other company's pricelists must never show up on this order.
        * **Specific Customer** — empty ``customer_ids`` means "applies to
          every customer of that class"; otherwise the partner must be
          listed.
        """
        domain = [('active', '=', True)]
        if company:
            domain += ['|', ('company_id', '=', False),
                       ('company_id', '=', company.id)]
        group_class_id = partner.group_class_id.id if partner else False
        domain += [('group_class_id', '=', group_class_id)]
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
        # Group Class dulu (aturan milik aos_cashback): pricelist kelas lain
        # tidak boleh dipakai, apa pun isi customer_ids-nya.
        self._fky_check_group_class(partner, pricelist)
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

    @api.model
    def _fky_check_group_class(self, partner, pricelist):
        """Raise when the pricelist belongs to another Group Class.

        The Group Class rule is owned by ``aos_cashback`` (its view domain on
        ``sale.order.pricelist_id`` is
        ``[('group_class_id', '=', group_class_id)]``).  This module only
        makes sure that the Specific Customer restriction never bypasses it.
        """
        if not pricelist or not partner:
            return True
        partner_class = partner.group_class_id
        if pricelist.group_class_id == partner_class:
            return True
        raise models.ValidationError(_(
            'Pricelist "%(pricelist)s" is for Group Class "%(own_class)s", '
            'but customer "%(partner)s" is Group Class "%(partner_class)s". '
            'Pick a pricelist that matches the customer Group Class.',
            pricelist=pricelist.display_name,
            own_class=pricelist.group_class_id.display_name or _('none'),
            partner=partner.display_name,
            partner_class=partner_class.display_name or _('none'),
        ))
