{
    'name': 'FKY Status Sales',
    'version': '15.0.1.12.0',
    'category': 'Sales',
    'summary': 'Show stock information in quotations',
    'description': """
    Adds stock information to quotation/order lines, taken only from the
    exact Stock location (warehouse.lot_stock_id) of each warehouse:

    - On-Hand Qty / Available Qty: the warehouse selected on the Sales Order.
      For draft/sent orders Available Qty deducts the quotation line qty;
      cancel returns the full quantity and confirmed orders use Odoo stock
      reservations (available = quantity - reserved).
    - Adireksa layout (company layout = warehouse): named TOKO / GDADR / GDSM
      columns for the other warehouses; the pair of the selected warehouse is
      hidden automatically.
    - Other layout (company layout = other, e.g. Annapurna): Other On-Hand Qty
      and Other Available Qty = total of all other warehouses of the company
      (archived warehouses included via active_test=False).
    - Availability Status: Available when raw available > 0 and line qty <=
      raw available; otherwise Unavailable.
    - Layout and warehouse roles are configured per company on res.company
      (fky_status_layout, fky_status_wh_*_id), seeded automatically on
      fresh install by post_init_hook and auto-detected from warehouse codes
      on direct upgrade without migration.
    """,
    'depends': ['sale', 'stock'],
    'assets': {
        'web.assets_backend': [
            'fky_status_sales/static/src/css/status_sales.css',
        ],
    },
    'data': [
        'views/sale_order_views.xml',
    ],
    'installable': True,
    'auto_install': False,
    'application': False,
    'post_init_hook': 'post_init_hook',
}
