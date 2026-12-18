##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo import api, models


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    # The depends of the core compute are repeated here: Odoo reads them from the
    # method of the final class, so the override has to carry them again
    @api.depends_context("display_default_code", "print_only_description")
    @api.depends("product_id", "name")
    def _compute_label(self):
        super()._compute_label()
        if not self.env.context.get("print_only_description"):
            return
        for line in self:
            if line.product_id and line.name and not line._is_rental_line():
                line.label = line.name

    def _is_rental_line(self):
        """An invoiced rental line stays out of the setting, like its sale line."""
        return any(sale_line._is_rental_line() for sale_line in self.sale_line_ids)
