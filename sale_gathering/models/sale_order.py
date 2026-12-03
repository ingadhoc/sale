from odoo import Command, _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import str2bool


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
            lambda order: (
                order.is_gathering and order.state == "sale" and any(order.order_line.filtered("is_downpayment"))
            )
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
            # only the posted original advance counts: canje deductions go with a negative quantity,
            # and a multi-tax down payment has one positive line per tax group
            for line in lines.filtered(
                lambda l: l.is_downpayment
                and not l.display_type
                and any(il.parent_state == "posted" and il.quantity > 0 for il in l.sudo().invoice_lines)
            ):
                total_downpayment_amount += line.tax_id.with_context(round=False).compute_all(
                    line.price_unit,
                    currency=line.currency_id,
                    quantity=1,
                    product=line.product_id,
                    partner=line.order_id.partner_shipping_id,
                )["total_included"]

            total_amount = 0
            for line in lines.filtered(lambda x: not x.is_downpayment):
                price_reduce = line.price_unit * (1 - (line.discount or 0.0) / 100.0)
                total_amount += line.tax_id.compute_all(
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
        for rec in self.filtered(lambda x: x.is_gathering and x.gathering_balance >= -1.0):
            for line in rec.order_line.filtered("is_downpayment"):
                if final:
                    invoiceable_lines |= line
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
        for order in self.filtered("is_gathering"):
            if not order.amount_total:
                raise ValidationError(
                    _("You cannot confirm a gathering order (%s) with a total amount of 0.") % order.name
                )
            lines_commands = []
            for line in order._get_gathering_lines().filtered(lambda l: l.product_uom_qty > 0):
                lines_commands.append(
                    Command.update(line.id, {"initial_qty_gathered": line.product_uom_qty, "product_uom_qty": 0})
                )
            if lines_commands:
                # for compatibility with sale_exception
                order.with_context(check_exception=False).write({"order_line": lines_commands})
        return super()._action_confirm()

    @api.depends("order_line.initial_qty_gathered", "is_gathering")
    def _compute_gathering_amount(self):
        orders_gathering = self.filtered(
            lambda x: x.is_gathering and x.order_line.filtered(lambda x: x.initial_qty_gathered > 0)
        )
        for order in orders_gathering:
            lines = order._get_gathering_lines()
            price_subtotal_with_taxes = 0
            for line in lines.filtered(lambda x: x.initial_qty_gathered > 0):
                price_reduce = line.price_unit * (1 - (line.discount or 0.0) / 100.0)
                subtotal = line.tax_id.compute_all(
                    price_reduce,
                    currency=line.currency_id,
                    quantity=line.initial_qty_gathered,
                    product=line.product_id,
                    partner=line.order_id.partner_shipping_id,
                )
                price_subtotal_with_taxes += subtotal["total_included"]
            order.gathering_amount_with_taxes = price_subtotal_with_taxes
        (self - orders_gathering).gathering_amount_with_taxes = 0.0

    @api.depends("is_gathering", "invoice_ids", "invoice_ids.state")
    def _compute_has_gathering_invoice(self):
        invoiced = self.filtered("is_gathering")._get_orders_with_gathering_invoice(
            [
                ("move_id.move_type", "in", ("out_invoice", "out_refund")),
                ("move_id.state", "!=", "cancel"),
            ]
        )
        invoiced.has_gathering_invoice = True
        (self - invoiced).has_gathering_invoice = False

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

    def _gathering_total_included(self, taxes, price_unit, quantity=1.0):
        self.ensure_one()
        return taxes.compute_all(
            price_unit,
            currency=self.currency_id,
            quantity=quantity,
            partner=self.partner_shipping_id,
        )["total_included"]

    def _gathering_uncovered_tax_groups(self):
        """Taxes about to be withdrawn that no down payment line of this order carries.

        Returns {frozenset(tax ids): net amount being withdrawn}. A group the down payment
        does have is left out: its deduction already works.
        """
        self.ensure_one()
        downpayment_keys = {
            frozenset(line.tax_id.ids) for line in self.order_line if line.is_downpayment and not line.display_type
        }
        uncovered = {}
        for line in self.order_line:
            if line.is_downpayment or line.display_type or not line.qty_to_invoice:
                continue
            key = frozenset(line.tax_id.ids)
            if key in downpayment_keys:
                continue
            price = line.price_unit * (1 - (line.discount or 0.0) / 100.0)
            uncovered[key] = (
                uncovered.get(key, 0.0)
                + line.tax_id.compute_all(
                    price,
                    currency=line.currency_id,
                    quantity=line.qty_to_invoice,
                    product=line.product_id,
                    partner=self.partner_shipping_id,
                )["total_excluded"]
            )
        return uncovered

    def _reclassify_gathering_downpayment(self):
        """Move the slice of the down payment the withdrawal needs onto the taxes it is taxed with.

        The down payment invoice fixed the taxes of the money paid in advance, so a withdrawal
        taxed differently cannot be deducted against it: the deduction is an invoice line with
        its own taxes, and crossing rates would discharge the wrong tax. What this does is the
        pair of documents a person would issue by hand -- a refund of the slice under its
        original taxes and a new down payment for the same amount including taxes -- and then
        splits the order's down payment line accordingly, so the canje closes at zero as usual.

        Returns the corrective moves it created.
        """
        self.ensure_one()
        moves = self.env["account.move"]
        uncovered = self._gathering_uncovered_tax_groups()
        if not uncovered:
            return moves

        AccountTax = self.env["account.tax"]
        for tax_ids, net in uncovered.items():
            taxes = AccountTax.browse(sorted(tax_ids))
            needed = self._gathering_total_included(taxes, net)
            source = self._gathering_downpayment_source(needed)
            source_total = self._gathering_total_included(source.tax_id, source.price_unit)
            # the slice is moved by its amount including taxes, which is what the customer paid
            moved_net = source.price_unit * needed / source_total
            target = source.copy(
                {
                    "order_id": self.id,
                    "tax_id": [Command.set(taxes.ids)],
                    "price_unit": net,
                    "sequence": source.sequence,
                }
            )
            source.with_context(check_exception=False).write({"price_unit": source.price_unit - moved_net})
            moves |= self._gathering_reclassification_moves(source, moved_net, target, net)
        return moves

    def _gathering_downpayment_source(self, needed):
        """The down payment line the slice is taken from: the one with enough left."""
        self.ensure_one()
        candidates = self.order_line.filtered(
            lambda line: line.is_downpayment and not line.display_type and line.price_unit > 0
        )
        for line in candidates.sorted(lambda line: -line.price_unit):
            if (
                self.currency_id.compare_amounts(self._gathering_total_included(line.tax_id, line.price_unit), needed)
                >= 0
            ):
                return line
        raise ValidationError(
            _(
                "The gathering of %(order)s does not have enough down payment left to withdraw"
                " %(amount)s under other taxes.\n\nWithdraw less, or invoice a down payment that"
                " covers it.",
                order=self.name,
                amount=needed,
            )
        )

    def _gathering_reclassification_moves(self, source, source_net, target, target_net):
        """Refund the slice under its original taxes and invoice it back under the new ones."""
        self.ensure_one()
        refund = self.env["account.move"].create(
            {
                **self._prepare_invoice(),
                "move_type": "out_refund",
                "ref": _("Down payment reclassification"),
                "invoice_line_ids": [Command.create(source._prepare_invoice_line(quantity=1.0, price_unit=source_net))],
            }
        )
        invoice = self.env["account.move"].create(
            {
                **self._prepare_invoice(),
                "move_type": "out_invoice",
                "ref": _("Down payment reclassification"),
                "invoice_line_ids": [Command.create(target._prepare_invoice_line(quantity=1.0, price_unit=target_net))],
            }
        )
        refund.reversed_entry_id = invoice
        return refund + invoice

    def _create_invoices(self, grouped=False, final=False, date=None):
        if self.env.context.get("invoice_gathering"):
            corrective = self.env["account.move"]
            for order in self.filtered("is_gathering"):
                corrective |= order._reclassify_gathering_downpayment()
            if corrective:
                corrective.action_post()
            split_invoice_and_credit_note = str2bool(
                self.env["ir.config_parameter"]
                .sudo()
                .get_param("sale_gathering.split_invoice_and_credit_note", "False")
            )
            if split_invoice_and_credit_note:
                downpayment_invoice = super()._create_invoices(final=True, grouped=grouped, date=date)

                downpayment_invoice.invoice_line_ids.filtered(lambda x: not x.is_downpayment).unlink()
                # usamos final=True aca tambien porque si no en los casos de devoluciones no funcionaba crear la
                # factura por los productos devueltos
                products_invoice = super()._create_invoices(final=True, grouped=grouped, date=date)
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
                invoices = super()._create_invoices(final=True, grouped=grouped, date=date)
            return corrective + invoices
        return super()._create_invoices(grouped=grouped, final=final, date=date)

    def _create_account_invoices(self, invoice_vals_list, final):
        """Actualizacion de importes de acopio cuando facturas involucra acopios"""
        invoices = super()._create_account_invoices(invoice_vals_list, final)
        if self._context.get("invoice_gathering"):
            for invoice in invoices:
                downpayment_lines = invoice.invoice_line_ids.filtered("is_downpayment")
                if not downpayment_lines:
                    continue

                # Si viene por contexto uso esa factura (es porque se hizo el split FC + NC) y sino uso invoices
                gathering_invoice = self._context.get("gathering_invoice", invoice)
                regular_lines = gathering_invoice.invoice_line_ids.filtered(
                    lambda l: not l.is_downpayment and l.display_type == "product"
                )
                if not regular_lines:
                    continue

                tax_groups = {}
                for line in regular_lines:
                    if line.sale_line_ids:
                        tax_key = frozenset(line.sale_line_ids.tax_id.ids)
                        tax_groups.setdefault(tax_key, 0.0)
                        tax_groups[tax_key] += line.price_subtotal

                for downpayment_line in downpayment_lines:
                    if downpayment_line.sale_line_ids:
                        downpayment_tax_key = frozenset(downpayment_line.sale_line_ids.tax_id.ids)
                        amount_for_this_tax_group = tax_groups.get(downpayment_tax_key, 0.0)
                        if amount_for_this_tax_group < 0.0:
                            sign = -1.0
                        else:
                            sign = 1.0
                        downpayment_line.write(
                            {
                                "price_unit": amount_for_this_tax_group * sign,
                                "quantity": -1.0 * sign,
                            }
                        )
        return invoices
