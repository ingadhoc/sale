from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestInvoiceStatusReturn(AccountTestInvoicingCommon):
    """Facturación de las devoluciones en 20: la de Odoo, sin descontar lo devuelto.

    Con política "según lo pedido", lo devuelto ya no se resta de lo que se
    factura: un cambio (Exchange) no deja una nota de crédito pendiente, y una
    devolución sin reposición se abona a mano. Con "según lo entregado", Odoo
    descuenta la devolución de lo entregado y pide la nota de crédito, como
    siempre.
    """

    @classmethod
    def get_default_groups(cls):
        # El usuario de AccountTestInvoicingCommon no trae grupos de ventas y no
        # puede crear la orden del escenario.
        return super().get_default_groups() | cls.quick_ref("sales_team.group_sale_manager")

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse = cls.env["stock.warehouse"].search([("company_id", "=", cls.env.company.id)], limit=1)
        # Entrega en 1 paso para un escenario determinista.
        cls.warehouse.delivery_steps = "ship_only"
        cls.partner = cls.env["res.partner"].create({"name": "Test Partner", "customer_rank": 1})
        cls.product = cls.env["product.product"].create(
            {
                "name": "Test almacenable",
                "type": "consu",
                "is_storable": True,
                "invoice_policy": "order",
                "list_price": 100.0,
                "property_account_income_id": cls.company_data["default_account_revenue"].id,
                "property_account_expense_id": cls.company_data["default_account_expense"].id,
            }
        )
        # Evitar que reglas de excepción bloqueen la confirmación en runbot.
        # sudo() porque el usuario de AccountTestInvoicingCommon no está en el
        # grupo "Exception manager" y sin él el write falla con AccessError.
        if cls.env["sale.order"]._fields.get("ignore_exception"):
            cls.env["exception.rule"].sudo().search([("active", "=", True)]).write({"active": False})

    def _create_order(self, qty, product=None):
        product = product or self.product
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "warehouse_id": self.warehouse.id,
                "order_line": [(0, 0, {"product_id": product.id, "product_uom_qty": qty, "price_unit": 100.0})],
            }
        )
        order.action_confirm()
        return order

    def _validate(self, picking):
        picking.action_confirm()
        picking.action_assign()
        for move in picking.move_ids:
            move.move_line_ids.unlink()
            move.quantity = move.product_uom_qty
            move.picked = True
        picking._action_done()

    def _make_return(self, picking, quantity):
        # En 20 la devolución es un albarán en borrador (sin asistente) y devuelve "para abonar" por defecto.
        returned = self.env["stock.picking"].browse(picking.action_return()["res_id"])
        returned.move_ids.product_uom_qty = quantity
        self._validate(returned)
        return returned

    def _invoice(self, order):
        invoices = order._create_invoices(final=True)
        invoices.action_post()
        return invoices

<<<<<<< 06c1fde407da5f7c2e39aacf3cba1a0f85e65743
    def test_partial_return_keeps_ordered_billed(self):
        """Según lo pedido: devolver 1 de 2 no deja nada a facturar ni a acreditar."""
||||||| fb04e064c8119f091c368bd325230662dba43834
    def test_total_return_is_nothing_to_invoice(self):
        """Devolución total: tras la nota de crédito el estado es "no"."""
        order = self._create_order(1.0)
        line = order.order_line
        delivery = order.picking_ids
        self._validate(delivery)
        self._invoice(order)
        self.assertEqual(line.invoice_status, "invoiced", "Entregado y facturado debe ser 'invoiced'")

        # Devolvemos TODO -> queda pendiente la nota de crédito.
        self._make_return(delivery, quantity=1.0)
        self.assertEqual(line.invoice_status, "to invoice", "Con la NC pendiente debe ser 'to invoice'")

        # Emitimos la nota de crédito -> no queda nada por facturar.
        self._invoice(order)
        self.assertEqual(line.invoice_status, "no", "Devolución total facturada debe quedar 'no' (nada que facturar)")

    def test_partial_return_stays_invoiced(self):
        """Devolución parcial: tras la nota de crédito sigue "invoiced"."""
=======
    def test_total_return_is_nothing_to_invoice(self):
        """Devolución total: tras la nota de crédito el estado es "no"."""
        order = self._create_order(1.0)
        line = order.order_line
        delivery = order.picking_ids
        self._validate(delivery)
        self._invoice(order)
        self.assertEqual(line.invoice_status, "invoiced", "Entregado y facturado debe ser 'invoiced'")

        # Devolvemos TODO -> queda pendiente la nota de crédito.
        self._make_return(delivery, quantity=1.0)
        self.assertEqual(line.invoice_status, "to invoice", "Con la NC pendiente debe ser 'to invoice'")

        # Emitimos la nota de crédito -> no queda nada por facturar.
        self._invoice(order)
        self.assertEqual(line.invoice_status, "no", "Devolución total facturada debe quedar 'no' (nada que facturar)")
        self.assertEqual(order.invoice_status, "no", "Si todo se devolvió, la OV queda 'no'")

    def test_partial_return_stays_invoiced(self):
        """Devolución parcial: tras la nota de crédito sigue "invoiced"."""
>>>>>>> 8318f89554024eaf96d073b97a8df61b3e146ae8
        order = self._create_order(2.0)
        line = order.order_line
        delivery = order.picking_ids
        self._validate(delivery)
        self._invoice(order)

        self._make_return(delivery, quantity=1.0)

        self.assertEqual(line.quantity_returned, 1.0)
        self.assertEqual(line.qty_to_invoice, 0.0)
        self.assertEqual(line.invoice_status, "invoiced")
        self.assertAlmostEqual(line.amount_to_invoice, 0.0, places=2)

    def test_exchange_leaves_nothing_to_invoice(self):
        """Según lo pedido: devolver 2 de 10 y cambiarlas no deja una nota de crédito pendiente."""
        order = self._create_order(10.0)
        line = order.order_line
        delivery = order.picking_ids
        self._validate(delivery)
        self._invoice(order)

        returned = self._make_return(delivery, quantity=2.0)
        exchange = self.env["stock.picking"].browse(returned.action_exchange()["res_id"])
        self._validate(exchange)

        self.assertEqual(line.qty_delivered, 10.0)
        self.assertEqual(line.qty_to_invoice, 0.0)
        self.assertEqual(line.invoice_status, "invoiced")
        self.assertAlmostEqual(line.amount_to_invoice, 0.0, places=2)

    def test_delivered_policy_return_asks_credit_note(self):
        """Según lo entregado: la devolución queda a acreditar, como en Odoo."""
        product = self.product.copy({"invoice_policy": "delivery"})
        order = self._create_order(2.0, product=product)
        line = order.order_line
        delivery = order.picking_ids
        self._validate(delivery)
        self._invoice(order)

        self._make_return(delivery, quantity=1.0)

        self.assertEqual(line.qty_to_invoice, -1.0)
        self.assertEqual(line.invoice_status, "to invoice")
<<<<<<< 06c1fde407da5f7c2e39aacf3cba1a0f85e65743
||||||| fb04e064c8119f091c368bd325230662dba43834

        self._invoice(order)
        self.assertEqual(line.invoice_status, "invoiced", "Devolución parcial facturada neta debe quedar 'invoiced'")

    def test_no_return_full_invoice_stays_invoiced(self):
        """Sin devolución: entregado y facturado queda "invoiced" (no regresión)."""
        order = self._create_order(3.0)
        line = order.order_line
        self._validate(order.picking_ids)
        self._invoice(order)
        self.assertEqual(line.invoice_status, "invoiced")

    def test_partial_return_leaves_no_amount_to_invoice(self):
        """Devolución parcial: tras la nota de crédito no queda saldo pendiente."""
        order = self._create_order(2.0)
        line = order.order_line
        delivery = order.picking_ids
        self._validate(delivery)
        self._invoice(order)
        self._make_return(delivery, quantity=1.0)
        self._invoice(order)

        self.assertEqual(line.invoice_status, "invoiced")
        self.assertAlmostEqual(line.amount_to_invoice, 0.0, places=2)
        self.assertAlmostEqual(line.untaxed_amount_to_invoice, 0.0, places=2)
        self.assertAlmostEqual(order.amount_to_invoice, 0.0, places=2)

    def test_no_return_keeps_core_amount_to_invoice(self):
        """Sin devolución el monto pendiente sigue siendo el del core."""
        order = self._create_order(3.0)
        line = order.order_line
        self.assertAlmostEqual(line.amount_to_invoice, line.price_total, places=2)

        self._validate(order.picking_ids)
        self._invoice(order)
        self.assertAlmostEqual(line.amount_to_invoice, 0.0, places=2)
=======

        self._invoice(order)
        self.assertEqual(line.invoice_status, "invoiced", "Devolución parcial facturada neta debe quedar 'invoiced'")

    def test_no_return_full_invoice_stays_invoiced(self):
        """Sin devolución: entregado y facturado queda "invoiced" (no regresión)."""
        order = self._create_order(3.0)
        line = order.order_line
        self._validate(order.picking_ids)
        self._invoice(order)
        self.assertEqual(line.invoice_status, "invoiced")

    def test_fully_returned_line_ignored_in_order_status(self):
        """La OV se calcula sin las líneas devueltas enteras (ticket 134258).

        La línea devuelta entera queda "no"; la OV toma el estado del resto:
        resto facturado -> "invoiced" (sin saldo pendiente), resto en venta
        adicional -> "upselling", resto en "no" (servicio sin entregar) -> "no".
        """
        accounts = {
            "property_account_income_id": self.company_data["default_account_revenue"].id,
            "property_account_expense_id": self.company_data["default_account_expense"].id,
        }
        storable = self.env["product.product"].create(
            {"name": "Test almacenable 2", "is_storable": True, "invoice_policy": "order", **accounts}
        )
        service = self.env["product.product"].create(
            {
                "name": "Test servicio",
                "type": "service",
                "invoice_policy": "delivery",
                "service_type": "manual",
                **accounts,
            }
        )
        for other, extra_qty, expected in [
            (storable, 0.0, "invoiced"),
            (storable, 1.0, "upselling"),
            (service, 0.0, "no"),
        ]:
            with self.subTest(expected=expected):
                order = self.env["sale.order"].create(
                    {
                        "partner_id": self.partner.id,
                        "warehouse_id": self.warehouse.id,
                        "order_line": [
                            (0, 0, {"product_id": product.id, "product_uom_qty": 1.0, "price_unit": 100.0})
                            for product in (self.product, other)
                        ],
                    }
                )
                order.action_confirm()
                delivery = order.picking_ids
                # Entregar de más la otra línea la deja en venta adicional.
                delivery.move_ids.filtered(lambda m: m.product_id == other).product_uom_qty += extra_qty
                self._validate(delivery)
                self._invoice(order)

                wizard = (
                    self.env["stock.return.picking"]
                    .with_context(active_id=delivery.id, active_ids=delivery.ids, active_model="stock.picking")
                    .create({})
                )
                for return_line in wizard.product_return_moves:
                    return_line.to_refund = True
                    return_line.quantity = 1.0 if return_line.product_id == self.product else 0.0
                self._validate(self.env["stock.picking"].browse(wizard.action_create_returns()["res_id"]))
                self._invoice(order)

                returned_line = order.order_line.filtered(lambda line: line.product_id == self.product)
                self.assertEqual(returned_line.invoice_status, "no")
                self.assertEqual(order.invoice_status, expected)
                if expected == "invoiced":
                    self.assertAlmostEqual(order.amount_uninvoiced, 0.0, places=2)

    def test_partial_return_leaves_no_amount_to_invoice(self):
        """Devolución parcial: tras la nota de crédito no queda saldo pendiente."""
        order = self._create_order(2.0)
        line = order.order_line
        delivery = order.picking_ids
        self._validate(delivery)
        self._invoice(order)
        self._make_return(delivery, quantity=1.0)
        self._invoice(order)

        self.assertEqual(line.invoice_status, "invoiced")
        self.assertAlmostEqual(line.amount_to_invoice, 0.0, places=2)
        self.assertAlmostEqual(line.untaxed_amount_to_invoice, 0.0, places=2)
        self.assertAlmostEqual(order.amount_to_invoice, 0.0, places=2)

    def test_no_return_keeps_core_amount_to_invoice(self):
        """Sin devolución el monto pendiente sigue siendo el del core."""
        order = self._create_order(3.0)
        line = order.order_line
        self.assertAlmostEqual(line.amount_to_invoice, line.price_total, places=2)

        self._validate(order.picking_ids)
        self._invoice(order)
        self.assertAlmostEqual(line.amount_to_invoice, 0.0, places=2)
>>>>>>> 8318f89554024eaf96d073b97a8df61b3e146ae8
