from odoo import models, fields, api, _
from odoo.exceptions import UserError
import logging
_logger = logging.getLogger(__name__)

class CommissionSettlementGroup(models.Model):
    _name = 'commission.settlement.group'
    _description = 'Grupo de Liquidaciones de Comisiones'
    _inherit = ['mail.thread', 'mail.activity.mixin']

    name = fields.Char(string="Referencia", default="Borrador", copy=False, readonly=True)
    date_start = fields.Date(string="Fecha Inicio", required=True, states={'posted': [('readonly', True)]})
    date_end = fields.Date(string="Fecha Fin", required=True, states={'posted': [('readonly', True)]})
    commission_percentage = fields.Float(string="% a Pagar", default=100.0, help="Porcentaje de las comisiones a considerar en este grupo.", states={'posted': [('readonly', True)]})
    company_id = fields.Many2one('res.company', string='Compañía', required=True, default=lambda self: self.env.company, states={'posted': [('readonly', True)]})
    
    user_id = fields.Many2one('res.users', string="Contacto", help="Campo migrado desde Studio", copy=True, store=True)

    line_ids = fields.One2many('commission.settlement.group.line', 'group_id', string="Liquidaciones Incluidas")
    
    total_sales_amount = fields.Monetary(string="Total Ventas", compute="_compute_totals", store=True)
    total_commission_amount = fields.Monetary(string="Total Comisiones Original", compute="_compute_totals", store=True)
    total_commission_to_pay = fields.Monetary(string="Total Comisiones a Pagar", compute="_compute_totals", store=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    
    payment_ids = fields.One2many('account.payment', 'commission_settlement_group_id', string="Pagos")
    payment_count = fields.Integer(compute='_compute_payment_count', string="Contador de Pagos")
    has_active_payments = fields.Boolean(compute='_compute_has_active_payments')

    state = fields.Selection([('draft', 'Borrador'), ('posted', 'Confirmado'), ('paid', 'Pagado'), ('cancel', 'Cancelado')], default='draft', string="Estado", tracking=True)

    @api.depends('line_ids.total_sales', 'line_ids.commission_to_pay', 'line_ids.original_commission')
    def _compute_totals(self):
        for group in self:
            group.total_sales_amount = sum(group.line_ids.mapped('total_sales'))
            group.total_commission_amount = sum(group.line_ids.mapped('original_commission'))
            group.total_commission_to_pay = sum(group.line_ids.mapped('commission_to_pay'))

    @api.depends('payment_ids')
    def _compute_payment_count(self):
        for group in self:
            group.payment_count = len(group.payment_ids)

    @api.depends('payment_ids', 'payment_ids.state')
    def _compute_has_active_payments(self):
        for group in self:
            group.has_active_payments = any(p.state != 'canceled' for p in group.payment_ids)

    def action_generate_lines(self):
        self.ensure_one()

        # 1. VALIDACIÓN: Evitar grupos duplicados para el mismo usuario y fecha
        if self.user_id:
            duplicate = self.env['commission.settlement.group'].search([
                ('id', '!=', self.id),
                ('user_id', '=', self.user_id.id),
                ('company_id', '=', self.company_id.id),
                ('date_start', '=', self.date_start),
                ('date_end', '=', self.date_end),
                ('state', '!=', 'cancel'),
            ], limit=1)

            if duplicate:
                raise UserError(_("Ya existe un grupo de comisión para el usuario %s en este rango.") % self.user_id.name)

        # 2. LIMPIEZA
        self.line_ids.unlink()

        # 3. DOMINIO
        domain = [
            ('state', '=', 'posted'),
            ('company_id', '=', self.company_id.id),
            ('confirmation_date', '>=', self.date_start),
            ('confirmation_date', '<=', self.date_end),
        ]
        
        """ if self.user_id:
            # CAMBIO: Usamos 'user_id' en lugar del inexistente 'agent_id'
            # Si tu campo se llama 'user_id' en la liquidación, cámbialo aquí también.
            domain.append(('user_id', '=', self.user_id.id)) """

        # 4. BÚSQUEDA
        settlements = self.env['commission.settlement'].search(domain)
        
        if not settlements:
            raise UserError(_("No hay liquidaciones para %s en las fechas indicadas.") % self.user_id.name)

        # 5. ASIGNACIÓN
        self.line_ids = [(0, 0, {'settlement_id': s.id}) for s in settlements]

        return True


    def action_confirm(self):
        self.ensure_one()
        if self.name == 'Borrador' or not self.name:
             self.name = self.env['ir.sequence'].with_company(self.company_id).next_by_code('commission.settlement.group') or 'Nuevo'
        self.state = 'posted'

    def action_draft(self):
        for group in self:
            if any(p.state not in ('cancel', 'draft') for p in group.payment_ids):
                raise UserError(_("No puede restablecer a borrador un grupo con pagos activos. Cancele o restablezca a borrador los pagos primero."))
            group.state = 'draft'

    def action_cancel(self):
        self.state = 'cancel'

    def action_open_payment_wizard(self):
        self.ensure_one()
        return {
            'name': 'Registrar Pago de Grupo de Liquidaciones',
            'type': 'ir.actions.act_window',
            'res_model': 'commission.payment.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_group_settlement_id': self.id,
                'default_amount': self.total_commission_to_pay,
                'default_company_id': self.company_id.id,
            }
        }

    def action_view_payments(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('account.action_account_payments_payable')
        action['domain'] = [('id', 'in', self.payment_ids.ids)]
        return action

class CommissionSettlementGroupLine(models.Model):
    _name = 'commission.settlement.group.line'
    _description = 'Línea de Grupo de Liquidación'

    group_id = fields.Many2one('commission.settlement.group', string="Grupo de Liquidación", ondelete='cascade')
    settlement_id = fields.Many2one('commission.settlement', string="Liquidación Original", required=True, readonly=True)
    
    salesperson_id = fields.Many2one(related='settlement_id.user_id', string="Vendedor", store=True)
    total_sales = fields.Monetary(string="Monto Total Venta", compute='_compute_line_amounts', store=True)
    original_commission = fields.Monetary(string="Comisión Original", compute='_compute_line_amounts', store=True)
    commission_to_pay = fields.Monetary(string="Comisión a Pagar", compute='_compute_line_amounts', store=True)
    commission_to_pay_pct = fields.Float(string="Comisión a Pagar porcentaje", digits=(12, 6), compute='_compute_line_amounts', store=True)
    currency_id = fields.Many2one(related='group_id.currency_id')

    @api.depends('settlement_id', 'group_id.commission_percentage')
    def _compute_line_amounts(self):
        for line in self:
            if line.settlement_id:
                line.commission_to_pay_pct = line.group_id.commission_percentage / 100.0
                total_sales_base = sum(line.settlement_id.line_ids.mapped('amount_base'))
                line.total_sales = total_sales_base
                line.original_commission = line.settlement_id.total_commission
                line.commission_to_pay = total_sales_base * line.commission_to_pay_pct
            else:
                line.total_sales = 0
                line.original_commission = 0
                line.commission_to_pay = 0