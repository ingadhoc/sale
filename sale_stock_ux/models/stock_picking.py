##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo import _, fields, models
from odoo.exceptions import UserError


class StockPicking(models.Model):
    _inherit = "stock.picking"

    sale_return_closed = fields.Boolean(
        copy=False, readonly=True, help="The sale was closed when validating this customer return."
    )
    sale_return_redelivered = fields.Boolean(
        copy=False,
        readonly=True,
        help="Validating this customer return created the delivery to send the returned products again.",
    )

    def _prepare_return_move_default_values(self, move_id):
        vals = super()._prepare_return_move_default_values(move_id)
        # Returns and exchanges made in 20 are not the exchanges of the 19 wizard
        vals["is_exchange_move"] = False
        return vals

    def _get_sale_return_lines(self):
        """Sale lines of the customer returns in self still to validate, unless an Exchange already replaces them.

        A dropship return goes from the customer straight to the vendor, so it is a customer return too.
        """
        returns = self.filtered(
            lambda p: p.picking_type_code in ("incoming", "dropship")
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
        lines = self._get_sale_return_lines() if "sale_return_close" not in self.env.context else []
        # a subscription is not closed on a return: its quantity is also the one of the next renewals
        if any(not line._is_subscription_delivery() for line in lines):
            return {
                "name": _("Customer return"),
                "type": "ir.actions.act_window",
                "res_model": "sale.return.close",
                "view_mode": "form",
                "views": [(False, "form")],
                "target": "new",
                "context": dict(self.env.context, default_picking_ids=self.ids),
            }
        return super()._pre_action_done_hook()

    def _action_done(self):
        returns = self.filtered(lambda p: p._get_sale_return_lines())
        res = super()._action_done()
        returns = returns.filtered(lambda p: p.state == "done")
        if self.env.context.get("sale_return_close"):
            lines = returns._get_done_sale_return_lines().filtered(
                lambda line: line.delivery_status == "to deliver" and not line._is_subscription_delivery()
            )
            # the backorder of the return being validated is not another open return, and what it still has to
            # receive must not be delivered again
            lines.with_context(
                skip_open_return_ids=(self | self.backorder_ids).ids, ignore_open_returns=True
            ).button_cancel_remaining()
            for picking in returns:
                if picking._get_done_sale_return_lines() & lines:
                    picking.sale_return_closed = True
        if self.env.context.get("sale_return_close") is False:
            for picking in returns:
                picking.sale_return_redelivered = picking._get_done_sale_return_lines()._redeliver_returned()
        return res

    def _get_done_sale_return_lines(self):
        return self.move_ids.filtered(
            lambda m: m.state == "done" and m.location_id.usage == "customer" and m.to_refund and m.sale_line_id
        ).sale_line_id

    def action_exchange(self):
        if self.sale_return_closed:
            raise UserError(
                _(
                    "This return closed the sale, so the customer keeps what is left. To deliver the "
                    "products again, increase the quantity on the sale order."
                )
            )
        if self.sale_return_redelivered:
            raise UserError(
                _(
                    "The delivery to send these products again was already created when this return was "
                    "validated. To deliver more, increase the quantity on the sale order."
                )
            )
        return super().action_exchange()
