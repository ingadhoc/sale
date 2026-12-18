from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import tagged

from .common import SaleGatheringCommon


@tagged("post_install", "-at_install")
class TestGatheringTaxAllocation(SaleGatheringCommon):
    """El canje descuenta el anticipo por total, a su alicuota y con tope por linea.

    Antes el canje descontaba de cada linea de anticipo lo retirado con su mismo conjunto de
    impuestos y sin tope: retirar de una alicuota mas de lo que se cobro con ella descontaba IVA
    que nunca se cobro, y retirar una alicuota que el anticipo no tiene dejaba el canje en 0 y
    facturaba de mas.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tax_21 = cls.env["account.tax"].create(
            {
                "name": "Gathering VAT 21",
                "amount": 21.0,
                "amount_type": "percent",
                "type_tax_use": "sale",
            }
        )
        cls.tax_105 = cls.env["account.tax"].create(
            {
                "name": "Gathering VAT 10.5",
                "amount": 10.5,
                "amount_type": "percent",
                "type_tax_use": "sale",
            }
        )
        cls.env["ir.config_parameter"].sudo().set_bool("sale_gathering.split_invoice_and_credit_note", True)

    # ------------------------------------------------------------------ helpers

    def _line_vals(self, product, qty, price, tax):
        return Command.create(
            {
                "product_id": product.id,
                "product_uom_qty": qty,
                "price_unit": price,
                "tax_ids": [Command.set(tax.ids)],
            }
        )

    def _gathering_order(self, lines):
        """Acopio confirmado con su anticipo del 100% cobrado."""
        order = self._confirm_gathering_order(lines=lines)
        wizard = (
            self.env["sale.advance.payment.inv"]
            .with_context(active_model="sale.order", active_ids=order.ids)
            .create({"advance_payment_method": "percentage", "amount": 100.0})
        )
        wizard.create_invoices()
        downpayment = order.invoice_ids.sorted("id")[-1]
        self._post_invoice(downpayment)
        self._register_payment(downpayment)
        return order, downpayment

    def _invoice_withdrawal(self, order):
        invoices_before = order.invoice_ids
        self._create_invoice_gathering_zero_wizard(order).create_invoices()
        return order.invoice_ids - invoices_before

    def _vat(self, moves):
        """IVA debito de los comprobantes; la nota de credito ya viene con el signo contrario."""
        return sum(-line.balance for line in moves.line_ids.filtered("tax_line_id"))

    def _downpayment_line(self, invoice, tax):
        return invoice.invoice_line_ids.filtered(lambda line: line.is_downpayment and line.tax_ids == tax)

    # ------------------------------------------------------------------- tests

    def test_withdrawal_over_its_rate_is_capped_and_covered_by_the_other_rate(self):
        """Anticipo 21% / 10,5% y un retiro de todo al 21%: ninguna linea pasa su saldo."""
        order, downpayment = self._gathering_order(
            [
                self._line_vals(self.product_a, 10.0, 100.0, self.tax_21),
                self._line_vals(self.product_b, 10.0, 100.0, self.tax_105),
            ]
        )
        self.assertAlmostEqual(downpayment.amount_total, 2315.0, places=2)

        order.order_line.filtered(lambda line: line.product_id == self.product_a).write({"product_uom_qty": 15.0})
        invoices = self._invoice_withdrawal(order)
        credit_note = invoices.filtered(lambda move: move.move_type == "out_refund")
        invoice = invoices.filtered(lambda move: move.move_type == "out_invoice")

        # la NC devuelve los 1.210 cobrados al 21% y 605 de los 1.105 cobrados al 10,5%
        self.assertAlmostEqual(self._downpayment_line(credit_note, self.tax_21).price_total, 1210.0, places=2)
        self.assertAlmostEqual(self._downpayment_line(credit_note, self.tax_105).price_total, 605.0, places=2)
        self.assertAlmostEqual(credit_note.amount_total, invoice.amount_total, places=2)

        # 21% de lo entregado (315) mas el 10,5% contenido en el saldo que queda (47,51)
        self.assertAlmostEqual(self._vat(downpayment + invoices), 362.51, places=2)
        order.invalidate_recordset(["gathering_balance"])
        self.assertAlmostEqual(order.gathering_balance, 500.0, places=2)

    def test_withdrawal_of_a_rate_the_downpayment_does_not_have(self):
        """Acopio todo al 21% y un retiro al 10,5%: el canje ya no sale en 0."""
        order, downpayment = self._gathering_order([self._line_vals(self.product_a, 10.0, 100.0, self.tax_21)])
        self.env["sale.order.line"].create(
            {
                "order_id": order.id,
                "product_id": self.product_b.id,
                "product_uom_qty": 1.0,
                "price_unit": 100.0,
                "tax_ids": [Command.set(self.tax_105.ids)],
            }
        )
        invoices = self._invoice_withdrawal(order)
        credit_note = invoices.filtered(lambda move: move.move_type == "out_refund")
        invoice = invoices.filtered(lambda move: move.move_type == "out_invoice")

        self.assertAlmostEqual(credit_note.amount_total, 110.50, places=2)
        self.assertAlmostEqual(invoice.amount_total, 110.50, places=2)
        # la mercaderia paga su 10,5% y el anticipo devuelve 110,50 al 21%
        self.assertAlmostEqual(self._vat(downpayment + invoices), 201.32, places=2)

    def test_successive_withdrawals_consume_the_remaining_balance(self):
        """Tres retiros sobre el mismo acopio: cada uno descuenta del saldo que quedo."""
        order, downpayment = self._gathering_order(
            [
                self._line_vals(self.product_a, 10.0, 100.0, self.tax_21),
                self._line_vals(self.product_b, 10.0, 100.0, self.tax_105),
            ]
        )
        line_a = order.order_line.filtered(lambda line: line.product_id == self.product_a)
        line_b = order.order_line.filtered(lambda line: line.product_id == self.product_b)

        moves = downpayment
        for line, qty, balance in [(line_a, 15.0, 500.0), (line_a, 18.0, 137.0), (line_b, 1.0, 26.50)]:
            line.write({"product_uom_qty": qty})
            invoices = self._invoice_withdrawal(order)
            invoices.action_post()
            moves |= invoices
            order.invalidate_recordset(["gathering_balance"])
            self.assertAlmostEqual(order.gathering_balance, balance, places=2)

        # 21% de 18 A (378) + 10,5% de 1 B (10,50) + 10,5% contenido en el saldo de 26,50 (2,52)
        self.assertAlmostEqual(self._vat(moves), 391.02, places=2)

    def test_the_exchange_closes_at_zero_with_uneven_amounts(self):
        """El canje tiene que cerrar en cero exacto aunque el excedente cruce de alicuota."""
        order, _downpayment = self._gathering_order(
            [
                self._line_vals(self.product_a, 7.0, 123.45, self.tax_21),
                self._line_vals(self.product_b, 3.0, 77.77, self.tax_105),
            ]
        )
        order.order_line.filtered(lambda line: line.product_id == self.product_a).write({"product_uom_qty": 8.0})
        invoices = self._invoice_withdrawal(order)
        invoice = invoices.filtered(lambda move: move.move_type == "out_invoice")
        credit_note = invoices.filtered(lambda move: move.move_type == "out_refund")

        self.assertTrue(order.currency_id.is_zero(invoice.amount_total - credit_note.amount_total))

    def test_a_single_rate_gathering_keeps_working(self):
        """Un acopio de una sola alicuota se descuenta igual que antes."""
        order, downpayment = self._gathering_order([self._line_vals(self.product_a, 10.0, 100.0, self.tax_21)])
        order.order_line.filtered(lambda line: line.product_id == self.product_a).write({"product_uom_qty": 2.0})
        invoices = self._invoice_withdrawal(order)
        invoice = invoices.filtered(lambda move: move.move_type == "out_invoice")
        credit_note = invoices.filtered(lambda move: move.move_type == "out_refund")

        self.assertAlmostEqual(invoice.amount_total, 242.0, places=2)
        self.assertAlmostEqual(credit_note.amount_total, 242.0, places=2)
        # el IVA del acopio no se mueve: se entrego mercaderia de la misma alicuota
        self.assertAlmostEqual(self._vat(downpayment + invoices), 210.0, places=2)

    def test_without_the_split_a_cross_rate_withdrawal_is_blocked(self):
        """Con factura unica el canje cruzado dejaria un IVA negativo: se frena con un mensaje."""
        self.env["ir.config_parameter"].sudo().set_bool("sale_gathering.split_invoice_and_credit_note", False)
        order, _downpayment = self._gathering_order([self._line_vals(self.product_a, 10.0, 100.0, self.tax_21)])
        self.env["sale.order.line"].create(
            {
                "order_id": order.id,
                "product_id": self.product_b.id,
                "product_uom_qty": 1.0,
                "price_unit": 100.0,
                "tax_ids": [Command.set(self.tax_105.ids)],
            }
        )
        with self.assertRaises(ValidationError):
            self._invoice_withdrawal(order)
