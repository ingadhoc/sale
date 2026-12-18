##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
import re

from lxml import etree
from odoo import Command
from odoo.tests import HttpCase, tagged

from .common import SaleUxCommon


@tagged("post_install", "-at_install")
class TestPrintOnlyDescription(SaleUxCommon):
    """The setting "Print only the description on documents" on the sale and invoice reports."""

    SETTING = "sale_ux.print_only_description"
    # The title of a line of the online quotation
    TITLE = re.compile(r'<span name="span_product_name"[^>]*>(.*?)</span>', re.S)
    DESCRIPTION = "Reinforced steel beam, 6 m, delivered on site"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.product.write({"name": "Internal Product Name", "default_code": "INT-001"})
        cls.product_display_name = cls.product.display_name

    def _order_with_description(self, description=DESCRIPTION):
        order = self._create_sale_order()
        order.order_line.name = description
        return order

    def _render(self, report, records):
        html, _ = self.env["ir.actions.report"]._render_qweb_html(report, records.ids)
        return html.decode()

    def _render_order(self, order):
        return self._render("sale.report_saleorder", order)

    def _render_invoice(self, invoice):
        return self._render("account.account_invoices", invoice)

    def _render_portal(self, order):
        return str(self.env["ir.qweb"]._render("sale.sale_order_portal_content", {"sale_order": order}))

    def _portal_line_titles(self, order):
        """The title of each line of the online quotation, the cell the setting changes.

        Read from the cell and not from the whole page: what else the page shows depends
        on the modules installed in the base.
        """
        found = self.TITLE.findall(self._render_portal(order))
        self.assertTrue(found, "the online quotation printed no line title")
        return [re.sub(r"\s+", " ", title).strip() for title in found]

    def _invoice_from(self, order):
        order.action_confirm()
        return order._create_invoices()

    def test_setting_off_prints_the_product_name(self):
        self.IrConfig.set_bool(self.SETTING, False)
        order = self._order_with_description()

        html = self._render_order(order)

        self.assertIn("INT-001", html)
        self.assertIn(self.DESCRIPTION, html)

    def test_order_report_prints_only_the_description(self):
        self.IrConfig.set_bool(self.SETTING, True)
        order = self._order_with_description()

        html = self._render_order(order)

        self.assertIn(self.DESCRIPTION, html)
        self.assertNotIn("INT-001", html)
        self.assertNotIn("Internal Product Name", html)

    def test_invoice_report_prints_only_the_description(self):
        self.IrConfig.set_bool(self.SETTING, True)
        invoice = self._invoice_from(self._order_with_description())

        html = self._render_invoice(invoice)

        self.assertIn(self.DESCRIPTION, html)
        self.assertNotIn("INT-001", html)
        self.assertNotIn("Internal Product Name", html)

    def test_invoice_report_with_the_setting_off_keeps_the_product_name(self):
        self.IrConfig.set_bool(self.SETTING, False)
        invoice = self._invoice_from(self._order_with_description())

        html = self._render_invoice(invoice)

        self.assertIn("INT-001", html)

    def test_online_quotation_prints_only_the_description(self):
        """The whole description is the title of the line, with no second row under it."""
        self.IrConfig.set_bool(self.SETTING, True)
        # Starting with "[" is the interesting case: the small screen cuts the title up to its
        # "]" to drop the internal reference of the product
        description = "[Promo] %s" % self.DESCRIPTION
        order = self._order_with_description(description)

        line = order._get_order_lines_to_report()
        titles = self._portal_line_titles(order)

        detail = "printed %r, with label %r and the setting on the line %r" % (
            titles,
            line.label,
            line._print_only_description(),
        )
        self.assertIn(description, titles, detail)
        self.assertNotIn(self.product.name, " ".join(titles), detail)

    def test_the_online_quotation_takes_our_change(self):
        """The template of the base has to carry our change, whatever else is installed."""
        template = self.env["ir.qweb"]._get_template("sale.sale_order_portal_content")[0]

        self.assertIn("_print_only_description", etree.tostring(template).decode())

    def test_online_quotation_with_the_setting_off_keeps_the_product_name(self):
        self.IrConfig.set_bool(self.SETTING, False)
        order = self._order_with_description()

        titles = self._portal_line_titles(order)

        # the product is the title and the description goes under it, as a second row
        self.assertIn(self.product.name, " ".join(titles))
        self.assertNotIn(self.DESCRIPTION, " ".join(titles))

    def test_line_without_description_keeps_printing_the_product(self):
        self.IrConfig.set_bool(self.SETTING, True)
        order = self._order_with_description(description="")

        html = self._render_order(order)

        self.assertIn("INT-001", html)

    def test_line_without_product_is_printed_as_always(self):
        self.IrConfig.set_bool(self.SETTING, True)
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner_a.id,
                "order_line": [Command.create({"name": self.DESCRIPTION, "price_unit": 100.0})],
            }
        )

        html = self._render_order(order)

        self.assertIn(self.DESCRIPTION, html)

    def test_the_line_keeps_its_product_and_its_label(self):
        """The setting changes what is printed, not what the line stores nor what the form shows."""
        self.IrConfig.set_bool(self.SETTING, True)
        order = self._order_with_description()
        line = order.order_line

        self.assertEqual(line.product_id, self.product)
        self.assertEqual(line.name, self.DESCRIPTION)
        self.assertEqual(line.label, "%s\n%s" % (self.product_display_name, self.DESCRIPTION))
        self.assertEqual(line.with_context(print_only_description=True).label, self.DESCRIPTION)

    def test_the_invoice_line_keeps_its_label(self):
        self.IrConfig.set_bool(self.SETTING, True)
        line = self._invoice_from(self._order_with_description()).invoice_line_ids

        self.assertEqual(line.label, "%s\n%s" % (self.product_display_name, self.DESCRIPTION))
        self.assertEqual(line.with_context(print_only_description=True).label, self.DESCRIPTION)

    def test_the_lines_of_a_customer_document_carry_the_setting(self):
        """Both reports read their lines from these methods, so the setting travels with them."""
        self.IrConfig.set_bool(self.SETTING, True)
        order = self._order_with_description()
        invoice = self._invoice_from(order)

        order_line = order._get_order_lines_to_report()
        invoice_line = invoice._get_move_lines_to_report().filtered(lambda line: line.display_type == "product")

        self.assertEqual(order_line.label, self.DESCRIPTION)
        self.assertEqual(invoice_line.label, self.DESCRIPTION)

    def test_a_vendor_bill_is_not_touched(self):
        """The setting is of Sales: it does not change what a vendor bill prints."""
        self.IrConfig.set_bool(self.SETTING, True)
        bill = self.env["account.move"].create(
            {
                "move_type": "in_invoice",
                "partner_id": self.partner_a.id,
                "invoice_line_ids": [
                    Command.create(
                        {
                            "product_id": self.product.id,
                            "name": self.DESCRIPTION,
                            "quantity": 1.0,
                            "price_unit": 100.0,
                            "tax_ids": [Command.clear()],
                        }
                    )
                ],
            }
        )

        line = bill._get_move_lines_to_report().filtered(lambda line: line.display_type == "product")

        self.assertEqual(line.label, "%s\n%s" % (self.product_display_name, self.DESCRIPTION))

    def test_a_rental_line_keeps_the_product_and_an_ordinary_one_does_not(self):
        """An order can mix both, so the setting is decided line by line."""
        if "is_rental" not in self.env["sale.order.line"]._fields:
            self.skipTest("sale_renting is not installed: the rental line cannot be built here")
        self.IrConfig.set_bool(self.SETTING, True)
        rental_product = self.env["product.product"].create(
            {
                "name": "Rented Product Name",
                "default_code": "RENT-001",
                "type": "consu",
                "rent_periodicity": "weeks",
                "invoice_policy": "order",
                "list_price": 50.0,
                "taxes_id": [Command.clear()],
            }
        )
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner_a.id,
                "rental_start_date": "2026-12-01 09:00:00",
                "rental_return_date": "2026-12-08 18:00:00",
                "order_line": [
                    Command.create({"product_id": rental_product.id, "tax_ids": [Command.clear()]}),
                    Command.create({"product_id": self.product.id, "tax_ids": [Command.clear()]}),
                ],
            }
        )
        rental_line, ordinary_line = order.order_line
        rental_line.name = "1 Week"
        ordinary_line.name = self.DESCRIPTION

        self.assertTrue(rental_line.is_rental, "the line of the rental product is not rental")
        self.assertFalse(ordinary_line.is_rental)
        lines = order._get_order_lines_to_report()
        self.assertEqual(lines[0].label, "%s\n1 Week" % rental_product.display_name)
        self.assertEqual(lines[1].label, self.DESCRIPTION)

    def test_the_invoice_of_a_rental_line_keeps_the_product(self):
        if "is_rental" not in self.env["sale.order.line"]._fields:
            self.skipTest("sale_renting is not installed: the rental line cannot be built here")
        self.IrConfig.set_bool(self.SETTING, True)
        self.product.write({"rent_periodicity": "weeks"})
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner_a.id,
                "rental_start_date": "2026-12-01 09:00:00",
                "rental_return_date": "2026-12-08 18:00:00",
                "order_line": [Command.create({"product_id": self.product.id, "tax_ids": [Command.clear()]})],
            }
        )
        order.order_line.name = "1 Week"

        invoice = self._invoice_from(order)
        invoice_line = invoice._get_move_lines_to_report().filtered(lambda line: line.display_type == "product")

        self.assertTrue(invoice_line._is_rental_line())
        self.assertEqual(invoice_line.label, "%s\n1 Week" % self.product_display_name)

    def test_the_setting_is_for_the_whole_database(self):
        """It is an ir.config_parameter, so it is not set per company."""
        self.IrConfig.set_bool(self.SETTING, True)
        other_company = self.env["res.company"].create({"name": "Print Only Description Co"})
        line = self._order_with_description().order_line

        label = line.with_company(other_company).with_context(print_only_description=True).label

        self.assertEqual(label, self.DESCRIPTION)


@tagged("post_install", "-at_install")
class TestPrintOnlyDescriptionPortal(SaleUxCommon, HttpCase):
    """The online quotation as the customer opens it, over HTTP.

    Rendering the template by hand is not enough: on the frontend Odoo wraps the records of
    a template, and what works in a direct render can raise a 500 on the real page.
    """

    def test_the_online_quotation_opens_and_shows_only_the_description(self):
        self.env["ir.config_parameter"].sudo().set_bool("sale_ux.print_only_description", True)
        description = "Reinforced steel beam, 6 m, delivered on site"
        self.product.write({"name": "Internal Product Name", "default_code": "INT-001"})
        order = self._create_sale_order()
        order.order_line.name = description
        order._portal_ensure_token()

        page = self.url_open("/my/orders/%s?access_token=%s" % (order.id, order.access_token))

        self.assertEqual(page.status_code, 200)
        self.assertIn(description, page.text)
