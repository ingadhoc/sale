##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from datetime import date

import odoo.tests.common as common


class TestAccountMoveSequence(common.TransactionCase):
    def setUp(self):
        super().setUp()
        self.company = self.env.company
        self.company.write({"fiscalyear_last_day": 30, "fiscalyear_last_month": "6"})
        self.journal = self.env["account.journal"].create(
            {
                "name": "Test Sale Year Range",
                "code": "TSYR",
                "type": "sale",
                "company_id": self.company.id,
            }
        )
        self.move_date = date(2026, 9, 1)
        # Reference move so the journal is deduced as numbered by fiscal year range
        self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "journal_id": self.journal.id,
                "date": self.move_date,
                "name": "TSYR/26-27/0001",
            }
        )

    def _new_move(self, company_id):
        return self.env["account.move"].new(
            {
                "move_type": "out_invoice",
                "journal_id": self.journal.id,
                "date": self.move_date,
                "company_id": company_id,
                "name": "TSYR/26-27/0002",
            }
        )

    def test_onchange_journal_resets_name(self):
        move = self._new_move(self.company.id)
        move._onchange_journal()
        self.assertEqual(move.name, "/")

    def test_onchange_journal_without_company(self):
        """_compute_sale_type_id calls this while company_id is being computed."""
        move = self._new_move(False)
        self.assertFalse(move.company_id)
        move._onchange_journal()
        self.assertEqual(move.name, "TSYR/26-27/0002")
