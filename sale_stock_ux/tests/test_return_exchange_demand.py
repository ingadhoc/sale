##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestReturnExchangeDemand(TransactionCase):
    """Devoluciones y cambios con el flujo de Odoo 20 (albarán de devolución y botón Exchange).

    Regresión ticket 120871: una 2da devolución no debe nacer con su demanda
    descontada por lo ya devuelto. Y un cambio (Exchange) vuelve a entregar lo
    devuelto, así que lo entregado vuelve a subir.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.product = cls.env["product.product"].create(
            {
                "name": "Test Return Product",
                "list_price": 100.0,
                "type": "consu",
                "is_storable": True,
                "invoice_policy": "order",
            }
        )
        cls.partner = cls.env["res.partner"].create({"name": "Test Return Partner", "customer_rank": 1})
        warehouse = cls.env["stock.warehouse"].search([("company_id", "=", cls.env.company.id)], limit=1)
        cls.env["stock.quant"]._update_available_quantity(cls.product, warehouse.lot_stock_id, 100.0)
        # evitar errores de reglas de excepcion en runbot
        if cls.env["sale.order"]._fields.get("ignore_exception"):
            cls.env["exception.rule"].search([("active", "=", True)]).write({"active": False})

    def _new_order(self, qty=10):
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "order_line": [(0, 0, {"product_id": self.product.id, "product_uom_qty": qty, "price_unit": 100.0})],
            }
        )
        order.action_confirm()
        return order

    def _validate(self, picking):
        picking.action_confirm()
        picking.action_assign()
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty
        picking.move_ids.picked = True
        picking._action_done()

    def _return(self, picking, qty):
        returned = self.env["stock.picking"].browse(picking.action_return()["res_id"])
        returned.move_ids.product_uom_qty = qty
        return returned

    def test_second_return_demand(self):
        """1ra devolucion (2u) + 2da devolucion (3u): la 2da debe nacer con demanda 3, no 3 - 2."""
        order = self._new_order(qty=10)
        delivery = order.picking_ids
        self._validate(delivery)

        self._validate(self._return(delivery, qty=2))
        self.assertEqual(order.order_line.quantity_returned, 2.0)

        second = self._return(delivery, qty=3)
        self.assertEqual(second.move_ids.product_uom_qty, 3.0)

    def test_return_then_exchange(self):
        """Devolver 2u y cambiarlas: lo entregado baja y vuelve a subir."""
        order = self._new_order(qty=10)
        line = order.order_line
        delivery = order.picking_ids
        self._validate(delivery)

        returned = self._return(delivery, qty=2)
        self._validate(returned)
        self.assertEqual(line.qty_delivered, 8.0)
        self.assertEqual(line.quantity_returned, 2.0)

        exchange = self.env["stock.picking"].browse(returned.action_exchange()["res_id"])
        self.assertEqual(
            exchange.move_ids.product_uom_qty,
            2.0,
            "El cambio debe pedir 2u; el hack lo dejaba en 2 - quantity_returned.",
        )
        self._validate(exchange)
        self.assertEqual(line.qty_delivered, 10.0)
        self.assertEqual(line.delivery_status, "full")
        self.assertEqual(line.quantity_returned, 0.0, "Lo cambiado no queda como devuelto.")
        self.assertFalse(order.with_returns)

    def _increase_after_exchange(self, validate_exchange):
        order = self._new_order(qty=10)
        line = order.order_line
        delivery = order.picking_ids
        self._validate(delivery)
        returned = self._return(delivery, qty=2)
        self._validate(returned)
        exchange = self.env["stock.picking"].browse(returned.action_exchange()["res_id"])
        if validate_exchange:
            self._validate(exchange)
        moves_before = line.move_ids

        line.product_uom_qty = 11

        new_moves = line.move_ids - moves_before
        if validate_exchange:
            # Sin entregas pendientes la línea abre una entrega nueva por la unidad agregada.
            self.assertEqual(len(new_moves), 1)
            pending = new_moves
        else:
            # Con el cambio pendiente, Odoo suma la unidad a esa entrega.
            pending = line.move_ids.filtered(
                lambda m: m.state not in ("done", "cancel") and m.location_dest_id.usage == "customer"
            )
        self.assertFalse(
            line.move_ids.filtered(lambda m: m.state != "cancel" and m.location_id.usage == "customer")
            - returned.move_ids,
            "Subir la cantidad no debe crear una recepción desde el cliente.",
        )
        self.assertEqual(sum(pending.mapped("product_uom_qty")), 1.0 if validate_exchange else 3.0)

    def test_increase_after_exchange_delivers(self):
        """Subir la cantidad después de un cambio entrega la unidad nueva (no crea una recepción)."""
        self._increase_after_exchange(validate_exchange=True)

    def test_increase_with_pending_exchange_delivers(self):
        self._increase_after_exchange(validate_exchange=False)

    def test_cancel_remaining_keeps_pending_exchange(self):
        """Cancelar remanente con un cambio sin entregar no baja lo que el cambio va a entregar."""
        order = self._new_order(qty=10)
        line = order.order_line
        delivery = order.picking_ids
        self._validate(delivery)
        returned = self._return(delivery, qty=6)
        self._validate(returned)
        exchange = self.env["stock.picking"].browse(returned.action_exchange()["res_id"])
        moves_before = line.move_ids

        line.button_cancel_remaining()

        self.assertEqual(line.product_uom_qty, 10.0)
        self.assertFalse(
            line.move_ids - moves_before, "No debe crear una recepción por lo que el cambio va a entregar."
        )
        self._validate(exchange)
        self.assertEqual(line.qty_delivered, 10.0)
        self.assertEqual(line.qty_to_invoice, 10.0)

    def test_cancel_remaining_after_return(self):
        """Sin cambio, cancelar remanente deja la cantidad en lo entregado."""
        order = self._new_order(qty=10)
        line = order.order_line
        delivery = order.picking_ids
        self._validate(delivery)
        self._validate(self._return(delivery, qty=6))

        line.button_cancel_remaining()

        self.assertEqual(line.product_uom_qty, 4.0)
        self.assertEqual(line.qty_to_invoice, 4.0)
        self.assertEqual(line.delivery_status, "full")
        self.assertIn(self.product.name, order.message_ids[0].body)

    def test_return_from_old_exchange_counts(self):
        """Una devolución hecha desde una reposición de 19 (marcada como cambio) resta de lo entregado."""
        order = self._new_order(qty=10)
        line = order.order_line
        delivery = order.picking_ids
        self._validate(delivery)
        delivery.move_ids.is_exchange_move = True
        returned = self._return(delivery, qty=3)
        self.assertFalse(returned.move_ids.is_exchange_move, "La devolución de 20 no hereda la marca de cambio.")
        self._validate(returned)
        returned.move_ids.is_exchange_move = True
        delivery.move_ids.is_exchange_move = False
        line._compute_qty_delivered()
        self.assertEqual(line.qty_delivered, 7.0)

    def test_cancel_remaining_keeps_pending_kit_exchange(self):
        """Kit: el cambio pendiente se cuenta en kits completos a partir de los componentes."""
        if "mrp.bom" not in self.env:
            self.skipTest("mrp is not installed")
        kit = self.env["product.product"].create(
            {"name": "Test Return Kit", "type": "consu", "invoice_policy": "order"}
        )
        self.env["mrp.bom"].create(
            {
                "product_tmpl_id": kit.product_tmpl_id.id,
                "type": "phantom",
                "bom_line_ids": [(0, 0, {"product_id": self.product.id, "product_qty": 2})],
            }
        )
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "order_line": [(0, 0, {"product_id": kit.id, "product_uom_qty": 2, "price_unit": 100.0})],
            }
        )
        order.action_confirm()
        line = order.order_line
        delivery = order.picking_ids
        self._validate(delivery)
        returned = self._return(delivery, qty=2)
        self._validate(returned)
        exchange = self.env["stock.picking"].browse(returned.action_exchange()["res_id"])

        line.button_cancel_remaining()

        self.assertEqual(line.product_uom_qty, 2.0)
        self._validate(exchange)
        self.assertEqual(line.qty_delivered, 2.0)
        self.assertEqual(line.qty_to_invoice, 2.0)
        self.assertEqual(line.quantity_returned, 0.0, "Lo que el cambio volvió a entregar ya no cuenta como devuelto.")

    def test_cancel_remaining_never_raises_nor_goes_negative(self):
        """Dos cambios sobre la misma devolución no suben lo pedido, y dos devoluciones de todo no lo dejan negativo."""
        order = self._new_order(qty=10)
        line = order.order_line
        delivery = order.picking_ids
        self._validate(delivery)
        returned = self._return(delivery, qty=3)
        self._validate(returned)
        returned.action_exchange()
        returned.action_exchange()

        line.button_cancel_remaining()
        self.assertEqual(line.product_uom_qty, 10.0)

        order = self._new_order(qty=10)
        line = order.order_line
        delivery = order.picking_ids
        self._validate(delivery)
        self._validate(self._return(delivery, qty=10))
        self._validate(self._return(delivery, qty=10))

        line.button_cancel_remaining()
        self.assertEqual(line.product_uom_qty, 0.0)

    def test_mass_cancel_remaining_skips_services(self):
        """La cancelación masiva no toca las líneas de servicio."""
        service = self.env["product.product"].create(
            {"name": "Test Return Service", "type": "service", "invoice_policy": "order"}
        )
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "order_line": [
                    (0, 0, {"product_id": self.product.id, "product_uom_qty": 10, "price_unit": 100.0}),
                    (0, 0, {"product_id": service.id, "product_uom_qty": 1, "price_unit": 500.0}),
                ],
            }
        )
        order.action_confirm()
        delivery = order.picking_ids
        self._validate(delivery)
        self._validate(self._return(delivery, qty=10))

        wizard = self.env["sale.order.cancel.remaining"].with_context(active_ids=order.ids).create({})
        wizard.action_confirm()

        self.assertEqual(order.order_line.filtered(lambda line: line.product_id == self.product).product_uom_qty, 0.0)
        self.assertEqual(order.order_line.filtered(lambda line: line.product_id == service).product_uom_qty, 1.0)

    def test_cancel_remaining_blocked_by_open_return(self):
        """Con una devolución sin validar, cancelar remanente pide validarla o cancelarla primero."""
        order = self._new_order(qty=10)
        line = order.order_line
        delivery = order.picking_ids
        self._validate(delivery)
        returned = self._return(delivery, qty=3)

        with self.assertRaises(UserError):
            line.button_cancel_remaining()
        self.assertEqual(line.product_uom_qty, 10.0)

        returned.action_cancel()
        line.button_cancel_remaining()
        self.assertEqual(
            line.product_uom_qty, 10.0, "Sin devoluciones ni nada pendiente, no hay remanente que cancelar."
        )

    def _validate_return(self, returned, close=None):
        """Validate a return as the user does; close=None returns the question it asks."""
        res = returned.button_validate()
        if close is None:
            return res
        self.assertEqual(res["res_model"], "sale.return.close")
        # Barcode runs the action without loading it, so it has to bring its views
        self.assertEqual(res["views"], [(False, "form")])
        wizard = self.env["sale.return.close"].with_context(**res["context"]).create({})
        return wizard.action_close() if close else wizard.action_keep()

    def test_return_asks_to_close_the_sale(self):
        """Al validar una devolución se elige si la venta se cierra por lo entregado o queda pendiente."""
        order = self._new_order(qty=10)
        line = order.order_line
        delivery = order.picking_ids
        self._validate(delivery)
        returned = self._return(delivery, qty=6)

        self._validate_return(returned, close=True)

        self.assertEqual(returned.state, "done")
        self.assertEqual(line.product_uom_qty, 4.0)
        self.assertEqual(line.qty_to_invoice, 4.0)
        self.assertEqual(line.delivery_status, "full")

        order = self._new_order(qty=10)
        line = order.order_line
        delivery = order.picking_ids
        self._validate(delivery)
        returned = self._return(delivery, qty=6)

        self._validate_return(returned, close=False)

        self.assertEqual(returned.state, "done")
        self.assertEqual(line.product_uom_qty, 10.0)
        self.assertEqual(line.delivery_status, "to deliver")

    def _pending_out(self, order):
        return order.order_line.move_ids.filtered(
            lambda m: m.state not in ("done", "cancel") and m.location_id.usage == "internal"
        )

    def test_keep_pending_creates_the_delivery(self):
        """Dejar pendiente crea la entrega de lo devuelto, y Cambio ya no la puede duplicar."""
        order = self._new_order(qty=8)
        line = order.order_line
        delivery = order.picking_ids
        self._validate(delivery)
        returned = self._return(delivery, qty=2)

        self._validate_return(returned, close=False)

        self.assertEqual(self._pending_out(order).product_uom_qty, 2.0)
        self.assertEqual(line.quantity_returned, 2.0)
        with self.assertRaises(UserError):
            returned.action_exchange()

        self._validate(self._pending_out(order).picking_id)
        self.assertEqual(line.qty_delivered, 8.0)
        self.assertEqual(line.quantity_returned, 0.0, "Lo que se volvió a entregar no queda como devuelto.")
        self.assertFalse(order.with_returns)

    def test_keep_pending_then_cancel_remaining(self):
        order = self._new_order(qty=8)
        delivery = order.picking_ids
        self._validate(delivery)
        self._validate_return(self._return(delivery, qty=2), close=False)

        order.order_line.button_cancel_remaining()

        self.assertEqual(order.order_line.product_uom_qty, 6.0)
        self.assertEqual(order.order_line.quantity_returned, 2.0)
        self.assertFalse(self._pending_out(order))
        self.assertFalse(order.order_line._get_open_returns())

    def test_keep_pending_on_locked_order(self):
        order = self._new_order(qty=8)
        delivery = order.picking_ids
        self._validate(delivery)
        returned = self._return(delivery, qty=2)
        order.action_lock()

        self._validate_return(returned, close=False)

        self.assertTrue(order.locked)
        self.assertEqual(self._pending_out(order).product_uom_qty, 2.0)

    def test_keep_pending_with_return_backorder(self):
        """Solo se vuelve a entregar lo recibido, no lo que todavía falta devolver."""
        order = self._new_order(qty=10)
        delivery = order.picking_ids
        self._validate(delivery)
        returned = self._return(delivery, qty=5)
        returned.action_confirm()
        returned.move_ids.quantity = 3
        returned.move_ids.picked = True
        res = self._validate_return(returned, close=False)
        self.env[res["res_model"]].with_context(**res["context"]).create({}).process()
        self.assertEqual(self._pending_out(order).product_uom_qty, 3.0)

        backorder = returned.backorder_ids
        backorder.action_assign()
        backorder.move_ids.picked = True
        self._validate_return(backorder, close=False)
        self.assertEqual(sum(self._pending_out(order).mapped("product_uom_qty")), 5.0)

    def test_keep_pending_two_steps(self):
        """En 2 pasos la entrega nueva empieza por el pick, y la demanda de la línea queda bien contada."""
        warehouse = self.env["stock.warehouse"].create(
            {"name": "Test 2 steps", "code": "T2S", "delivery_steps": "pick_ship"}
        )
        self.env["stock.quant"]._update_available_quantity(self.product, warehouse.lot_stock_id, 20.0)
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "warehouse_id": warehouse.id,
                "order_line": [(0, 0, {"product_id": self.product.id, "product_uom_qty": 8, "price_unit": 100.0})],
            }
        )
        order.action_confirm()
        self._validate(order.picking_ids)
        delivery = order.picking_ids.filtered(lambda p: p.state != "done")
        self._validate(delivery)

        self._validate_return(self._return(delivery, qty=2), close=False)

        pending = self._pending_out(order)
        self.assertEqual(pending.picking_type_id, warehouse.pick_type_id)
        self.assertEqual(pending.product_uom_qty, 2.0)

    def test_keep_pending_mto_uses_exchange(self):
        """Con MTO no se compra de nuevo lo que ya volvió al stock: se repone con Cambio."""
        mto = self.env.ref("stock.route_warehouse0_mto")
        mto.write({"active": True, "product_selectable": True})
        order = self._new_order(qty=8)
        delivery = order.picking_ids
        self._validate(delivery)
        delivery.move_ids.rule_id = self.env["stock.rule"].search(
            [("route_id", "=", mto.id), ("procure_method", "=", "make_to_order")], limit=1
        )
        returned = self._return(delivery, qty=2)
        wizard = self.env["sale.return.close"].create({"picking_ids": [(6, 0, returned.ids)]})
        self.assertTrue(wizard.needs_exchange)

        self._validate_return(returned, close=False)

        self.assertFalse(self._pending_out(order))
        returned.action_exchange()
        self.assertEqual(self._pending_out(order).product_uom_qty, 2.0)

    def test_return_with_exchange_does_not_ask(self):
        """Si ya se apretó Cambio, la devolución se valida sin preguntar y la venta no se toca."""
        order = self._new_order(qty=10)
        line = order.order_line
        delivery = order.picking_ids
        self._validate(delivery)
        returned = self._return(delivery, qty=3)
        returned.action_confirm()
        returned.action_exchange()

        res = self._validate_return(returned)

        self.assertNotEqual(isinstance(res, dict) and res.get("res_model"), "sale.return.close")
        self.assertEqual(returned.state, "done")
        self.assertEqual(line.product_uom_qty, 10.0)

    def test_close_only_touches_returned_lines(self):
        """Cerrar la venta desde una devolución de un producto no toca los otros productos de la venta."""
        other = self.product.copy({"name": "Test Return Other"})
        warehouse = self.env["stock.warehouse"].search([("company_id", "=", self.env.company.id)], limit=1)
        self.env["stock.quant"]._update_available_quantity(other, warehouse.lot_stock_id, 100.0)
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "order_line": [
                    (0, 0, {"product_id": self.product.id, "product_uom_qty": 10, "price_unit": 100.0}),
                    (0, 0, {"product_id": other.id, "product_uom_qty": 10, "price_unit": 100.0}),
                ],
            }
        )
        order.action_confirm()
        delivery = order.picking_ids
        delivery.action_assign()
        for move in delivery.move_ids:
            move.quantity = 6
        delivery.move_ids.picked = True
        delivery._action_done()
        returned = self.env["stock.picking"].browse(delivery.action_return()["res_id"])
        returned.move_ids.filtered(lambda m: m.product_id == self.product).product_uom_qty = 2

        self._validate_return(returned, close=True)

        line = order.order_line.filtered(lambda line: line.product_id == self.product)
        other_line = order.order_line - line
        self.assertEqual(line.product_uom_qty, 4.0)
        self.assertEqual(other_line.product_uom_qty, 10.0, "El producto que no se devolvió sigue pendiente.")

    def test_close_with_return_backorder(self):
        """Cerrar con una devolución validada en parte (crea backorder) no se frena por ese backorder."""
        order = self._new_order(qty=10)
        line = order.order_line
        delivery = order.picking_ids
        self._validate(delivery)
        returned = self._return(delivery, qty=5)
        returned.action_confirm()
        returned.move_ids.quantity = 3
        returned.move_ids.picked = True

        res = self._validate_return(returned, close=True)
        self.assertEqual(res["res_model"], "stock.backorder.confirmation")
        self.env[res["res_model"]].with_context(**res["context"]).create({}).process()

        self.assertEqual(returned.state, "done")
        self.assertTrue(returned.backorder_ids)
        self.assertEqual(line.product_uom_qty, 7.0)
        self.assertEqual(line.quantity_returned, 3.0)
        self.assertFalse(self._pending_out(order), "Lo que falta devolver no se vuelve a entregar.")

        # al llegar lo que faltaba se vuelve a preguntar
        self._validate_return(returned.backorder_ids, close=True)
        self.assertEqual(line.product_uom_qty, 5.0)
        self.assertFalse(self._pending_out(order))

    def _new_kit_order(self, qty):
        if "mrp.bom" not in self.env:
            self.skipTest("mrp is not installed")
        kit = self.env["product.product"].create(
            {"name": "Test Return Kit", "type": "consu", "invoice_policy": "order"}
        )
        self.env["mrp.bom"].create(
            {
                "product_tmpl_id": kit.product_tmpl_id.id,
                "type": "phantom",
                "bom_line_ids": [(0, 0, {"product_id": self.product.id, "product_qty": 2})],
            }
        )
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "order_line": [(0, 0, {"product_id": kit.id, "product_uom_qty": qty, "price_unit": 100.0})],
            }
        )
        order.action_confirm()
        return order

    def _return_kit_with_backorder(self, close):
        """5 kits entregados, se devuelven 2 y se recibe 1."""
        order = self._new_kit_order(5)
        delivery = order.picking_ids
        self._validate(delivery)
        returned = self._return(delivery, qty=4)
        returned.action_confirm()
        returned.move_ids.quantity = 2
        returned.move_ids.picked = True
        res = self._validate_return(returned, close=close)
        self.env[res["res_model"]].with_context(**res["context"]).create({}).process()
        return order, returned

    def test_close_kit_with_return_backorder(self):
        order, returned = self._return_kit_with_backorder(close=True)
        self.assertTrue(returned.backorder_ids)
        self.assertEqual(order.order_line.product_uom_qty, 4.0)
        self.assertFalse(self._pending_out(order))

    def test_keep_pending_kit_with_return_backorder(self):
        order, returned = self._return_kit_with_backorder(close=False)
        self.assertTrue(returned.sale_return_redelivered)
        self.assertEqual(sum(self._pending_out(order).mapped("product_uom_qty")), 2.0, "Solo el kit recibido.")

    def test_close_skips_what_was_not_returned(self):
        """Un producto que queda sin preparar en la devolución («Sin backorder») no se cierra."""
        other = self.product.copy({"name": "Test Not Returned"})
        warehouse = self.env["stock.warehouse"].search([("company_id", "=", self.env.company.id)], limit=1)
        self.env["stock.quant"]._update_available_quantity(other, warehouse.lot_stock_id, 100.0)
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "order_line": [
                    (0, 0, {"product_id": product.id, "product_uom_qty": 10, "price_unit": 100.0})
                    for product in (self.product, other)
                ],
            }
        )
        order.action_confirm()
        delivery = order.picking_ids
        delivery.action_assign()
        delivery.move_ids.quantity = 6
        delivery.move_ids.picked = True
        delivery.with_context(skip_backorder=True)._action_done()
        returned = self._return(delivery, qty=2)
        returned.action_confirm()
        returned.move_ids.quantity = 2
        returned.move_ids.filtered(lambda m: m.product_id == self.product).picked = True

        res = self._validate_return(returned, close=True)
        self.assertEqual(res["res_model"], "stock.backorder.confirmation")
        self.env[res["res_model"]].with_context(**res["context"]).create({}).process_cancel_backorder()

        line, other_line = order.order_line.sorted(lambda sol: sol.product_id != self.product)
        self.assertEqual(line.product_uom_qty, 4.0)
        self.assertEqual(other_line.product_uom_qty, 10.0)
        self.assertEqual(self._pending_out(order).product_id, other)
        self.assertEqual(self._pending_out(order).product_uom_qty, 4.0)

    def test_line_button_cancels_a_service(self):
        """El botón de la línea cancela un servicio igual con y sin la cantidad no vendida activa."""
        service = self.env["product.product"].create(
            {"name": "Test Return Service", "type": "service", "invoice_policy": "order"}
        )
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "order_line": [(0, 0, {"product_id": service.id, "product_uom_qty": 3, "price_unit": 100.0})],
            }
        )
        order.action_confirm()
        line = order.order_line
        self.assertEqual(line.delivery_status, "to deliver")

        action = line.action_open_cancel_remaining()
        self.env[action["res_model"]].with_context(**action["context"]).create({}).action_confirm()
        self.assertEqual(line.product_uom_qty, 0.0)

    def test_return_does_not_close_a_subscription(self):
        """La cantidad de una suscripción es también la de las renovaciones: no se pregunta ni se baja."""
        if "recurring_invoice" not in self.env["sale.order.line"]._fields:
            self.skipTest("sale_subscription is not installed")
        self.product.recurring_invoice = True
        plan = self.env["sale.subscription.plan"].create(
            {"name": "Test Monthly", "billing_period_value": 1, "billing_period_unit": "month"}
        )
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "plan_id": plan.id,
                "order_line": [(0, 0, {"product_id": self.product.id, "product_uom_qty": 5, "price_unit": 100.0})],
            }
        )
        order.action_confirm()
        delivery = order.picking_ids
        self._validate(delivery)
        returned = self._return(delivery, qty=2)

        res = self._validate_return(returned)

        self.assertNotIn("sale.return.close", str(res))
        self.assertEqual(returned.state, "done")
        self.assertEqual(order.order_line.product_uom_qty, 5.0)

    def test_mass_cancel_skips_orders_with_open_returns(self):
        """La cancelación masiva saltea la venta con una devolución abierta y cancela las demás."""
        orders = self.env["sale.order"]
        for _i in range(2):
            order = self._new_order(qty=10)
            delivery = order.picking_ids
            delivery.action_assign()
            delivery.move_ids.quantity = 6
            delivery.move_ids.picked = True
            delivery.with_context(cancel_backorder=False)._action_done()
            orders |= order
        order_open, order_ok = orders
        self._return(order_open.picking_ids.filtered(lambda p: p.state == "done"), qty=2)

        wizard = self.env["sale.order.cancel.remaining"].with_context(active_ids=orders.ids).create({})
        res = wizard.action_confirm()

        self.assertEqual(res["tag"], "display_notification")
        self.assertIn(order_open.name, res["params"]["message"])
        self.assertEqual(order_open.order_line.product_uom_qty, 10)
        self.assertEqual(order_ok.order_line.product_uom_qty, 6)

    def test_cancel_remaining_after_return_from_pack(self):
        """3 pasos: devolver desde el pack y cancelar el remanente no deja la venta trabada.

        Odoo crea solo una recepción desde el cliente con lo que sobra del envío: no es una devolución
        hecha con Devolver, así que no frena el próximo cancelar remanente.
        """
        warehouse = self.env["stock.warehouse"].create(
            {"name": "Test 3 steps", "code": "T3S", "delivery_steps": "pick_pack_ship"}
        )
        self.env["stock.quant"]._update_available_quantity(self.product, warehouse.lot_stock_id, 20.0)
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "warehouse_id": warehouse.id,
                "order_line": [(0, 0, {"product_id": self.product.id, "product_uom_qty": 10, "price_unit": 100.0})],
            }
        )
        order.action_confirm()
        line = order.order_line

        def by_type(picking_type):
            return order.picking_ids.filtered(lambda p: p.picking_type_id == picking_type and p.state != "done")

        self._validate(by_type(warehouse.pick_type_id))
        pack = by_type(warehouse.pack_type_id)
        self._validate(pack)
        self._validate(self._return(pack, qty=4))
        out = by_type(warehouse.out_type_id)
        out.action_assign()
        out.move_ids.quantity = 6
        out.move_ids.picked = True
        out.with_context(cancel_backorder=False)._action_done()
        self._validate(by_type(warehouse.pack_type_id))

        line.button_cancel_remaining()
        self.assertEqual(line.product_uom_qty, 6.0)
        self.assertFalse(line._get_open_returns())
        line.button_cancel_remaining()

    def test_no_exchange_after_closing(self):
        """Una devolución que cerró la venta no ofrece Cambio: entregaría más de lo pedido."""
        order = self._new_order(qty=10)
        delivery = order.picking_ids
        self._validate(delivery)
        returned = self._return(delivery, qty=6)
        self._validate_return(returned, close=True)

        self.assertTrue(returned.sale_return_closed)
        with self.assertRaises(UserError):
            returned.action_exchange()

        order = self._new_order(qty=10)
        delivery = order.picking_ids
        self._validate(delivery)
        returned = self._return(delivery, qty=6)
        self._validate_return(returned, close=False)

        self.assertFalse(returned.sale_return_closed)
        self.assertEqual(order.order_line.product_uom_qty, 10.0)

    def test_credit_note_from_invoice_warns(self):
        """La NC desde la factura de una venta con productos avisa que conviene hacerla desde la venta."""
        order = self._new_order(qty=10)
        invoice = order._create_invoices()
        invoice.action_post()

        reversal = (
            self.env["account.move.reversal"]
            .with_context(active_model="account.move", active_ids=invoice.ids)
            .create({"journal_id": invoice.journal_id.id})
        )

        self.assertTrue(reversal.sale_stock_warning)

    def test_credit_note_does_not_warn_with_delivered_quantities(self):
        """Con «según lo entregado» lo devuelto no se vuelve a facturar: no hay nada que avisar."""
        self.product.invoice_policy = "delivery"
        order = self._new_order(qty=10)
        if "type_id" in order._fields:
            order.type_id = False
        self._validate(order.picking_ids)
        invoice = order._create_invoices()
        invoice.action_post()

        reversal = (
            self.env["account.move.reversal"]
            .with_context(active_model="account.move", active_ids=invoice.ids)
            .create({"journal_id": invoice.journal_id.id})
        )

        self.assertFalse(reversal.sale_stock_warning)
