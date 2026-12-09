from odoo.tests import tagged

from .common import SaleUxCommon


@tagged("post_install", "-at_install")
class TestPartnerShippingDomain(SaleUxCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.branch_a = cls.env["res.partner"].create(
            {
                "name": "Sale UX Customer A - Branch",
                "type": "delivery",
                "parent_id": cls.partner_a.id,
            }
        )
        cls.branch_b = cls.env["res.partner"].create(
            {
                "name": "Sale UX Customer B - Branch",
                "type": "delivery",
                "parent_id": cls.partner_b.id,
            }
        )

    def _available_addresses(self, order):
        return self.env["res.partner"].search(order.partner_shipping_domain)

    def test_setting_off_offers_every_contact(self):
        self.IrConfig.set_param("sale_ux.restrict_shipping_address", "False")
        order = self._create_sale_order()

        available = self._available_addresses(order)

        self.assertIn(self.branch_a, available)
        self.assertIn(self.branch_b, available)

    def test_setting_on_offers_only_the_customer_addresses(self):
        self.IrConfig.set_param("sale_ux.restrict_shipping_address", "True")
        order = self._create_sale_order()

        available = self._available_addresses(order)

        self.assertIn(self.partner_a, available)
        self.assertIn(self.branch_a, available)
        self.assertNotIn(self.partner_b, available)
        self.assertNotIn(self.branch_b, available)

    def test_setting_on_takes_the_parent_company_of_a_branch(self):
        """Selling to a branch still offers the addresses of its parent company."""
        self.IrConfig.set_param("sale_ux.restrict_shipping_address", "True")
        other_branch = self.env["res.partner"].create(
            {
                "name": "Sale UX Customer A - Other Branch",
                "type": "delivery",
                "parent_id": self.partner_a.id,
            }
        )
        order = self._create_sale_order(partner_id=self.branch_a.id)

        available = self._available_addresses(order)

        self.assertIn(self.partner_a, available)
        self.assertIn(other_branch, available)
        self.assertNotIn(self.branch_b, available)

    def test_domain_keeps_the_addresses_of_the_parent_company(self):
        """An order of a branch company still offers the addresses of its parent company."""
        self.IrConfig.set_param("sale_ux.restrict_shipping_address", "False")
        branch_company = self.env["res.company"].create(
            {
                "name": "Sale UX Branch Company",
                "parent_id": self.env.company.id,
            }
        )
        unrelated_company = self.env["res.company"].create({"name": "Sale UX Unrelated Company"})
        parent_company_address = self.env["res.partner"].create(
            {
                "name": "Sale UX Customer A - Head Office Branch",
                "type": "delivery",
                "parent_id": self.partner_a.id,
                "company_id": self.env.company.id,
            }
        )
        unrelated_address = self.env["res.partner"].create(
            {
                "name": "Sale UX Customer A - Unrelated Branch",
                "type": "delivery",
                "parent_id": self.partner_a.id,
                "company_id": unrelated_company.id,
            }
        )
        order = self._create_sale_order(company_id=branch_company.id)

        available = self._available_addresses(order)

        self.assertIn(parent_company_address, available)
        self.assertNotIn(unrelated_address, available)

    def test_domain_keeps_the_company_of_the_order(self):
        self.IrConfig.set_param("sale_ux.restrict_shipping_address", "True")
        other_company = self.env["res.company"].create({"name": "Sale UX Other Company"})
        foreign_address = self.env["res.partner"].create(
            {
                "name": "Sale UX Customer A - Foreign Branch",
                "type": "delivery",
                "parent_id": self.partner_a.id,
                "company_id": other_company.id,
            }
        )
        order = self._create_sale_order(partner_shipping_id=self.branch_a.id)

        available = self._available_addresses(order)

        self.assertIn(self.branch_a, available)
        self.assertNotIn(foreign_address, available)
