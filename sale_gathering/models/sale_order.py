from odoo import Command, _, api, fields, models
from odoo.exceptions import ValidationError


class SaleOrder(models.Model):
    _inherit = "sale.order"

    is_gathering = fields.Boolean("Is Gathering?")
    gathering_balance = fields.Float(
        compute="_compute_gathering_balance",
        digits="Product Price",
        store=True,
        tracking=True,
        help="Balance entre la factura de acopio/anticipo y los retiros de mercaderia que realizo el cliente. Monto positivo es a favor del cliente",
    )
    gathering_amount_with_taxes = fields.Float(compute="_compute_gathering_amount", help="Monto acopiado inicialmente.")
    has_gathering_invoice = fields.Boolean(compute="_compute_has_gathering_invoice")
    withdrawn_amount = fields.Float(
        compute="_compute_withdrawn_amount",
        help="El monto retirado (o solicitado) se calcula en base a la columna cantidad de las lineas de ventas, no necesariamente tienen que estar entregadas/facturadas esas lineas de venta.",
    )

    def _get_gathering_lines(self):
        self.ensure_one()
        return self.order_line

    def _get_orders_with_gathering_invoice(self, move_domain):
        """Orders whose down payment already has an invoice matching `move_domain`.

        Answered with a grouped query on `account.move.line` rather than by reading
        `invoice_ids`. That relation is built from `order_line.invoice_lines`, which
        the multi-company record rule on `account.move.line` filters: when the
        gathering invoice belongs to a company the user has disabled in the company
        selector it comes back empty and an already invoiced order looks uninvoiced.
        Reading it through `sudo()` returns the right value but leaves the unfiltered
        records in the cache entry the user's own reads go through, which desyncs
        `invoice_ids` from `invoice_count` and breaks the invoice smart button. A
        query answers the same question and writes nothing to that cache.
        """
        downpayment_lines = self.order_line.filtered(lambda line: line.is_downpayment and not line.display_type)
        if not downpayment_lines:
            return self.browse()
        line_to_order = {line.id: line.order_id.id for line in downpayment_lines}
        domain = [
            ("sale_line_ids", "in", list(line_to_order)),
            # same condition as `account.move._is_downpayment()`: no regular sale line
            "!",
            ("move_id.line_ids.sale_line_ids.is_downpayment", "=", False),
        ] + move_domain
        groups = self.env["account.move.line"].sudo()._read_group(domain, groupby=["sale_line_ids"])
        return self.browse({line_to_order[line.id] for (line,) in groups if line.id in line_to_order})

    @api.depends(
        "is_gathering",
        "state",
        "order_line.product_id",
        "order_line.price_unit",
        "order_line.product_uom_qty",
        "order_line.is_downpayment",
        "order_line.quantity_returned",
        "order_line.invoice_lines.parent_state",
        "order_line.invoice_lines.quantity",
    )
    def _compute_gathering_balance(self):
        orders_gathering = self.filtered(
            lambda order: (order.is_gathering and order.state == "sale" and order.order_line.filtered("is_downpayment"))
        )

        # invoice_lines may be cached empty from a read under a restricted
        # multi-company context, which would zero the down payment
        downpayment_lines = orders_gathering.order_line.filtered(
            lambda line: line.is_downpayment and not line.display_type
        )
        if downpayment_lines:
            downpayment_lines.invalidate_recordset(["invoice_lines"])

        for order in orders_gathering:
            lines = order._get_gathering_lines()
            total_downpayment_amount = 0
            # Solo suma anticipos con una linea de factura confirmada y positiva (el anticipo original).
            # - parent_state == "posted" descarta anticipos en borrador o cancelados.
            # - quantity > 0 descarta las lineas de deduccion/canje del anticipo (que van con quantity -1),
            #   evitando resucitar un anticipo cancelado sin depender de referencias tipo "Canje".
            # Un pedido con productos de impuestos distintos genera una linea de anticipo por grupo
            # impositivo; todas son positivas y confirmadas, asi que aca se cuentan todas (fix doble anticipo).
            for line in lines.filtered(
                lambda l: l.is_downpayment
                and not l.display_type
                and any(il.parent_state == "posted" and il.quantity > 0 for il in l.sudo().invoice_lines)
            ):
                total_downpayment_amount += line.tax_ids.with_context(round=False).compute_all(
                    line.price_unit,
                    currency=line.currency_id,
                    quantity=1,
                    product=line.product_id,
                    partner=line.order_id.partner_shipping_id,
                )["total_included"]

            total_amount = 0
            for line in lines.filtered(lambda x: not x.is_downpayment):
                price_reduce = line.price_unit * (1 - (line.discount or 0.0) / 100.0)
                total_amount += line.tax_ids.compute_all(
                    price_reduce,
                    currency=line.currency_id,
                    quantity=line.product_uom_qty - line.quantity_returned,
                    product=line.product_id,
                    partner=line.order_id.partner_shipping_id,
                )["total_included"]

            order.gathering_balance = total_downpayment_amount - total_amount

        (self - orders_gathering).gathering_balance = 0

    def _get_invoiceable_lines(self, final=False):
        """Return the invoiceable lines for order `self`."""
        invoiceable_lines = super()._get_invoiceable_lines(final=final)
        gathering_orders = self.filtered(lambda x: x.is_gathering and x.gathering_balance >= -1.0)
        if final:
            for rec in gathering_orders:
                invoiceable_lines |= rec.order_line.filtered("is_downpayment")
        if gathering_orders:
            invoiceable_lines = invoiceable_lines.filtered(
                lambda line: line.display_type not in ["line_section", "line_note"]
            )
        return invoiceable_lines

    @api.constrains("is_gathering", "amount_total")
    def _check_gathering_balance(self):
        for rec in self.filtered("is_gathering"):
            if rec.gathering_balance < -1:
                raise ValidationError(
                    _(
                        "The gathering balance will be negative (%s), you cannot make this modification to the order. Order: %s"
                    )
                    % (rec.gathering_balance, rec.name)
                )

    def _action_confirm(self):
        self._check_gathering_single_tax()
        for order in self.filtered("is_gathering"):
            if not order.amount_total:
                raise ValidationError(
                    _("You cannot confirm a gathering order (%s) with a total amount of 0.") % order.name
                )
            lines_commands = []
            for line in order._get_gathering_lines().filtered(lambda l: l.product_uom_qty > 0):
                lines_commands.append(Command.update(line.id, order._get_gathering_confirm_line_vals(line)))
            if lines_commands:
                # for compatibility with sale_exception
                order.with_context(check_exception=False).write({"order_line": lines_commands})
        return super()._action_confirm()

    def _get_gathering_confirm_line_vals(self, line):
        """Values written on a gathered line when the order is confirmed.

        Extension point: the quantity is moved to `initial_qty_gathered` here, so modules needing
        to snapshot line data at confirmation time must do it from this method (before the
        quantity is reset).
        """
        self.ensure_one()
        return {"initial_qty_gathered": line.product_uom_qty, "product_uom_qty": 0}

    def _get_gathering_amount(self, price_unit_getter):
        """Sum the tax-included total over the gathered lines.

        `price_unit_getter(line)` returns the base unit price (before discount) for a line.
        """
        self.ensure_one()
        total = 0.0
        for line in self._get_gathering_lines().filtered(lambda l: l.initial_qty_gathered > 0):
            price_reduce = price_unit_getter(line) * (1 - (line.discount or 0.0) / 100.0)
            total += line.tax_ids.compute_all(
                price_reduce,
                currency=line.currency_id,
                quantity=line.initial_qty_gathered,
                product=line.product_id,
                partner=line.order_id.partner_shipping_id,
            )["total_included"]
        return total

    @api.depends("order_line.initial_qty_gathered", "is_gathering")
    def _compute_gathering_amount(self):
        orders_gathering = self.filtered(
            lambda order: order.is_gathering and any(line.initial_qty_gathered > 0 for line in order.order_line)
        )
        for order in orders_gathering:
            order.gathering_amount_with_taxes = order._get_gathering_amount(lambda line: line.price_unit)
        (self - orders_gathering).gathering_amount_with_taxes = 0.0

    @api.depends("is_gathering", "invoice_ids", "invoice_ids.state")
    def _compute_has_gathering_invoice(self):
        # on `_origin`: having a gathering invoice is a fact of the database, and the query
        # cannot take the virtual ids an onchange works with
        invoiced = self.filtered("is_gathering")._origin._get_orders_with_gathering_invoice(
            [
                ("move_id.move_type", "in", ("out_invoice", "out_refund")),
                ("move_id.state", "!=", "cancel"),
            ]
        )
        for order in self:
            order.has_gathering_invoice = order._origin in invoiced

    def action_lock(self):
        super(SaleOrder, self - self.filtered("is_gathering")).action_lock()

    @api.depends("gathering_balance", "gathering_amount_with_taxes")
    def _compute_withdrawn_amount(self):
        orders = self.filtered("is_gathering")
        for rec in orders:
            rec.withdrawn_amount = rec.gathering_amount_with_taxes - rec.gathering_balance
        (self - orders).withdrawn_amount = 0.0

    def lock_sale_order(self):
        res = super().lock_sale_order()
        return res if not self.is_gathering else self.state == "sale"

    def _get_protected_fields(self):
        return super()._get_protected_fields() + ["is_gathering"]

<<<<<<< 46b3b6dd729cd667f10c93a592a9e2265e806626
    def _create_invoices(self, final=False, grouped=False):
||||||| 639ce640d0e96a94a77860e8f3f9e47fa7d8f974
    def _create_invoices(self, grouped=False, final=False, date=None):
=======
    def _gathering_rate_taxes(self, taxes):
        """Out of everything a line carries, the taxes that make up its rate.

        Only VAT. A perception is not another rate: the fiscal position maps one per VAT, so
        counting it would reject an order whose VAT is the same on every line.

        What it cannot recognise as VAT it keeps, instead of dropping: with no Argentinian
        localization, or with a tax sitting in a group that has no code, dropping would leave
        every line with the same empty rate and the check would quietly stop firing. Keeping
        them can only block an order too eagerly, which is visible; dropping them lets the
        mixed order through, which is the bug this whole check exists for.
        """
        if "l10n_ar_vat_afip_code" not in self.env["account.tax.group"]._fields:
            return taxes
        return taxes.filtered(lambda tax: tax.tax_group_id.l10n_ar_vat_afip_code) or taxes

    def _gathering_rate_keys(self, lines):
        """The rates of `lines`, which is what a gathering order may not mix."""
        return {frozenset(self._gathering_rate_taxes(line.tax_ids).ids) for line in lines if not line.display_type}

    def _gathering_tax_names(self, keys):
        """`keys` spelled out for the user, who knows the rates and not the tax ids."""
        AccountTax = self.env["account.tax"]
        # `_()` reads the language off the `self` of the frame that calls it, and a comprehension
        # has a frame of its own: called from inside one it logs a warning and skips the translation
        untaxed = _("no taxes")
        names = [", ".join(AccountTax.browse(sorted(key)).mapped("name")) or untaxed for key in keys]
        return ", ".join(sorted(names))

    def _check_gathering_single_tax(self):
        """A gathering order holds a single set of taxes.

        The canje deducts the down payment with an invoice line that carries its own taxes, so
        it can only match what was withdrawn under the same ones: a withdrawal of another rate
        is matched against nothing, deducted as 0 and charged again. Checked as lines are
        created and whenever one changes rate, instead of with a constraint, so the orders
        already saved with mixed rates still open and still write.

        What counts is the rate alone, here and in the canje: perceptions are ignored.
        """
        for order in self.filtered("is_gathering"):
            keys = order._gathering_rate_keys(order.order_line.filtered(lambda line: not line.is_downpayment))
            if len(keys) > 1:
                raise ValidationError(
                    _(
                        "A gathering order holds one tax rate only, and %(order)s mixes %(taxes)s.\n\n"
                        "The down payment is deducted against the lines taxed like it, so a withdrawal of"
                        " another rate would be deducted as 0 and charged a second time. Use one gathering"
                        " order per rate.",
                        order=order.name,
                        taxes=order._gathering_tax_names(keys),
                    )
                )

    def _check_gathering_withdrawal_taxes(self):
        """What is being withdrawn has to be taxed like the down payment that pays for it.

        `_check_gathering_single_tax` only guards the orders written from now on; the ones
        already saved with mixed rates reach this point, and this is where the mismatch turns
        into money: the deduction comes out at 0 and the customer pays again for goods the
        gathering already covered.
        """
        for order in self.filtered("is_gathering"):
            downpayment_keys = order._gathering_rate_keys(order.order_line.filtered("is_downpayment"))
            if not downpayment_keys:
                continue
            withdrawn = order.order_line.filtered(lambda line: not line.is_downpayment and line.qty_to_invoice)
            uncovered = order._gathering_rate_keys(withdrawn) - downpayment_keys
            if uncovered:
                raise ValidationError(
                    _(
                        "The gathering of %(order)s was invoiced with %(downpayment)s and you are withdrawing"
                        " %(withdrawn)s, which it cannot pay for.\n\n"
                        "The deduction would come out at 0 and the goods would be charged a second time."
                        " Withdraw the products taxed like the gathering, or have the order corrected"
                        " before invoicing.",
                        order=order.name,
                        downpayment=order._gathering_tax_names(downpayment_keys),
                        withdrawn=order._gathering_tax_names(uncovered),
                    )
                )

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        orders._check_gathering_single_tax()
        return orders

    def write(self, vals):
        res = super().write(vals)
        # an order can be marked as gathering after its lines are loaded, which is the one way
        # mixed rates would get in without a line being created
        if vals.get("is_gathering"):
            self._check_gathering_single_tax()
        return res

    def _create_invoices(self, grouped=False, final=False, date=None):
>>>>>>> cd2c216c60ca8f850b964106912b5d93b18b9574
        if self.env.context.get("invoice_gathering"):
<<<<<<< 46b3b6dd729cd667f10c93a592a9e2265e806626
            split_invoice_and_credit_note = (
                self.env["ir.config_parameter"].sudo().get_bool("sale_gathering.split_invoice_and_credit_note")
||||||| 639ce640d0e96a94a77860e8f3f9e47fa7d8f974
            split_invoice_and_credit_note = str2bool(
                self.env["ir.config_parameter"]
                .sudo()
                .get_param("sale_gathering.split_invoice_and_credit_note", "False")
=======
            self._check_gathering_withdrawal_taxes()
            split_invoice_and_credit_note = str2bool(
                self.env["ir.config_parameter"]
                .sudo()
                .get_param("sale_gathering.split_invoice_and_credit_note", "False")
>>>>>>> cd2c216c60ca8f850b964106912b5d93b18b9574
            )
            if split_invoice_and_credit_note:
                downpayment_invoice = super()._create_invoices(final=True, grouped=grouped)

                downpayment_invoice.invoice_line_ids.filtered(lambda x: not x.is_downpayment).unlink()
                # usamos final=True aca tambien porque si no en los casos de devoluciones no funcionaba crear la
                # factura por los productos devueltos
                products_invoice = super()._create_invoices(final=True, grouped=grouped)
                # cuando borramos las lineas de anticipo borramos tmb la linea de seccion que crea odoo
                # lo podemos hacer porque en realidad en "_get_invoiceable_lines" en acopios, solo estamos mandando a facturas
                # líneas normales (nunca notas ni secciones)
                products_invoice.invoice_line_ids.filtered(
                    lambda x: x.is_downpayment or x.display_type in ["line_section"]
                ).unlink()

                invoices = downpayment_invoice + products_invoice
                if moves_to_switch := invoices.sudo().filtered(lambda m: m.amount_total < 0):
                    with self.env.protecting([invoices._fields["team_id"]], moves_to_switch):
                        moves_to_switch.action_switch_move_type()
                if downpayment_invoice.move_type == "out_refund":
                    downpayment_invoice.reversed_entry_id = products_invoice
                    invoices.write({"ref": "Canje"})
                else:
                    products_invoice.reversed_entry_id = downpayment_invoice
                    invoices.write({"ref": "Devolución Canje"})
                invoices = invoices.sorted(lambda m: 0 if m.move_type == "out_invoice" else 1)
            else:
                invoices = super()._create_invoices(final=True, grouped=grouped)
            return invoices
        return super()._create_invoices(grouped=grouped, final=final)

<<<<<<< 46b3b6dd729cd667f10c93a592a9e2265e806626
    def _create_account_invoices(self, invoice_vals_list):
||||||| 639ce640d0e96a94a77860e8f3f9e47fa7d8f974
    def _create_account_invoices(self, invoice_vals_list, final):
=======
    def _drop_gathering_perceptions(self, invoices):
        """Leave the canje with the rate alone, which is what has to net to zero.

        The perception is charged on the down payment invoice, where the money comes in. The canje
        only swaps that down payment for goods, so a perception on either side leaves a remainder:
        the one the down payment carries and the withdrawal does not comes back to the customer,
        and the other way around it is charged twice. It stays on the order and on the down payment
        invoice; only the canje drops it.
        """
        for line in invoices.invoice_line_ids.filtered(lambda line: line.display_type == "product"):
            rate = self._gathering_rate_taxes(line.tax_ids)
            if rate != line.tax_ids:
                line.tax_ids = [Command.set(rate.ids)]

    def _create_account_invoices(self, invoice_vals_list, final):
>>>>>>> cd2c216c60ca8f850b964106912b5d93b18b9574
        """Actualizacion de importes de acopio cuando facturas involucra acopios"""
        invoices = super()._create_account_invoices(invoice_vals_list)
        if self.env.context.get("invoice_gathering"):
            self._drop_gathering_perceptions(invoices)
            for invoice in invoices:
                downpayment_lines = invoice.invoice_line_ids.filtered("is_downpayment")
                if not downpayment_lines:
                    continue

                # Si viene por contexto uso esa factura (es porque se hizo el split FC + NC) y sino uso invoices
                gathering_invoice = self.env.context.get("gathering_invoice", invoice)
                regular_lines = gathering_invoice.invoice_line_ids.filtered(
                    lambda l: not l.is_downpayment and l.display_type == "product"
                )
                if not regular_lines:
                    continue

                tax_groups = {}
                for line in regular_lines:
                    if line.sale_line_ids:
                        # paired by VAT rate only: perceptions may differ between down payment and withdrawal
                        tax_key = frozenset(self._gathering_rate_taxes(line.sale_line_ids.tax_ids).ids)
                        tax_groups.setdefault(tax_key, 0.0)
                        tax_groups[tax_key] += line.price_subtotal

                for downpayment_line in downpayment_lines:
                    if downpayment_line.sale_line_ids:
                        downpayment_tax_key = frozenset(
                            self._gathering_rate_taxes(downpayment_line.sale_line_ids.tax_ids).ids
                        )
                        # pop: two down payments of the same rate must not both deduct the full amount
                        amount_for_this_tax_group = tax_groups.pop(downpayment_tax_key, 0.0)
                        sign = -1.0 if amount_for_this_tax_group < 0.0 else 1.0
                        downpayment_line.write(
                            {
                                "price_unit": amount_for_this_tax_group * sign,
                                "quantity": -1.0 * sign,
                            }
                        )
        return invoices
