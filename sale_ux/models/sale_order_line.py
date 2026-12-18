##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import float_round
from odoo.tools.float_utils import float_compare, float_is_zero

PRICE_IN_PRODUCT_UOM_PARAM = "sale_ux.report_in_product_uom"
SKIP_ROUNDING_CONTEXT = "skip_price_unit_product_uom_rounding"


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    date_order = fields.Datetime("Order Date", related="order_id.date_order")

    team_id = fields.Many2one("crm.team", string="Sales Team", related="order_id.team_id")

    price_unit_product_uom = fields.Float(
        string="Price per Product Unit",
        compute="_compute_price_unit_product_uom",
        readonly=False,
        # Same as purchase.order.line.price_unit_product_uom in core: only the decimals the value
        # has are shown, which priced per product unit are those of any other price
        min_display_digits="Product Price",
        help="Unit price in the unit of the product, for instance per kg on a line sold by "
        "packaging, with the same tax criteria as the printed quotation. If you change it, the "
        "unit price of the line is recomputed.",
    )
    price_unit_product_uom_editable = fields.Boolean(compute="_compute_price_unit_product_uom_editable")

    is_sold = fields.Boolean(
        string="Sold",
        default=True,
        copy=False,
        help="Uncheck to record that the customer did not buy this line. The whole quantity moves to "
        "'Unsold Quantity' and the line is neither delivered nor invoiced.",
    )

    lost_qty = fields.Float(
        string="Unsold Quantity",
        digits="Product Unit of Measure",
        copy=False,
        help="Quantity quoted to the customer but not sold, in the unit of measure of the line.",
    )

    lost_reason_id = fields.Many2one(
        "sale.order.line.lost.reason",
        string="Unsold Reason",
        ondelete="restrict",
        copy=False,
    )

    lost_amount = fields.Monetary(
        string="Unsold Amount",
        compute="_compute_lost_amount",
        store=True,
        currency_field="currency_id",
    )

    lost_qty_enabled = fields.Boolean(compute="_compute_lost_qty_enabled")

    quoted_qty = fields.Float(
        string="Quoted Quantity",
        digits="Product Unit of Measure",
        compute="_compute_quoted_qty",
        help="Quantity quoted to the customer: the ordered quantity plus the unsold one. "
        "It is what the two columns share out while the quotation is edited.",
    )

    def _compute_lost_qty_enabled(self):
        # only here to switch view elements: "groups" cannot express an AND of two groups
        self.lost_qty_enabled = self.env.user.has_group("sale_ux.group_lost_qty")

    def _compute_quoted_qty(self):
        # no depends on purpose: the client sends the quoted total back on every onchange, and
        # that is the only value that says how much there was to share out before the edit
        for line in self:
            line.quoted_qty = line.product_uom_qty + line.lost_qty

    @api.depends("lost_qty", "price_unit", "discount")
    def _compute_lost_amount(self):
        for line in self:
            line.lost_amount = line.price_unit * line.lost_qty * (1 - (line.discount or 0.0) / 100.0)

    @api.constrains("lost_qty", "lost_reason_id")
    def _check_lost_reason(self):
        precision = self.env["decimal.precision"].precision_get("Product Unit of Measure")
        for line in self:
            if float_compare(line.lost_qty, 0.0, precision_digits=precision) > 0 and not line.lost_reason_id:
                raise ValidationError(
                    _('You must set an unsold reason for line "%s", which has an unsold quantity.', line.name)
                )

    def _balance_lost_qty_vals(self, vals):
        """Keep the quoted total (ordered + unsold) when only one of the two sides is written.

        The onchanges below do this for the form and the list; this does it for every other
        path (an import, the API), where no onchange runs. When both sides come together they
        were already shared out by the onchange, so they are written as they are.
        """
        self.ensure_one()
        precision = self.env["decimal.precision"].precision_get("Product Unit of Measure")
        line_vals = dict(vals)
        quoted_qty = self.product_uom_qty + self.lost_qty
        if "lost_qty" in vals:
            if "product_uom_qty" not in vals:
                line_vals["product_uom_qty"] = max(quoted_qty - vals["lost_qty"], 0.0)
            if float_is_zero(vals["lost_qty"], precision_digits=precision):
                line_vals.setdefault("lost_reason_id", False)
            line_vals.setdefault("is_sold", not float_is_zero(line_vals["product_uom_qty"], precision_digits=precision))
        elif "product_uom_qty" not in vals:
            if vals["is_sold"]:
                line_vals["product_uom_qty"] = quoted_qty
                line_vals["lost_qty"] = 0.0
                line_vals.setdefault("lost_reason_id", False)
            else:
                line_vals["lost_qty"] = quoted_qty
                line_vals["product_uom_qty"] = 0.0
        return line_vals

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._round_price_unit_product_uom()
        return lines

    def write(self, vals):
        precision = self.env["decimal.precision"].precision_get("Product Unit of Measure")
        if self.env.context.get("skip_lost_qty_balance"):
            res = super().write(vals)
        elif "is_sold" in vals or "lost_qty" in vals:
            for line in self:
                super(SaleOrderLine, line).write(line._balance_lost_qty_vals(vals))
            res = True
        elif (
            "product_uom_qty" in vals
            and not float_is_zero(vals["product_uom_qty"], precision_digits=precision)
            and (unsold := self.filtered(lambda line: not line.is_sold))
        ):
            # otherwise it is delivered and invoiced but left out of the printed quotation and the portal
            super(SaleOrderLine, unsold).write({**vals, "is_sold": True})
            rest = self - unsold
            res = super(SaleOrderLine, rest).write(vals) if rest else True
        else:
            res = super().write(vals)
        if not self.env.context.get(SKIP_ROUNDING_CONTEXT) and (
            {"price_unit", "product_id", "product_uom_id"} & vals.keys()
        ):
            self._round_price_unit_product_uom()
        return res

    @api.onchange("product_uom_qty")
    def _onchange_product_uom_qty_quoted(self):
        """Changing the ordered quantity moves the quoted total with it, and an unsold line
        that gets a quantity again is sold."""
        precision = self.env["decimal.precision"].precision_get("Product Unit of Measure")
        for line in self:
            line.quoted_qty = line.product_uom_qty + line.lost_qty
            if not line.is_sold and not float_is_zero(line.product_uom_qty, precision_digits=precision):
                line.is_sold = True

    @api.onchange("is_sold")
    def _onchange_is_sold(self):
        """Move the whole quantity to (or back from) the unsold column.

        It only acts when the two controls disagree, because every onchange that leaves
        'is_sold' changed runs this one again and would otherwise undo a partial loss.
        """
        precision = self.env["decimal.precision"].precision_get("Product Unit of Measure")
        for line in self:
            line_is_empty = float_is_zero(line.product_uom_qty, precision_digits=precision)
            if line.is_sold and line_is_empty:
                line.product_uom_qty += line.lost_qty
                line.lost_qty = 0.0
                line.lost_reason_id = False
            elif not line.is_sold and not line_is_empty:
                line.lost_qty += line.product_uom_qty
                line.product_uom_qty = 0.0

    @api.onchange("lost_qty")
    def _onchange_lost_qty(self):
        """A partial loss is taken out of the ordered quantity, which never goes negative.

        What is shared out is the quoted total, so that editing the unsold quantity several
        times, or editing the ordered one first, keeps giving the same result. A line that is
        still new has no saved values to fall back on, which is why the total is a field of
        its own and not the saved quantity.
        """
        precision = self.env["decimal.precision"].precision_get("Product Unit of Measure")
        for line in self:
            line.product_uom_qty = max(line.quoted_qty - line.lost_qty, 0.0)
            if float_is_zero(line.lost_qty, precision_digits=precision):
                line.lost_reason_id = False
            # keep both controls coherent: nothing left to deliver means the line is not sold
            line.is_sold = not float_is_zero(line.product_uom_qty, precision_digits=precision)

    @api.depends("order_id.force_invoiced_status")
    def _compute_invoice_status(self):
        """
        Sobreescribimos directamente el invoice status y no el qty_to_invoice
        ya que no nos importa tipo de producto y lo hace mas facil.
        Ademas no molesta dependencias con otros modulos que ya sobreescribian
        _get_to_invoice_qty
        """
        super()._compute_invoice_status()
        for line in self:
            # solo seteamos facturado si en sale o done
            if line.order_id.state not in ["sale", "done"]:
                continue
            if line.order_id.force_invoiced_status:
                line.invoice_status = line.order_id.force_invoiced_status

    def action_sale_history(self):
        self.ensure_one()
        action = self.env["ir.actions.actions"]._for_xml_id("sale_ux.action_sale_order_line_usability_tree")
        action["domain"] = [("state", "in", ["sale", "done"]), ("product_id", "=", self.product_id.id)]
        action["display_name"] = _("Sale History for %s", self.product_id.display_name)
        action["context"] = {
            "search_default_order_partner_id": self.order_partner_id.parent_id.id or self.order_partner_id.id,
            "search_default_partner_id": 1,
        }
        return action

    def _get_protected_fields(self):
        return super()._get_protected_fields() + ["discount"]

    def _compute_discount(self):
        if "discount1" in self._fields:
            return super()._compute_discount()
        lines = self.filtered(
            lambda x: x.order_id.state == "sale"
            and not (x.order_id.pricelist_id and x.pricelist_item_id._show_discount())
        )
        super(SaleOrderLine, self - lines)._compute_discount()

    def _compute_product_uom_id(self):
        """Override to respect only_packagings configuration"""
        for line in self:
            if line.product_id.product_tmpl_id.only_packagings and line.product_id.uom_ids:
                if line.product_uom_id and line.product_uom_id in line.product_id.uom_ids:
                    continue
                line.product_uom_id = line.product_id.uom_ids[0]
            else:
                super()._compute_product_uom_id()

    @api.depends("product_template_id.only_packagings")
    def _compute_allowed_uom_ids(self):
        lines = self.filtered(lambda x: x.product_id.product_tmpl_id.only_packagings)
        for line in lines:
            line.allowed_uom_ids = line.product_id.uom_ids
        super(SaleOrderLine, self - lines)._compute_allowed_uom_ids()

    def _get_product_catalog_lines_data(self, parent_record, **kwargs):
        res = super()._get_product_catalog_lines_data(parent_record, **kwargs)
        if (
            len(self) == 1
            and self.product_id.product_tmpl_id.only_packagings
            and self.product_uom_id in self.product_id.uom_ids
        ):
            res["uomDisplayName"] = self.product_uom_id.display_name
        return res

    @api.depends("invoice_lines.amount_currency")
    def _compute_qty_invoiced(self):
        super()._compute_qty_invoiced()
        # Odoo sums the company-currency balance, which does not net to zero when the down payment
        # was invoiced and deducted at different rates: check it in the order currency instead.
        for line in self.filtered("is_downpayment"):
            amount = 0.0
            for invoice_line in line._get_invoice_lines():
                move = invoice_line.move_id
                if move.state == "cancel" and move.payment_state != "invoicing_legacy":
                    continue
                amount += invoice_line.currency_id._convert(
                    invoice_line.amount_currency,
                    line.currency_id,
                    invoice_line.company_id,
                    move.invoice_date or move.date or fields.Date.context_today(line),
                )
            line.qty_invoiced = 0 if line.currency_id.is_zero(amount) else 1

    def _get_downpayment_line_price_unit(self, invoices):
        """Core sums the down payment invoice lines without converting currencies.

        Needed when the down payment invoice currency differs from the order one
        (account_invoice_move_currency).
        """
        total = super()._get_downpayment_line_price_unit(invoices)
        for line in self.invoice_lines:
            if line.move_id.state != "posted" or line.move_id in invoices:
                continue
            if line.currency_id and self.currency_id and line.currency_id != self.currency_id:
                sign = 1 if line.move_id.move_type == "out_invoice" else -1
                converted_price_unit = line.currency_id._convert(
                    line.price_unit,
                    self.currency_id,
                    line.company_id,
                    line.move_id.invoice_date or line.move_id.date or fields.Date.context_today(self),
                )
                total += sign * (converted_price_unit - line.price_unit)
        return total

    @api.model
    def _price_in_product_uom(self):
        """Whether lines sold in another unit are priced per product unit."""
        return self.env["ir.config_parameter"].sudo().get_bool(PRICE_IN_PRODUCT_UOM_PARAM)

    def _get_report_price_unit(self, price=None):
        """Unit price shown on customer documents, in the line UoM. Hook for localizations;
        `price` evaluates it on a price other than the one of the line."""
        self.ensure_one()
        return self.price_unit if price is None else price

    def _get_price_unit_from_report_price(self, report_price):
        """Inverse of _get_report_price_unit, both in the line UoM.

        The report price is affine on the unit price, whatever the taxes do with it, so two
        probes are enough and a localization only has to implement the direct hook.
        """
        self.ensure_one()
        base = self._get_report_price_unit(price=0.0)
        slope = self._get_report_price_unit(price=1.0) - base
        if not slope:
            return report_price
        return (report_price - base) / slope

    def _get_report_product_uom(self):
        """Product UoM when the line is sold in another UoM of the same reference (e.g. a
        packaging), so prices can also be expressed per product unit. False otherwise.
        """
        self.ensure_one()
        product_uom = self.product_id.uom_id
        line_uom = self.product_uom_id
        if (
            self.display_type
            or not product_uom
            or not line_uom
            or line_uom == product_uom
            or not line_uom._has_common_reference(product_uom)
        ):
            return False
        return product_uom

    @api.model
    def _get_product_uom_price_digits(self):
        """Decimals of the price per product unit.

        Priced per product unit, that price is the one agreed with the customer and needs no more
        decimals than any other price. Otherwise it comes from a conversion that rarely divides
        evenly, and the extra decimals are what makes quantity x unit price match the subtotal.
        """
        price_digits = self.env["decimal.precision"].precision_get("Product Price")
        return price_digits if self._price_in_product_uom() else max(price_digits, 4)

    def _get_product_uom_price(self, product_uom):
        """Price of the line per product unit, with the tax criteria of the printed document."""
        self.ensure_one()
        return float_round(
            self.product_uom_id._compute_price(self._get_report_price_unit(), product_uom),
            precision_digits=self._get_product_uom_price_digits(),
        )

    def _get_price_unit_from_product_uom_price(self, product_uom_price, product_uom):
        """Unit price of the line, in the unit of the line, for a price per product unit."""
        self.ensure_one()
        report_price = product_uom._compute_price(product_uom_price, self.product_uom_id)
        price_unit = self._get_price_unit_from_report_price(report_price)
        if self._price_in_product_uom():
            # Rounding here is what would bring the extra decimals back
            return price_unit
        return float_round(price_unit, precision_digits=self.env["decimal.precision"].precision_get("Product Price"))

    def _rounded_price_unit(self):
        """Unit price of the line brought onto a whole price per product unit, so the price and
        the quantity of the printed document multiply into the subtotal. The unit price as it is
        when the line is not priced per product unit.
        """
        self.ensure_one()
        product_uom = self._price_in_product_uom() and self._get_report_product_uom()
        if not product_uom:
            return self.price_unit
        return self._get_price_unit_from_product_uom_price(self._get_product_uom_price(product_uom), product_uom)

    def _round_price_unit_product_uom(self):
        """Apply the rounding to prices that did not come from the pricelist, such as an imported
        order or a price written over the API."""
        for line in self:
            price_unit = line._rounded_price_unit()
            if price_unit == line.price_unit:
                continue
            vals = {"price_unit": price_unit}
            currency = line.currency_id or line.company_id.currency_id or self.env.company.currency_id
            if not currency.compare_amounts(line.technical_price_unit, line.price_unit):
                # A price of the pricelist stays one: core tells a manual price apart by comparing
                # the two, and goes on recomputing the line only while they agree
                vals["technical_price_unit"] = price_unit
            line.with_context(**{SKIP_ROUNDING_CONTEXT: True}).write(vals)

    @api.model
    def _round_open_quotations_price_unit_product_uom(self):
        """Bring the quotations still open onto a whole price per product unit. A quotation
        entered before the setting rounded it keeps a unit price the rounded price per product
        unit no longer multiplies into, so the printed document does not add up to the subtotal.
        A confirmed order is left alone: its price is the one agreed with the customer."""
        if not self._price_in_product_uom():
            return
        self.search(
            [("state", "in", ("draft", "sent")), ("display_type", "=", False), ("qty_invoiced", "<=", 0)]
        )._round_price_unit_product_uom()

    def _reset_price_unit(self):
        """The price of the pricelist is rounded per product unit before it reaches the line: the
        rule rounds the price of the packaging, and the division to the product unit undoes it."""
        super()._reset_price_unit()
        price_unit = self._rounded_price_unit()
        if price_unit != self.price_unit:
            # technical_price_unit too, so the price goes on being one of the pricelist for core
            self.update({"price_unit": price_unit, "technical_price_unit": price_unit})

    @api.depends("price_unit", "product_uom_id", "product_id.uom_id", "qty_invoiced")
    def _compute_price_unit_product_uom(self):
        for line in self:
            product_uom = line._get_report_product_uom()
            line.price_unit_product_uom = line._get_product_uom_price(product_uom) if product_uom else 0.0

    # Own compute: the form always reads it, and the price may need taxes computed
    @api.depends("display_type", "product_uom_id", "product_id.uom_id", "qty_invoiced")
    def _compute_price_unit_product_uom_editable(self):
        for line in self:
            # A price of zero is a valid price, so what tells the column apart is the UoM
            line.price_unit_product_uom_editable = bool(line._get_report_product_uom()) and line.qty_invoiced <= 0

    @api.onchange("price_unit_product_uom")
    def _onchange_price_unit_product_uom(self):
        """Onchange and not inverse: the field is not stored, so an inverse would only run on
        save and the salesperson would not see the new unit price."""
        for line in self:
            product_uom = line._get_report_product_uom()
            if not product_uom:
                continue
            # technical_price_unit is left alone, so the line keeps a manual price
            line.price_unit = line._get_price_unit_from_product_uom_price(line.price_unit_product_uom, product_uom)

    @api.onchange("price_unit")
    def _onchange_price_unit(self):
        """So a price typed by hand lands on the rounding while the salesperson is on the line."""
        for line in self:
            line.price_unit = line._rounded_price_unit()

    def _invoice_qty_in_product_uom(self, qty, product_uom):
        """Quantity in the unit of the product, when it converts into the decimals an invoice
        line states a quantity with. False when it does not: rounded there, the invoice would no
        longer add up to the order and the order would keep a fraction left to invoice."""
        self.ensure_one()
        product_qty = self.product_uom_id._compute_quantity(qty, product_uom, round=False)
        digits = self.env["decimal.precision"].precision_get("Product Unit")
        if float_compare(product_qty, float_round(product_qty, precision_digits=digits), precision_digits=digits + 4):
            return False
        return product_qty

    def _prepare_invoice_line(self, **optional_values):
        """Invoice in the unit of the product, so the invoice states the same price per product
        unit as the order and the two documents add up to the same amounts."""
        vals = super()._prepare_invoice_line(**optional_values)
        product_uom = not self.is_downpayment and self._price_in_product_uom() and self._get_report_product_uom()
        if not product_uom or vals.get("display_type") != "product":
            return vals
        quantity = self._invoice_qty_in_product_uom(vals["quantity"], product_uom)
        if quantity is False:
            return vals
        vals.update(
            {
                "product_uom_id": product_uom.id,
                "quantity": quantity,
                # From the price of the line and not from the report price: the invoice line
                # carries the taxes of the order line and would charge them a second time
                "price_unit": self.product_uom_id._compute_price(self.price_unit, product_uom),
            }
        )
        return vals

    def _print_only_description(self):
        """Whether the document being printed shows only the description of this line.

        The flag travels in the context, put there by `_get_order_lines_to_report`.
        """
        return self.env.context.get("print_only_description", False) and not self._is_rental_line()

    def _is_rental_line(self):
        """Rental lines stay out of the setting.

        Odoo writes the rented period in their description ("1 Week"), so printing only the
        description would hide what the customer is renting. An order can mix rental lines
        with ordinary ones, so this is decided line by line. `is_rental` comes from
        `sale_renting`, which this module does not depend on.
        """
        if "is_rental" not in self._fields:
            return False
        return any(self.mapped("is_rental"))

    # The depends of the core compute are repeated here: Odoo reads them from the
    # method of the final class, so the override has to carry them again
    @api.depends_context("print_only_description")
    @api.depends("product_id", "name", "order_id.partner_id")
    def _compute_label(self):
        super()._compute_label()
        if not self.env.context.get("print_only_description"):
            return
        for line in self:
            if line.product_id and line.name and line._print_only_description():
                line.label = line.name

    def _get_report_product_uom_values(self):
        """Quantity and unit price in the product UoM for customer documents.

        Only when the setting is enabled and the line is sold in another UoM of the same
        reference (e.g. a packaging). Returns False otherwise.
        """
        self.ensure_one()
        if not self._price_in_product_uom():
            return False
        product_uom = self._get_report_product_uom()
        if not product_uom:
            return False
        price_digits = self.env["decimal.precision"].precision_get("Product Price")
        return {
            "qty": self.product_uom_id._compute_quantity(self.product_uom_qty, product_uom, round=False),
            "uom": product_uom,
            "price_unit": self._get_product_uom_price(product_uom),
            "price_options": {
                "widget": "float",
                "precision": self._get_product_uom_price_digits(),
                "min_precision": price_digits,
            },
        }

    def _compute_line_number_offset(self):
        """Number only the lines that are not sections, subsections or notes.

        Odoo 20 numbers every row when the company setting "Line Numbers" is on, sections and notes
        included. In 19 our module `sale_order_line_number` numbered only the lines without
        `display_type`, so the numbers of the lines are kept as they were.
        """
        sale_order_lines = set(self)
        for order, lines in self.grouped("order_id").items():
            lines.line_number_offset = 0
            if not order.show_sol_numbers:
                continue
            line_count = 0
            for line in order.order_line.sorted("sequence"):
                if line in sale_order_lines:
                    line.line_number_offset = line_count
                if line.display_type or (
                    line.parent_id.collapse_composition or line.parent_id.parent_id.collapse_composition
                ):
                    continue
                line_count += 1
