##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo import fields, models


class SaleReturnClose(models.TransientModel):
    _name = "sale.return.close"
    _description = "Close the sale on a customer return"

    picking_ids = fields.Many2many("stock.picking", required=True)
    sale_order_ids = fields.Many2many("sale.order", compute="_compute_sale_order_ids")

    def _compute_sale_order_ids(self):
        for wizard in self:
            wizard.sale_order_ids = wizard.picking_ids._get_sale_return_lines().order_id

    def action_close(self):
        return self.picking_ids.with_context(sale_return_close=True).button_validate()

    def action_keep(self):
        return self.picking_ids.with_context(sale_return_close=False).button_validate()
