##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from collections import defaultdict

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.float_utils import float_compare


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    quantity_returned = fields.Float(
        string="Returned Quantity",
        compute="_compute_quantity_returned",
        copy=False,
        digits="Product Unit",
    )

    delivery_status = fields.Selection(
        [
            ("no", "Nothing to deliver"),
            ("to deliver", "To Deliver"),
            ("full", "Fully Delivered"),
        ],
        compute="_compute_delivery_status",
        store=True,
        readonly=True,
        copy=False,
        default="no",
    )

    stock_by_location = fields.Text(compute="_compute_stock_by_location")

    def _get_qty_procurement(self, previous_product_uom_qty=False):
        qty = super()._get_qty_procurement(previous_product_uom_qty=previous_product_uom_qty)
        bom = self.env.context.get("ignore_open_returns") and self._get_kit_bom()
        if bom:
            return self._get_kit_qty_procurement_without_open_returns(bom, previous_product_uom_qty)
        outgoing_moves = self._get_outgoing_incoming_moves(strict=False)[0]
        for move in outgoing_moves.filtered(lambda m: m.is_exchange_move):
            qty_to_compute = move.quantity if move.state == "done" else move.product_uom_qty
            qty -= move.uom_id._compute_quantity(qty_to_compute, self.product_uom_id, rounding_method="HALF-UP")
        return qty

    def _get_outgoing_incoming_moves(self, strict=True):
        outgoing_moves, incoming_moves = super()._get_outgoing_incoming_moves(strict=strict)
        if self.env.context.get("ignore_open_returns"):
            # goods not received yet must not be delivered again
            incoming_moves = incoming_moves.filtered(lambda m: m.state == "done")
        return outgoing_moves, incoming_moves

    def _get_kit_bom(self):
        self.ensure_one()
        if "bom_ids" not in self.env["product.template"]._fields:
            return False
        boms = self.env["mrp.bom"].sudo()
        return boms._bom_find(self.product_id, bom_type="phantom", company_id=self.company_id.id)[self.product_id]

    def _get_kit_qty_procurement_without_open_returns(self, bom, previous_product_uom_qty=False):
        """Same as Odoo does for kits, without the component moves of the returns not received yet."""
        moves = self.move_ids.filtered(
            lambda m: (
                m.state != "cancel"
                and m.location_dest_usage != "inventory"
                and (m.state == "done" or m.location_id.usage != "customer")
            )
        )
        order_qty = (previous_product_uom_qty or {}).get(self.id, self.product_uom_qty)
        order_qty = self.product_uom_id._compute_quantity(order_qty, bom.uom_id)
        qty = moves._compute_kit_quantities(self.product_id, order_qty, bom, self._get_incoming_outgoing_moves_filter())
        return bom.uom_id._compute_quantity(qty, self.product_uom_id)

    def _is_subscription_delivery(self):
        """Lines delivered on every renewal: their quantity is the one of the next periods too."""
        self.ensure_one()
        return bool(
            "recurring_invoice" in self._fields and self.recurring_invoice and not self._subscription_is_one_time_sale()
        )

    def _get_exchange_moves(self):
        return self.move_ids.filtered(
            lambda m: m.state != "cancel" and m.location_dest_id.usage == "customer" and m.picking_id.return_id
        )

    def _can_redeliver_returned(self):
        """Whether launching the stock rules delivers exactly what was returned. If not, Exchange is used.

        - Dropship: Odoo does not count the return, so nothing would be created.
        - MTO: it would buy or manufacture again what is already back in stock.
        - Subscriptions: Odoo handles the deliveries of each period.
        - Exchanges Odoo does not count as delivered (2 and 3 steps, kits) would be delivered twice.
        """
        self.ensure_one()
        if self._is_subscription_delivery():
            return False
        first_move = self.move_ids.sorted("id")[:1]
        if first_move._is_dropshipped() or first_move.rule_id.procure_method == "make_to_order":
            return False
        exchange_moves = self._get_exchange_moves()
        if self.move_ids.product_id - self.product_id:
            return not exchange_moves
        return not exchange_moves - self._get_outgoing_incoming_moves(strict=False)[0]

    def _redeliver_returned(self):
        """Create the delivery of the returned products, as Odoo only does it when the quantity changes.

        Returns whether it was created. It is all or nothing, because Exchange works on the whole return.
        """
        # the warehouse user validating the return may have no access to the sale
        lines = self.sudo().with_context(ignore_open_returns=True)
        precision = self.env["decimal.precision"].precision_get("Product Unit")
        lines = lines.filtered(
            lambda line: (
                line.state == "sale"
                and float_compare(line._get_qty_procurement(), line.product_uom_qty, precision_digits=precision) < 0
            )
        )
        if not lines or not all(line._can_redeliver_returned() for line in lines):
            return False
        orders_to_relock = lines.order_id.filtered("locked").with_context(tracking_disable=True)
        orders_to_relock.write({"locked": False})
        lines._action_launch_stock_rule()
        orders_to_relock.write({"locked": True})
        return True

    @api.depends()
    def _compute_qty_delivered(self):
        super()._compute_qty_delivered()
        for line in self:
            if line.qty_delivered_method == "stock_move":
                outgoing_moves = line._get_outgoing_incoming_moves()[0]
                for move in outgoing_moves.filtered(lambda m: m.is_exchange_move and m.state == "done"):
                    line.qty_delivered -= move.uom_id._compute_quantity(
                        move.quantity, line.product_uom_id, rounding_method="HALF-UP"
                    )

    @api.depends("order_id.state", "qty_delivered", "product_uom_qty", "order_id.force_delivery_status")
    def _compute_delivery_status(self):
        precision = self.env["decimal.precision"].precision_get("Product Unit")
        for line in self:
            if line.state not in ("sale", "done"):
                line.delivery_status = "no"
                continue

            if line.order_id.force_delivery_status:
                line.delivery_status = line.order_id.force_delivery_status
                continue

            if float_compare(line.qty_delivered, line.product_uom_qty, precision_digits=precision) == -1:
                delivery_status = "to deliver"
            elif float_compare(line.qty_delivered, line.product_uom_qty, precision_digits=precision) >= 0:
                delivery_status = "full"
            else:
                delivery_status = "no"
            line.delivery_status = delivery_status

    def action_open_cancel_remaining(self):
        """Open the cancel remaining wizard restricted to these lines, to ask for the unsold reason."""
        return {
            "type": "ir.actions.act_window",
            "name": _("Cancel remaining quantities"),
            "res_model": "sale.order.cancel.remaining",
            "view_mode": "form",
            "target": "new",
            "context": {**self.env.context, "default_sale_order_line_ids": [(6, 0, self.ids)]},
        }

    def button_cancel_remaining(self):
        # la cancelación de kits no está bien resuelta ya que odoo solo computa
        # la cantidad entregada cuando todo el kit se entregó. Cuestión que,
        # por ahora, desactivamos la cancelación de kits

        open_returns = self._get_open_returns()
        if open_returns:
            if self.env.context.get("sale_return_close"):
                raise UserError(
                    _(
                        "The sale cannot be closed while these other returns are open: %s. Validate or "
                        "cancel them first, or choose Keep pending.",
                        ", ".join(open_returns.mapped("name")),
                    )
                )
            raise UserError(
                _(
                    "Validate or cancel these returns before cancelling the remaining quantity: %s",
                    ", ".join(open_returns.mapped("name")),
                )
            )

        # Manejar órdenes bloqueadas: desbloquear temporalmente sin tracking
        orders_to_relock = self.mapped("order_id").filtered(lambda o: o.locked)
        if orders_to_relock:
            orders_to_relock.with_context(tracking_disable=True).write({"locked": False})

        pack_enable = "pack_ok" in self.env["product.template"]._fields
        lost_reason_id = self.env.context.get("cancel_lost_reason_id")
        precision = self.env["decimal.precision"].precision_get("Product Unit")
        # price and discounts depend on the quantity: lowering it must not reprice the sale with today's prices
        protected = [
            self._fields[name]
            for name in ("price_unit", "technical_price_unit", "discount", "discount1", "discount2", "discount3")
            if name in self._fields
        ]
        for rec in self.filtered("product_id"):
            # For product pack compatibility to cancel all of componept in case the product parent is cancel
            if pack_enable and rec.product_id.pack_ok and rec.pack_type == "detailed" and rec.pack_child_line_ids:
                qty_delivered = rec.qty_delivered
                rec.pack_child_line_ids.with_context(
                    cancel_from_order=True, cancel_lost_reason_id=lost_reason_id
                ).button_cancel_remaining()
                # with its components already lowered, the pack is recomputed as fully delivered
                if float_compare(rec.qty_delivered, qty_delivered, precision_digits=precision):
                    rec.qty_delivered = qty_delivered
            old_product_uom_qty = rec.product_uom_qty

            # Resetear printed=False en pickings asociados para evitar contra-entregas
            # cuando Odoo intente mezclar moves en pickings ya impresos
            pickings_to_reset = rec.order_id.picking_ids.filtered(
                lambda p: p.state not in ("done", "cancel") and p.printed
            )
            if pickings_to_reset:
                pickings_to_reset.write({"printed": False})

            # Al final permitimos cancelar igual porque es necesario, por ej,
            # si no se va a entregar y ya está facturado y se quiere hacer
            # la nota de crédito. además se puede volver a subir la cantidad
            # si se requiere
            # if rec.qty_invoiced > rec.qty_delivered:
            #     raise ValidationError(_(
            #         'You can not cancel remianing qty to deliver because '
            #         'there are more product invoiced than the delivered. '
            #         'You should correct invoice or ask for a refund'))
            # cancel remaining only lowers the quantity, and never below zero
            new_qty = min(max(rec.qty_delivered + rec._get_pending_exchange_qty(), 0.0), old_product_uom_qty)
            if not float_compare(new_qty, old_product_uom_qty, precision_digits=precision):
                continue
            with self.env.protecting(protected, rec):
                rec.with_context(skip_locked_order_line_check=True).product_uom_qty = new_qty
            # what was cancelled is recorded as quoted and not sold, with its reason
            cancelled_qty = old_product_uom_qty - rec.product_uom_qty
            if lost_reason_id and float_compare(cancelled_qty, 0.0, precision_digits=precision) > 0:
                # the quantity was already taken off the line above, so it must not be rebalanced
                rec.with_context(skip_locked_order_line_check=True, skip_lost_qty_balance=True).write(
                    {"lost_qty": rec.lost_qty + cancelled_qty, "lost_reason_id": lost_reason_id}
                )
            rec.order_id.message_post(
                body=_('Cancel remaining call for line "%s" (id %s), line qty updated from %s to %s')
                % (rec.label, rec.id, old_product_uom_qty, rec.product_uom_qty)
            )

        # Volver a bloquear las órdenes que estaban bloqueadas sin generar mensaje
        if orders_to_relock:
            orders_to_relock.with_context(tracking_disable=True).write({"locked": True})

    def _get_open_returns(self):
        """Customer returns of the lines still to validate: Odoo already counts them as coming back.

        Only returns made with Return: the receipt Odoo creates by itself when cancelling quantity already
        picked in a 2 or 3 steps delivery is not one, and blocking on it would leave the sale stuck.
        """
        return self.move_ids.filtered(
            lambda m: (
                m.state not in ("done", "cancel")
                and m.location_id.usage == "customer"
                and m.origin_returned_move_id
                and m.to_refund
                and m.product_uom_qty
            )
        ).picking_id - self.env["stock.picking"].browse(self.env.context.get("skip_open_return_ids", []))

    def _get_pending_exchange_qty(self):
        """Quantity still on its way to the customer to replace a return (Exchange)."""
        self.ensure_one()
        moves = self.move_ids.filtered(
            lambda m: (
                m.state not in ("done", "cancel") and m.location_dest_id.usage == "customer" and m.picking_id.return_id
            )
        )
        if not moves:
            return 0.0
        bom = self._get_kit_bom()
        if bom:
            # kits are counted in whole kits from the component moves, as Odoo does for the delivered quantity
            order_qty = self.product_uom_id._compute_quantity(self.product_uom_qty, bom.uom_id)
            filters = {"incoming_moves": lambda m: True, "outgoing_moves": lambda m: False}
            qty = moves._compute_kit_quantities(self.product_id, order_qty, bom, filters)
            return bom.uom_id._compute_quantity(qty, self.product_uom_id)
        moves = moves.filtered(lambda m: m.product_id == self.product_id)
        return sum(m.uom_id._compute_quantity(m.product_uom_qty, self.product_uom_id) for m in moves)

    @api.onchange("product_uom_qty")
    def _onchange_product_uom_qty(self):
        """
        Sobre escribimos este método para no permitir reducir cantidad
        we do it this way for this reason:
        https://github.com/odoo/odoo/commit/
        8fe7229e1984811f3456dbf502cb03fba879e180
        """
        if self._origin:
            product_uom_qty_origin = self._origin.read(["product_uom_qty"])[0]["product_uom_qty"]
        else:
            product_uom_qty_origin = 0
        if (
            self.state == "sale"
            and self.product_id.type in ["product", "consu"]
            and self.product_uom_qty < product_uom_qty_origin
        ):
            warning_mess = {
                "title": _("Ordered quantity decreased!"),
                "message": _(
                    "You are decreasing the ordered quantity! We recommend using the"
                    " cancel remaining button and then setting the desired quantity."
                ),
            }
            self.product_uom_qty = self._origin.product_uom_qty
            return {"warning": warning_mess}
        return {}

    @api.depends(
        "qty_delivered_method",
        "move_ids.state",
        "move_ids.is_scrap",
        "move_ids.product_uom_qty",
        "move_ids.quantity",
        "move_ids.uom_id",
        "move_ids.picking_id.sale_return_redelivered",
    )
    def _compute_quantity_returned(self):
        for order_line in self:
            quantity_returned = 0.0
            # we use same method as in odoo use to delivery's
            if order_line.qty_delivered_method == "stock_move":
                return_moves = order_line.mapped("move_ids").filtered(
                    lambda r: (
                        r.state == "done" and not r.is_scrap and r.location_dest_id.usage != "customer" and r.to_refund
                    )
                )
                # In multi-step deliveries, we need to avoid counting the same return multiple times
                for move in return_moves.filtered(lambda m: m.location_id.usage == "customer"):
                    quantity_returned += move.uom_id._compute_quantity(
                        move.quantity, order_line.product_uom_id, rounding_method="HALF-UP"
                    )
                # An Exchange delivers the returned products again: they are no longer returned
                exchange_moves = order_line.move_ids.filtered(
                    lambda m: m.state == "done" and m.location_dest_id.usage == "customer" and m.picking_id.return_id
                )
                for move in exchange_moves:
                    quantity_returned -= move.uom_id._compute_quantity(
                        move.quantity, order_line.product_uom_id, rounding_method="HALF-UP"
                    )
                kept_moves, redelivery_moves = order_line._get_redelivery_moves(return_moves)
                quantity_returned -= min(
                    sum(m.uom_id._compute_quantity(m.quantity, order_line.product_uom_id) for m in moves)
                    for moves in (kept_moves, redelivery_moves)
                )
                quantity_returned = max(quantity_returned, 0.0)
                bom_enable = "bom_ids" in self.env["product.template"]._fields
                if bom_enable:
                    boms = return_moves.mapped("bom_line_id.bom_id")
                    dropship = False
                    if not boms and any([m._is_dropshipped() for m in return_moves]):
                        boms = boms._bom_find(
                            products=order_line.product_id, company_id=order_line.company_id.id, bom_type="phantom"
                        )[order_line.product_id]
                        dropship = True
                    # We fetch the BoMs of type kits linked to the order_line,
                    # the we keep only the one related to the finished produst.
                    # This bom shoud be the only one since bom_line_id was written on the moves
                    relevant_bom = boms.filtered(
                        lambda b: (
                            b.type == "phantom"
                            and (
                                b.product_id == order_line.product_id
                                or (b.product_tmpl_id == order_line.product_id.product_tmpl_id and not b.product_id)
                            )
                        )
                    )
                    if relevant_bom:
                        # In case of dropship, we use a 'all or nothing' policy since 'bom_line_id' was
                        # not written on a move coming from a PO.
                        # FIXME: if the components of a kit have different suppliers, multiple PO
                        # are generated. If one PO is confirmed and all the others are in draft, receiving
                        # the products for this PO will set the qty_delivered. We might need to check the
                        # state of all PO as well... but sale_mrp doesn't depend on purchase.
                        if dropship:
                            if order_line.move_ids and all([m.state == "done" for m in return_moves]):
                                quantity_returned = order_line.product_uom_qty
                            else:
                                quantity_returned = 0.0
                            continue
                        filters = {
                            "outgoing_moves": lambda m: (
                                m.location_dest_id.usage == "customer"
                                and (not m.origin_returned_move_id or (m.origin_returned_move_id and m.to_refund))
                            ),
                            "incoming_moves": lambda m: (
                                m.location_dest_id.usage != "customer"
                                and m.location_id.usage == "customer"
                                and m.to_refund
                            ),
                        }
                        order_qty = order_line.product_uom_id._compute_quantity(
                            order_line.product_uom_qty, relevant_bom.uom_id
                        )
                        quantity_returned = return_moves._compute_kit_quantities(
                            order_line.product_id, order_qty, relevant_bom, filters
                        )
                        if exchange_moves:
                            # whole kits delivered again by an Exchange are no longer returned
                            exchanged = exchange_moves._compute_kit_quantities(
                                order_line.product_id,
                                order_qty,
                                relevant_bom,
                                {"incoming_moves": lambda m: True, "outgoing_moves": lambda m: False},
                            )
                            quantity_returned = max(quantity_returned - exchanged, 0.0)
                        kept_moves, redelivery_moves = order_line._get_redelivery_moves(return_moves)
                        if redelivery_moves:
                            all_in = {"incoming_moves": lambda m: True, "outgoing_moves": lambda m: False}
                            quantity_returned -= min(
                                moves._compute_kit_quantities(order_line.product_id, order_qty, relevant_bom, all_in)
                                for moves in (kept_moves, redelivery_moves)
                            )

                    # If no relevant BOM is found, fall back on the all-or-nothing policy. This happens
                    # when the product sold is made only of kits. In this case, the BOM of the stock moves
                    # do not correspond to the product sold => no relevant BOM.
                    elif boms:
                        if all([m.state == "done" for m in return_moves]):
                            quantity_returned = order_line.product_uom_qty
                        else:
                            quantity_returned = 0.0
            order_line.quantity_returned = quantity_returned

    def _get_redelivery_moves(self, return_moves):
        """Returns that created a new delivery, and the deliveries done after them (they are not linked)."""
        self.ensure_one()
        kept_moves = return_moves.filtered(
            lambda m: m.location_id.usage == "customer" and m.picking_id.sale_return_redelivered
        )
        if not kept_moves:
            return kept_moves, kept_moves
        since = min((m.date, m.id) for m in kept_moves)
        redelivery_moves = self.move_ids.filtered(
            lambda m: (
                m.state == "done"
                and m.location_dest_id.usage == "customer"
                and not m.picking_id.return_id
                and (m.date, m.id) > since
            )
        )
        return kept_moves, redelivery_moves

    @api.depends("product_template_id")
    def _compute_stock_by_location(self):
        # Batched: a single grouped query for every product in the recordset instead
        # of a stock.quant read_group per line (avoids an N+1 on the order form load).
        self.stock_by_location = ""
        lines = self.filtered("product_id")
        if not lines:
            return

        available_by_product = defaultdict(list)
        for product, location, available_quantity in self.env["stock.quant"]._read_group(
            domain=[
                ("location_id.usage", "=", "internal"),
                ("location_id.show_stock_on_products", "=", True),
                ("product_id", "in", lines.product_id.ids),
                ("quantity", ">", 0),
            ],
            groupby=["product_id", "location_id"],
            aggregates=["available_quantity:sum"],
        ):
            if available_quantity > 0:
                available_by_product[product.id].append((location.display_name, available_quantity))

        for line in lines:
            stock_lines = []
            for location_name, free_qty in available_by_product.get(line.product_id.id, []):
                if line.product_uom_id and line.product_uom_id != line.product_id.uom_id:
                    free_qty = line.product_id.uom_id._compute_quantity(free_qty, line.product_uom_id)
                stock_lines.append(f"{location_name}: {free_qty:.2f} {line.product_uom_id.name}")
            line.stock_by_location = "\n".join(stock_lines)

    def _get_protected_fields(self):
        """Override to allow modifications when skip_locked_order_line_check context is set."""
        if self.env.context.get("skip_locked_order_line_check"):
            return []
        return super()._get_protected_fields()
