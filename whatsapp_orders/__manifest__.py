{
    'name': 'WhatsApp Orders',
    'version': '19.0.1.1.0',
    'summary': 'Register orders received by WhatsApp and turn them into sales orders',
    'category': 'Sales',
    'license': 'LGPL-3',
    'depends': ['sale_management', 'sale_stock'],
    'data': [
        'security/whatsapp_orders_security.xml',
        'security/ir.model.access.csv',
        'data/ir_sequence_data.xml',
        'views/whatsapp_order_views.xml',
        'views/whatsapp_messaging_views.xml',
    ],
    'demo': [
        'demo/whatsapp_orders_demo.xml',
    ],
    'application': True,
}
