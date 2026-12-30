##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo.addons.account_payment.tests.common import AccountPaymentCommon
from odoo.addons.sale.tests.common import SaleCommon
from odoo.tests import tagged
from odoo.tools import mute_logger


@tagged("post_install", "-at_install")
class TestDownpaymentAlreadyInvoiced(AccountPaymentCommon, SaleCommon):
    """Online payments confirmed on orders with the automatic invoice enabled."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if "exception.rule" in cls.env:
            cls.env["exception.rule"].sudo().search([]).write({"active": False})
        cls.env.company.sale_automatic_invoice = True
        cls.order = cls.sale_order
        cls.order.order_line.product_id.invoice_policy = "order"
        cls.currency = cls.order.currency_id
        cls.partner = cls.order.partner_invoice_id
        cls.partial_amount = cls.currency.round(cls.order.amount_total / 3)
        cls.order.action_confirm()

    def _create_payment_tx(self, reference):
        return self._create_transaction(
            flow="direct",
            amount=self.partial_amount,
            reference=reference,
            sale_order_ids=[self.order.id],
            state="pending",
        )

    def _confirm_tx(self, tx):
        tx.with_context(payment_safe_write=True)._set_done()
        with mute_logger("odoo.addons.sale.models.payment_transaction"):
            self._run_post_processing()

    def _invoice_order(self):
        invoice = self.order._create_invoices(final=True)
        invoice.action_post()
        return invoice

    def test_pending_payment_confirmed_after_invoicing(self):
        tx = self._create_payment_tx("pending-then-invoiced")
        invoice = self._invoice_order()

        self._confirm_tx(tx)

        self.assertEqual(self.order.invoice_ids, invoice)
        self.assertEqual(tx.invoice_ids, invoice)
        self.assertAlmostEqual(invoice.amount_residual, invoice.amount_total - self.partial_amount)

    def test_payment_started_after_invoicing(self):
        invoice = self._invoice_order()
        tx = self._create_payment_tx("invoiced-then-paid")

        self._confirm_tx(tx)

        self.assertEqual(self.order.invoice_ids, invoice)
        self.assertTrue(tx.payment_id)

    def test_payment_does_not_post_a_draft_invoice(self):
        tx = self._create_payment_tx("pending-with-draft")
        draft_invoice = self.order._create_invoices(final=True)

        self._confirm_tx(tx)

        self.assertEqual(draft_invoice.state, "draft")
        self.assertNotIn(draft_invoice, tx.invoice_ids)
        self.assertEqual(tx.invoice_ids.amount_residual, 0.0)

    def test_order_only_marked_as_invoiced_gets_its_down_payment(self):
        tx = self._create_payment_tx("invoicing-closed")
        self.order.action_close_invoicing()

        self._confirm_tx(tx)

        self.assertEqual(len(self.order.invoice_ids), 1)
        self.assertEqual(self.order.invoice_ids, tx.invoice_ids)

    def test_order_delivered_over_the_ordered_quantity(self):
        tx = self._create_payment_tx("upselling")
        invoice = self._invoice_order()
        for line in self.order.order_line:
            line.qty_delivered = line.product_uom_qty + 1
        self.assertEqual(self.order.invoice_status, "upselling")

        self._confirm_tx(tx)

        self.assertEqual(self.order.invoice_ids, invoice)

    def test_each_payment_of_an_uninvoiced_order_gets_its_down_payment(self):
        first_tx = self._create_payment_tx("first")
        second_tx = self._create_payment_tx("second")

        self._confirm_tx(first_tx)
        self._confirm_tx(second_tx)

        self.assertEqual(len(self.order.invoice_ids), 2)
        self.assertNotEqual(first_tx.invoice_ids, second_tx.invoice_ids)
        self.assertEqual(set(self.order.invoice_ids.mapped("amount_residual")), {0.0})
