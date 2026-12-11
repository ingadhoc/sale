from odoo import api, fields, models


class PosPaymentMethod(models.Model):
    _inherit = "pos.payment.method"

    split_transactions = fields.Boolean(default=True)

    @api.model
    def _get_journal_bank_payment_account(self, journal):
        """Return the bank account when the journal books its incoming payments straight to it (no reconciliation)."""
        accounts = journal.inbound_payment_method_line_ids.payment_account_id
        if journal.type == "bank" and accounts and accounts == journal.default_account_id:
            return accounts
        return self.env["account.account"]

    @api.model
    def _get_default_outstanding_account(self, company):
        # Same default the point of sale uses for bank journals
        chart_template = self.with_context(allowed_company_ids=company.root_id.ids).env["account.chart.template"]
        return (
            chart_template.ref("account_journal_payment_debit_account_id", raise_if_not_found=False)
            or company.transfer_account_id
        )

    @api.onchange("journal_id")
    def _onchange_journal_id(self):
        res = super()._onchange_journal_id()
        for pm in self:
            bank_account = pm._get_journal_bank_payment_account(pm.journal_id)
            if bank_account:
                pm.outstanding_account_id = bank_account
        return res

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            journal = self.env["account.journal"].browse(vals.get("journal_id"))
            bank_account = self._get_journal_bank_payment_account(journal)
            if not bank_account:
                continue
            # Only replace the default, e.g. on the "Card" method the point of sale creates on its own
            default_account = self._get_default_outstanding_account(journal.company_id or self.env.company)
            if vals.get("outstanding_account_id") in (False, None, default_account.id):
                vals["outstanding_account_id"] = bank_account.id
        return super().create(vals_list)
