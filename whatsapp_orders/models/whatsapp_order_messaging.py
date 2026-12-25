from datetime import timedelta

import requests

from odoo import fields, models
from odoo.exceptions import UserError

GRAPH_URL = 'https://graph.facebook.com/v27.0'


class WhatsappOrder(models.Model):
    _inherit = 'whatsapp.order'

    wa_sender = fields.Char(string='WhatsApp Number', readonly=True, copy=False, index=True)
    wa_user_id = fields.Char(string='WhatsApp User ID', readonly=True, copy=False, index=True)
    last_inbound_at = fields.Datetime(string='Last Message On', readonly=True, copy=False)
    wa_message_ids = fields.One2many(
        'whatsapp.message', 'order_id', string='Conversation', readonly=True)

    def action_open_reply(self):
        self.ensure_one()
        body = ''
        if self.state == 'confirmed':
            body = self.env._(
                'Hi %(customer)s, your order %(order)s is confirmed.',
                customer=self.partner_id.name, order=self.name)
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Reply on WhatsApp'),
            'res_model': 'whatsapp.reply',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_order_id': self.id, 'default_body': body},
        }

    def _send_whatsapp(self, body):
        self.ensure_one()
        self.check_access('write')
        if not self.wa_sender:
            raise UserError(self.env._('This order has no WhatsApp number to reply to.'))
        # The window belongs to the customer, not to one order: a later message
        # may have opened another order. Access to this one was checked above.
        last_message = self.env['whatsapp.message'].sudo().search([
            ('direction', '=', 'inbound'),
            ('order_id.wa_sender', '=', self.wa_sender),
            ('order_id.company_id', '=', self.company_id.id),
        ], order='date desc', limit=1)
        limit = fields.Datetime.now() - timedelta(hours=24)
        if not last_message or last_message.date < limit:
            raise UserError(self.env._(
                'The customer has not written in the last 24 hours. WhatsApp only allows '
                'approved templates now, which this module does not send.'))
        parameters = self.env['ir.config_parameter'].sudo()
        token = parameters.get_param('whatsapp_orders.access_token')
        number_id = parameters.get_param('whatsapp_orders.phone_number_id')
        if not token or not number_id:
            raise UserError(self.env._('WhatsApp is not configured. Ask your administrator.'))
        try:
            response = requests.post(
                '%s/%s/messages' % (GRAPH_URL, number_id),
                headers={'Authorization': 'Bearer %s' % token},
                json={
                    'messaging_product': 'whatsapp',
                    'recipient_type': 'individual',
                    'to': '+' + self.wa_sender,
                    'type': 'text',
                    'text': {'body': body},
                },
                timeout=10,
            )
            data = response.json()
        except (requests.RequestException, ValueError) as error:
            raise UserError(self.env._('Could not reach WhatsApp. Try again later.')) from error
        if not response.ok:
            raise UserError(self.env._(
                'WhatsApp rejected the message: %s',
                data.get('error', {}).get('message', response.status_code)))
        self.env['whatsapp.message'].sudo().create({
            'order_id': self.id,
            'wa_message_id': data['messages'][0]['id'],
            'direction': 'outbound',
            'body': body,
        })
