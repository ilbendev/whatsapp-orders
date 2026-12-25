from odoo import Command, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare


class WhatsappOrder(models.Model):
    _name = 'whatsapp.order'
    _description = 'WhatsApp Order'
    _order = 'date_order desc, id desc'

    name = fields.Char(
        string='Reference', required=True, readonly=True, copy=False, default='New')
    partner_id = fields.Many2one('res.partner', string='Customer', required=True)
    phone = fields.Char(compute='_compute_phone', store=True, readonly=False)
    message = fields.Text(string='Original Message')
    date_order = fields.Datetime(
        string='Received On', required=True, default=fields.Datetime.now, copy=False)
    user_id = fields.Many2one(
        'res.users', string='Salesperson', default=lambda self: self.env.user)
    company_id = fields.Many2one(
        'res.company', required=True, default=lambda self: self.env.company)
    warehouse_id = fields.Many2one(
        'stock.warehouse', required=True, check_company=True,
        compute='_compute_warehouse_id', store=True, readonly=False, precompute=True)
    line_ids = fields.One2many(
        'whatsapp.order.line', 'order_id', string='Order Lines', copy=True)
    state = fields.Selection(
        [('draft', 'Draft'), ('confirmed', 'Confirmed'), ('cancelled', 'Cancelled')],
        string='Status', required=True, readonly=True, copy=False, default='draft')
    sale_order_id = fields.Many2one(
        'sale.order', string='Sales Order', readonly=True, copy=False)
    stock_warning = fields.Text(compute='_compute_stock_warning')

    @api.depends('partner_id')
    def _compute_phone(self):
        for order in self:
            order.phone = order.partner_id.phone

    @api.depends('company_id')
    def _compute_warehouse_id(self):
        for order in self:
            order.warehouse_id = self.env['stock.warehouse'].search(
                [('company_id', '=', order.company_id.id)], limit=1)

    @api.depends('state', 'warehouse_id', 'line_ids.product_id', 'line_ids.quantity')
    def _compute_stock_warning(self):
        for order in self:
            order.stock_warning = order._get_stock_warning()

    def _get_stock_warning(self):
        """Return a message listing the products without enough stock, or False.

        Only draft orders are checked: once confirmed, the delivery reserves the
        goods and the free quantity no longer tells whether this order is covered.
        """
        self.ensure_one()
        if self.state != 'draft':
            return False
        demand = {}
        for line in self.line_ids:
            if line.product_id.is_storable:
                demand[line.product_id] = demand.get(line.product_id, 0.0) + line.quantity
        shortages = []
        for product, quantity in demand.items():
            available = product.with_context(warehouse_id=self.warehouse_id.id).free_qty
            if float_compare(quantity, available, precision_rounding=product.uom_id.rounding) > 0:
                shortages.append(self.env._(
                    '%(product)s: %(quantity)s requested, %(available)s available',
                    product=product.display_name, quantity=quantity, available=available))
        if not shortages:
            return False
        return '\n'.join([self.env._('Not enough stock:')] + shortages)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('whatsapp.order') or 'New'
        return super().create(vals_list)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_confirmed(self):
        if any(order.state == 'confirmed' for order in self):
            raise UserError(self.env._('You cannot delete a confirmed order.'))

    def action_confirm(self):
        self.ensure_one()
        if self.state != 'draft':
            raise UserError(self.env._('Only draft orders can be confirmed.'))
        if not self.line_ids:
            raise UserError(self.env._('Add at least one line before confirming.'))
        warning = self.stock_warning
        sale_order = self.env['sale.order'].with_company(self.company_id).create(
            self._prepare_sale_order_values())
        sale_order.action_confirm()
        self.write({'state': 'confirmed', 'sale_order_id': sale_order.id})
        if not warning:
            return True
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': self.env._('Order confirmed with missing stock'),
                'message': warning,
                'type': 'warning',
                'sticky': True,
                'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
            },
        }

    def _prepare_sale_order_values(self):
        self.ensure_one()
        return {
            'partner_id': self.partner_id.id,
            'user_id': self.user_id.id,
            'company_id': self.company_id.id,
            'warehouse_id': self.warehouse_id.id,
            'origin': self.name,
            'order_line': [
                Command.create({
                    'product_id': line.product_id.id,
                    'product_uom_qty': line.quantity,
                })
                for line in self.line_ids
            ],
        }

    def action_cancel(self):
        if any(order.state != 'draft' for order in self):
            raise UserError(self.env._('Only draft orders can be cancelled.'))
        self.write({'state': 'cancelled'})

    def action_draft(self):
        if any(order.state != 'cancelled' for order in self):
            raise UserError(self.env._('Only cancelled orders can be set back to draft.'))
        self.write({'state': 'draft'})

    def action_view_sale_order(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'sale.order',
            'res_id': self.sale_order_id.id,
            'view_mode': 'form',
        }
