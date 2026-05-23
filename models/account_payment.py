from odoo import models, fields

class AccountPayment(models.Model):
    _inherit = 'account.payment'

    commission_settlement_id = fields.Many2one('commission.settlement', string="Liquidación de Comisión", readonly=True)
    commission_settlement_group_id = fields.Many2one('commission.settlement.group', string="Grupo de Liquidación", readonly=True)

    def action_cancel(self):
        """ Al cancelar el pago, regresamos la comisión a estado Confirmado """
        res = super().action_cancel()
        for rec in self:
            if rec.commission_settlement_id:
                rec.commission_settlement_id.state = 'posted'
            if rec.commission_settlement_group_id:
                rec.commission_settlement_group_id.state = 'posted'
        return res

    def action_post(self):
        """ Al confirmar el pago, marcamos la comisión como Pagada """
        res = super().action_post()
        for rec in self:
            if rec.commission_settlement_id:
                rec.commission_settlement_id.state = 'paid'
            if rec.commission_settlement_group_id:
                rec.commission_settlement_group_id.state = 'paid'
        return res

    def action_draft(self):
        """ Al restablecer a borrador el pago, regresamos la comisión a estado Confirmado """
        res = super().action_draft()
        for rec in self:
            if rec.commission_settlement_id:
                rec.commission_settlement_id.state = 'posted'
            if rec.commission_settlement_group_id:
                rec.commission_settlement_group_id.state = 'posted'
        return res
