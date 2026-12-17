##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase


class TestDistributorWriteAccess(TransactionCase):
    """El distribuidor es un cliente: lee listas de precios, unidades, categorías y
    stock para cargar sus pedidos, pero no los modifica. La confirmación del pedido
    corre como superusuario, así que vender no necesita esa escritura."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.ref("base.main_company")
        cls.warehouse = cls.env["stock.warehouse"].search([("company_id", "=", cls.company.id)], limit=1)
        cls.distributor = cls.env["res.users"].create(
            {
                "name": "Distribuidor escritura",
                "login": "distributor_write_access_test",
                "email": "distributor_write_access_test@example.com",
                "company_id": cls.company.id,
                "company_ids": [(6, 0, cls.company.ids)],
                "groups_id": [
                    (
                        6,
                        0,
                        [
                            cls.env.ref("base.group_portal").id,
                            cls.env.ref("portal_backend.group_portal_backend").id,
                            cls.env.ref("portal_sale_distributor.group_portal_backend_distributor").id,
                        ],
                    )
                ],
            }
        )
        cls.env["exception.rule"].search([("model", "in", ("sale.order", "sale.order.line"))]).write({"active": False})
        cls.product = cls.env["product.product"].create(
            {"name": "Producto distribuidor", "type": "consu", "is_storable": True, "list_price": 100.0}
        )
        cls.env["stock.quant"]._update_available_quantity(cls.product, cls.warehouse.lot_stock_id, 10)
        cls.pricelist = cls.env["product.pricelist"].create(
            {
                "name": "Lista distribuidores",
                "company_id": cls.company.id,
                "item_ids": [
                    (0, 0, {"applied_on": "0_product_variant", "product_id": cls.product.id, "fixed_price": 80.0})
                ],
            }
        )
        cls.distributor.partner_id.commercial_partner_id.property_product_pricelist = cls.pricelist

    def _create_order(self, quantity=1.0):
        return (
            self.env["sale.order"]
            .with_user(self.distributor)
            .create(
                {
                    "partner_id": self.distributor.partner_id.commercial_partner_id.id,
                    "order_line": [(0, 0, {"product_id": self.product.id, "product_uom_qty": quantity})],
                }
            )
        )

    def test_distributor_cannot_write_shared_records(self):
        order = self._create_order()
        order.with_user(self.distributor).action_confirm_distributor()
        writes = [
            (self.pricelist, {"name": "Cambiada"}),
            (self.pricelist.item_ids, {"fixed_price": 1.0}),
            (self.product.categ_id, {"name": "Cambiada"}),
            (self.product.uom_id, {"name": "Cambiada"}),
            (self.warehouse.lot_stock_id, {"name": "Cambiada"}),
            (self.env["stock.route"].search([], limit=1), {"name": "Cambiada"}),
            (
                self.env["stock.quant"].search([("product_id", "=", self.product.id)], limit=1),
                {"inventory_quantity": 1},
            ),
            (order.order_line.move_ids, {"name": "Cambiada"}),
        ]
        for record, vals in writes:
            if not record:
                continue
            with self.subTest(model=record._name):
                with self.assertRaises(AccessError):
                    record.with_user(self.distributor).write(vals)

    def test_distributor_sells_and_changes_quantity(self):
        order = self._create_order()
        self.assertEqual(order.order_line.price_unit, 80.0)
        order.with_user(self.distributor).action_confirm_distributor()
        self.assertEqual(order.state, "sale")
        order.order_line.with_user(self.distributor).write({"product_uom_qty": 3.0})
        self.assertEqual(sum(order.order_line.move_ids.mapped("product_uom_qty")), 3.0)
