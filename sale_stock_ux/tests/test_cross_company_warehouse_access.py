from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestCrossCompanyWarehouseAccess(TransactionCase):
    """Una venta puede entregarse desde el depósito de otra compañía (Odoo 20). El usuario
    del depósito tiene que poder operar esa entrega con permiso solo sobre su compañía."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.selling_company = cls.env["res.company"].create({"name": "Test Selling Company 83030"})
        cls.warehouse_company = cls.env["res.company"].create({"name": "Test Warehouse Company 83030"})
        cls.warehouse = cls.env["stock.warehouse"].search([("company_id", "=", cls.warehouse_company.id)], limit=1)
        cls.product = cls.env["product.product"].create(
            {"name": "Test Cross Company Product", "type": "consu", "is_storable": True}
        )
        cls.partner = cls.env["res.partner"].create({"name": "Test Cross Company Partner", "customer_rank": 1})
        cls.env["stock.quant"]._update_available_quantity(cls.product, cls.warehouse.lot_stock_id, 100.0)
        if cls.env["sale.order"]._fields.get("ignore_exception"):
            cls.env["exception.rule"].search([("active", "=", True)]).write({"active": False})

        cls.stock_user = new_test_user(
            cls.env,
            login="test_stock_user_83030",
            groups="base.group_user,stock.group_stock_user",
            company_id=cls.warehouse_company.id,
            company_ids=[(6, 0, [cls.warehouse_company.id])],
        )

        cls.order = (
            cls.env["sale.order"]
            .with_company(cls.selling_company)
            .create(
                {
                    "partner_id": cls.partner.id,
                    "company_id": cls.selling_company.id,
                    "warehouse_id": cls.warehouse.id,
                    "order_line": [(0, 0, {"product_id": cls.product.id, "product_uom_qty": 3.0})],
                }
            )
        )
        cls.order.action_confirm()
        cls.picking = cls.order.picking_ids

    def _as_stock_user(self, records):
        return records.with_user(self.stock_user).with_context(allowed_company_ids=self.warehouse_company.ids)

    def test_delivery_belongs_to_the_warehouse_company(self):
        self.assertEqual(self.picking.company_id, self.warehouse_company)
        self.assertEqual(self.order.company_id, self.selling_company)

    def test_stock_user_reads_the_order_of_the_delivery(self):
        """Sin esto el formulario de la entrega no abre: lee sale_id."""
        picking = self._as_stock_user(self.picking)
        self.assertEqual(picking.sale_id.display_name, self.order.display_name)
        self.assertTrue(picking.sale_id.order_line.mapped("display_name"))

    def test_stock_user_validates_the_delivery(self):
        picking = self._as_stock_user(self.picking)
        picking.move_ids.write({"quantity": 3.0, "picked": True})
        picking.with_context(skip_sms=True).button_validate()
        self.assertEqual(self.picking.state, "done")
        self.assertEqual(self.order.order_line.qty_delivered, 3.0)

    def test_stock_user_can_not_write_on_the_order(self):
        """La lectura se ensancha; escribir sigue pidiendo permiso sobre la compañía."""
        order = self._as_stock_user(self.order)
        with self.assertRaises(AccessError):
            order.write({"client_order_ref": "nope"})

    def test_stock_user_does_not_see_unrelated_orders(self):
        other = (
            self.env["sale.order"]
            .with_company(self.selling_company)
            .create(
                {
                    "partner_id": self.partner.id,
                    "company_id": self.selling_company.id,
                    "order_line": [(0, 0, {"product_id": self.product.id, "product_uom_qty": 1.0})],
                }
            )
        )
        found = self._as_stock_user(self.env["sale.order"]).search([("id", "=", other.id)])
        self.assertFalse(found)
