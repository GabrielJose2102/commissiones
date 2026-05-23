from odoo import models, fields, api

class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    # 1) Porcentaje de comisión tomado desde el producto
    commission_percent = fields.Float(
        string="Porcentaje Comisión",
        compute="_compute_commission_percent",
        store=False
    )

    # 2) Monto de comisión calculado
    commission_amount = fields.Monetary(
        string="Monto Comisión",
        compute="_compute_commission_amount",
        store=False,
        currency_field='currency_id'
    )

    @api.depends('product_id')
    def _compute_commission_percent(self):
        for line in self:
            # Traemos el porcentaje desde product.template
            # product_id es product.product → hereda commission_percentage
            line.commission_percent = line.product_id.commission_percentage or 0.0

    @api.depends('price_subtotal', 'commission_percent')
    def _compute_commission_amount(self):
        for line in self:
            subtotal_company_currency = line.move_id.company_currency_id._convert(
                line.price_subtotal or 0.0,
                line.move_id.company_currency_id,
                line.move_id.company_id,
                line.move_id.date
            )
            line.commission_amount = (subtotal_company_currency * line.commission_percent) / 100.0



class AccountMove(models.Model):
    _inherit = 'account.move'

    # 3) Total de comisiones de todas las líneas
    commission_total = fields.Monetary(
        string="Total Comisión",
        compute="_compute_commission_totals",
        store=False,
        currency_field='currency_id'
    )

    # 4) Porcentaje que representa la comisión sobre el total de la factura
    commission_ratio = fields.Float(
        string="Porcentaje Comisión Factura",
        compute="_compute_commission_totals",
        store=False
    )

    @api.depends('invoice_line_ids.commission_amount', 'amount_total')
    def _compute_commission_totals(self):
        for move in self:
            total_comm = sum(move.invoice_line_ids.mapped('commission_amount'))
            move.commission_total = total_comm

            if move.amount_total:
                move.commission_ratio = (total_comm / move.amount_total) * 100.0
            else:
                move.commission_ratio = 0.0
