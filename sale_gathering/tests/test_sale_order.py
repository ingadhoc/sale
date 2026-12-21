from odoo.tests import tagged

from .common import SaleGatheringCommon


@tagged("post_install", "-at_install")
class TestSaleGatheringOrder(SaleGatheringCommon):
    def test_action_confirm_moves_quantities_to_initial_qty(self):
        order = self._create_order()

        order.action_confirm()

        self.assertEqual(order.state, "sale")
        self.assertTrue(order.is_gathering)
        self.assertEqual(order.order_line.product_uom_qty, 0.0)
        self.assertEqual(order.order_line.initial_qty_gathered, 2.0)

    def test_gathering_flow_computes_balances_after_paid_downpayment_and_withdrawal(self):
        order = self._confirm_gathering_order()
        self._create_and_pay_gathering_downpayment(order, amount=250.0)

        gathering_line = order.order_line.filtered(lambda line: not line.is_downpayment)
        gathering_line.write({"product_uom_qty": 1.0})

        order._compute_has_gathering_invoice()
        order._compute_gathering_balance()
        order._compute_withdrawn_amount()

        self.assertTrue(order.has_gathering_invoice)
        self.assertAlmostEqual(order.gathering_amount_with_taxes, 200.0)
        self.assertAlmostEqual(order.gathering_balance, 150.0)
        self.assertAlmostEqual(order.withdrawn_amount, 50.0)

    def test_draft_downpayment_is_excluded_from_gathering_balance(self):
        # Un anticipo en borrador (no confirmado) no debe computar en el balance.
        order = self._confirm_gathering_order()
        wizard = self._create_advance_payment_wizard(order, amount=150.0)
        wizard.create_invoices()

        draft_invoice = order.invoice_ids.filtered(lambda move: move.state == "draft")
        self.assertTrue(draft_invoice, "El anticipo deberia quedar en borrador")

        order._compute_gathering_balance()
        self.assertAlmostEqual(order.gathering_balance, 0.0)

    def test_invoice_gathering_zero_creates_exchange_invoice_lines(self):
        order = self._confirm_gathering_order()
        self._create_and_pay_gathering_downpayment(order, amount=250.0)

        gathering_line = order.order_line.filtered(lambda line: not line.is_downpayment)
        gathering_line.write({"product_uom_qty": 1.0})

        wizard = self._create_invoice_gathering_zero_wizard(order)
        wizard.create_invoices()

        posted_or_draft_invoices = order.invoice_ids.filtered(lambda move: move.state != "cancel")
        canje_invoice = posted_or_draft_invoices.sorted("id")[-1]
        self.assertTrue(canje_invoice.invoice_line_ids.filtered(lambda line: line.display_type == "product"))
        self.assertTrue(canje_invoice.invoice_line_ids.filtered("is_downpayment"))

    def test_onchange_on_gathering_order_with_downpayment(self):
        # Durante un onchange las lineas son registros virtuales: sus NewId no pueden
        # llegar al dominio de la consulta, psycopg2 no los sabe convertir.
        order = self._confirm_gathering_order()
        self._create_and_pay_gathering_downpayment(order, amount=250.0)

        fields_spec = {
            "is_gathering": {},
            "has_gathering_invoice": {},
            "order_line": {"fields": {"product_uom_qty": {}, "is_downpayment": {}}},
        }
        order.onchange({"is_gathering": True}, ["is_gathering"], fields_spec)

        virtual_order = self.env["sale.order"].new({"order_line": order.order_line, "is_gathering": True}, origin=order)
        self.assertTrue(virtual_order.has_gathering_invoice)

        # la factura existe en la base: sacar el anticipo de la pantalla no la hace desaparecer
        self.env.invalidate_all()
        kept_lines = order.order_line.filtered(lambda line: not line.is_downpayment)
        without_downpayment = self.env["sale.order"].new({"order_line": kept_lines, "is_gathering": True}, origin=order)
        self.assertTrue(without_downpayment.has_gathering_invoice)
