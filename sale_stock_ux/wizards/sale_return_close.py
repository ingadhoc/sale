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
    purchase_order_names = fields.Char(compute="_compute_purchase_order_names")
    needs_exchange = fields.Boolean(compute="_compute_needs_exchange")

    def _compute_sale_order_ids(self):
        for wizard in self:
            wizard.sale_order_ids = wizard.picking_ids._get_sale_return_lines().order_id

    def _compute_purchase_order_names(self):
        for wizard in self:
            names = []
            if "purchase_line_id" in self.env["stock.move"]._fields:
                lines = wizard.picking_ids._get_sale_return_lines()
                moves = wizard.picking_ids.move_ids.filtered(lambda m: m.sale_line_id in lines)
                names = moves.purchase_line_id.order_id.mapped("name")
            wizard.purchase_order_names = ", ".join(names)

    def _compute_needs_exchange(self):
        for wizard in self:
            lines = wizard.picking_ids._get_sale_return_lines().sudo()
            lines = lines.with_context(skip_open_return_ids=wizard.picking_ids.ids)
            wizard.needs_exchange = not all(line._can_redeliver_returned() for line in lines)

    def _validate(self, close):
        ctx = {"sale_return_close": close}
        # A dropship return also goes back to the vendor: the same answer is used for the purchase, so it is
        # asked once (purchase_return_close is the key purchase_stock_ux reads). Only when every picking is a
        # dropship, so a vendor return validated in the same batch still gets its own question.
        if all(picking.picking_type_code == "dropship" for picking in self.picking_ids):
            ctx["purchase_return_close"] = close
        return self.picking_ids.with_context(**ctx).button_validate()

    def action_close(self):
        return self._validate(True)

    def action_keep(self):
        return self._validate(False)
