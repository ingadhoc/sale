##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
import base64
import io
import re

from odoo import Command
from odoo.tests import HttpCase, TransactionCase, tagged
from PIL import Image

# 1x1 png
IMAGE = b"iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


@tagged("post_install", "-at_install")
class TestReportProductImage(TransactionCase):
    """La imagen del producto viaja embebida en el reporte, no como enlace.

    Con un enlace a /web/image el PDF se arma con la sesion de quien lo pide, y un
    usuario de portal no puede leer los productos que no estan publicados en el sitio
    web: la regla de website_sale se lo bloquea y la foto sale vacia.
    """

    def _render_image_cell(self, order):
        html = self.env["ir.actions.report"]._render_qweb_html("sale.report_saleorder", order.ids)[0]
        cell = re.search(rb'<td[^>]*name="td_image".*?</td>', html, re.S)
        self.assertTrue(cell, "El reporte no trae la columna de imagen")
        return cell.group(0).decode()

    def test_product_image_is_embedded(self):
        self.env["ir.config_parameter"].sudo().set_param("sale_ux.show_product_image_on_report", "True")
        product = self.env["product.product"].create({"name": "Report image", "image_1920": IMAGE})
        self.assertTrue(product.image_sale_order)
        order = self.env["sale.order"].create(
            {
                "partner_id": self.env["res.partner"].create({"name": "Report image customer"}).id,
                "order_line": [Command.create({"product_id": product.id, "product_uom_qty": 1})],
            }
        )

        cell = self._render_image_cell(order)

        self.assertIn("data:image", cell)
        self.assertNotIn("/web/image", cell)


@tagged("post_install", "-at_install")
class TestPortalProductImage(HttpCase):
    def setUp(self):
        super().setUp()
        self.product = self.env["product.product"].create({"name": "Portal image", "image_1920": IMAGE})
        self.order = self.env["sale.order"].create(
            {
                "partner_id": self.env["res.partner"].create({"name": "Portal image customer"}).id,
                "order_line": [Command.create({"product_id": self.product.id, "product_uom_qty": 1})],
            }
        )
        self.order.action_quotation_sent()

    def _get_portal_product_cell(self):
        # anonymous customer with the access token: the product is not readable for them
        response = self.url_open(self.order.get_portal_url())
        self.assertEqual(response.status_code, 200)
        cell = re.search(r'<td[^>]*name="td_product_name".*?</td>', response.text, re.S)
        self.assertTrue(cell, "The online quotation has no product cell")
        return cell.group(0)

    def test_online_quotation_follows_the_setting(self):
        params = self.env["ir.config_parameter"].sudo()

        params.set_param("sale_ux.show_product_image_on_report", "True")
        self.assertIn("data:image", self._get_portal_product_cell())

        params.set_param("sale_ux.show_product_image_on_report", False)
        self.assertNotIn("data:image", self._get_portal_product_cell())

    def test_online_quotation_shows_the_variant_image(self):
        self.env["ir.config_parameter"].sudo().set_param("sale_ux.show_product_image_on_report", "True")
        stream = io.BytesIO()
        Image.new("RGB", (1, 1), "red").save(stream, format="PNG")
        self.product.image_variant_1920 = base64.b64encode(stream.getvalue())
        template_image = self.product.product_tmpl_id.image_128.decode()
        variant_image = self.product.image_variant_128.decode()
        self.assertNotEqual(variant_image, template_image)

        cell = self._get_portal_product_cell()

        self.assertIn(variant_image, cell)
        self.assertNotIn(template_image, cell)
