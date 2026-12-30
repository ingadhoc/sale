##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase
from odoo.tools import SQL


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

    def _withdraw(self, order, product, qty, price, taxes=None):
        anteriores = order.order_line
        order.write({"order_line": [(0, 0, {"product_id": product.id, "product_uom_qty": qty, "price_unit": price})]})
        if taxes is not None:
            # antes de facturar: la linea de la factura nace con los impuestos que tenga la de la venta
            (order.order_line - anteriores).tax_id = taxes
        wizard = (
            self.env["sale.advance.payment.inv"]
            .with_context(active_ids=order.ids, active_model="sale.order")
            .create({"advance_payment_method": "invoice_gathering_zero", "sale_order_ids": [(6, 0, order.ids)]})
        )
        return wizard.create_invoices()

    def _mezclar_sin_pasar_por_write(self, line, tax):
        """Deja `line` con otro impuesto sin que el chequeo lo vea.

        Es lo unico que simula a una OV de las que ya quedaron guardadas mezcladas: hoy
        ninguna via del ORM las deja entrar. El nombre de la tabla lo da el propio campo.
        """
        rel = self.env["sale.order.line"]._fields["tax_id"]
        self.env.cr.execute(
            SQL(
                "UPDATE %s SET %s = %s WHERE %s = %s",
                SQL.identifier(rel.relation),
                SQL.identifier(rel.column2),
                tax.id,
                SQL.identifier(rel.column1),
                line.id,
            )
        )
        line.invalidate_recordset(["tax_id"])

    def _con_percepcion(self, amount=3.0):
        """Deja el IVA del test en un grupo de IVA y devuelve una percepcion de `amount`.

        Los grupos los crea el test: buscarlos en la base lo dejaba a merced de como este
        armada, y en runbot la compania por defecto no tiene ninguno, asi que el caso de las
        percepciones no se corria en ningun lado.
        """
        grupos = self.env["account.tax.group"]
        if "l10n_ar_vat_afip_code" not in grupos._fields:
            self.skipTest("Sin la localizacion argentina no hay como distinguir una percepcion del IVA.")
        if not self.tax_21.tax_group_id.l10n_ar_vat_afip_code:
            self.tax_21.tax_group_id = grupos.create({"name": "IVA del test", "l10n_ar_vat_afip_code": "5"})
        percepcion = self._create_tax("IIBB %s" % amount, amount)
        percepcion.tax_group_id = grupos.create({"name": "Percepcion del test"})
        return percepcion

    def _anticipo(self, order):
        return order.order_line.filtered(lambda line: line.is_downpayment and not line.display_type)

    def _descuentos(self, canje):
        return canje.invoice_line_ids.filtered(lambda line: line.is_downpayment and line.display_type == "product")

    def _retirado(self, canje):
        return canje.invoice_line_ids.filtered(lambda line: not line.is_downpayment and line.display_type == "product")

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

    def test_changing_the_rate_after_saving_is_blocked(self):
        # El camino por el que se evadia el chequeo: guardar todo a una alicuota
        # y despues editar una linea para volver a la otra.
        order = self.env["sale.order"].create(
            self._order_vals([(self.product_21, 10.0, 1000.0), (self.product_21, 10.0, 500.0)])
        )
        linea = order.order_line[1]
        with self.assertRaises(ValidationError):
            linea.write({"tax_id": [(6, 0, self.tax_105.ids)]})

    def test_changing_the_product_after_saving_is_blocked(self):
        # Cambiar el producto recalcula los impuestos, asi que es la misma puerta.
        order = self.env["sale.order"].create(self._order_vals([(self.product_21, 10.0, 1000.0)]))
        order.write({"order_line": [(0, 0, {"product_id": self.product_21.id, "product_uom_qty": 1.0})]})
        with self.assertRaises(ValidationError):
            order.order_line[1].write({"product_id": self.product_105.id})

    def test_confirming_a_mixed_order_is_blocked(self):
        # Ultima red: aunque la mezcla haya entrado por una via que no chequeamos,
        # el acopio no se confirma mezclado.
        order = self.env["sale.order"].create(
            self._order_vals([(self.product_21, 10.0, 1000.0), (self.product_21, 10.0, 500.0)])
        )
        self._mezclar_sin_pasar_por_write(order.order_line[1], self.tax_105)
        with self.assertRaises(ValidationError):
            order.action_confirm()

    def test_a_perception_is_not_another_rate(self):
        # Regla del equipo: las percepciones de IIBB no cuentan como alicuota.
        iibb_3 = self._con_percepcion()
        iibb_15 = self._create_tax("IIBB 1,5", 1.5)
        iibb_15.tax_group_id = iibb_3.tax_group_id

        order = self.env["sale.order"].create(self._order_vals([(self.product_21, 10.0, 1000.0)]))
        order.write({"order_line": [(0, 0, {"product_id": self.product_21.id, "product_uom_qty": 5.0})]})
        order.order_line[0].tax_id = self.tax_21 | iibb_3
        order.order_line[1].tax_id = self.tax_21 | iibb_15
        self.assertEqual(len(order.order_line), 2, "Mismo IVA con distinta percepcion no es mezclar alicuotas.")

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

    def _legacy_mixed_order(self):
        """Un acopio de los que ya estaban guardados mezclados, con su anticipo cobrado al 21%."""
        order, _downpayment = self._gathered_order([(self.product_21, 10.0, 1000.0), (self.product_21, 2.0, 500.0)])
        vieja = order.order_line.filtered(lambda line: not line.is_downpayment)[1]
        self._mezclar_sin_pasar_por_write(vieja, self.tax_105)
        return order, vieja

    def test_a_legacy_mixed_order_still_loads_the_gathered_rate(self):
        # El PV 001-00044216 del ticket: quedo mezclado de antes y, con el bloqueo, dejo de
        # aceptar cualquier producto, incluso de la alicuota del acopio. Ese saldo hay que
        # poder entregarlo.
        order, _vieja = self._legacy_mixed_order()
        order.write(
            {"order_line": [(0, 0, {"product_id": self.product_21.id, "product_uom_qty": 3.0, "price_unit": 1000.0})]}
        )
        self.assertEqual(
            len(order.order_line.filtered(lambda line: line.product_id == self.product_21)),
            3,
            "Un acopio ya mezclado tiene que seguir cargando productos de la alicuota que acopio.",
        )

    def test_a_legacy_mixed_order_still_rejects_a_new_rate(self):
        # Que ya este mezclado no lo vuelve tierra de nadie: una alicuota que no tenia se frena.
        order, _vieja = self._legacy_mixed_order()
        exento = self._create_product("Exento", self.env["account.tax"])
        with self.assertRaises(ValidationError):
            order.write(
                {"order_line": [(0, 0, {"product_id": exento.id, "product_uom_qty": 1.0, "price_unit": 100.0})]}
            )

    def test_a_legacy_mixed_order_rejects_another_line_of_the_uncovered_rate(self):
        # Lo que se compara es el IVA del anticipo, no lo que el pedido ya tiene: si se
        # comparara contra el pedido, una segunda linea de la alicuota descolgada entraria,
        # el canje la frenaria despues y con ella todo lo pendiente del pedido.
        order, _vieja = self._legacy_mixed_order()
        with self.assertRaises(ValidationError) as error:
            order.write(
                {
                    "order_line": [
                        (0, 0, {"product_id": self.product_105.id, "product_uom_qty": 2.0, "price_unit": 500.0})
                    ]
                }
            )
        self.assertIn("IVA 10,5", str(error.exception), "El mensaje tiene que nombrar la alicuota que no se cubre.")

    def test_a_legacy_mixed_order_keeps_editing_the_gathered_rate(self):
        # Corregir una linea de la alicuota del acopio sigue saliendo, aunque el pedido este
        # mezclado: lo que se mira es la linea que se toca, no el resto del pedido.
        order, _vieja = self._legacy_mixed_order()
        otra_chapa = self._create_product("Otra chapa", self.tax_21)
        linea = order.order_line.filtered(lambda line: line.product_id == self.product_21)[0]
        linea.write({"product_id": otra_chapa.id})
        self.assertEqual(linea.product_id, otra_chapa)
        self.assertEqual(linea.tax_id, self.tax_21)

    def test_a_paid_gathering_keeps_loading_what_the_down_payment_covers(self):
        # El acopio sano: con el anticipo ya cobrado se sigue cargando su misma alicuota.
        order, _downpayment = self._gathered_order([(self.product_21, 10.0, 1000.0)])
        order.write(
            {"order_line": [(0, 0, {"product_id": self.product_21.id, "product_uom_qty": 2.0, "price_unit": 1000.0})]}
        )
        self.assertEqual(len(order.order_line.filtered(lambda line: line.product_id == self.product_21)), 2)

    def test_order_already_mixed_cannot_invoice_the_canje(self):
        # Las ~30 ordenes ya guardadas con alicuotas mezcladas no pasan por el chequeo de
        # create, y el canje es donde la mezcla se convierte en plata.
        order, _downpayment = self._gathered_order([(self.product_21, 10.0, 1000.0), (self.product_21, 10.0, 500.0)])
        mixta = order.order_line.filtered(lambda line: not line.is_downpayment)[1]
        self._mezclar_sin_pasar_por_write(mixta, self.tax_105)
        mixta.write({"product_uom_qty": 2.0})

        with self.assertRaises(ValidationError) as error:
            self.env["sale.advance.payment.inv"].with_context(active_ids=order.ids, active_model="sale.order").create(
                {"advance_payment_method": "invoice_gathering_zero", "sale_order_ids": [(6, 0, order.ids)]}
            ).create_invoices()
        self.assertIn("IVA 10,5", str(error.exception))

    def _canje_con_percepciones(self, en_el_anticipo, en_el_retiro):
        """Un retiro del mismo IVA, con la percepcion donde la ponga cada caso."""
        iibb_anticipo = self._con_percepcion(3.0)
        iibb_retiro = self._con_percepcion(1.5) if en_el_retiro else self.env["account.tax"]
        order, downpayment_invoice = self._gathered_order([(self.product_21, 10.0, 1000.0)])
        if en_el_anticipo:
            self._anticipo(order).tax_id = self.tax_21 | iibb_anticipo

        self._withdraw(order, self.product_21, 2.0, 1000.0, taxes=self.tax_21 | iibb_retiro if en_el_retiro else None)
        order.invalidate_recordset()
        return order.invoice_ids - downpayment_invoice, iibb_anticipo | iibb_retiro

    def _assert_canje_sin_percepcion(self, canje, percepciones):
        self.assertTrue(canje, "Mismo IVA con otra percepcion tiene que poder retirarse.")
        self.assertAlmostEqual(
            sum(self._descuentos(canje).mapped("price_subtotal")),
            -sum(self._retirado(canje).mapped("price_subtotal")),
            msg="El descuento tiene que cubrir todo lo retirado.",
        )
        en_el_canje = canje.invoice_line_ids.tax_ids & percepciones
        self.assertFalse(en_el_canje, "El canje no lleva percepciones: se cobran en el anticipo.")
        self.assertAlmostEqual(canje.amount_total, 0.0, msg="Sin percepciones el canje cierra en cero.")

    def test_a_perception_only_on_the_down_payment_does_not_block_the_canje(self):
        # Lo que pasa en produccion (electricidadcanning): la percepcion viene de la factura de
        # anticipo y las lineas de producto no la tienen. El IVA es el mismo, el retiro sale.
        canje, percepciones = self._canje_con_percepciones(en_el_anticipo=True, en_el_retiro=False)
        self._assert_canje_sin_percepcion(canje, percepciones)

    def test_a_perception_only_on_the_withdrawal_does_not_reach_the_canje(self):
        # Al reves: el anticipo se facturo sin percepcion y el producto retirado si la tiene.
        canje, percepciones = self._canje_con_percepciones(en_el_anticipo=False, en_el_retiro=True)
        self._assert_canje_sin_percepcion(canje, percepciones)

    def test_two_different_perceptions_do_not_reach_the_canje(self):
        # Las dos puntas con percepcion, y distinta: es lo que descolgaba el canje.
        canje, percepciones = self._canje_con_percepciones(en_el_anticipo=True, en_el_retiro=True)
        self._assert_canje_sin_percepcion(canje, percepciones)

    def test_two_down_payments_of_the_same_rate_do_not_both_deduct(self):
        # Emparejados por alicuota, dos anticipos del mismo IVA (uno con percepcion y otro sin)
        # coinciden los dos con el mismo retiro: si cada uno descontara el total, el canje
        # devolveria el doble de lo retirado.
        iibb = self._con_percepcion()
        order, downpayment_invoice = self._gathered_order([(self.product_21, 10.0, 1000.0)])
        anticipo = self._anticipo(order)
        anticipo.tax_id = self.tax_21 | iibb
        order.write(
            {
                "order_line": [
                    (
                        0,
                        0,
                        {
                            "product_id": anticipo.product_id.id,
                            "name": anticipo.name,
                            "is_downpayment": True,
                            "product_uom_qty": 0.0,
                            "price_unit": 1000.0,
                            "tax_id": [(6, 0, self.tax_21.ids)],
                        },
                    )
                ]
            }
        )

        self._withdraw(order, self.product_21, 2.0, 1000.0)
        order.invalidate_recordset()

        canje = order.invoice_ids - downpayment_invoice
        descuentos = self._descuentos(canje)
        self.assertEqual(len(descuentos), 2, "Las dos lineas de anticipo entran al canje.")
        self.assertAlmostEqual(
            sum(descuentos.mapped("price_subtotal")),
            -sum(self._retirado(canje).mapped("price_subtotal")),
            msg="Lo retirado se descuenta una vez, no una por cada linea de anticipo.",
        )
