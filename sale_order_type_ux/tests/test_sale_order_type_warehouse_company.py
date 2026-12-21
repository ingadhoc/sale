##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo import Command

from .common import SaleOrderTypeUxCommon


class TestSaleOrderTypeWarehouseCompany(SaleOrderTypeUxCommon):
    """The warehouse of the type offers every company the user has permission on.

    The type is what feeds the warehouse of the order, and what runs on its own
    ticks no company in the selector, so the choice cannot depend on it.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.other_warehouse = cls.env["stock.warehouse"].search([("company_id", "=", cls.other_company.id)], limit=1)

    def _warehouse_domain_for(self, companies):
        self.env.user.company_ids = [Command.set(companies.ids)]
        return (
            self.env["sale.order.type"]
            .with_context(allowed_company_ids=self.company.ids)
            .fields_get(["warehouse_id"])["warehouse_id"]["domain"]
        )

    def test_the_domain_offers_the_warehouse_of_a_company_that_is_not_ticked(self):
        domain = self._warehouse_domain_for(self.company | self.other_company)

        self.assertIn(self.other_warehouse, self.env["stock.warehouse"].search(domain))

    def test_the_domain_leaves_out_a_company_the_user_has_no_permission_on(self):
        domain = self._warehouse_domain_for(self.company)

        self.assertNotIn(self.other_warehouse, self.env["stock.warehouse"].search(domain))

    def test_the_type_takes_a_warehouse_of_another_company(self):
        sale_type = self.env["sale.order.type"].create(
            {
                "name": "SOT UX Type with the warehouse of the stock owner",
                "company_id": self.company.id,
                "warehouse_id": self.other_warehouse.id,
            }
        )

        self.assertEqual(sale_type.warehouse_id, self.other_warehouse)
        self.assertNotEqual(sale_type.company_id, sale_type.warehouse_id.company_id)
