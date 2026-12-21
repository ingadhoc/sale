from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import date_utils, format_date


class ExceptionRule(models.Model):
    _inherit = "exception.rule"

    domain = fields.Char(default="[]")
    relative_date_field_id = fields.Many2one(
        "ir.model.fields",
        string="Date field",
        domain="[('model', '=', model), ('ttype', 'in', ('date', 'datetime'))]",
        ondelete="cascade",
        help="Leave empty to use only the domain.",
    )
    relative_date_condition = fields.Selection(
        [
            ("older", "more than ... ago"),
            ("recent", "since ... ago"),
            ("upcoming", "until ... from now"),
            ("later", "more than ... from now"),
        ],
        string="Condition",
        default="older",
    )
    relative_date_qty = fields.Integer(string="Amount", default=10)
    relative_date_unit = fields.Selection(
        [("d", "days"), ("w", "weeks"), ("m", "months"), ("y", "years")],
        string="Unit",
        default="d",
    )
    relative_date_preview = fields.Char(
        string="Today it means",
        compute="_compute_relative_date_preview",
    )

    @api.constrains("relative_date_qty")
    def _check_relative_date_qty(self):
        if any(rule.relative_date_qty < 0 for rule in self):
            raise ValidationError(self.env._("The amount of the relative date can't be negative."))

    def _get_relative_date_bounds(self):
        """Return (start, end) as smart dates, end excluded; False means no bound."""
        self.ensure_one()
        offset = f"{self.relative_date_qty}{self.relative_date_unit}" if self.relative_date_qty else ""
        past = f"today -{offset}" if offset else "today"
        future = f"today +{offset}" if offset else "today"
        return {
            "older": (False, past),
            "recent": (past, "today +1d"),
            "upcoming": ("today", f"{future} +1d"),
            "later": (f"{future} +1d", False),
        }[self.relative_date_condition]

    def _get_relative_date_domain(self):
        self.ensure_one()
        if not (self.relative_date_field_id and self.relative_date_condition and self.relative_date_unit):
            return []
        name = self.relative_date_field_id.name
        start, end = self._get_relative_date_bounds()
        return ([(name, ">=", start)] if start else []) + ([(name, "<", end)] if end else [])

    def _get_domain(self):
        # The value stays as a relative string, so the cached rule is still resolved at check time
        return list(super()._get_domain()) + self._get_relative_date_domain()

    @api.depends(
        "relative_date_field_id",
        "relative_date_condition",
        "relative_date_qty",
        "relative_date_unit",
    )
    def _compute_relative_date_preview(self):
        for rule in self:
            if not rule._get_relative_date_domain():
                rule.relative_date_preview = False
                continue
            start, end = rule._get_relative_date_bounds()
            start = start and format_date(self.env, date_utils.parse_date(start, self.env))
            # The end bound is excluded, so the last day included is the one before
            end = end and format_date(self.env, date_utils.parse_date(f"{end} -1d", self.env))
            if not start:
                text = self.env._("%(field)s up to %(end)s")
            elif not end:
                text = self.env._("%(field)s from %(start)s on")
            else:
                text = self.env._("%(field)s from %(start)s to %(end)s")
            rule.relative_date_preview = text % {
                "field": rule.relative_date_field_id.field_description,
                "start": start,
                "end": end,
            }
