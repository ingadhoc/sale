##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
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

    def test_withdraw_tax_not_in_downpayment_reclassifies_it(self):
        # El caso del ticket: el anticipo se facturo con IVA 21% y se libera un
        # producto con IVA 10,5%, que el anticipo no cubre. El acopio se
        # reclasifica solo y el canje cierra en cero igual.
        order, downpayment_invoice = self._gathered_order([(self.product_21, 10.0, 1000.0)])
        balance_before = order.gathering_balance
        self._withdraw(order, self.product_105, 2.0, 500.0)
        order.invalidate_recordset()

        new_moves = order.invoice_ids - downpayment_invoice
        corrective = new_moves.filtered(lambda m: m.ref == "Down payment reclassification")
        self.assertEqual(len(corrective), 2, "Faltan los comprobantes de la reclasificacion.")
        self.assertEqual(
            sorted(corrective.mapped("move_type")),
            ["out_invoice", "out_refund"],
            "La reclasificacion es una NC por la alicuota vieja y una factura por la nueva.",
        )
        self.assertEqual(
            corrective[0].amount_total,
            corrective[1].amount_total,
            "Los dos comprobantes de la reclasificacion tienen que cancelarse entre si.",
        )

        withdrawal = new_moves - corrective
        self.assertEqual(withdrawal.amount_total, 0.0, "La factura del retiro tiene que salir en 0.")
        self.assertEqual(
            order.order_line.filtered(lambda line: line.is_downpayment and line.tax_id == self.tax_105).price_unit,
            1000.0,
            "El acopio tiene que quedar con una linea de anticipo al 10,5% por lo retirado.",
        )
        self.assertAlmostEqual(
            order.gathering_balance,
            balance_before - 1105.0,
            2,
            "El balance baja por el total con impuestos de lo retirado, ni mas ni menos.",
        )

    def test_withdraw_tax_not_in_downpayment_with_split_documents(self):
        # hierrosan factura el canje partido en FC + NC: la reclasificacion
        # tiene que funcionar igual por ese camino.
        self.env["ir.config_parameter"].sudo().set_param("sale_gathering.split_invoice_and_credit_note", "True")
        order, downpayment_invoice = self._gathered_order([(self.product_21, 10.0, 1000.0)])
        balance_before = order.gathering_balance
        self._withdraw(order, self.product_105, 2.0, 500.0)
        order.invalidate_recordset()

        new_moves = order.invoice_ids - downpayment_invoice
        corrective = new_moves.filtered(lambda m: m.ref == "Down payment reclassification")
        self.assertEqual(len(corrective), 2)
        withdrawal = new_moves - corrective
        self.assertEqual(
            sum(withdrawal.mapped(lambda m: m.amount_total * (-1 if m.move_type == "out_refund" else 1))),
            0.0,
            "La factura y la nota de credito del canje se tienen que cancelar entre si.",
        )
        self.assertAlmostEqual(order.gathering_balance, balance_before - 1105.0, 2)

    def test_withdraw_mixing_a_covered_and_an_uncovered_tax(self):
        # La forma del caso mas caro del ticket: una misma entrega con lineas al
        # 21% (que el anticipo cubre) y al 10,5% (que no). Las dos se tienen que
        # descontar, no solo la cubierta.
        order, downpayment_invoice = self._gathered_order([(self.product_21, 10.0, 1000.0)])
        balance_before = order.gathering_balance
        order.write(
            {
                "order_line": [
                    (0, 0, {"product_id": self.product_21.id, "product_uom_qty": 1.0, "price_unit": 1000.0}),
                    (0, 0, {"product_id": self.product_105.id, "product_uom_qty": 2.0, "price_unit": 500.0}),
                ]
            }
        )
        self.env["sale.advance.payment.inv"].with_context(active_ids=order.ids, active_model="sale.order").create(
            {"advance_payment_method": "invoice_gathering_zero", "sale_order_ids": [(6, 0, order.ids)]}
        ).create_invoices()
        order.invalidate_recordset()

        new_moves = order.invoice_ids - downpayment_invoice
        withdrawal = new_moves.filtered(lambda m: m.ref != "Down payment reclassification")
        self.assertEqual(
            withdrawal.amount_total, 0.0, "La entrega mixta tambien tiene que salir en 0, no en la parte al 21%."
        )
        # 1 x 1000 al 21% = 1210, mas 2 x 500 al 10,5% = 1105
        self.assertAlmostEqual(order.gathering_balance, balance_before - 2315.0, 2)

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
