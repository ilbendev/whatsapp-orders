from odoo import Command
from psycopg2.errors import CheckViolation

from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger


@tagged('post_install', '-at_install')
class TestWhatsappOrder(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = new_test_user(
            cls.env, login='wa_user', groups='whatsapp_orders.group_whatsapp_user')
        cls.other_user = new_test_user(
            cls.env, login='wa_other', groups='whatsapp_orders.group_whatsapp_user')
        cls.manager = new_test_user(
            cls.env, login='wa_manager', groups='whatsapp_orders.group_whatsapp_manager')
        cls.employee = new_test_user(cls.env, login='wa_employee', groups='base.group_user')
        cls.partner = cls.env['res.partner'].create(
            {'name': 'Test Customer', 'phone': '+34 600 000 000'})
        cls.product = cls.env['product.product'].create(
            {'name': 'Test Product', 'type': 'consu', 'is_storable': True})
        warehouse = cls.env['stock.warehouse'].search(
            [('company_id', '=', cls.env.company.id)], limit=1)
        cls.env['stock.quant']._update_available_quantity(
            cls.product, warehouse.lot_stock_id, 5)

    def _create_order(self, *quantities, user=None):
        return self.env['whatsapp.order'].with_user(user or self.user).create({
            'partner_id': self.partner.id,
            'line_ids': [
                Command.create({'product_id': self.product.id, 'quantity': quantity})
                for quantity in quantities
            ],
        })

    def test_defaults(self):
        order = self._create_order(1)
        self.assertTrue(order.name.startswith('WA/'))
        self.assertEqual(order.phone, self.partner.phone)
        self.assertEqual(order.state, 'draft')
        self.assertTrue(order.warehouse_id)

    def test_confirm_creates_sale_order(self):
        order = self._create_order(2)
        self.assertFalse(order.stock_warning)
        self.assertIs(order.action_confirm(), True)
        self.assertEqual(order.state, 'confirmed')
        sale_order = order.sale_order_id
        self.assertEqual(sale_order.state, 'sale')
        self.assertEqual(sale_order.partner_id, self.partner)
        self.assertEqual(sale_order.origin, order.name)
        self.assertEqual(sale_order.order_line.product_uom_qty, 2)
        self.assertTrue(sale_order.picking_ids)

    def test_confirm_twice(self):
        order = self._create_order(1)
        order.action_confirm()
        with self.assertRaises(UserError):
            order.action_confirm()

    def test_confirm_without_lines(self):
        with self.assertRaises(UserError):
            self._create_order().action_confirm()

    def test_missing_stock_warns_but_confirms(self):
        order = self._create_order(8)
        self.assertIn(self.product.name, order.stock_warning)
        result = order.action_confirm()
        self.assertEqual(result['params']['type'], 'warning')
        self.assertEqual(order.state, 'confirmed')

    def test_repeated_product_is_added_up(self):
        self.assertTrue(self._create_order(3, 3).stock_warning)

    @mute_logger('odoo.sql_db')
    def test_quantity_must_be_positive(self):
        with self.assertRaises(CheckViolation):
            self._create_order(0)

    def test_users_only_see_their_orders(self):
        order = self._create_order(1)
        with self.assertRaises(AccessError):
            order.with_user(self.other_user).read(['name'])
        with self.assertRaises(AccessError):
            order.line_ids.with_user(self.other_user).read(['quantity'])
        self.assertEqual(order.with_user(self.manager).name, order.name)

    def test_employee_has_no_access(self):
        with self.assertRaises(AccessError):
            self._create_order(1, user=self.employee)

    def test_only_manager_can_delete(self):
        order = self._create_order(1)
        with self.assertRaises(AccessError):
            order.unlink()
        order.with_user(self.manager).unlink()

    def test_confirmed_order_cannot_be_deleted(self):
        order = self._create_order(1)
        order.action_confirm()
        with self.assertRaises(UserError):
            order.with_user(self.manager).unlink()

    def test_cancel_and_back_to_draft(self):
        order = self._create_order(1)
        order.action_cancel()
        with self.assertRaises(UserError):
            order.action_confirm()
        order.action_draft()
        self.assertEqual(order.state, 'draft')
