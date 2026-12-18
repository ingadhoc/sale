from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestInvoiceStatusReturn(AccountTestInvoicingCommon):
    """Estado y saldo pendiente de la OV tras devoluciones (ticket 123997).

    En ``sale_stock_ux`` una devolución PARCIAL totalmente facturada debe
    quedar "invoiced" (lo entregado neto se facturó), pero una devolución
    TOTAL debe caer a "no" (no queda nada por facturar), igual que el core de
    Odoo. Antes del fix la devolución total quedaba erróneamente "invoiced".

    El monto pendiente (``amount_to_invoice``) tiene que acompañar a ese
    estado: una línea "invoiced" no puede dejar saldo sin facturar.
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

    def _create_order(self, qty):
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "warehouse_id": self.warehouse.id,
                "order_line": [(0, 0, {"product_id": self.product.id, "product_uom_qty": qty, "price_unit": 100.0})],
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
        wizard = (
            self.env["stock.return.picking"]
            .with_context(active_id=picking.id, active_ids=picking.ids, active_model="stock.picking")
            .create({})
        )
        for line in wizard.product_return_moves:
            line.to_refund = True
            line.quantity = quantity
        action = wizard.action_create_returns()
        returned = self.env["stock.picking"].browse(action["res_id"])
        self._validate(returned)
        return returned

    def _invoice(self, order):
        invoices = order._create_invoices(final=True)
        invoices.action_post()
        return invoices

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
        order = self._create_order(2.0)
        line = order.order_line
        delivery = order.picking_ids
        self._validate(delivery)
        self._invoice(order)
        self.assertEqual(line.invoice_status, "invoiced")

        self._make_return(delivery, quantity=1.0)
        self.assertEqual(line.invoice_status, "to invoice")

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
