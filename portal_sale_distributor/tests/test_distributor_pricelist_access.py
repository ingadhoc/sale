##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo.exceptions import AccessError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestDistributorPricelistAccess(TransactionCase):
    """Un distribuidor es un usuario externo: lee las listas de precios para cotizar,
    pero no puede cambiarlas. No hay regla de registro que acote la escritura a las
    listas del propio distribuidor, así que el permiso de escritura dejaba a cualquiera
    modificar las listas de la empresa por RPC. Lo mismo vale para las categorías de
    producto y las unidades de medida, que son datos maestros de la compañía."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # la confirmación no depende de las reglas de excepción que traiga la base
        cls.env["exception.rule"].search([]).write({"active": False})
        cls.distributor = cls.env["res.users"].create(
            {
                "name": "Distribuidor test",
                "login": "distributor_pricelist_access_test",
                "company_id": cls.env.company.id,
                "company_ids": [(6, 0, cls.env.company.ids)],
                "group_ids": [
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
        cls.pricelist = cls.env["product.pricelist"].create(
            {
                "name": "Lista test",
                "item_ids": [(0, 0, {"compute_price": "fixed", "fixed_price": 10.0})],
            }
        )
        # La regla de sale.order del distribuidor solo deja operar pedidos de su propio partner
        cls.partner = cls.env["res.partner"].create(
            {"name": "Cliente test", "parent_id": cls.distributor.commercial_partner_id.id}
        )
        cls.product = cls.env["product.product"].create({"name": "Producto test", "list_price": 100.0})

    def test_distributor_reads_pricelists(self):
        pricelist = self.pricelist.with_user(self.distributor)
        self.assertEqual(pricelist.name, "Lista test")
        self.assertEqual(pricelist.item_ids.fixed_price, 10.0)

    def test_distributor_cannot_write_pricelist(self):
        with self.assertRaises(AccessError):
            self.pricelist.with_user(self.distributor).write({"name": "Cambiada"})

    def test_distributor_cannot_write_pricelist_item(self):
        with self.assertRaises(AccessError):
            self.pricelist.item_ids.with_user(self.distributor).write({"fixed_price": 1.0})

    def test_distributor_cannot_write_product_category(self):
        category = self.env["product.category"].create({"name": "Categoría test"})
        self.assertEqual(category.with_user(self.distributor).name, "Categoría test")
        with self.assertRaises(AccessError):
            category.with_user(self.distributor).write({"name": "Cambiada"})

    def test_distributor_cannot_write_uom(self):
        uom = self.env.ref("uom.product_uom_unit")
        self.assertTrue(uom.with_user(self.distributor).name)
        with self.assertRaises(AccessError):
            uom.with_user(self.distributor).write({"name": "Cambiada"})

    def test_distributor_can_quote_and_confirm_with_pricelist(self):
        """Sacar la escritura no debe romper el trabajo del distribuidor: cotiza con
        una lista de precios asignada y confirma la cotización."""
        order = (
            self.env["sale.order"]
            .with_user(self.distributor)
            .create(
                {
                    "partner_id": self.partner.id,
                    "pricelist_id": self.pricelist.id,
                    "order_line": [(0, 0, {"product_id": self.product.id, "product_uom_qty": 2.0})],
                }
            )
        )
        self.assertEqual(order.order_line.price_unit, 10.0)
        order.action_confirm_distributor()
        self.assertEqual(order.state, "sale")
