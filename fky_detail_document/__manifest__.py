# -*- coding: utf-8 -*-
{
    'name': 'FKY Detail Document',
    'version': '15.0.1.3.0',
    'summary': 'Tampilkan semua Source Document dan Destination Documents pada transfer gabungan',
    'description': """
Odoo menggabungkan beberapa transfer ke dalam satu dokumen (picking) selama
dokumen tersebut belum selesai. Sayangnya field Source Document hanya menyimpan
asal dari transfer pertama, sehingga dokumen sumber berikutnya tidak terbaca.

Modul ini menambahkan semua dokumen sumber ke field Source Document setiap kali
sebuah picking menerima move baru.
""",
    'author': 'FKY',
    'category': 'Inventory/Inventory',
    'depends': ['stock'],
    'data': ['views/stock_picking_views.xml'],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
