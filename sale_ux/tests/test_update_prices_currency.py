##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo import Command
from odoo.addons.sale.tests.common import TestSaleCommon
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestUpdatePricesCurrency(TestSaleCommon):
    """The "Update Prices" button on a quotation whose pricelist changed of currency."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if "exception.rule" in cls.env:
            cls.env["exception.rule"].sudo().search([]).write({"active": False})
        cls.company_currency = cls.env.company.currency_id
        cls.other_currency = cls.setup_other_currency("EUR", rates=[("2016-01-01", 2.0)])
        cls.pricelist = cls.env["product.pricelist"].create(
            {"name": "Update prices pricelist", "currency_id": cls.company_currency.id}
        )
        cls.product = cls._create_product(name="Update prices product", list_price=100.0, taxes_id=False)

    def _create_order(self):
        return self.env["sale.order"].create(
            {
                "partner_id": self.partner_a.id,
                "pricelist_id": self.pricelist.id,
                "order_line": [Command.create({"product_id": self.product.id, "product_uom_qty": 1.0})],
            }
        )

    def test_quotation_takes_the_new_currency_of_its_pricelist(self):
        order = self._create_order()
        self.assertEqual(order.currency_id, self.company_currency)
        self.assertEqual(order.order_line.price_unit, 100.0)

        self.pricelist.currency_id = self.other_currency
        order.action_update_prices()

        self.assertEqual(order.currency_id, self.other_currency)
        self.assertEqual(order.order_line.price_unit, 200.0)

    def test_confirmed_order_keeps_the_currency_it_was_sold_in(self):
        order = self._create_order()
        order.action_confirm()
        self.assertEqual(order.state, "sale")

        self.pricelist.currency_id = self.other_currency
        order.action_update_prices()

        self.assertEqual(order.currency_id, self.company_currency)

    def test_unchanged_pricelist_currency_leaves_the_quotation_as_it_was(self):
        order = self._create_order()

        order.action_update_prices()

        self.assertEqual(order.currency_id, self.company_currency)
        self.assertEqual(order.order_line.price_unit, 100.0)
