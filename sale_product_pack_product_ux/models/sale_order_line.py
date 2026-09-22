##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo import models


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    def _get_pack_descendant_lines(self):
        self.ensure_one()
        lines = self.env["sale.order.line"]
        for child in self.pack_child_line_ids:
            lines |= child | child._get_pack_descendant_lines()
        return lines

    def _get_whole_pack_discounted_price(self):
        self.ensure_one()
        price = self._get_discounted_price()
        if not self.product_uom_qty:
            return price
        for line in self._get_pack_descendant_lines():
            price += line._get_discounted_price() * line.product_uom_qty / self.product_uom_qty
        return price

    def _get_catalog_unit_price(self, parent_record, **kwargs):
        if len(self) == 1 and self.pack_child_line_ids:
            return self._get_whole_pack_discounted_price()
        return super()._get_catalog_unit_price(parent_record, **kwargs)
