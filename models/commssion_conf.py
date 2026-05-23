from odoo import models, fields, api

class CommissionRule(models.Model):
    _name = 'commission.rule'
    _description = 'Reglas de Comisión'

    name = fields.Char(string="Nombre", required=True) # Ej: Interno, Externo
    calculation_method = fields.Selection([
        ('salesperson_rule', 'Basado en Regla de Vendedor'),
        ('product_based', 'Basado en Producto')
    ], string="Método de Cálculo", required=True, default='salesperson_rule')

    base_percentage = fields.Float(string="% Base", help="Porcentaje estándar")
    
    # Primer tramo de penalización
    tier1_days = fields.Integer(string="Días Vencimiento (Tramo 1)")
    tier1_percentage = fields.Float(string="% Tramo 1")

    # Segundo tramo de penalización
    tier2_days = fields.Integer(string="Días Vencimiento (Tramo 2)")
    tier2_percentage = fields.Float(string="% Tramo 2")

    salesperson_type = fields.Selection([
        ('internal', 'Interno'),
        ('external', 'Externo'),
        ('special', 'Especial')
    ], string="Tipo de Vendedor")
    partner_ids = fields.One2many('res.partner', 'commission_rule_id', string="Vendedores Asociados")

    company_id = fields.Many2one('res.company', string='Compañía', required=True, default=lambda self: self.env.company)

    _sql_constraints = [
        ('name_company_uniq', 'unique (name, company_id)', 'El nombre de la regla ya existe en esta compañía!')
    ]

    def get_percentage(self, days_late):
        """ Retorna el % según los días de retraso """
        self.ensure_one()
        if days_late > self.tier2_days and self.tier2_days > 0:
            return self.tier2_percentage
        elif days_late > self.tier1_days and self.tier1_days > 0:
            return self.tier1_percentage
        return self.base_percentage
