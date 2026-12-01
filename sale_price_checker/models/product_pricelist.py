##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo import fields, models


class ProductPricelist(models.Model):
    _inherit = "product.pricelist"

    show_in_price_checker = fields.Boolean(
        help="Allow the public price checker to show this pricelist when its id is passed in the URL.",
    )
