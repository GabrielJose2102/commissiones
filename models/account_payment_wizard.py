from odoo import models, fields, api, _
from odoo.exceptions import UserError

class CommissionPaymentWizard(models.TransientModel):
    _name = 'commission.payment.wizard'
    _description = 'Wizard de Pago de Comisiones'

    settlement_id = fields.Many2one('commission.settlement', string="Liquidación Vendedor")
    group_settlement_id = fields.Many2one('commission.settlement.group', string="Grupo de Liquidación")
    partner_id = fields.Many2one('res.partner', string="Pagar a")
    
    company_id = fields.Many2one('res.company', string='Compañía', required=True)
    journal_id = fields.Many2one(
        'account.journal',
        string="Diario de Pago",
        # Filtrar por compañía de la liquidación
        domain="[('type', 'in', ('bank', 'cash')), ('company_id', '=', company_id)]",
        required=True
    )
    payment_date = fields.Date(string="Fecha de Pago", default=fields.Date.context_today)
    
    # Moneda y Tasa
    currency_id = fields.Many2one(
        'res.currency',
        string="Moneda de Pago",
        required=True,
        default=lambda self: self.env.company.currency_id
    )

    # Monto original que viene desde la liquidación
    amount = fields.Monetary(string="Monto Comisión")

    # ============================
    # Inicializar converted_amount
    # ============================
    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)

        # Si viene default_amount desde el contexto, úsalo
        if res.get('amount'):
            res['converted_amount'] = res['amount']

        return res

    # ============================
    # Moneda según diario
    # ============================
    @api.onchange('journal_id')
    def _onchange_journal_id(self):
        if self.journal_id:
            if self.journal_id.currency_id:
                self.currency_id = self.journal_id.currency_id
            else:
                self.currency_id = self.env.company.currency_id


    # ============================
    # Tasa según fecha + caso USD/VES
    # ============================
    exchange_rate = fields.Float(
        string="Tasa de Cambio",
        digits=(12, 6),
        compute="_compute_exchange_rate",
        store=True
    )

    converted_amount = fields.Monetary(
        string="Monto Convertido",
        digits=(12, 2),
        compute="_compute_exchange_rate",
        store=True
    )

    @api.depends('payment_date', 'currency_id', 'amount', 'company_id')
    def _compute_exchange_rate(self):
        ves_currency = self.env['res.currency'].search([('name', '=', 'VES')], limit=1)

        for rec in self:
            rate = 1.0
            converted = rec.amount

            if rec.currency_id and rec.payment_date:
                # Caso especial USD → usar tasa VES
                if rec.currency_id.name == 'USD' and ves_currency:
                    rate_line = self.env['res.currency.rate'].search([
                        ('currency_id', '=', ves_currency.id),
                        ('name', '=', rec.payment_date)
                    ], limit=1)
                    rate = rate_line.company_rate if rate_line else 1.0
                    converted = rec.amount

                elif rec.currency_id.name == 'VES' and ves_currency:
                    rate_line = self.env['res.currency.rate'].search([
                        ('currency_id', '=', ves_currency.id),
                        ('name', '=', rec.payment_date)
                    ], limit=1)
                    rate = rate_line.company_rate if rate_line else 1.0
                    converted = rec.amount * rate

                else:
                    # Otras monedas → su propia tasa
                    rate_line = self.env['res.currency.rate'].search([
                        ('currency_id', '=', rec.currency_id.id),
                        ('name', '=', rec.payment_date)
                    ], limit=1)
                    rate = rate_line.company_rate if rate_line else 1.0
                    converted = rec.amount * rate

            rec.exchange_rate = rate
            rec.converted_amount = converted



    # ============================
    # Crear pago usando converted_amount
    # ============================
    def action_create_payment(self):
        self.ensure_one()
        
        payment_vals = {
            'payment_type': 'outbound',
            'partner_type': 'supplier',
            'amount': self.converted_amount,
            'rate_usd': self.exchange_rate,
            'currency_id': self.currency_id.id,
            'date': self.payment_date,
            'journal_id': self.journal_id.id,
            'state': 'draft',
            'company_id': self.company_id.id,
        }

        if self.settlement_id:
            payment_vals.update({
                'partner_id': self.settlement_id.user_id.partner_id.id,
                'memo': f"Comisión {self.settlement_id.period_name}",
                'commission_settlement_id': self.settlement_id.id,
            })
            payment = self.env['account.payment'].create(payment_vals)
            self.settlement_id.payment_id = payment.id

        elif self.group_settlement_id:
            if not self.partner_id:
                raise UserError(_("Debe seleccionar un beneficiario para el pago del grupo."))
            
            payment_vals.update({
                'partner_id': self.partner_id.id,
                'memo': f"Pago Grupo Comisiones {self.group_settlement_id.name}",
                'commission_settlement_group_id': self.group_settlement_id.id,
            })
            payment = self.env['account.payment'].create(payment_vals)
        
        else:
            raise UserError(_("No se encontró una liquidación o grupo para pagar."))
        
        return {
            'name': 'Pago',
            'view_mode': 'form',
            'res_model': 'account.payment',
            'res_id': payment.id,
            'type': 'ir.actions.act_window',
        }
