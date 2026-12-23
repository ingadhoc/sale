from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestCancelRemainingPrice(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.ref("base.group_user").write({"implied_ids": [(4, cls.env.ref("sale.group_discount_per_so_line").id)]})
        cls.product = cls.env["product.product"].create(
            {"name": "Cancel Remaining Price", "list_price": 100.0, "type": "consu", "is_storable": True}
        )
        cls.partner = cls.env["res.partner"].create({"name": "Cancel Remaining Price Partner", "customer_rank": 1})
        cls.pricelist = cls.env["product.pricelist"].create(
            {
                "name": "Cancel Remaining 5%",
                "item_ids": [(0, 0, {"applied_on": "3_global", "compute_price": "discount", "price_discount": 5})],
            }
        )
        # sale_exception rolls back the whole transaction inside action_confirm when a rule matches
        if cls.env["sale.order"]._fields.get("ignore_exception"):
            cls.env["exception.rule"].search([("active", "=", True)]).write({"active": False})

    def _cancel_remaining_after_price_rise(self, pricelist=None):
        """10 at $100 with 20 % discount, 4 delivered, then the product goes up to $150."""
        vals = {
            "partner_id": self.partner.id,
            "order_line": [(0, 0, {"product_id": self.product.id, "product_uom_qty": 10})],
        }
        if pricelist:
            vals["pricelist_id"] = pricelist.id
        order = self.env["sale.order"].create(vals)
        order.order_line.discount = 20
        order.action_confirm()
        picking = order.picking_ids
        picking.move_ids.quantity = 4
        picking.move_ids.picked = True
        picking.with_context(skip_backorder=True)._action_done()
        self.product.list_price = 150
        line = order.order_line
        line.button_cancel_remaining()
        return line

    def test_cancel_remaining_keeps_price_and_discount(self):
        line = self._cancel_remaining_after_price_rise()
        self.assertEqual(line.product_uom_qty, 4)
        self.assertEqual(line.price_unit, 100)
        self.assertAlmostEqual(line.discount, 20)
        self.assertAlmostEqual(line.price_subtotal, 320, msg="4 at $100 with 20 % off, not at today's price")

    def test_cancel_remaining_keeps_discount_with_pricelist_rule(self):
        line = self._cancel_remaining_after_price_rise(self.pricelist)
        self.assertEqual(line.product_uom_qty, 4)
        self.assertEqual(line.price_unit, 100)
        self.assertAlmostEqual(
            line.discount, 20, msg="the 5 % of the pricelist must not replace the discount of the sale"
        )
        self.assertAlmostEqual(line.price_subtotal, 320, msg="4 at $100 with 20 % off, not at today's price")
