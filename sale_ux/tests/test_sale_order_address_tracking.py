##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
import re

from odoo.tests import tagged

from .common import SaleUxCommon


@tagged("post_install", "-at_install")
class TestSaleOrderAddressTracking(SaleUxCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # the common setup disables tracking, but tracking is exactly what we test here
        cls.tracked_env = cls.env(
            context={
                key: value for key, value in cls.env.context.items() if key not in ("tracking_disable", "mail_notrack")
            }
        )
        # an unrelated company, like the one the user picks in the address selector
        cls.other_company = cls.env["res.partner"].create(
            {
                "name": "Sale UX Other Company",
                "property_account_receivable_id": cls.receivable_account.id,
                "property_account_payable_id": cls.payable_account.id,
            }
        )

    def _flush_tracking(self):
        """Tracking messages are only written when the transaction is flushed."""
        self.env.flush_all()
        self.env.cr.flush()

    def _new_tracked_order(self):
        order = self._create_sale_order().with_env(self.tracked_env)
        # the order was created with tracking disabled, drop that pending state
        self._flush_tracking()
        return order

    def _tracking_body(self, order):
        """The chatter of the tracking messages posted on the order.

        The tracked values live in the body of the message: the model that stores them
        apart ('mail.tracking.value') moved to the 'mail_tracking' module in 20.0, which
        this module does not depend on.
        """
        self._flush_tracking()
        messages = order.message_ids.sudo().filtered(lambda message: message.message_type == "tracking")
        return "".join(messages.mapped("body"))

    def _assert_tracked(self, body, field_name, old_value, new_value):
        label = self.env["sale.order"].fields_get([field_name], ["string"])[field_name]["string"]
        expected = r"%s\s*→\s*<b>%s</b>\s*<i>\(%s\)</i>" % (
            re.escape(old_value.display_name),
            re.escape(new_value.display_name),
            re.escape(label),
        )
        self.assertRegex(body, expected, "%s was not tracked" % field_name)

    def test_invoice_address_change_is_tracked(self):
        order = self._new_tracked_order()
        self.assertEqual(order.partner_invoice_id, self.partner_a)

        order.write({"partner_invoice_id": self.other_company.id})

        self._assert_tracked(self._tracking_body(order), "partner_invoice_id", self.partner_a, self.other_company)

    def test_delivery_address_change_is_tracked(self):
        order = self._new_tracked_order()
        self.assertEqual(order.partner_shipping_id, self.partner_a)

        order.write({"partner_shipping_id": self.other_company.id})

        self._assert_tracked(self._tracking_body(order), "partner_shipping_id", self.partner_a, self.other_company)

    def test_customer_change_tracks_the_three_addresses(self):
        """Both addresses are stored computes: the recompute must be tracked too."""
        order = self._new_tracked_order()

        order.write({"partner_id": self.partner_b.id})

        body = self._tracking_body(order)
        for field_name in ("partner_id", "partner_invoice_id", "partner_shipping_id"):
            self._assert_tracked(body, field_name, self.partner_a, self.partner_b)

    def test_address_change_posts_a_chatter_message(self):
        order = self._new_tracked_order()
        messages_before = order.message_ids

        order.write({"partner_invoice_id": self.other_company.id})
        self._flush_tracking()

        new_messages = order.message_ids - messages_before
        self.assertTrue(new_messages, "no message was posted in the chatter")
        self.assertEqual(new_messages.mapped("message_type"), ["tracking"])
