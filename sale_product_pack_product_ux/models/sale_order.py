##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo import models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _get_product_catalog_default_prices(self, products, **kwargs):
        return super()._get_product_catalog_default_prices(products.with_context(whole_pack_price=True), **kwargs)
