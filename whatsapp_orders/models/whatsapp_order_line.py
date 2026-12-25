from odoo import fields, models


class WhatsappOrderLine(models.Model):
    _name = 'whatsapp.order.line'
    _description = 'WhatsApp Order Line'

    order_id = fields.Many2one(
        'whatsapp.order', string='Order', required=True, ondelete='cascade', index=True)
    product_id = fields.Many2one(
        'product.product', string='Product', required=True,
        domain=[('sale_ok', '=', True)])
    quantity = fields.Float(digits='Product Unit', required=True, default=1.0)
    uom_id = fields.Many2one(related='product_id.uom_id', string='Unit')

    _quantity_positive = models.Constraint(
        'CHECK(quantity > 0)', 'The quantity must be greater than zero.')
