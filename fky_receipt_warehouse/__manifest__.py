{
    'name': 'FKY Receipt Warehouse',
    'version': '15.0.1.2.0',
    'category': 'Inventory/Purchase',
    'summary': 'Change PO receipt warehouse with no-gap numbering, active receipt type filter, for all companies',
    'description': """
    Lets warehouse staff change the destination warehouse of an open incoming
    receipt created from a purchase order, including a backorder, before it is
    validated, so goods can be received directly into the actual warehouse
    such as GDSM/Stock without creating an extra internal transfer or mutation.

    No-gap receipt numbering: the receipt number follows the incoming operation
    type sequence of the destination warehouse, for example GDADR/IN/... becomes
    GDSM/IN/.... Before taking a number from the destination sequence, the
    previous number is returned to its source sequence when the source sequence
    uses the no_gap implementation without date range, the number is still the
    latest allocated number of that sequence, and no other receipt has already
    consumed the next number.

    In that case switching warehouses from GDADR to GDSM returns the unused
    GDADR number to its sequence, and switching back from GDSM to GDADR reuses
    the same GDADR number. Repeated switches before validation therefore do not
    create unused gaps and do not advance the receipt sequences needlessly. The
    rule is generic and applies to every company, including PT. ADIREKSA BUANA
    SAKTI (for example GDADR and GDSM) and PT. ANNAPURNA HATEJA MANDIRI (for
    example GDANA): the source and target sequence are always resolved from the
    selected warehouse operation type in the receipt's company and are never
    hardcoded to one company or warehouse.

    If another receipt already consumed the next number of the source sequence,
    or the sequence uses the standard PostgreSQL implementation, the old number
    cannot be returned safely and may remain a gap. Gaps already created before
    this version are not repaired automatically.

    Other behaviour: only available for incoming receipts before done or cancel
    and before any quantity done is entered, blocked for inactive or
    cross-company warehouses. The Ubah Gudang Penerimaan button is shown only
    when the receipt's company has at least one other active warehouse with an
    active incoming receipt operation type; for a company with only one such
    warehouse (for example PT. Annapurna Hateja Mandiri with only GDANA
    active) the button is hidden automatically. The destination Gudang
    Penerimaan dropdown filters to active warehouses of the same company whose
    in_type_id is an active incoming operation type and excludes the current
    warehouse, so TOKO ADIREKSA and TOKO ANNAPURNA (inactive Receipts types) do
    not appear in the filter. On Purchase Orders, the Deliver To picking type
    dropdown is also filtered to active receipt operation types that are the
    active warehouse in_type_id of the order's company; TOKO warehouses and
    return operation types are not offered. Updates the picking type,
    destination location, moves, move lines and move references, and updates
    the linked purchase order operation type when no other open receipt exists.
    Changes are logged in the receipt and purchase order chatter, including
    whether the old number was returned to its source sequence. The module adds
    no persistent models, menus, crons or server actions, and the wizard and
    inherited view are removed cleanly on uninstall.
    """,
    'author': 'FKY',
    'depends': ['purchase_stock'],
    'data': [
        'security/ir.model.access.csv',
        'views/stock_picking_views.xml',
        'views/purchase_order_views.xml',
        'wizard/receiving_warehouse_wizard_views.xml',
    ],
    'installable': True,
    'auto_install': False,
    'application': False,
    'license': 'LGPL-3',
}
