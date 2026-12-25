import hashlib
import hmac
import json
import time
from datetime import timedelta
from unittest.mock import patch

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import Form, HttpCase, new_test_user, tagged
from odoo.tools import mute_logger

POST = 'odoo.addons.whatsapp_orders.models.whatsapp_order_messaging.requests.post'
SECRET = 'test-app-secret'


@tagged('post_install', '-at_install')
class TestWhatsappIntegration(HttpCase):

    def setUp(self):
        super().setUp()
        self.user = new_test_user(
            self.env, login='wa_inbox', groups='whatsapp_orders.group_whatsapp_user')
        parameters = self.env['ir.config_parameter']
        for key, value in {
            'app_secret': SECRET,
            'verify_token': 'test-verify',
            'access_token': 'test-token',
            'phone_number_id': '1000',
            'user_id': str(self.user.id),
        }.items():
            parameters.set_param('whatsapp_orders.' + key, value)

    def _webhook(self, message_id, text='2 mugs please', sender='34699111222',
                 number_id='1000', secret=SECRET):
        body = json.dumps({'object': 'whatsapp_business_account', 'entry': [{'changes': [{
            'field': 'messages',
            'value': {
                'metadata': {'phone_number_id': number_id},
                'contacts': [{'profile': {'name': 'Ana Test'}}],
                'messages': [{
                    'from': sender, 'id': message_id, 'timestamp': str(int(time.time())),
                    'type': 'text', 'text': {'body': text},
                }],
            },
        }]}]}).encode()
        signature = 'sha256=' + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        return self.url_open('/whatsapp/webhook', data=body, headers={
            'Content-Type': 'application/json', 'X-Hub-Signature-256': signature})

    def _orders(self, sender='34699111222'):
        return self.env['whatsapp.order'].search([('wa_sender', '=', sender)])

    def test_verification(self):
        url = '/whatsapp/webhook?hub.mode=subscribe&hub.challenge=12345&hub.verify_token='
        response = self.url_open(url + 'test-verify')
        self.assertEqual((response.status_code, response.text), (200, '12345'))
        self.assertEqual(self.url_open(url + 'wrong').status_code, 403)

    @mute_logger('odoo.addons.whatsapp_orders.controllers.webhook')
    def test_bad_signature_is_rejected(self):
        self.assertEqual(self._webhook('wamid.1', secret='other').status_code, 403)
        self.assertFalse(self._orders())

    def test_message_creates_draft_order_once(self):
        self.assertEqual(self._webhook('wamid.1').status_code, 200)
        self.assertEqual(self._webhook('wamid.1').status_code, 200)
        order = self._orders()
        self.assertEqual(len(order), 1)
        self.assertEqual(order.state, 'draft')
        self.assertEqual(order.user_id, self.user)
        self.assertEqual(order.partner_id.name, 'Ana Test')
        self.assertEqual(order.message, '2 mugs please')
        self.assertEqual(len(order.wa_message_ids), 1)
        self.assertFalse(order.line_ids)

    def test_follow_up_joins_draft(self):
        self._webhook('wamid.1')
        self._webhook('wamid.2', text='and 1 coffee')
        order = self._orders()
        self.assertEqual(order.message, '2 mugs please\nand 1 coffee')
        order.action_cancel()
        self._webhook('wamid.3')
        self.assertEqual(len(self._orders()), 2)
        self.assertEqual(len(self._orders().partner_id), 1)

    def test_known_contact_without_country_code(self):
        partner = self.env['res.partner'].create({'name': 'Known', 'phone': '699 33 44 55'})
        self._webhook('wamid.1', sender='34699334455')
        self.assertEqual(self._orders('34699334455').partner_id, partner)

    @mute_logger('odoo.addons.whatsapp_orders.models.whatsapp_message')
    def test_other_phone_number_is_ignored(self):
        self._webhook('wamid.1', number_id='9999')
        self.assertFalse(self._orders())

    def test_reply(self):
        self._webhook('wamid.1')
        order = self._orders().with_user(self.user)
        with patch(POST) as post:
            post.return_value.ok = True
            post.return_value.json.return_value = {'messages': [{'id': 'wamid.out'}]}
            order._send_whatsapp('On its way')
        self.assertEqual(post.call_args.kwargs['json']['to'], '+34699111222')
        self.assertEqual(order.wa_message_ids.mapped('direction'), ['inbound', 'outbound'])

    def test_reply_rejected_by_api(self):
        self._webhook('wamid.1')
        with patch(POST) as post:
            post.return_value.ok = False
            post.return_value.json.return_value = {'error': {'message': 'bad token'}}
            with self.assertRaisesRegex(UserError, 'bad token'):
                self._orders()._send_whatsapp('Hello')

    def test_no_reply_after_24_hours(self):
        self._webhook('wamid.1')
        order = self._orders()
        order.wa_message_ids.date = fields.Datetime.now() - timedelta(hours=25)
        with patch(POST) as post, self.assertRaises(UserError):
            order._send_whatsapp('Hello')
        post.assert_not_called()

    def test_window_follows_the_customer_across_orders(self):
        self._webhook('wamid.1')
        order = self._orders()
        product = self.env['product.product'].create({'name': 'Mug', 'type': 'consu'})
        order.line_ids = [Command.create({'product_id': product.id, 'quantity': 1})]
        order.action_confirm()
        order.wa_message_ids.date = fields.Datetime.now() - timedelta(hours=25)
        self._webhook('wamid.2', text='Where is my order?')
        with patch(POST) as post:
            post.return_value.ok = True
            post.return_value.json.return_value = {'messages': [{'id': 'wamid.out'}]}
            order.with_user(self.user)._send_whatsapp('On its way')
        post.assert_called_once()

    def test_reply_from_dialog(self):
        self._webhook('wamid.1')
        order = self._orders().with_user(self.user)
        action = order.action_open_reply()
        form = Form(order.env['whatsapp.reply'].with_context(**action['context']))
        form.body = 'Thanks!'
        wizard = form.save()
        with patch(POST) as post:
            post.return_value.ok = True
            post.return_value.json.return_value = {'messages': [{'id': 'wamid.out'}]}
            wizard.action_send()
        self.assertEqual(post.call_args.kwargs['json']['text'], {'body': 'Thanks!'})
