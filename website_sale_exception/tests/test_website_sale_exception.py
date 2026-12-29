##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo.addons.base_exception.exceptions import BaseExceptionError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestWebsiteSaleException(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Only the rules of this test decide, no matter what the database carries
        cls.env["exception.rule"].search([]).write({"active": False})
        cls.partner = cls.env["res.partner"].create({"name": "Website Exception Partner"})
        cls.product = cls.env["product.product"].create(
            {"name": "Website Exception Product", "type": "consu", "list_price": 100.0}
        )
        cls.print_rule = cls.env["exception.rule"].create(
            {
                "name": "Blocks printing",
                "model": "sale.order",
                "exception_type": "by_py_code",
                "code": "failed = self.client_order_ref == 'block-print'",
                "block_print": True,
            }
        )
        cls.confirm_rule = cls.env["exception.rule"].create(
            {
                "name": "Blocks confirmation only",
                "model": "sale.order",
                "exception_type": "by_py_code",
                "code": "failed = self.client_order_ref == 'block-confirm'",
            }
        )

    def _new_order(self, client_order_ref):
        return self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "client_order_ref": client_order_ref,
                "order_line": [(0, 0, {"product_id": self.product.id, "product_uom_qty": 1})],
            }
        )

    def test_preview_with_a_rule_that_does_not_block_printing(self):
        """The preview opens the portal page, the exception only blocks the confirmation."""
        order = self._new_order("block-confirm")
        action = order.action_preview_sale_order()
        self.assertEqual(action["type"], "ir.actions.act_url")
        self.assertIn(str(order.id), action["url"])

    def test_preview_with_a_rule_that_blocks_printing(self):
        """A print exception stops the preview, the popup is shown by the error handler."""
        order = self._new_order("block-print")
        with self.assertRaises(BaseExceptionError):
            order.action_preview_sale_order()
