from odoo import models
from odoo.exceptions import UserError


class AccountPaymentMethodLine(models.Model):
    _inherit = "account.payment.method.line"

    def write(self, vals):
        if "payment_account_id" not in vals:
            return super().write(vals)
        # sudo: accounting users configure journals without point of sale access
        PosPaymentMethod = self.env["pos.payment.method"].sudo()
        journals = self.journal_id.sudo().filtered(lambda j: j.type == "bank" and j.pos_payment_method_ids)
        previous = {journal: PosPaymentMethod._get_journal_bank_payment_account(journal) for journal in journals}
        res = super().write(vals)
        for journal in journals:
            bank_account = PosPaymentMethod._get_journal_bank_payment_account(journal)
            if bank_account:
                # The journal stopped reconciling: point of sale payments go straight to the bank
                methods = journal.pos_payment_method_ids.filtered(lambda pm: pm.outstanding_account_id != bank_account)
                account = bank_account
            else:
                # The journal reconciles again: follow its outstanding account
                accounts = journal.inbound_payment_method_line_ids.payment_account_id
                if not previous[journal] or len(accounts) != 1:
                    continue
                methods = journal.pos_payment_method_ids.filtered(
                    lambda pm, old=previous[journal]: pm.outstanding_account_id == old
                )
                account = accounts
            open_configs = methods.open_session_ids.config_id
            if open_configs:
                raise UserError(
                    self.env._(
                        "You cannot change the bank connection or the payment accounts of the journal %(journal)s while "
                        "these points of sale have an open session: %(configs)s. Close them and try again.",
                        journal=journal.name,
                        configs=", ".join(open_configs.mapped("name")),
                    )
                )
            methods.write({"outstanding_account_id": account.id})
        return res
