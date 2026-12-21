from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.fields import Domain


class SaleOrderTypology(models.Model):
    _inherit = "sale.order.type"
    _order = "sequence asc"

    team_id = fields.Many2one(
        "crm.team",
        check_company=True,
        domain="['|', ('company_id', '=', False), ('company_id', '=', company_id),]",
        help="This field will not be considered for sales coming from eCommerce. You should configure it directly in Settings > Website.",
    )

    active = fields.Boolean(default=True, help="Set active to false to hide the type of sale without removing it.")

    fiscal_position_id = fields.Many2one(
        "account.fiscal.position",
        string="Fiscal Position",
        check_company=True,
        help="If you choose a fiscal position then this fiscal positioon would be used as default instead of the "
        "automatically detected or setted on the partner",
    )

    warehouse_id = fields.Many2one(
        check_company=False,
        domain=lambda self: [("company_id", "in", self.env.user.company_ids.ids)],
        help="It can be a warehouse of another company you have permission on, even if it is not "
        "ticked in the company selector. "
        "This field will not be considered for sales coming from eCommerce. You should configure it directly in Settings > Website.",
    )

    picking_type_id = fields.Many2one(
        "stock.picking.type",
        string="Operation Type",
        check_company=True,
        compute="_compute_picking_type_id",
        store=True,
        readonly=False,
        domain="[('code', '=', 'outgoing'), ('warehouse_id', '=', warehouse_id)]",
        help="Operation type used for the deliveries of the orders with this type. "
        "Leave it empty to use the one configured on the warehouse rules. "
        "If the warehouse changes, it is cleared.",
    )

    company_id = fields.Many2one(
        help="It goes first: it defines which journals, pricelists and teams can be chosen. "
        "This field will not be considered for sales coming from eCommerce. You should configure it directly in Settings > Website."
    )

    pricelist_id = fields.Many2one(
        help="This field will not be considered for sales coming from eCommerce. You should configure it directly in Settings > Website."
    )
    invoice_company_id = fields.Many2one(
        "res.company",
        string="Invoice Company",
        domain="[('id', 'child_of', company_id)]",
        help="It takes the Company; you can choose a child company.",
        compute="_compute_invoice_company_id",
        store=True,
        readonly=False,
        precompute=True,
    )
    journal_domain = fields.Json(compute="_compute_journal_domain")
    journal_id = fields.Many2one(
        "account.journal", string="Invoice Journal", domain="journal_domain", check_company=False
    )
    invoice_company_not_active = fields.Boolean(
        compute="_compute_invoice_company_not_active",
        help="The invoice company of the type is not active in the company selector.",
    )

    @api.depends("warehouse_id")
    def _compute_picking_type_id(self):
        """Clear the operation type when it does not belong to the warehouse anymore."""
        for rec in self:
            if rec.picking_type_id.warehouse_id != rec.warehouse_id:
                rec.picking_type_id = False

    @api.constrains("warehouse_id", "picking_type_id")
    def _check_picking_type_warehouse(self):
        for rec in self:
            if rec.picking_type_id and rec.picking_type_id.warehouse_id != rec.warehouse_id:
                raise ValidationError(
                    self.env._(
                        "The operation type '%s' does not belong to the warehouse of this sale order type.",
                        rec.picking_type_id.display_name,
                    )
                )

    @api.depends("company_id")
    def _compute_invoice_company_id(self):
        for rec in self:
            rec.invoice_company_id = rec.company_id

    @api.depends("invoice_company_id")
    @api.depends_context("allowed_company_ids")
    def _compute_invoice_company_not_active(self):
        for rec in self:
            rec.invoice_company_not_active = bool(rec.invoice_company_id - self.env.companies)

    @api.depends("invoice_company_id")
    def _compute_journal_domain(self):
        for rec in self:
            rec.journal_domain = list(
                Domain(rec.env["account.journal"]._check_company_domain(rec.invoice_company_id))
                & Domain("type", "=", "sale")
            )

    @api.constrains("invoice_company_id", "journal_id")
    def _check_journal_company(self):
        for rec in self:
            if rec.journal_id and rec.journal_id not in rec.env["account.journal"].search(rec.journal_domain):
                raise ValidationError("The selected 'Invoice Journal' does not belong to the selected invoice company.")
