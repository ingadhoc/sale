##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import tagged

from .common import SaleOrderTypeUxCommon


@tagged("post_install", "-at_install")
class TestSaleOrderTypeWarehouseCompany(SaleOrderTypeUxCommon):
    """The warehouse of the type may belong to another company.

    It is the base of the scheme where two companies share the stock: the one
    that sells takes the warehouse of the other one and invoices in its own
    branch. The sale order already allows it in 20.0, the type did not.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.other_warehouse = cls.env["stock.warehouse"].search([("company_id", "=", cls.other_company.id)], limit=1)
        cls.own_warehouse = cls.env["stock.warehouse"].search([("company_id", "=", cls.company.id)], limit=1)

    def test_type_is_created_with_a_warehouse_of_another_company(self):
        sale_type = self.env["sale.order.type"].create(
            {
                "name": "SOT UX Type of the selling company",
                "company_id": self.company.id,
                "warehouse_id": self.other_warehouse.id,
            }
        )

        self.assertEqual(sale_type.warehouse_id, self.other_warehouse)
        self.assertNotEqual(sale_type.company_id, sale_type.warehouse_id.company_id)

    def test_warehouse_of_another_company_is_written_on_an_existing_type(self):
        """The usual path from the form: the type already exists and its warehouse changes."""
        self.type_a.warehouse_id = self.other_warehouse

        self.assertEqual(self.type_a.warehouse_id, self.other_warehouse)

    def test_order_takes_the_warehouse_of_another_company_from_its_type(self):
        """What the type is for: the order is born with that warehouse, nobody picks it by hand."""
        self.type_a.warehouse_id = self.other_warehouse

        order = self._create_order(self.type_a)

        self.assertEqual(order.warehouse_id, self.other_warehouse)
        self.assertEqual(order.company_id, self.company)

    def test_operation_type_of_that_warehouse_is_accepted(self):
        self.type_a.write(
            {
                "warehouse_id": self.other_warehouse.id,
                "picking_type_id": self.other_warehouse.out_type_id.id,
            }
        )

        self.assertEqual(self.type_a.picking_type_id, self.other_warehouse.out_type_id)

    def test_operation_type_of_another_warehouse_is_still_rejected(self):
        """Relaxing the company check must not open the door to a mismatched operation type."""
        with self.assertRaises(ValidationError):
            self.type_a.write(
                {
                    "warehouse_id": self.other_warehouse.id,
                    "picking_type_id": self.own_warehouse.out_type_id.id,
                }
            )

    def test_the_field_offers_the_warehouses_of_the_company_selector(self):
        """The domain is the one of the sale order: every warehouse of the active companies."""
        self.env.user.company_ids = [Command.link(self.other_company.id)]
        companies = self.company | self.other_company
        model = self.env["sale.order.type"].with_context(allowed_company_ids=companies.ids)

        domain = model.fields_get(["warehouse_id"])["warehouse_id"]["domain"]

        self.assertIn(self.other_warehouse, self.env["stock.warehouse"].search(domain))
