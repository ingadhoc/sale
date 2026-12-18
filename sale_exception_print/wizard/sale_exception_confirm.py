##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo import models


class SaleExceptionConfirm(models.TransientModel):
    _inherit = "sale.exception.confirm"

    def action_confirm(self):
        if self.ignore and self.env.context.get("print_exceptions", False):
            # Ignoring from the print popup ignores every exception of the
            # order: nothing blocks it afterwards, neither printing nor
            # confirming.
            self.related_model_id.action_ignore_exceptions()
            # Cleared so that super() does not confirm the order as well
            self.ignore = False
        return super().action_confirm()
