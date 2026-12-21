##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo import Command
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestWarehouseCompanyDomain(TransactionCase):
    """The warehouse of the order offers every company the user has permission on."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.other_company = cls.env["res.company"].create({"name": "T83029 stock owner"})
        cls.other_warehouse = cls.env["stock.warehouse"].search([("company_id", "=", cls.other_company.id)], limit=1)

    def _warehouse_domain_for(self, companies):
        self.env.user.company_ids = [Command.set(companies.ids)]
        return (
            self.env["sale.order"]
            .with_context(allowed_company_ids=self.company.ids)
            .fields_get(["warehouse_id"])["warehouse_id"]["domain"]
        )

    def test_the_domain_offers_the_warehouse_of_a_company_that_is_not_ticked(self):
        domain = self._warehouse_domain_for(self.company | self.other_company)

        self.assertIn(self.other_warehouse, self.env["stock.warehouse"].search(domain))

    def test_the_domain_leaves_out_a_company_the_user_has_no_permission_on(self):
        domain = self._warehouse_domain_for(self.company)

        self.assertNotIn(self.other_warehouse, self.env["stock.warehouse"].search(domain))
