from odoo import models, fields, api, _
from odoo.exceptions import UserError
from odoo.tools import float_round

class CommissionSettlement(models.Model):
    _name = 'commission.settlement'
    _description = 'Liquidación de Comisiones'
    _inherit = ['mail.thread', 'mail.activity.mixin']

    name = fields.Char(string="Referencia", default="Borrador", copy=False)
    user_id = fields.Many2one('res.users', string="Vendedor", required=True)
    date_start = fields.Date(string="Fecha Inicio", required=True)
    date_end = fields.Date(string="Fecha Fin", required=True)
    period_name = fields.Char(string="Periodo a Pagar", help="Ej: 202602-1")
    company_id = fields.Many2one('res.company', string='Compañía', required=True, readonly=True, states={'draft': [('readonly', False)]}, default=lambda self: self.env.company)
    
    line_ids = fields.One2many('commission.settlement.line', 'settlement_id', string="Detalle")
    total_commission = fields.Monetary(string="Total Comisión", compute="_compute_total", store=True)
    currency_id = fields.Many2one(related='company_id.currency_id', string="Moneda")
    
    state = fields.Selection([
        ('draft', 'Borrador'),
        ('posted', 'Confirmado'),
        ('paid', 'Pagado'),
        ('cancel', 'Cancelado')
    ], default='draft', string="Estado", tracking=True)

    payment_id = fields.Many2one('account.payment', string="Pago Relacionado", readonly=True)
    payment_state = fields.Selection(related='payment_id.state', string="Estado del Pago")

    confirmation_date = fields.Date(
        string="Fecha de Confirmación",
        readonly=False,
        copy=False,
        tracking=True
    )

    @api.depends('line_ids.amount_commission')
    def _compute_total(self):
        for rec in self:
            rec.total_commission = sum(rec.line_ids.mapped('amount_commission'))

    def _is_financial_cn(self, move):
        """ Determina si una NC es financiera (sin productos físicos) """
        for line in move.invoice_line_ids:
            if line.display_type != 'product':
                continue
            # Si hay al menos un producto almacenable o consumible, es devolución de producto
            if line.product_id and line.product_id.type in ('consu', 'product'):
                return False
        return True

    def _get_invoices_for_settlement(self):
        """ Helper to find candidate invoices for this settlement. """
        self.ensure_one()
        domain = [
            ('move_type', '=', 'out_invoice'),
            ('state', '=', 'posted'),
            ('payment_state', '=', 'paid'),
            ('invoice_user_id', '=', self.user_id.id),
            ('amount_residual', '=', 0),
            #('company_id', '=', self.company_id.id),
        ]
        return self.env['account.move'].search(domain)

    def _prepare_invoice_lines(self):
        """ Prepara las líneas de liquidación basadas en facturas pagadas. """
        invoices = self._get_invoices_for_settlement()
        lines_vals = []

        for inv in invoices:
            reconciled_payments = inv._get_reconciled_payments()
            if not reconciled_payments:
                continue

            last_payment_date = max(reconciled_payments.mapped('date'))
            last_payment_obj = reconciled_payments.sorted('date', reverse=True)[0]
            last_payment_ref = last_payment_obj.name

            if not (self.date_start <= last_payment_date <= self.date_end):
                continue

            prev_comm = self.env['commission.settlement.line'].search_count([
                ('move_id', '=', inv.id),
                ('settlement_id.state', '!=', 'draft'),
                ('company_id', '=', self.company_id.id),
            ])
            if prev_comm > 0:
                continue

            days_late = (last_payment_date - inv.invoice_date_due).days
            days_late = max(0, days_late)

            base_amount = inv.amount_untaxed
            financial_deduction = 0.0
            related_cns = self.env['account.move']

            for line in inv.line_ids.filtered(lambda l: l.account_type == 'asset_receivable'):
                for partial in line.matched_credit_ids:
                    credit_move = partial.credit_move_id.move_id
                    if credit_move.move_type == 'out_refund' and self._is_financial_cn(credit_move):
                        if credit_move.amount_total != 0:
                            ratio = credit_move.amount_untaxed / credit_move.amount_total
                            reconciled_amount = partial.debit_amount_currency if partial.debit_amount_currency else partial.amount
                            financial_deduction += abs(reconciled_amount) * ratio
                            related_cns |= credit_move

            base_amount -= financial_deduction

            rule = self.user_id.commission_rule_id
            if not rule:
                continue

            amount_commission = 0.0
            effective_pct = 0.0

            if rule.calculation_method == 'salesperson_rule':
                # --- MÉTODO POR VENDEDOR (igual que antes) ---
                pct = rule.get_percentage(days_late)
                amount_commission = base_amount * (pct / 100.0)
                effective_pct = pct

            elif rule.calculation_method == 'product_based':
                # --- MÉTODO POR PRODUCTO: Usar commission_ratio de la factura ---
                effective_pct = inv.commission_ratio

            lines_vals.append({
                'move_id': inv.id,
                'date_invoice': inv.invoice_date,
                'date_due': inv.invoice_date_due,
                'days_late_calc': days_late,
                'amount_total': inv.amount_total,
                'amount_base': base_amount,
                'amount_cn': financial_deduction,
                'last_payment_ref': last_payment_ref,
                'last_payment_id': last_payment_obj.id,
                'last_payment_date': last_payment_date,
                'cn_ids': [(6, 0, related_cns.ids)],
                'commission_pct': effective_pct,
                'notes': f"Pagado {days_late} días después del vencimiento."
            })

        return lines_vals


    def _prepare_refund_lines(self):
        """ Prepara las líneas de liquidación negativas para NC de productos. """
        domain_cn = [
            ('move_type', '=', 'out_refund'),
            ('state', '=', 'posted'),
            ('invoice_user_id', '=', self.user_id.id),
            ('invoice_date', '>=', self.date_start),
            ('invoice_date', '<=', self.date_end),
            ('company_id', '=', self.company_id.id),
        ]
        refunds = self.env['account.move'].search(domain_cn)
        lines_vals = []

        for cn in refunds:

            # 1. Evitar duplicados
            prev_comm = self.env['commission.settlement.line'].search_count([
                ('move_id', '=', cn.id),
                ('settlement_id.state', '!=', 'draft'),
                ('company_id', '=', self.company_id.id),
            ])
            if prev_comm > 0:
                continue

            # 2. Excluir NC financieras
            if self._is_financial_cn(cn):
                continue

            # 3. Obtener factura original
            invoice = cn.reversed_entry_id

            # 3A. Si la factura original NO está pagada → NO entra
            if invoice and invoice.payment_state not in ('paid', 'reversed'):
                continue

            # 3B. Si la NC revierte el 100% de la factura → NO entra
            if invoice and abs(cn.amount_total) == abs(invoice.amount_total):
                continue

            rule = self.user_id.commission_rule_id
            if not rule:
                continue

            # 4. Base negativa
            base_amount = -cn.amount_untaxed
            amount_commission = 0.0
            effective_pct = 0.0

            if rule.calculation_method == 'salesperson_rule':
                pct = rule.base_percentage
                amount_commission = base_amount * (pct / 100.0)
                effective_pct = pct

            elif rule.calculation_method == 'product_based':
                # --- MÉTODO POR PRODUCTO: Usar commission_ratio de la NC ---
                effective_pct = cn.commission_ratio

            lines_vals.append({
                'move_id': cn.id,
                'date_invoice': cn.invoice_date,
                'date_due': cn.invoice_date_due,
                'days_late_calc': 0,
                'amount_total': -cn.amount_total,
                'amount_base': base_amount,
                'amount_cn': 0.0,
                'last_payment_ref': 'N/A',
                'last_payment_id': False,
                'last_payment_date': cn.invoice_date,
                'cn_ids': [],
                'commission_pct': effective_pct,
                'notes': "Nota de Crédito de Producto"
            })

        return lines_vals

    def action_generate_commissions(self):
        """ Lógica principal de cálculo """
        self.ensure_one()
        # Limpiar líneas anteriores si está en borrador
        self.line_ids.unlink()
        
        # 1. Procesar Facturas
        lines_vals = self._prepare_invoice_lines()
        # 2. Procesar Notas de Crédito de Productos (Negativas)
        lines_vals += self._prepare_refund_lines()

        self.line_ids = [(0, 0, val) for val in lines_vals]
        self.name = f"BORRADOR-{self.period_name or ''}-{self.user_id.name}"
        # Mantenemos el estado en borrador para permitir revisiones
        self.state = 'draft'

    def action_approve(self):
        """ Confirma la liquidación para proceder al pago """
        self.ensure_one()
        if not self.line_ids:
            raise UserError(_("No se puede confirmar una liquidación sin líneas."))
        
        # Generar secuencia si es borrador
        if self.name.startswith('BORRADOR') or self.name == 'Borrador':
            self.name = self.env['ir.sequence'].with_company(self.company_id).next_by_code('commission.settlement') or 'New'
        self.state = 'posted'
        self.confirmation_date = fields.Date.context_today(self)

    def action_draft(self):
        """ Restablece a borrador si no hay pago o está cancelado """
        for rec in self:
            if rec.payment_id:
                if rec.payment_id.state not in ('canceled', 'draft'):
                    raise UserError(_("No puede restablecer a borrador una comisión con un pago activo. Cancele el pago o restablézcalo a borrador primero."))
                # Si el pago asociado está solo en borrador, lo eliminamos al restablecer.
                if rec.payment_id.state == 'draft':
                    rec.payment_id.unlink()
            rec.state = 'draft'

    def action_cancel(self):
        self.state = 'cancel'

    def action_open_payment_wizard(self):
        """ Abre el wizard para pagar """
        return {
            'name': 'Generar Pago de Comisión',
            'type': 'ir.actions.act_window',
            'res_model': 'commission.payment.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_settlement_id': self.id,
                'default_amount': self.total_commission,
                'default_company_id': self.company_id.id,
            }
        }

class CommissionSettlementLine(models.Model):
    _name = 'commission.settlement.line'
    _description = 'Línea de Comisión'

    settlement_id = fields.Many2one('commission.settlement', string="Liquidación", ondelete='cascade')
    # Campo relacionado para traer el estado (`state`) del modelo padre (selection)
    company_id = fields.Many2one(related='settlement_id.company_id', store=True)

    move_id = fields.Many2one('account.move', string="Factura/NC", required=True)
    
    # Campos relacionados para el Grid
    partner_id = fields.Many2one(related='move_id.partner_id', string="Cliente")
    partner_vat = fields.Char(related='move_id.partner_id.vat', string="RIF")
    move_name = fields.Char(related='move_id.name', string="Nro Factura")
    
    date_invoice = fields.Date(string="Fecha Factura")
    date_due = fields.Date(string="Fecha Vencimiento")
    days_late_calc = fields.Integer(string="Días Retraso (Cálculo)")
    
    amount_total = fields.Monetary(string="Monto Total Doc", currency_field='currency_id')
    amount_base = fields.Monetary(string="Base Comisión", help="Base imponible - NC Financieras")
    amount_cn = fields.Monetary(string="Monto NC", help="Total Notas de Crédito descontadas")
    
    last_payment_ref = fields.Char(string="Ref. Último Pago")
    last_payment_id = fields.Many2one('account.payment', string="Pago")
    last_payment_date = fields.Date(string="Fecha Último Pago")
    cn_ids = fields.Many2many('account.move', string="Notas de Crédito Relacionadas")
    

    # ... dentro de tu clase ...

    commission_pct = fields.Float(string="% Comisión", digits=(16, 2))

    # Mantenemos digits=(16, 4) para que guarde el 0.0493 completo
    commission_pct_d = fields.Float(
        string="% Comisión (Decimal)", 
        digits=(16, 4), 
        compute="_compute_commission_values", 
        store=True
    )

    # Agregamos compute aquí también para que el monto se calcule solo
    amount_commission = fields.Monetary(
        string="Monto Comisión", 
        currency_field='currency_id',
        compute="_compute_commission_values",
        store=True
    )

    notes = fields.Char(string="Observaciones")
    currency_id = fields.Many2one(related='settlement_id.currency_id')

    @api.depends('commission_pct', 'amount_base')
    def _compute_commission_values(self):
        for record in self:
            # 1. Calculamos el porcentaje decimal limpio (4.93 -> 0.0493)
            val_pct_d = (record.commission_pct / 100.0) if record.commission_pct else 0.0
            record.commission_pct_d = val_pct_d
            
            # 2. Calculamos el monto de la comisión
            if record.amount_base and val_pct_d:
                # Forzamos el uso de los valores actuales para evitar decimales ocultos
                base_limpia = float_round(record.amount_base, precision_digits=2)
                
                # 4421.92 * 0.0493 = 218.000656
                resultado_bruto = base_limpia * val_pct_d
                
                # Redondeo final a 2 decimales -> 218.00
                record.amount_commission = float_round(
                    resultado_bruto, 
                    precision_digits=2, 
                    rounding_method='HALF-UP'
                )
            else:
                record.amount_commission = 0.0
    
    """ commission_pct = fields.Float(string="% Comisión", digits=(16, 2))


    #commission_pct_d = fields.Float(string="% Comisión", digits=(16, 2))
    commission_pct_d = fields.Float(
        string="% Comisión (Decimal)", 
        digits=(16, 4), # Sugerencia: más decimales para evitar redondeos prematuros
        compute="_compute_commission_values", 
        store=True
    )

    amount_commission = fields.Monetary(string="Monto Comisión", currency_field='currency_id')
    
    notes = fields.Char(string="Observaciones")
    currency_id = fields.Many2one(related='settlement_id.currency_id')




    @api.onchange('commission_pct', 'amount_base')
    def _onchange_calculation(self):
        if self.amount_base:
            #self.commission_pct_d = self.commission_pct / 100.0
            self.amount_commission = self.amount_base * self.commission_pct_d,
    


    

# ... dentro de tu clase ...

    @api.onchange('commission_pct', 'amount_base')
    def _onchange_calculation(self):
        for record in self:
            # 1. Validamos que ambos campos tengan valor
            if record.amount_base and record.commission_pct:
                
                # 2. Forzamos a que el % decimal sea EXACTAMENTE lo que dice el campo
                # Dividimos por 100.0 para que 4.93 sea 0.0493
                val_pct_d = record.commission_pct / 100.0
                record.commission_pct_d = val_pct_d
                
                # 3. Realizamos el cálculo matemático puro
                # 4421.92 * 0.0493 = 218.000656
                resultado_bruto = record.amount_base * val_pct_d
                
                # 4. Redondeamos SOLO el resultado final a 2 decimales
                # El 218.000656 se convertirá en 218.00
                record.amount_commission = float_round(
                    resultado_bruto, 
                    precision_digits=2,
                    rounding_method='HALF-UP'
                )
            else:
                record.amount_commission = 0.0
                record.commission_pct_d = 0.0

    @api.depends('commission_pct', 'amount_base')
    def _compute_commission_values(self):
        for record in self:
            # Evitamos errores de división por cero o valores nulos
            record.commission_pct_d = record.commission_pct / 100.0 if record.commission_pct else 0.0 """


    def action_view_invoice(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'res_id': self.move_id.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_view_payment(self):
        self.ensure_one()
        if not self.last_payment_id:
            return
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'account.payment',
            'res_id': self.last_payment_id.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_view_cns(self):
        self.ensure_one()
        return {
            'name': 'Notas de Crédito Descontadas',
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.cn_ids.ids)],
            'target': 'current',
        }
