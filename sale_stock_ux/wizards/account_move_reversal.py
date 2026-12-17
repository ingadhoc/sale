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
            wizard.sale_stock_warning = any(line.product_id.type == "consu" for line in sale_lines)
