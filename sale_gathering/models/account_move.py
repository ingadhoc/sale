from odoo import fields, models


class AccountMove(models.Model):
    _inherit = "account.move"

    def _prepare_product_base_line_for_taxes_computation(self, product_line):
        # the gathering exchange deducts the down payment by total, with the tax included in it
        results = super()._prepare_product_base_line_for_taxes_computation(product_line)
        if product_line.gathering_tax_included:
            results["special_mode"] = "total_included"
        return results

    def action_post(self):
        down_payment_lines = self.line_ids.filtered(
            lambda line: line.is_downpayment and line.sale_line_ids.order_id.is_gathering
        )

        sale_lines_data = []
        for move_line in down_payment_lines:
            for sale_line in move_line.sale_line_ids:
                sale_lines_data.append((sale_line, sale_line.tax_ids.ids, sale_line.price_unit))

        res = super().action_post()

        for sale_line, tax_ids, price_unit in sale_lines_data:
            sale_line.write(
                {
                    "tax_ids": [(6, 0, tax_ids)],
                    "price_unit": price_unit,
                }
            )
        return res

    def _post(self, soft=True):
        # Odoo only auto-reconciles when credit note is posted after invoice, not vice versa

        reversed_entries = {}
        # Temporarily unlink reversed_entry_id to avoid validation error when posting invoices with afip connecting journal
        # as the reversed entry is still in draft state and l10n_latam_document_number is not set yet, this leads to a validation error.
        for move in self.filtered(lambda m: m.reversed_entry_id and m.reversed_entry_id.state == "draft"):
            reversed_entries[move] = move.reversed_entry_id
            move.reversed_entry_id = False
        result = super()._post(soft=soft)

        for move, rev in reversed_entries.items():
            move.reversed_entry_id = rev

        for move in self.filtered(lambda m: m.state == "posted" and m.move_type == "out_invoice"):
            is_gathering_sale = any(
                line.sale_line_ids.order_id.is_gathering for line in move.invoice_line_ids if line.sale_line_ids
            )
            if not is_gathering_sale:
                continue
            credit_notes = self.env["account.move"].search(
                [("reversed_entry_id", "=", move.id), ("state", "=", "posted"), ("move_type", "=", "out_refund")],
                limit=1,
            )
            if credit_notes:
                # `_reconcile_reversed_moves` is gone in 20: `_post` reconciles the reversal inline,
                # with the same grouping replayed here
                lines = (move.line_ids + credit_notes.line_ids).filtered(
                    lambda line: not line.reconciled and line.is_account_reconcile
                )
                self.env["account.move.line"]._reconcile_plan(
                    list(lines.grouped(lambda line: (line.account_id, line.currency_id, line.tax_line_id)).values())
                )
        return result


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    gathering_tax_included = fields.Boolean(
        copy=False,
        help="Gathering exchange line whose amount already includes taxes, so the tax is computed"
        " as included and the down payment is given back at the rate it was collected at.",
    )
