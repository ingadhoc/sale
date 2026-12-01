from unittest.mock import patch

from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tools import config, mute_logger


@tagged("post_install", "-at_install")
class TestSaleExceptionCompat(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.rule = cls.env.ref("sale_exception.excep_no_zip")
        cls.rule.active = True
        partner = cls.env["res.partner"].create({"name": "No ZIP customer"})
        product = cls.env["product.product"].create({"name": "Exception product"})
        cls.order = cls.env["sale.order"].create(
            {
                "partner_id": partner.id,
                "order_line": [Command.create({"product_id": product.id, "product_uom_qty": 1})],
            }
        )

    def test_confirm_button_keeps_popup_flow(self):
        self.order.with_context(sale_exception_from_button=True).action_confirm()
        self.assertEqual(self.order.state, "draft")
        self.assertIn(self.rule, self.order.exception_ids)

    def test_other_callers_stop_on_blocked_confirmation(self):
        with self.assertRaisesRegex(ValidationError, self.rule.name):
            self.order.with_context(sale_exception_from_button=False).action_confirm()
        self.assertEqual(self.order.state, "draft")
        self.assertIn(self.rule, self.order.exception_ids)

    def test_second_cursor_writes_the_exceptions(self):
        # test_enable sends the write to the current cursor, so the branch the
        # other callers take is never run by the suite. Test mode makes
        # registry.cursor() share this transaction, so it can be run here.
        self.registry.enter_test_mode(self.cr)
        self.addCleanup(self.registry.leave_test_mode)
        order = self.order.with_context(sale_exception_from_button=False)
        with patch.dict(config.options, {"test_enable": False}):
            order._write_back_exceptions({order.id: self.rule.ids})
        self.order.invalidate_recordset()
        self.assertIn(self.rule, self.order.exception_ids)

    @mute_logger("odoo.addons.sale_exception_compat.models.sale_order")
    def test_failing_to_write_keeps_the_error_of_the_caller(self):
        # Writing on the second cursor can fail on its own; the caller is due
        # the ValidationError with the rules, not that failure.
        self.registry.enter_test_mode(self.cr)
        self.addCleanup(self.registry.leave_test_mode)
        order = self.order.with_context(sale_exception_from_button=False)
        with (
            patch.dict(config.options, {"test_enable": False}),
            patch.object(type(self.order), "_write_exception_ids", side_effect=ValueError("boom")),
        ):
            order._write_back_exceptions({order.id: self.rule.ids})
