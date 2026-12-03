##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase


class TestGatheringWithdrawalTaxes(TransactionCase):
    """El canje del acopio se empareja con la linea de anticipo de los mismos
    impuestos: retirar una alicuota que el anticipo no tiene descontaba 0 y el
    cliente pagaba dos veces la misma mercaderia (ticket 134607)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env["res.partner"].create({"name": "Cliente acopio"})
        cls.tax_21 = cls._create_tax("IVA 21", 21.0)
        cls.tax_105 = cls._create_tax("IVA 10,5", 10.5)
        cls.product_21 = cls._create_product("Chapa", cls.tax_21)
        cls.product_105 = cls._create_product("Regulador", cls.tax_105)
        if "exception.rule" in cls.env:
            cls.env["exception.rule"].search([("model", "in", ("sale.order", "sale.order.line"))]).write(
                {"active": False}
            )

    @classmethod
    def _create_tax(cls, name, amount):
        return cls.env["account.tax"].create(
            {
                "name": name,
                "amount": amount,
                "amount_type": "percent",
                "type_tax_use": "sale",
                "company_id": cls.env.company.id,
            }
        )

    @classmethod
    def _create_product(cls, name, tax):
        return cls.env["product.product"].create(
            {
                "name": name,
                "type": "consu",
                "invoice_policy": "order",
                "list_price": 1000.0,
                "taxes_id": [(6, 0, tax.ids)],
            }
        )

    def _gathered_order(self, lines):
        """Acopio confirmado con su anticipo facturado y cobrado."""
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "is_gathering": True,
                "order_line": [
                    (0, 0, {"product_id": product.id, "product_uom_qty": qty, "price_unit": price})
                    for product, qty, price in lines
                ],
            }
        )
        order.action_confirm()
        wizard = (
            self.env["sale.advance.payment.inv"]
            .with_context(active_ids=order.ids, active_model="sale.order")
            .create(
                {
                    "advance_payment_method": "fixed",
                    "fixed_amount": order.gathering_amount_with_taxes,
                    "sale_order_ids": [(6, 0, order.ids)],
                }
            )
        )
        wizard.create_invoices()
        downpayment_invoice = order.invoice_ids
        downpayment_invoice.action_post()
        self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=downpayment_invoice.ids
        ).create({})._create_payments()
        order.invalidate_recordset()
        return order, downpayment_invoice

    def _withdraw(self, order, product, qty, price):
        order.write({"order_line": [(0, 0, {"product_id": product.id, "product_uom_qty": qty, "price_unit": price})]})
        wizard = (
            self.env["sale.advance.payment.inv"]
            .with_context(active_ids=order.ids, active_model="sale.order")
            .create({"advance_payment_method": "invoice_gathering_zero", "sale_order_ids": [(6, 0, order.ids)]})
        )
        wizard.create_invoices()

    def test_withdraw_tax_not_in_downpayment_is_blocked(self):
        # El caso del ticket: el anticipo se facturo con IVA 21% y se libera un
        # producto con IVA 10,5%, que el anticipo no cubre.
        order, _dp = self._gathered_order([(self.product_21, 10.0, 1000.0)])
        with self.assertRaises(ValidationError):
            self._withdraw(order, self.product_105, 2.0, 500.0)

    def test_withdraw_same_tax_deducts_the_gathering(self):
        order, downpayment_invoice = self._gathered_order([(self.product_21, 10.0, 1000.0)])
        self._withdraw(order, self.product_21, 2.0, 1000.0)

        withdrawal = order.invoice_ids - downpayment_invoice
        deduction = withdrawal.invoice_line_ids.filtered("is_downpayment")
        self.assertEqual(len(deduction), 1)
        self.assertEqual(deduction.price_unit, 2000.0, "El canje tiene que descontar lo retirado, no 0.")
        self.assertEqual(deduction.quantity, -1.0)
        self.assertEqual(withdrawal.amount_total, 0.0, "La factura de canje tiene que salir en 0.")

    def test_withdraw_one_tax_of_a_multi_tax_downpayment(self):
        # Un anticipo multi-alicuota tiene una linea por grupo de impuestos:
        # retirar solo uno de los grupos deja el otro en 0, y eso es correcto.
        order, downpayment_invoice = self._gathered_order(
            [(self.product_21, 10.0, 1000.0), (self.product_105, 10.0, 500.0)]
        )
        self.assertEqual(
            len(downpayment_invoice.invoice_line_ids.filtered("is_downpayment")),
            2,
            "El anticipo se tiene que partir en una linea por grupo de impuestos.",
        )
        self._withdraw(order, self.product_21, 2.0, 1000.0)

        withdrawal = order.invoice_ids - downpayment_invoice
        deductions = withdrawal.invoice_line_ids.filtered("is_downpayment")
        amounts = sorted(deductions.mapped("price_unit"))
        self.assertEqual(amounts, [0.0, 2000.0], "Solo se descuenta el grupo de impuestos retirado.")
        self.assertEqual(withdrawal.amount_total, 0.0)
