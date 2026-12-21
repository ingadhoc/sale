from datetime import date

from freezegun import freeze_time
from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestRelativeDate(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.tz = "UTC"
        cls.model = next(iter(dict(cls.env["exception.rule"]._fields["model"].selection)), False)
        cls.date_field = cls.env["ir.model.fields"].search(
            [("model", "=", cls.model), ("ttype", "in", ("date", "datetime"))], limit=1
        )

    def _rule(self, **vals):
        return self.env["exception.rule"].create(
            {"name": "Relative", "model": self.model, "exception_type": "by_domain", **vals}
        )

    def _date_rule(self, **vals):
        if not self.date_field:
            self.skipTest("No model with a date field available")
        return self._rule(relative_date_field_id=self.date_field.id, **vals)

    def test_without_relative_date_keeps_domain(self):
        rule = self._rule(domain="[('id', '>', 0)]")
        self.assertEqual(rule._get_domain(), [("id", ">", 0)])
        self.assertFalse(rule.relative_date_preview)

    def test_relative_date_is_added_as_relative_string(self):
        rule = self._date_rule(relative_date_condition="older", relative_date_qty=10, relative_date_unit="d")
        name = self.date_field.name
        self.assertEqual(rule._get_domain(), [(name, "<", "today -10d")])
        rule.write({"domain": "[('id', '>', 0)]", "relative_date_condition": "recent", "relative_date_unit": "m"})
        self.assertEqual(rule._get_domain(), [("id", ">", 0), (name, ">=", "today -10m"), (name, "<", "today +1d")])
        rule.write({"relative_date_condition": "upcoming", "relative_date_unit": "w"})
        self.assertEqual(rule._get_domain()[1:], [(name, ">=", "today"), (name, "<", "today +10w +1d")])
        rule.write({"relative_date_condition": "later", "relative_date_qty": 0})
        self.assertEqual(rule._get_domain()[1:], [(name, ">=", "today +1d")])
        rule.relative_date_condition = False
        self.assertEqual(rule._get_domain(), [("id", ">", 0)])
        self.assertFalse(rule.relative_date_preview)

    @freeze_time("2026-12-21 12:00:00")
    def test_preview_shows_the_dates_of_today(self):
        rule = self._date_rule(relative_date_condition="older", relative_date_qty=10, relative_date_unit="d")
        label = self.date_field.field_description
        fmt = lambda d: d.strftime(self.env["res.lang"]._get_data(code=self.env.user.lang).date_format)  # noqa: E731
        self.assertEqual(rule.relative_date_preview, f"{label} up to {fmt(date(2026, 12, 10))}")
        rule.relative_date_condition = "recent"
        self.assertEqual(
            rule.relative_date_preview, f"{label} from {fmt(date(2026, 12, 11))} to {fmt(date(2026, 12, 21))}"
        )
        rule.write({"relative_date_condition": "later", "relative_date_unit": "w", "relative_date_qty": 1})
        self.assertEqual(rule.relative_date_preview, f"{label} from {fmt(date(2026, 12, 29))} on")

    def test_negative_amount_is_rejected(self):
        with self.assertRaises(ValidationError):
            self._rule(relative_date_qty=-1)
