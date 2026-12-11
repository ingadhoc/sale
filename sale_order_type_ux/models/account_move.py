##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo import models


class AccountMove(models.Model):
    _inherit = "account.move"

    def _sale_order_type_ux_redetect_fiscal_position(self):
        """Redetect the fiscal position of the invoices that the order type moved to
        another company.

<<<<<<< b1d42e4d53b44d6afe514ca9815947460bddd7ff
        ``_prepare_invoice`` only overrides ``company_id``, and the rest of the values it
        returns —the fiscal position and the taxes on each line— were computed for the
        company that sells. Given explicitly on create, no compute replaces them, so the
        invoice is born in the branch carrying the parent's taxes.
||||||| d30005bbb35cbdf893c2c8fef358ea6db188c2c5
    @api.onchange("journal_id")
    def _onchange_journal(self):
        if self.journal_id and self.journal_id.currency_id:
            new_currency = self.journal_id.currency_id
            if new_currency != self.currency_id:
                self.currency_id = new_currency
        if self.state == "draft" and self._get_last_sequence() and self.name and self.name != "/":
            self.name = "/"
=======
    @api.onchange("journal_id")
    def _onchange_journal(self):
        if self.journal_id and self.journal_id.currency_id:
            new_currency = self.journal_id.currency_id
            if new_currency != self.currency_id:
                self.currency_id = new_currency
        # company_id can still be empty here because _compute_sale_type_id calls this
        # method while company_id is being computed, and the sequence lookup needs the
        # company to resolve the fiscal year of a journal numbered by year range.
        if self.company_id and self.state == "draft" and self._get_last_sequence() and self.name and self.name != "/":
            self.name = "/"
>>>>>>> d6f0bc29e64e4a47190e73684b5dcb42fd625203

        Same two steps as the change company wizard of ``account_multicompany_ux``: the
        write recomputes the fiscal position but not the taxes, so the taxes are updated
        with the method behind the "Update Taxes" button, and only when the position
        actually changed, because it recomputes them from the product and discards the
        ones set by hand.

        An order type that already has a fiscal position is left alone: it was chosen by
        hand for that circuit, and the redetection only finds the auto applied ones.
        """
        for move in self:
            orders = move.invoice_line_ids.sale_line_ids.order_id
            if not orders or move.company_id in orders.company_id:
                continue
            if orders.type_id.fiscal_position_id:
                continue
            old_fiscal_position = move.fiscal_position_id
            move.with_company(move.company_id)._compute_fiscal_position_id()
            if move.state == "draft" and move.fiscal_position_id != old_fiscal_position:
                move.action_update_fpos_values()
