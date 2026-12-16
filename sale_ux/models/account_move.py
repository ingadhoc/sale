##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo import api, models


class AccountMove(models.Model):
    _inherit = "account.move"

    def _get_move_lines_to_report(self):
        """The lines of a customer document carry the setting that prints only the description.

        Set here and not with a `t-set` on the template: the localizations rebuild the cell
        from `line.label` and a module that wraps a block would leave the variable out of
        the scope of the lines.
        """
        lines = super()._get_move_lines_to_report()
        if not self.is_sale_document():
            return lines
        only_description = self.env["ir.config_parameter"].sudo().get_bool("sale_ux.print_only_description")
        return lines.with_context(print_only_description=only_description)

    @api.depends("move_type", "partner_id", "partner_id.lang", "company_id")
    def _compute_narration(self):
        """Override para respetar el parámetro propagate_note desde sale orders"""
        propagate_note = self.env["ir.config_parameter"].sudo().get_bool("sale.propagate_note")

        # Si propagate_note está activado y la factura viene de una SO, no tocar la narración
        if propagate_note:
            invoices_from_so = self.filtered(lambda m: m.invoice_origin)
            invoices_to_compute = self - invoices_from_so
        else:
            invoices_to_compute = self

        # Aplicar la lógica original solo a facturas que no vienen de SO o cuando propagate_note=False
        if invoices_to_compute:
            super(AccountMove, invoices_to_compute)._compute_narration()
