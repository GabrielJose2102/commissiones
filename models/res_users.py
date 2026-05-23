from odoo import fields, models

class ResUsers(models.Model):
    _inherit = 'res.users'

    commission_rule_id = fields.Many2one(
        'commission.rule',
        related='partner_id.commission_rule_id',
        string="Regla de Comisión",
        readonly=False, # Permite editar el campo desde la ficha del usuario
    )