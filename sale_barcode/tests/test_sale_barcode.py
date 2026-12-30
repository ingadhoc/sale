##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo.tests import Form, TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestSaleBarcode(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.group_ids += cls.env.ref("uom.group_uom")
        cls.unit = cls.env.ref("uom.product_uom_unit")
        cls.packaging_uom = cls.env["uom.uom"].create(
            {
                "name": "Pack of 12",
                "relative_factor": 12.0,
                "relative_uom_id": cls.unit.id,
            }
        )
        cls.product = cls.env["product.product"].create(
            {
                "name": "Scannable product",
                "list_price": 100.0,
                "barcode": "PRODUCT_BARCODE",
                "uom_id": cls.unit.id,
                "uom_ids": [(6, 0, cls.packaging_uom.ids)],
            }
        )
        cls.env["product.uom"].create(
            {
                "product_id": cls.product.id,
                "uom_id": cls.packaging_uom.id,
                "barcode": "PACKAGING_BARCODE",
            }
        )
        cls.partner = cls.env["res.partner"].create({"name": "Scannable partner"})

    def _new_order(self):
        return self.env["sale.order"].new({"partner_id": self.partner.id})

    def _new_form(self):
        order_form = Form(self.env["sale.order"])
        order_form.partner_id = self.partner
        return order_form

    def _scan(self, *barcodes, order_form=None):
        """Return the order lines resulting from scanning barcodes on a new order.

        The scan goes through the form field the widget writes to, which is the
        path a real scan takes, and not through on_barcode_scanned directly.
        """
        order_form = order_form or self._new_form()
        for barcode in barcodes:
            order_form._barcode_scanned = barcode
        return order_form.save().order_line

    def test_scan_product(self):
        lines = self._scan(*["PRODUCT_BARCODE"] * 15)
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines.product_uom_qty, 15.0)
        self.assertEqual(lines.product_uom_id, self.unit)

    def test_scan_packaging(self):
        lines = self._scan(*["PACKAGING_BARCODE"] * 3)
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines.product_uom_qty, 3.0)
        self.assertEqual(lines.product_uom_id, self.packaging_uom)

    def test_scan_packaging_on_line_sold_by_unit(self):
        """The packaging content is added to the line, in the unit of that line."""
        lines = self._scan("PRODUCT_BARCODE", "PRODUCT_BARCODE", "PACKAGING_BARCODE")
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines.product_uom_qty, 14.0)
        self.assertEqual(lines.product_uom_id, self.unit)

    def test_scan_product_on_line_sold_by_packaging(self):
        """A single unit adds a whole packaging instead of a fraction of one."""
        lines = self._scan("PACKAGING_BARCODE", "PRODUCT_BARCODE")
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines.product_uom_qty, 2.0)
        self.assertEqual(lines.product_uom_id, self.packaging_uom)

    def test_scan_product_on_line_with_packaging_set_manually(self):
        order_form = self._new_form()
        order_form._barcode_scanned = "PRODUCT_BARCODE"
        with order_form.order_line.edit(0) as line:
            line.product_uom_id = self.packaging_uom
            line.product_uom_qty = 1.0
        lines = self._scan("PRODUCT_BARCODE", order_form=order_form)
        self.assertEqual(lines.product_uom_qty, 2.0)
        self.assertEqual(lines.product_uom_id, self.packaging_uom)

    def test_scan_packaging_not_sellable(self):
        """A packaging not available for sale falls back to the product unit."""
        self.product.uom_ids = [(5, 0, 0)]
        lines = self._scan("PACKAGING_BARCODE")
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines.product_uom_qty, 12.0)
        self.assertEqual(lines.product_uom_id, self.unit)

    def test_scan_unknown_barcode(self):
        order = self._new_order()
        order._barcode_scanned = "UNKNOWN_BARCODE"
        result = order._onchange_barcode_scanned()
        self.assertIn("warning", result)
        self.assertFalse(order.order_line)

    def test_scanned_barcode_is_cleared(self):
        """The field is emptied so that scanning the same barcode twice runs twice."""
        order = self._new_order()
        order._barcode_scanned = "PRODUCT_BARCODE"
        order._onchange_barcode_scanned()
        self.assertFalse(order._barcode_scanned)

    def test_scanned_command_is_ignored(self):
        """Commands are handled in the frontend and must not reach the lines."""
        lines = self._scan("OCDSAVE", "OBTvalidate")
        self.assertFalse(lines)
