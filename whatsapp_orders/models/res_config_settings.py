from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    whatsapp_phone_number_id = fields.Char(
        string='Phone Number ID', config_parameter='whatsapp_orders.phone_number_id')
    whatsapp_access_token = fields.Char(
        string='Access Token', config_parameter='whatsapp_orders.access_token')
    whatsapp_app_secret = fields.Char(
        string='App Secret', config_parameter='whatsapp_orders.app_secret')
    whatsapp_verify_token = fields.Char(
        string='Verify Token', config_parameter='whatsapp_orders.verify_token')
    whatsapp_user_id = fields.Many2one(
        'res.users', string='Salesperson for Incoming Orders',
        domain=[('share', '=', False)], config_parameter='whatsapp_orders.user_id')
