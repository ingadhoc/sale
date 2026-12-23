##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare, float_is_zero


class SaleOrder(models.Model):
    _inherit = "sale.order"

    delivery_status = fields.Selection(
        selection_add=[
            ("no", "Nothing to Deliver"),
        ],
        readonly=True,
        default="no",
    )
    force_delivery_status = fields.Selection(
        [
            ("no", "Nothing to Deliver"),
            ("full", "Fully Delivered"),
        ],
        tracking=True,
        copy=False,
        help="Forces the delivery status of the order, ignoring the actual deliveries: "
        "'Fully Delivered' marks it as delivered even if deliveries are missing.",
    )

    with_returns = fields.Boolean(
        compute="_compute_with_returns",
        store=True,
    )

    @api.depends("order_line.quantity_returned")
    def _compute_with_returns(self):
        for order in self:
            order.with_returns = any(line.quantity_returned for line in order.order_line)

    def _compute_invoice_status(self):
        super()._compute_invoice_status()
        precision = self.env["decimal.precision"].precision_get("Product Unit of Measure")
        for order in self.filtered(lambda o: o.state == "sale" and o.invoice_status == "no"):
            # Fully returned lines have nothing left to invoice: they must not keep the order as "no".
            statuses = set(
                order.order_line.filtered(
                    lambda line: not line.is_downpayment
                    and not line.display_type
                    and (
                        float_is_zero(line.quantity_returned, precision_digits=precision)
                        or float_compare(line.quantity_returned, line.product_uom_qty, precision_digits=precision) < 0
                    )
                ).mapped("invoice_status")
            )
            if statuses and statuses <= {"invoiced", "upselling"}:
                order.invoice_status = "upselling" if "upselling" in statuses else "invoiced"

    def _check_cancel_allowed(self):
        delivered = self.filtered(lambda order: order.picking_ids.filtered(lambda x: x.state == "done"))
        if delivered:
            raise UserError(
                _(
                    "Unable to cancel sale order %s as some deliveries have already been done.",
                    ", ".join(delivered.mapped("display_name")),
                )
            )
        return super()._check_cancel_allowed()

    def action_cancel(self):
        return super(SaleOrder, self.with_context(cancel_from_order=True)).action_cancel()

    @api.depends("picking_ids", "picking_ids.state", "force_delivery_status")
    def _compute_delivery_status(self):
        super()._compute_delivery_status()
        for order in self:
            if not order.picking_ids or all(p.state == "cancel" for p in order.picking_ids):
                order.delivery_status = "no"
                continue
            if order.force_delivery_status:
                order.delivery_status = order.force_delivery_status
                continue

    def write(self, vals):
        self.check_force_delivery_status(vals)
        return super().write(vals)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self.check_force_delivery_status(vals)
        return super().create(vals_list)

    @api.model
    def check_force_delivery_status(self, vals):
        if vals.get("force_delivery_status") and not self.env.user.has_group("base.group_system"):
            group = self.env.ref("base.group_system").sudo()
            if group.privilege_id:
                raise UserError(
                    _('Only users with "%s / %s" can Set Delivered manually', group.privilege_id.name, group.name)
                )
            else:
                raise UserError(_('Only users with "%s" can Set Delivered manually', group.name))

    def _get_protected_fields(self):
        return super()._get_protected_fields() + ["picking_policy", "warehouse_id"]
