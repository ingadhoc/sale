from odoo import _, api, fields, models


class TaskStopRunningTimersConfirmation(models.TransientModel):
    _name = "sale.order.cancel.remaining"
    _description = "Sale Order Cancel Remaining"

    sale_order_line_ids = fields.Many2many(
        "sale.order.line", required=True, default=lambda self: self.default_sale_order_line_ids()
    )
    lost_reason_id = fields.Many2one("sale.order.line.lost.reason", string="Unsold Reason")
    lost_qty_enabled = fields.Boolean(compute="_compute_lost_qty_enabled")

    @api.model
    def default_sale_order_line_ids(self):
        # the mass cancellation does not touch services, the button of the line does
        orders = self.env["sale.order"].browse(self.env.context.get("active_ids", []))
        return orders.order_line.filtered(lambda line: line.product_id.type != "service")

    def _compute_lost_qty_enabled(self):
        self.lost_qty_enabled = self.env.user.has_group("sale_ux.group_lost_qty")

    def action_confirm(self):
        lines = self.sale_order_line_ids.filtered(lambda x: x.delivery_status == "to deliver")
        # an order with open returns is skipped instead of stopping the others
        skipped = lines.filtered(lambda line: line._get_open_returns()).order_id
        (lines - skipped.order_line).with_context(
            cancel_from_order=True, cancel_lost_reason_id=self.lost_reason_id.id
        ).button_cancel_remaining()
        if not skipped:
            return {"type": "ir.actions.act_window_close"}
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "type": "warning",
                "sticky": True,
                "message": _(
                    "These orders have open returns and were not cancelled: %s",
                    ", ".join(skipped.mapped("name")),
                ),
                "next": {"type": "ir.actions.act_window_close"},
            },
        }
