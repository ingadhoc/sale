##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo import _, models


class StockPicking(models.Model):
    _inherit = "stock.picking"

    def _prepare_return_move_default_values(self, move_id):
        vals = super()._prepare_return_move_default_values(move_id)
        # Returns and exchanges made in 20 are not the exchanges of the 19 wizard
        vals["is_exchange_move"] = False
        return vals

    def _get_sale_return_lines(self):
        """Sale lines of the customer returns in self still to validate, unless an Exchange already replaces them."""
        returns = self.filtered(
            lambda p: p.picking_type_code == "incoming"
            and p.return_id
            and not p.return_ids.filtered(lambda r: r.state != "cancel")
        )
        return returns.move_ids.filtered(
            lambda m: m.state not in ("done", "cancel")
            and m.product_uom_qty
            and m.location_id.usage == "customer"
            and m.to_refund
            and m.sale_line_id
        ).sale_line_id

    def _pre_action_done_hook(self):
        if "sale_return_close" not in self.env.context and self._get_sale_return_lines():
            return {
                "name": _("Customer return"),
                "type": "ir.actions.act_window",
                "res_model": "sale.return.close",
                "view_mode": "form",
                "target": "new",
                "context": dict(self.env.context, default_picking_ids=self.ids),
            }
        return super()._pre_action_done_hook()

    def _action_done(self):
        lines = self.env["sale.order.line"]
        if self.env.context.get("sale_return_close"):
            lines = self._get_sale_return_lines()
        res = super()._action_done()
        # the backorder of the return being validated is not another open return
        lines.filtered(lambda line: line.delivery_status == "to deliver").with_context(
            skip_open_return_ids=(self | self.backorder_ids).ids
        ).button_cancel_remaining()
        return res
