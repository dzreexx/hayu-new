{
    'name': 'FKY Specific Pricelist',
    'version': '15.0.1.10.0',
    'category': 'Sales',
    'summary': 'Per-customer pricelist allowlist + block selling below cost '
               '(with manager-only per-order override)',
    'author': 'FKY',
    'license': 'LGPL-3',
    'depends': ['sale', 'aos_sale_pricelist'],
    'data': [
        'views/product_pricelist_views.xml',
        'views/sale_order_views.xml',
    ],
    'installable': True,
    'application': False,
}
