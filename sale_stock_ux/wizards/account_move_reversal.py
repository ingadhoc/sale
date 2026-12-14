##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo import api, fields, models


class AccountMoveReversal(models.TransientModel):
    _inherit = "account.move.reversal"

    sale_stock_warning = fields.Boolean(compute="_compute_sale_stock_warning")

    @api.depends("move_ids")
    def _compute_sale_stock_warning(self):
        for wizard in self:
            sale_lines = wizard.move_ids.filtered(lambda m: m.move_type == "out_invoice").invoice_line_ids.sale_line_ids
            # with delivered quantities the returned products are not invoiced again
            wizard.sale_stock_warning = any(
                line.product_id.type == "consu" and self._is_invoiced_on_order(line) for line in sale_lines
            )

    def _is_invoiced_on_order(self, line):
        policy = line.product_id.invoice_policy
        sale_type = "type_id" in line.order_id._fields and line.order_id.type_id
        if sale_type and "invoice_policy" in sale_type._fields and sale_type.invoice_policy != "by_product":
            policy = sale_type.invoice_policy or policy
        return policy != "delivery"
