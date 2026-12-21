##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class SaleOrder(models.Model):
    _inherit = "sale.order"

    warehouse_id = fields.Many2one(
        domain=lambda self: [("company_id", "in", self.env.user.company_ids.ids)],
        help="It can be a warehouse of another company you have permission on, even if it is not "
        "ticked in the company selector.",
    )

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

    def _search_is_unfulfilled(self, operator, value):
        """El filtro nativo "To Deliver" (y la tarjeta del tablero) compara lo entregado
        contra lo pedido, así que una venta entregada con una devolución acreditada queda
        como pendiente. Usamos el estado de entrega de las líneas, que descuenta las
        devoluciones y respeta el estado forzado de la venta."""
        if operator not in {"=", "!="}:
            return NotImplemented
        if (operator == "=" and value) or (operator == "!=" and not value):
            effective_operator = "any"
        else:
            effective_operator = "not any"
        line_domain = [("delivery_status", "=", "to deliver"), ("product_id.type", "!=", "service")]
        return [("state", "=", "sale"), ("order_line", effective_operator, line_domain)]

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
