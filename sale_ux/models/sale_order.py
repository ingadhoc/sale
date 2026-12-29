##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from datetime import timedelta

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_is_zero


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def unlink(self):
        orders_with_invoices = self.filtered("invoice_ids")
        if orders_with_invoices:
            raise UserError(
                self.env._(
                    "You cannot delete this sales order because it has related invoices. "
                    "To preserve traceability, the record must remain archived or canceled."
                )
            )
        return super().unlink()

    internal_notes = fields.Html(groups="base.group_user")
    payment_term_id = fields.Many2one(
        tracking=True,
    )
    partner_invoice_id = fields.Many2one(
        tracking=True,
    )
    partner_shipping_id = fields.Many2one(
        tracking=True,
    )
    force_invoiced_status = fields.Selection(
        [("no", "Nothing to Invoice"), ("invoiced", "Fully Invoiced")],
        tracking=True,
        copy=False,
    )
    commercial_partner_id = fields.Many2one(
        "res.partner",
        string="Commercial Entity",
        related="partner_id.commercial_partner_id",
        store=True,
        compute_sudo=True,
    )
    partner_shipping_domain = fields.Json(
        compute="_compute_partner_shipping_domain",
        help="Domain applied to the delivery address field on the order form.",
    )
    amount_uninvoiced = fields.Monetary(
        string="Un-invoiced",
        compute="_compute_amount_uninvoiced",
        help="Uninvoiced amount, regardless of invoice policy.",
    )
    amount_to_invoice = fields.Monetary(
        help="Total amount available for invoicing according to the invoice policy for each sale order line."
        "Down payments are not included in this calculation."
    )

    @api.depends("commercial_partner_id", "company_id")
    def _compute_partner_shipping_domain(self):
        restrict = self.env["ir.config_parameter"].sudo().get_bool("sale_ux.restrict_shipping_address")
        for order in self:
            # the view domain replaces the one of the field, so check_company goes here
            domain = list(self.env["res.partner"]._check_company_domain(order.company_id))
            if restrict and order.commercial_partner_id:
                domain.append(("id", "child_of", order.commercial_partner_id.id))
            order.partner_shipping_domain = domain

    @api.depends("invoice_ids.state", "currency_id", "amount_total")
    def _compute_amount_uninvoiced(self):
        for order in self:
            if order.invoice_status == "invoiced" or order.state != "sale":
                order.amount_uninvoiced = 0.0
                continue
            invoices = order.invoice_ids.filtered(
                lambda x: x.state == "posted" or x.payment_state == "invoicing_legacy"
            )
            order.amount_uninvoiced = order.amount_total - invoices._get_sale_order_invoiced_amount(order)

    def _prepare_invoice(self):
        vals = super(SaleOrder, self)._prepare_invoice()
        propagate_internal_notes = self.env["ir.config_parameter"].sudo().get_bool("sale.propagate_internal_notes")
        propagate_note = self.env["ir.config_parameter"].sudo().get_bool("sale.propagate_note")
        if propagate_internal_notes and self.internal_notes:
            vals.update({"internal_notes": self.internal_notes})
        if "narration" in vals and not propagate_note:
            vals.pop("narration")
        company = (
            self.env.context.get("force_company", False)
            and self.env["res.company"].browse(self.env.context.get("force_company"))
            or self.env.company
        )
        if (
            not propagate_note
            and self.env["ir.config_parameter"].sudo().get_bool("account.use_invoice_terms")
            and company.invoice_terms
        ):
            vals["narration"] = company.invoice_terms
        return vals

    def _get_orders_blocking_cancel(self):
        """Orders whose invoices prevent cancellation, in one search for the whole recordset."""
        invoice_lines = self.sudo().env["account.move.line"].search([("sale_line_ids", "in", self.order_line.ids)])
        candidates = invoice_lines.move_id.filtered(
            lambda x: x.move_type in ("out_invoice", "out_refund") and x.state not in ["cancel", "draft"]
        )
        # read what the check needs up front, so filtering per order costs no extra query
        invoice_lines.sale_line_ids.fetch(["order_id"])
        candidates.fetch(["payment_state", "invoice_origin"])
        blocked = self.browse()
        for order in self:
            moves = invoice_lines.filtered(lambda line: order in line.sale_line_ids.order_id).move_id & candidates
            if moves and not order._invoices_allow_cancel(moves):
                blocked |= order
        return blocked

    def _invoices_allow_cancel(self, moves):
        self.ensure_one()
        # Check that all invoices are reversed and belong to this sale order
        invoices = moves.filtered(lambda m: m.move_type == "out_invoice")
        if not all(inv.payment_state == "reversed" and inv.invoice_origin == self.name for inv in invoices):
            return False
        # Check that all refunds are paid and belong to this sale order
        refunds = moves.filtered(lambda m: m.move_type == "out_refund")
        if not refunds:
            return False
        return all(ref.payment_state == "paid" and ref.invoice_origin == self.name for ref in refunds)

    def _check_cancel_allowed(self):
        """Raise if any order cannot be cancelled. Modules adding checks extend this."""
        blocked = self._get_orders_blocking_cancel()
        if blocked:
            raise UserError(
                _(
                    "Unable to cancel %s. You must first cancel related bills and pickings.",
                    ", ".join(blocked.mapped("display_name")),
                )
            )

    def action_cancel(self):
        # already cancelled orders are skipped: the standard mass cancel wizard passes the
        # whole selection through here, and some of them were cancelled by the old path
        self.filtered(lambda order: order.state != "cancel")._check_cancel_allowed()
        if any(order.locked for order in self):
            return self._action_cancel()
        else:
            return super().action_cancel()

    @api.constrains("force_invoiced_status")
    def check_force_invoiced_status(self):
        group = self.sudo().env.ref("base.group_system")
        for rec in self:
            if rec.force_invoiced_status and not self.env.user.has_group("base.group_system"):
                if group.privilege_id:
                    raise ValidationError(
                        _('Only users with "%s / %s" can Set Invoiced manually') % (group.privilege_id.name, group.name)
                    )
                else:
                    raise ValidationError(_('Only users with "%s" can Set Invoiced manually') % (group.name))

    # COMENTAMOS PARA FIX TICKET 68773. ToDo: Evaluar
    # def _get_forbidden_state_confirm(self):
    #     # This is because some reason the button are present when you
    #     # validate, this way the sale order only validate if the state are
    #     # 'draft' or 'sent'
    #     return super()._get_forbidden_state_confirm() | set({'sale'})

    def _get_update_prices_lines(self):
        lines = super()._get_update_prices_lines()
        lines_to_not_update_ids = self.env.context.get("lines_to_not_update_ids", [])
        return lines.filtered(lambda l: l.id not in lines_to_not_update_ids)

    def action_update_prices(self):
        """Odoo 20 recomputes prices only when the pricelist changes and dropped this button. We keep it
        (PO decision, task 76366) because in Argentina prices change daily with the exchange rate."""
        # avoiding execution for empty records
        if not self:
            return
        self.ensure_one()
        self._update_currency_from_pricelist()
        self._recompute_prices()
        if self.pricelist_id:
            message = _(
                "Product prices have been recomputed according to pricelist %s.",
                self.pricelist_id._get_html_link(),
            )
        else:
            message = _("Product prices have been recomputed.")
        self.message_post(body=message)

    def _update_currency_from_pricelist(self):
        """The order currency is recomputed only when the pricelist changes, not when the currency
        of that pricelist does, so a quotation keeps the old currency while showing the new one.
        Confirmed orders are left alone: they keep the currency they were sold in."""
        for order in self.filtered(lambda o: o.state in ("draft", "sent")):
            currency = order.pricelist_id.currency_id
            if currency and currency != order.currency_id:
                order.currency_id = currency

    def _create_invoices(self, final=False, grouped=False):
        invoices = super()._create_invoices(final=final, grouped=grouped)
        precision = self.env["decimal.precision"].precision_get("Product Unit")
        filtered_invoices = invoices.filtered(
            lambda i: (
                float_is_zero(i.amount_total, precision_digits=precision)
                and all([line.quantity <= 0.0 for line in i.invoice_line_ids])
            )
        )
        filtered_invoices.action_switch_move_type()
        filtered_invoices.mapped("invoice_line_ids").mapped(lambda line: line.write({"quantity": abs(line.quantity)}))
        return invoices

    def _get_invoiceable_lines(self, final=False):
        """Remove if user allow to remove all notes for invoiceable lines"""
        dont_send_notes_to_invoices = (
            self.env["ir.config_parameter"].sudo().get_bool("sale_ux.dont_send_notes_to_invoices")
        )
        res = super()._get_invoiceable_lines(final=final)
        if dont_send_notes_to_invoices:
            res -= res.filtered(lambda x: x.display_type == "line_note")

        return res

    def _prepare_analytic_account_data(self, prefix=None, plan_id=None):
        res = super()._prepare_analytic_account_data(prefix=prefix, plan_id=plan_id)
        if self.env["ir.config_parameter"].sudo().get_bool("sale_ux.analytic_account_without_company"):
            res["company_id"] = False
        return res

    def _cron_clean_old_quotations(self, website=None):
        cancel_old_quotations = self.env["ir.config_parameter"].sudo().get_bool("sale_ux.cancel_old_quotations")
        if cancel_old_quotations or website:
            today = fields.Date.today()
            days_to_keep = self.env["ir.config_parameter"].sudo().get_int("sale_ux.days_to_keep_quotations", 30)
            oldest_date = today - timedelta(days=days_to_keep)
            domain = [
                ("state", "in", ["draft", "sent"]),
                ("date_order", "<", oldest_date),
            ]
            if cancel_old_quotations and self.env.context.get("website_installed") and not website:
                # s.o que no tienen website
                domain = domain + [("website_id", "=", False)]
            elif not cancel_old_quotations and website:
                domain = domain + [("website_id", "!=", False)]
            quotations_to_cancel = self.env["sale.order"].search(domain)
            for quotation in quotations_to_cancel:
                quotation._action_cancel()
                quotation.message_post(body=_("This quotation has been automatically canceled due to its expiration."))

    @api.constrains("pricelist_id")
    def _check_changes_locked_orders(self):
        for rec in self.filtered(lambda x: x.state == "done"):
            raise ValidationError(_("You cannot modify already locked orders."))

    def get_update_included_pdf_params(self):
        result = super().get_update_included_pdf_params()
        auto_select_enabled = self.env["ir.config_parameter"].sudo().get_bool("sale_ux.auto_select_all_documents")
        if not auto_select_enabled:
            return result

        if self.available_quotation_document_ids and not self.quotation_document_ids:
            self.quotation_document_ids = self.available_quotation_document_ids
            selected_headers = self.quotation_document_ids.filtered(lambda d: d.document_type == "header")
            selected_footers = self.quotation_document_ids.filtered(lambda d: d.document_type == "footer")

            for header in result.get("headers", {}).get("files", []):
                if any(h.id == header["id"] for h in selected_headers):
                    header["is_selected"] = True

            for footer in result.get("footers", {}).get("files", []):
                if any(f.id == footer["id"] for f in selected_footers):
                    footer["is_selected"] = True

        for line in self.order_line:
            if line.available_product_document_ids and not line.product_document_ids:
                line.product_document_ids = line.available_product_document_ids

        for line_data in result.get("lines", []):
            line = self.order_line.filtered(lambda l: l.id == line_data["id"])
            if line and line.product_document_ids:
                for doc in line_data.get("files", []):
                    if any(d.id == doc["id"] for d in line.product_document_ids):
                        doc["is_selected"] = True

        return result

    def copy(self, default=None):
        default = dict(default or {})
        new_orders = super().copy(default)
        bodies = {}
        for old_order, new_order in zip(self, new_orders):
            bodies[new_order.id] = (
                "" if not old_order else _("This sale order was duplicated from %s", old_order._get_html_link())
            )
        new_orders._message_log_batch(bodies=bodies)
        for line_to_clean in new_orders.mapped("order_line").filtered(lambda x: False in x.mapped("tax_ids.active")):
            line_to_clean.tax_ids = [
                Command.unlink(x.id) for x in line_to_clean.tax_ids.filtered(lambda x: not x.active)
            ]
        return new_orders

    @api.depends("force_invoiced_status")
    def _compute_amount_to_invoice(self):
        remaining = self - self.filtered("force_invoiced_status")
        (self - remaining).amount_to_invoice = 0.0
        super(SaleOrder, remaining)._compute_amount_to_invoice()

    def lock_sale_order(self):
        self.ensure_one()
        return self.locked

    def _get_protected_fields(self):
        """Give the fields that should not be modified on a SO.
        :returns: list of field names
        :rtype: list
        """
        return ["partner_id", "partner_invoice_id", "partner_shipping_id", "pricelist_id"]

    def write(self, vals):
        # Lines created directly (down payments, delivery costs, extra moves) are still allowed.
        if any(command[0] == Command.CREATE for command in vals.get("order_line", [])) and any(self.mapped("locked")):
            raise UserError(_("You cannot add lines to blocked sale orders."))
        # Prevent writing on locked SOs.
        protected_fields = self._get_protected_fields()
        if any(order.lock_sale_order() for order in self) and any(f in vals for f in protected_fields):
            protected_fields_modified = list(set(protected_fields) & set(vals.keys()))
            fields = (
                self.env["ir.model.fields"]
                .sudo()
                .search([("name", "in", protected_fields_modified), ("model", "=", self._name)])
            )
            if fields:
                raise UserError(
                    _(
                        "It is forbidden to modify the following fields in a locked order:\n%s",
                        "\n".join(fields.mapped("field_description")),
                    )
                )
        return super().write(vals)

    def _get_product_catalog_order_data(self, products, **kwargs):
        """Override to use packaging UoM when only_packagings is set"""
        res = super()._get_product_catalog_order_data(products, **kwargs)
        for product in products:
            if product.product_tmpl_id.only_packagings and product.uom_ids:
                res[product.id]["uomDisplayName"] = product.uom_ids[0].display_name
        return res

    def _get_order_lines_to_report(self):
        """Unsold lines are internal information: they show up neither on the printed
        quotation nor on the portal. This hook feeds both."""
        return super()._get_order_lines_to_report().filtered("is_sold")
