##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase


class TestGatheringMixedTaxes(TransactionCase):
    """El canje empareja la linea de anticipo con las lineas retiradas que tengan
    sus mismos impuestos: retirar una alicuota que el anticipo no tiene descuenta
    0 y el cliente paga dos veces la misma mercaderia (ticket 134607). Hasta que
    la reimputacion de IVA se desarrolle en 20.0, en 18.0 se bloquea la mezcla."""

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

    def _order_vals(self, lines, is_gathering=True):
        return {
            "partner_id": self.partner.id,
            "is_gathering": is_gathering,
            "order_line": [
                (0, 0, {"product_id": product.id, "product_uom_qty": qty, "price_unit": price})
                for product, qty, price in lines
            ],
        }

    def _gathered_order(self, lines):
        """Acopio confirmado con su anticipo facturado y cobrado."""
        order = self.env["sale.order"].create(self._order_vals(lines))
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
        return wizard.create_invoices()

    def test_gathering_with_mixed_taxes_is_not_saved(self):
        # El acopio del ticket: el anticipo sale a una alicuota y el retiro a otra.
        with self.assertRaises(ValidationError) as error:
            self.env["sale.order"].create(
                self._order_vals([(self.product_21, 10.0, 1000.0), (self.product_105, 10.0, 500.0)])
            )
        self.assertIn("IVA 10,5", str(error.exception), "El mensaje tiene que nombrar las alicuotas mezcladas.")

    def test_gathering_with_one_tax_is_saved(self):
        order = self.env["sale.order"].create(
            self._order_vals([(self.product_21, 10.0, 1000.0), (self.product_21, 5.0, 800.0)])
        )
        self.assertTrue(order.is_gathering)

    def test_untaxed_line_is_its_own_rate(self):
        # Una linea sin impuestos tampoco la cubre un anticipo con IVA: el canje
        # la empareja por el conjunto de impuestos, y el conjunto vacio no es el 21%.
        exento = self._create_product("Exento", self.env["account.tax"])
        with self.assertRaises(ValidationError):
            self.env["sale.order"].create(self._order_vals([(self.product_21, 10.0, 1000.0), (exento, 1.0, 100.0)]))

    def test_non_gathering_order_may_mix_taxes(self):
        order = self.env["sale.order"].create(
            self._order_vals([(self.product_21, 10.0, 1000.0), (self.product_105, 10.0, 500.0)], is_gathering=False)
        )
        self.assertEqual(len(order.order_line), 2, "Una venta comun no tiene por que ser de una sola alicuota.")

    def test_marking_an_order_as_gathering_checks_its_rates(self):
        # Tildar "Es acopio" despues de cargar las lineas es la otra forma de entrar
        # a la mezcla sin crear ninguna linea.
        order = self.env["sale.order"].create(
            self._order_vals([(self.product_21, 10.0, 1000.0), (self.product_105, 10.0, 500.0)], is_gathering=False)
        )
        with self.assertRaises(ValidationError):
            order.write({"is_gathering": True})

    def test_adding_another_rate_to_a_paid_gathering_is_blocked(self):
        # El caso exacto del PED 0000200002628: el anticipo se facturo al 21% y
        # mucho despues se agrego y libero un producto al 10,5%.
        order, _downpayment = self._gathered_order([(self.product_21, 10.0, 1000.0)])
        with self.assertRaises(ValidationError):
            order.write(
                {
                    "order_line": [
                        (0, 0, {"product_id": self.product_105.id, "product_uom_qty": 2.0, "price_unit": 500.0})
                    ]
                }
            )

    def test_withdrawing_the_gathered_rate_still_works(self):
        order, downpayment_invoice = self._gathered_order([(self.product_21, 10.0, 1000.0)])
        self._withdraw(order, self.product_21, 2.0, 1000.0)
        order.invalidate_recordset()

        canje = order.invoice_ids - downpayment_invoice
        self.assertTrue(canje, "El retiro de la alicuota acopiada tiene que seguir facturando.")
        self.assertEqual(canje.amount_total, 0.0, "El canje de la alicuota acopiada cierra en cero.")

    def test_order_already_mixed_cannot_invoice_the_canje(self):
        # Las ~30 ordenes ya guardadas con alicuotas mezcladas no pasan por el chequeo
        # de create. Se las arma cambiando el impuesto de una linea, que es el unico
        # camino que queda abierto, y se verifica que el canje las frene.
        order, _downpayment = self._gathered_order([(self.product_21, 10.0, 1000.0), (self.product_21, 10.0, 500.0)])
        mixta = order.order_line.filtered(lambda line: not line.is_downpayment)[1]
        mixta.write({"tax_id": [(6, 0, self.tax_105.ids)]})
        mixta.write({"product_uom_qty": 2.0})

        with self.assertRaises(ValidationError) as error:
            self.env["sale.advance.payment.inv"].with_context(active_ids=order.ids, active_model="sale.order").create(
                {"advance_payment_method": "invoice_gathering_zero", "sale_order_ids": [(6, 0, order.ids)]}
            ).create_invoices()
        self.assertIn("IVA 10,5", str(error.exception))
