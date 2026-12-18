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

    def _create_invoices(self, final=False, grouped=False):
        if self.env.context.get("invoice_gathering"):
            if self._gathering_splits_invoice_and_credit_note():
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

    def _create_account_invoices(self, invoice_vals_list):
        """Actualizacion de importes de acopio cuando facturas involucra acopios"""
        invoices = super()._create_account_invoices(invoice_vals_list)
        if self.env.context.get("invoice_gathering"):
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

                self._set_gathering_downpayment_amounts(downpayment_lines, regular_lines)
        return invoices

    def _get_gathering_downpayment_balance(self, downpayment_line):
        """Pending amount, taxes included, of a down payment line.

        What was invoiced on the down payment minus the exchanges already posted against it.
        Draft moves do not count: only a posted exchange consumed the down payment.
        """
        sale_lines = downpayment_line.sale_line_ids
        if not sale_lines:
            return 0.0
        posted_lines = (
            self.env["account.move.line"]
            .sudo()
            .search(
                [
                    ("sale_line_ids", "in", sale_lines.ids),
                    ("parent_state", "=", "posted"),
                    ("id", "!=", downpayment_line.id),
                ]
            )
        )
        balance = 0.0
        for line in posted_lines:
            # a credit note holds the exchange with the sign already flipped by the move type
            sign = -1.0 if line.move_id.move_type == "out_refund" else 1.0
            balance += sign * line.price_total
        return balance

    def _set_gathering_downpayment_amounts(self, downpayment_lines, regular_lines):
        """Deduct the down payment by total, at each line's own tax rate and up to its balance.

        The exchange used to deduct the subtotal withdrawn under a tax set from the down payment
        line carrying that same tax set, with no cap: withdrawing more of a rate than what was
        collected with it deducted VAT that was never charged, and withdrawing a rate the down
        payment does not have produced an exchange of 0 and billed the customer twice (task 81945).

        Now every down payment line is deducted by its total with taxes included, so it gives back
        VAT at the rate it was collected at, and never for more than its pending balance. What a
        withdrawal exceeds its own rate is covered with the balance of the other rates.
        """
        withdrawn = {}
        for line in regular_lines.filtered("sale_line_ids"):
            tax_key = frozenset(line.sale_line_ids.tax_ids.ids)
            withdrawn.setdefault(tax_key, 0.0)
            withdrawn[tax_key] += line.price_total

        # returns are deducted as before: the cap belongs to a withdrawal (task 81369 covers them)
        if any(amount < 0.0 for amount in withdrawn.values()):
            for downpayment_line in downpayment_lines.filtered("sale_line_ids"):
                tax_key = frozenset(downpayment_line.sale_line_ids.tax_ids.ids)
                amount = withdrawn.get(tax_key, 0.0)
                sign = -1.0 if amount < 0.0 else 1.0
                downpayment_line.write({"price_unit": amount * sign, "quantity": -1.0 * sign})
            return

        balances = {
            line: max(0.0, self._get_gathering_downpayment_balance(line))
            for line in downpayment_lines.filtered("sale_line_ids")
        }
        deducted = dict.fromkeys(balances, 0.0)

        # each rate consumes the down payment collected with that same rate first
        for downpayment_line, balance in balances.items():
            tax_key = frozenset(downpayment_line.sale_line_ids.tax_ids.ids)
            amount = min(balance, withdrawn.get(tax_key, 0.0))
            if amount <= 0.0:
                continue
            deducted[downpayment_line] += amount
            balances[downpayment_line] -= amount
            withdrawn[tax_key] -= amount

        # what is left over is covered with the balance of the other rates, largest first
        pending = sum(amount for amount in withdrawn.values() if amount > 0.0)
        if pending > 0.0 and not self._gathering_splits_invoice_and_credit_note():
            raise ValidationError(
                _(
                    "The withdrawal of %(order)s takes more than what was collected with its own VAT"
                    " rate, so part of the down payment has to be given back at another rate. In a"
                    " single invoice that leaves a negative VAT, which ARCA rejects: enable the"
                    " setting that splits the exchange into an invoice and a credit note, or"
                    " withdraw only up to the balance of this rate.",
                    order=downpayment_lines.sale_line_ids.order_id.display_name,
                )
            )
        for downpayment_line in sorted(balances, key=lambda line: balances[line], reverse=True):
            if pending <= 0.0:
                break
            amount = min(balances[downpayment_line], pending)
            if amount <= 0.0:
                continue
            deducted[downpayment_line] += amount
            balances[downpayment_line] -= amount
            pending -= amount

        for downpayment_line, amount in deducted.items():
            downpayment_line.write(
                {
                    "price_unit": downpayment_line.currency_id.round(amount),
                    "quantity": -1.0,
                    "gathering_tax_included": bool(amount),
                }
            )

    def _gathering_splits_invoice_and_credit_note(self):
        return self.env["ir.config_parameter"].sudo().get_bool("sale_gathering.split_invoice_and_credit_note")
