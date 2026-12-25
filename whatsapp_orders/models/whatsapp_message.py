import logging
import re
from datetime import datetime, timezone

from odoo import api, fields, models
from odoo.tools import SQL

_logger = logging.getLogger(__name__)

# Message types that are never part of an order.
IGNORED_TYPES = ('reaction', 'system')


class WhatsappMessage(models.Model):
    _name = 'whatsapp.message'
    _description = 'WhatsApp Message'
    _order = 'date, id'

    order_id = fields.Many2one(
        'whatsapp.order', required=True, ondelete='cascade', index=True)
    wa_message_id = fields.Char(string='WhatsApp ID', required=True)
    direction = fields.Selection(
        [('inbound', 'Received'), ('outbound', 'Sent')], required=True)
    body = fields.Text(string='Message')
    date = fields.Datetime(required=True, default=fields.Datetime.now)

    _wa_message_id_unique = models.Constraint(
        'UNIQUE(wa_message_id)', 'This WhatsApp message is already registered.')

    @api.model
    def _process_payload(self, payload):
        """Register the messages of a webhook notification. Must run as superuser."""
        number_id = self.env['ir.config_parameter'].get_param('whatsapp_orders.phone_number_id')
        for entry in payload.get('entry', []):
            for change in entry.get('changes', []):
                value = change.get('value', {})
                if change.get('field') != 'messages' or not value.get('messages'):
                    continue
                if not number_id or value.get('metadata', {}).get('phone_number_id') != number_id:
                    _logger.warning('WhatsApp message for an unconfigured phone number ignored')
                    continue
                contacts = value.get('contacts', [])
                for message in value['messages']:
                    self._process_message(message, contacts[0] if contacts else {})

    @api.model
    def _process_message(self, message, contact):
        kind = message.get('type')
        if not message.get('id') or kind in IGNORED_TYPES:
            return
        # Meta retries notifications, so the same message can arrive again.
        if self.search_count([('wa_message_id', '=', message['id'])], limit=1):
            return
        sender = re.sub(r'\D', '', message.get('from') or '')
        user_id = message.get('from_user_id') or contact.get('user_id')
        if not sender and not user_id:
            return
        if kind == 'text':
            body = message.get('text', {}).get('body', '')
        else:
            caption = (message.get(kind) or {})
            caption = caption.get('caption', '') if isinstance(caption, dict) else ''
            body = ('[%s] %s' % (kind, caption)).strip()
        date = datetime.fromtimestamp(
            int(message['timestamp']), timezone.utc).replace(tzinfo=None) \
            if message.get('timestamp') else fields.Datetime.now()

        order = self._find_or_create_order(sender, user_id, contact, body, date)
        self.create({
            'order_id': order.id,
            'wa_message_id': message['id'],
            'direction': 'inbound',
            'body': body,
            'date': date,
        })

    @api.model
    def _find_or_create_order(self, sender, user_id, contact, body, date):
        """Add the text to the open draft of this customer, or start a new order."""
        Order = self.env['whatsapp.order']
        domain = [('wa_sender', '=', sender)] if sender else [('wa_user_id', '=', user_id)]
        previous = Order.search(domain, order='id desc', limit=1)
        draft = Order.search(domain + [('state', '=', 'draft')], order='id desc', limit=1)
        if draft:
            draft.write({
                'message': '\n'.join(filter(None, [draft.message, body])),
                'last_inbound_at': max(draft.last_inbound_at or date, date),
            })
            return draft

        partner = previous.partner_id or self._find_partner(sender)
        if not partner:
            name = contact.get('profile', {}).get('name')
            partner = self.env['res.partner'].create({
                'name': name or (sender and '+' + sender) or user_id,
                'phone': sender and '+' + sender,
            })
        configured = self.env['ir.config_parameter'].get_param('whatsapp_orders.user_id')
        user = self.env['res.users'].browse(int(configured or 0)).exists() \
            or self.env.ref('base.user_admin')
        return Order.with_company(user.company_id).create({
            'partner_id': partner.id,
            'user_id': user.id,
            'company_id': user.company_id.id,
            'message': body,
            'date_order': date,
            'wa_sender': sender,
            'wa_user_id': user_id,
            'last_inbound_at': date,
        })

    @api.model
    def _find_partner(self, sender):
        """Match a contact by phone digits, with or without the country code."""
        if not sender:
            return self.env['res.partner']
        self.env['res.partner'].flush_model(['phone', 'active'])
        rows = self.env.execute_query(SQL(
            r"""
            SELECT id
              FROM res_partner
             CROSS JOIN LATERAL regexp_replace(phone, '\D', '', 'g') AS digits
             WHERE active
               AND (digits = %(sender)s
                    OR (phone NOT LIKE '+%%' AND length(digits) >= 9
                        AND right(%(sender)s, length(digits)) = digits))
             ORDER BY digits = %(sender)s DESC, id
             LIMIT 1
            """,
            sender=sender,
        ))
        return self.env['res.partner'].browse(rows[0][0] if rows else [])
