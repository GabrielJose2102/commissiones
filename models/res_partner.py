from odoo import models, fields

class ResPartner(models.Model):
    _inherit = 'res.partner'

    commission_rule_id = fields.Many2one('commission.rule', string="Regla de Comisión")
