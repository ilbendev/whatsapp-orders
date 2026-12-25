from odoo import fields, models


class WhatsappReply(models.TransientModel):
    _name = 'whatsapp.reply'
    _description = 'Reply on WhatsApp'

    order_id = fields.Many2one('whatsapp.order', required=True, readonly=True)
    body = fields.Text(string='Message', required=True)

    def action_send(self):
        self.ensure_one()
        self.order_id._send_whatsapp(self.body)
        return {'type': 'ir.actions.act_window_close'}
