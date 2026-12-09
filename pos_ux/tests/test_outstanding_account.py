from odoo.exceptions import UserError
from odoo.tests import Form, TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestOutstandingAccount(TransactionCase):
    """A point of sale payment method on a bank journal that does not reconcile
    books its payments straight to the bank account, and follows the journal
    when it starts or stops reconciling."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.journal = cls.env["account.journal"].create(
            {
                "name": "Test POS Bank",
                "type": "bank",
                "code": "TPOSB",
            }
        )
        cls.bank_account = cls.journal.default_account_id
        cls.reconcile_account = cls.env["account.account"].create(
            {
                "name": "Test POS Outstanding",
                "code": "TPOSOUT",
                "account_type": "asset_current",
                "reconcile": True,
            }
        )
        cls.default_outstanding = cls.env["pos.payment.method"]._get_default_outstanding_account(cls.env.company)

    def _set_journal_account(self, account):
        self.journal.inbound_payment_method_line_ids.payment_account_id = account

    def test_journal_without_reconciliation_uses_bank_account(self):
        self._set_journal_account(self.bank_account)
        with Form(self.env["pos.payment.method"]) as form:
            form.name = "Test Card"
            form.journal_id = self.journal
            self.assertEqual(form.outstanding_account_id, self.bank_account)
        # The "Card" method the point of sale creates on its own comes with the default account
        method = self.env["pos.payment.method"].create(
            {
                "name": "Card",
                "journal_id": self.journal.id,
                "outstanding_account_id": self.default_outstanding.id,
            }
        )
        self.assertEqual(method.outstanding_account_id, self.bank_account)

    def test_journal_with_reconciliation_keeps_default(self):
        self._set_journal_account(self.reconcile_account)
        with Form(self.env["pos.payment.method"]) as form:
            form.name = "Test Card"
            form.journal_id = self.journal
            self.assertEqual(form.outstanding_account_id, self.default_outstanding)

    def test_method_follows_journal(self):
        self._set_journal_account(self.reconcile_account)
        method = self.env["pos.payment.method"].create(
            {
                "name": "Test Card",
                "journal_id": self.journal.id,
                "outstanding_account_id": self.default_outstanding.id,
            }
        )
        self._set_journal_account(self.bank_account)
        self.assertEqual(method.outstanding_account_id, self.bank_account)
        self._set_journal_account(self.reconcile_account)
        self.assertEqual(method.outstanding_account_id, self.reconcile_account)

    def test_open_session_names_the_point_of_sale(self):
        self._set_journal_account(self.reconcile_account)
        method = self.env["pos.payment.method"].create(
            {
                "name": "Test Card",
                "journal_id": self.journal.id,
                "outstanding_account_id": self.default_outstanding.id,
            }
        )
        config = self.env["pos.config"].create({"name": "Test POS Open", "payment_method_ids": [(6, 0, method.ids)]})
        self.env["pos.session"].create({"config_id": config.id, "user_id": self.env.user.id})
        with self.assertRaises(UserError) as error:
            self._set_journal_account(self.bank_account)
        self.assertIn("Test POS Open", str(error.exception))
        self.assertEqual(method.outstanding_account_id, self.default_outstanding)
