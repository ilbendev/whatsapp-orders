import hashlib
import hmac
import json
import logging

from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)


class WhatsappWebhook(http.Controller):

    @http.route('/whatsapp/webhook', type='http', auth='public', methods=['GET', 'POST'],
                csrf=False, save_session=False)
    def webhook(self, **params):
        if request.httprequest.method == 'GET':
            return self._verify(params)
        return self._receive()

    def _verify(self, params):
        """Answer the subscription check Meta sends when the webhook is saved."""
        token = request.env['ir.config_parameter'].sudo().get_param('whatsapp_orders.verify_token')
        if (token and params.get('hub.mode') == 'subscribe'
                and hmac.compare_digest(params.get('hub.verify_token', '').encode(), token.encode())):
            return request.make_response(
                params.get('hub.challenge', ''), headers=[('Content-Type', 'text/plain')])
        return request.make_response('Forbidden', status=403)

    def _receive(self):
        secret = request.env['ir.config_parameter'].sudo().get_param('whatsapp_orders.app_secret')
        body = request.httprequest.get_data()
        signature = request.httprequest.headers.get('X-Hub-Signature-256', '')
        expected = 'sha256=' + hmac.new((secret or '').encode(), body, hashlib.sha256).hexdigest()
        if not secret or not hmac.compare_digest(signature.encode(), expected.encode()):
            _logger.warning('WhatsApp webhook rejected: invalid signature or missing App Secret')
            return request.make_response('Forbidden', status=403)
        try:
            payload = json.loads(body)
        except ValueError:
            return request.make_response('Bad request', status=400)
        request.env['whatsapp.message'].sudo()._process_payload(payload)
        return request.make_response('OK')
