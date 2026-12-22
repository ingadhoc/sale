##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase


class TestGatheringNothingToWithdraw(TransactionCase):
    """Si las lineas del pedido ya se facturaron por otra via, el canje se
    quedaba solo con la linea de anticipo y emitia una nota de credito por el
    acopio entero en vez de por lo retirado."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env["res.partner"].create({"name": "Cliente acopio"})
        cls.tax = cls.env["account.tax"].create(
            {
                "name": "IVA 21 acopio",
                "amount": 21.0,
                "amount_type": "percent",
                "type_tax_use": "sale",
                "company_id": cls.env.company.id,
            }
        )
        cls.product = cls._create_product("Chapa")
        # sale_gathering_index rechaza una segunda linea de un producto ya acopiado, asi que el
        # retiro como linea nueva va con otro producto, con el impuesto del acopio
        cls.withdrawn_product = cls._create_product("Perfil")
        # hierrosan factura el canje como factura + nota de credito separadas
        cls.env["ir.config_parameter"].sudo().set_bool("sale_gathering.split_invoice_and_credit_note", True)
        if "exception.rule" in cls.env:
            cls.env["exception.rule"].search([("model", "in", ("sale.order", "sale.order.line"))]).write(
                {"active": False}
            )

    @classmethod
    def _create_product(cls, name):
        return cls.env["product.product"].create(
            {
                "name": name,
                "type": "consu",
                "invoice_policy": "order",
                "list_price": 1000.0,
                "taxes_id": [(6, 0, cls.tax.ids)],
            }
        )

    def _gathered_order(self):
        """Acopio de 10 u confirmado, con su anticipo facturado y cobrado."""
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "is_gathering": True,
                "order_line": [(0, 0, {"product_id": self.product.id, "product_uom_qty": 10.0, "price_unit": 1000.0})],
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
        downpayment = order.invoice_ids
        downpayment.action_post()
        self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=downpayment.ids
        ).create({})._create_payments()
        order.invalidate_recordset()
        return order, downpayment

    def _withdraw(self, order):
        wizard = (
            self.env["sale.advance.payment.inv"]
            .with_context(active_ids=order.ids, active_model="sale.order")
            .create({"advance_payment_method": "invoice_gathering_zero", "sale_order_ids": [(6, 0, order.ids)]})
        )
        return wizard.create_invoices()

    def _withdraw_as_new_line(self, order, qty):
        """El cliente retira como linea nueva del pedido."""
        order.write(
            {
                "order_line": [
                    (0, 0, {"product_id": self.withdrawn_product.id, "product_uom_qty": qty, "price_unit": 1000.0})
                ]
            }
        )

    def _withdraw_on_the_gathering_line(self, order, qty):
        """El cliente retira el mismo producto que acopio: la cantidad va sobre
        la propia linea de acopio, que quedo en 0 al confirmar."""
        gathering_line = order.order_line.filtered(lambda line: line.initial_qty_gathered > 0)
        gathering_line.write({"product_uom_qty": qty})

    def test_withdrawal_deducts_only_what_is_withdrawn(self):
        order, downpayment = self._gathered_order()
        self._withdraw_as_new_line(order, 2.0)
        self._withdraw(order)
        order.invalidate_recordset()

        refund = (order.invoice_ids - downpayment).filtered(lambda m: m.move_type == "out_refund")
        self.assertEqual(refund.amount_total, 2420.0, "La nota de credito tiene que descontar solo lo retirado.")

    def test_withdrawal_without_lines_left_does_not_invoice_the_gathering(self):
        # Las lineas del retiro ya se facturaron por otra via (una entrega que
        # factura en el mismo paso, o el reintento de una operacion que choco).
        order, downpayment = self._gathered_order()
        self._withdraw_as_new_line(order, 2.0)
        order._create_invoices()
        order.invalidate_recordset()

        with self.assertRaises(UserError):
            self._withdraw(order)
        order.invalidate_recordset()
        self.assertFalse(
            (order.invoice_ids - downpayment).filtered(lambda m: m.move_type == "out_refund"),
            "Sin nada que retirar no puede salir una nota de credito por el acopio.",
        )

    def test_withdrawal_on_the_gathering_line_deducts_only_what_is_withdrawn(self):
        order, downpayment = self._gathered_order()
        self._withdraw_on_the_gathering_line(order, 2.0)
        self._withdraw(order)
        order.invalidate_recordset()

        refund = (order.invoice_ids - downpayment).filtered(lambda m: m.move_type == "out_refund")
        self.assertEqual(refund.amount_total, 2420.0, "La nota de credito tiene que descontar solo lo retirado.")

    def test_withdrawal_on_the_gathering_line_without_lines_left_does_not_invoice_the_gathering(self):
        order, downpayment = self._gathered_order()
        self._withdraw_on_the_gathering_line(order, 2.0)
        order._create_invoices()
        order.invalidate_recordset()

        with self.assertRaises(UserError):
            self._withdraw(order)
        order.invalidate_recordset()
        self.assertFalse(
            (order.invoice_ids - downpayment).filtered(lambda m: m.move_type == "out_refund"),
            "Sin nada que retirar no puede salir una nota de credito por el acopio.",
        )
