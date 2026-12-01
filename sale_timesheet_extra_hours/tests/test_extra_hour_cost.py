from odoo import fields
from odoo.tests.common import TransactionCase


class TestExtraHourCost(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.today = fields.Date.today()
        cls.user = cls.env["res.users"].create(
            {
                "name": "Extra Hours User",
                "login": "extra_hours_user",
                "group_ids": [
                    fields.Command.set(
                        [
                            cls.env.ref("base.group_user").id,
                            cls.env.ref("hr.group_hr_user").id,
                            cls.env.ref("project.group_project_manager").id,
                            cls.env.ref("hr_timesheet.group_hr_timesheet_user").id,
                        ]
                    )
                ],
            }
        )
        cls.employee = cls.env["hr.employee"].create(
            {
                "name": "Extra Hours Employee",
                "user_id": cls.user.id,
                "hourly_cost": 100.0,
                "day_extra_hour_coef": 20.0,
                "night_extra_hour_coef": 50.0,
            }
        )
        product = cls.env["product.product"].create(
            {
                "name": "Timesheet service",
                "type": "service",
                "invoice_policy": "delivery",
                "service_type": "timesheet",
            }
        )
        order = cls.env["sale.order"].create(
            {
                "partner_id": cls.env["res.partner"].create({"name": "Extra Hours Customer"}).id,
                "order_line": [fields.Command.create({"product_id": product.id, "product_uom_qty": 10})],
            }
        )
        order.action_confirm()
        cls.sale_line = order.order_line

    def _project(self, employee_map=None):
        return self.env["project.project"].create(
            {
                "name": "Extra Hours Project",
                "allow_billable": True,
                "allow_timesheets": True,
                "partner_id": self.sale_line.order_partner_id.id,
                "sale_line_id": self.sale_line.id,
                "sale_line_employee_ids": employee_map and [fields.Command.create(employee_map)] or [],
            }
        )

    def _timesheet(self, project, user=None, **values):
        return (
            self.env["account.analytic.line"]
            .with_user(user or self.user)
            .create(
                {
                    "name": "Work",
                    "project_id": project.id,
                    "employee_id": self.employee.id,
                    "unit_amount": 2.0,
                    "date": self.today,
                    **values,
                }
            )
        )

    def test_fixed_rate_cost_follows_extra_hour_type(self):
        """Given a fixed rate project and an employee with day/night extra hour
        coefficients, when the timesheet is marked as extra hour and its type
        changes, then cost and amount are recalculated on every step.
        """
        timesheet = self._timesheet(self._project())
        self.assertEqual(timesheet.project_id.pricing_type, "fixed_rate")
        steps = [
            ("regular hour uses the employee hourly cost", {}, 100.0),
            ("marking an extra hour by day applies the day coefficient", {"extra_hour": True}, 120.0),
            ("switching to night applies the night coefficient", {"extra_hour_type": "night"}, 150.0),
            ("unmarking the extra hour goes back to the hourly cost", {"extra_hour": False}, 100.0),
        ]
        for label, values, expected_cost in steps:
            with self.subTest(label):
                timesheet.write(values)
                self.assertEqual(timesheet.cost, expected_cost)
                self.assertEqual(timesheet.amount, -2.0 * expected_cost)

    def test_extra_hour_cost_for_several_employees_in_one_write(self):
        """Given timesheets of two employees with different hourly costs and
        coefficients, when both are marked as extra hour in a single write,
        then each one takes the extra hour cost of its own employee.
        """
        other = self.env["hr.employee"].create(
            {"name": "Other Employee", "hourly_cost": 80.0, "day_extra_hour_coef": 25.0}
        )
        project = self._project()
        timesheets = self._timesheet(project, user=self.env.user) | self._timesheet(
            project, user=self.env.user, employee_id=other.id
        )
        timesheets.write({"extra_hour": True, "extra_hour_type": "day"})
        self.assertEqual(timesheets.mapped("cost"), [120.0, 100.0])
        self.assertEqual(timesheets.mapped("amount"), [-240.0, -200.0])

    def test_employee_rate_cost_comes_from_the_project_map(self):
        """Given an employee rate project whose map has its own regular, day and
        night costs, when a timesheet is created for each kind of hour, then the
        cost is the one in the map and not the one on the employee.
        """
        project = self._project(
            {
                "employee_id": self.employee.id,
                "sale_line_id": self.sale_line.id,
                "cost": 110.0,
                "cost_day_extra_hour": 130.0,
                "cost_night_extra_hour": 160.0,
            }
        )
        self.assertEqual(project.pricing_type, "employee_rate")
        cases = [
            ("regular hour", {}, 110.0),
            ("extra hour by day", {"extra_hour": True, "extra_hour_type": "day"}, 130.0),
            ("extra hour by night", {"extra_hour": True, "extra_hour_type": "night"}, 160.0),
        ]
        for label, values, expected_cost in cases:
            with self.subTest(label):
                timesheet = self._timesheet(project, **values)
                self.assertEqual(timesheet.cost, expected_cost)
                self.assertEqual(timesheet.amount, -2.0 * expected_cost)

    def test_employee_rate_cost_when_another_user_logs_the_hour(self):
        """Given an employee rate project with a map line for the employee, when
        a manager logs the hour for that employee, then the cost is still the
        one in the employee map line.
        """
        manager = self.env["res.users"].create(
            {
                "name": "Timesheet Manager",
                "login": "extra_hours_manager",
                "group_ids": [
                    fields.Command.set(
                        [
                            self.env.ref("base.group_user").id,
                            self.env.ref("project.group_project_manager").id,
                            self.env.ref("hr_timesheet.group_timesheet_manager").id,
                        ]
                    )
                ],
            }
        )
        project = self._project({"employee_id": self.employee.id, "sale_line_id": self.sale_line.id, "cost": 110.0})
        timesheet = self._timesheet(project, user=manager)
        self.assertEqual(timesheet.cost, 110.0)
        self.assertEqual(timesheet.amount, -220.0)

    def test_employee_rate_falls_back_to_the_employee_cost(self):
        """Given an employee rate project whose map has no line for the employee,
        when the employee logs an hour, then the cost is the hourly cost of the
        employee and not 0.
        """
        other = self.env["hr.employee"].create({"name": "Other Employee", "hourly_cost": 80.0})
        project = self._project({"employee_id": other.id, "sale_line_id": self.sale_line.id, "cost": 90.0})
        cases = [
            ("regular hour", {}, 100.0),
            ("extra hour by day", {"extra_hour": True, "extra_hour_type": "day"}, 120.0),
        ]
        for label, values, expected_cost in cases:
            with self.subTest(label):
                timesheet = self._timesheet(project, **values)
                self.assertEqual(timesheet.cost, expected_cost)
                self.assertEqual(timesheet.amount, -2.0 * expected_cost)
