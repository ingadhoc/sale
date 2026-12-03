from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import tagged

from .common import SaleGatheringCommon


@tagged("post_install", "-at_install")
class TestGatheringReturns(SaleGatheringCommon):
    """El balance de acopio mira lo pedido, no lo devuelto.

    Lo devuelto queda pendiente de volver a entregarse, y cancelar el remanente
    ya baja la cantidad pedida: restarlo tambien en el balance lo descontaba dos
    veces y dejaba retirar mercaderia que el anticipo no cubria.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.storable_product = cls.env["product.product"].create(
            {
                "name": "Sale Gathering Storable",
                "type": "consu",
                "is_storable": True,
                "invoice_policy": "order",
                "list_price": 100.0,
                "standard_price": 50.0,
                "property_account_income_id": cls.income_account.id,
                "property_account_expense_id": cls.expense_account.id,
                "taxes_id": [Command.clear()],
                "supplier_taxes_id": [Command.clear()],
            }
        )
        cls.warehouse = cls.env["stock.warehouse"].search([("company_id", "=", cls.env.company.id)], limit=1)
        cls.warehouse.delivery_steps = "ship_only"
        cls.env["stock.quant"]._update_available_quantity(cls.storable_product, cls.warehouse.lot_stock_id, 100.0)

    def _gathering_order(self):
        """Acopio de 10u a 100, con el anticipo por el total ya cobrado."""
        order = self._create_order(
            lines=[
                Command.create(
                    {
                        "product_id": self.storable_product.id,
                        "product_uom_qty": 10.0,
                        "price_unit": 100.0,
                        "tax_ids": [Command.clear()],
                    }
                )
            ]
        )
        order.action_confirm()
        self._create_and_pay_gathering_downpayment(order, amount=1000.0)
        return order

    def _withdraw(self, order, qty):
        """El retiro es subir la cantidad de la linea: de ahi nace la entrega."""
        line = order.order_line.filtered(lambda sol: not sol.is_downpayment)
        line.write({"product_uom_qty": qty})
        return line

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
        returned.move_ids.to_refund = True
        self._validate(returned)
        return returned

    def test_return_left_pending_keeps_the_balance_at_zero(self):
        """Devolver sin cerrar la venta: lo devuelto se vuelve a retirar, el anticipo sigue usado."""
        order = self._gathering_order()
        line = self._withdraw(order, 10.0)
        delivery = order.picking_ids
        self._validate(delivery)
        self.assertAlmostEqual(order.gathering_balance, 0.0)

        self._return(delivery, qty=6.0)

        self.assertAlmostEqual(line.quantity_returned, 6.0)
        self.assertAlmostEqual(order.gathering_balance, 0.0)

    def test_cancelling_the_remaining_gives_back_what_was_returned(self):
        """Cerrar la venta baja lo pedido a 4u: el anticipo de las otras 6 queda a favor."""
        order = self._gathering_order()
        line = self._withdraw(order, 10.0)
        delivery = order.picking_ids
        self._validate(delivery)
        self._return(delivery, qty=6.0)

        line.button_cancel_remaining()

        self.assertAlmostEqual(line.product_uom_qty, 4.0)
        self.assertAlmostEqual(order.gathering_balance, 600.0)

    def test_withdrawing_more_than_the_downpayment_is_blocked(self):
        """Despues de devolver, subir el retiro por encima de lo acopiado sigue dando error."""
        order = self._gathering_order()
        line = self._withdraw(order, 10.0)
        delivery = order.picking_ids
        self._validate(delivery)
        self._return(delivery, qty=6.0)

        with self.assertRaises(ValidationError):
            line.write({"product_uom_qty": 16.0})
