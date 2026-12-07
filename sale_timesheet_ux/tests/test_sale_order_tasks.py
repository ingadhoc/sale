from odoo import Command
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestSaleOrderTasks(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        partner = cls.env["res.partner"].create({"name": "Customer"})
        product = cls.env["product.product"].create({"name": "Service", "type": "service"})
        cls.order = cls.env["sale.order"].create(
            {
                "partner_id": partner.id,
                "order_line": [Command.create({"product_id": product.id})],
            }
        )
        cls.project = cls.env["project.project"].create(
            {"name": "Project", "allow_billable": True, "partner_id": partner.id}
        )

    def test_tasks_linked_by_order_id(self):
        Task = self.env["project.task"]
        by_line = Task.create(
            {
                "name": "Linked by line and order",
                "project_id": self.project.id,
                "sale_line_id": self.order.order_line.id,
                "order_id": self.order.id,
            }
        )
        open_task = Task.create({"name": "Open", "project_id": self.project.id, "order_id": self.order.id})
        done_task = Task.create(
            {"name": "Done", "project_id": self.project.id, "order_id": self.order.id, "state": "1_done"}
        )
        Task.create({"name": "Without project", "order_id": self.order.id})
        template = Task.create(
            {"name": "Template", "project_id": self.project.id, "order_id": self.order.id, "is_template": True}
        )
        Task.create(
            {
                "name": "Template subtask",
                "project_id": self.project.id,
                "order_id": self.order.id,
                "parent_id": template.id,
            }
        )
        self.env.invalidate_all()

        self.assertEqual(self.order.tasks_ids, by_line | open_task | done_task)
        self.assertEqual(self.order.tasks_count, 3)
        self.assertEqual(self.order.closed_task_count, 1)
