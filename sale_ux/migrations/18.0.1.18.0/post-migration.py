import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
<<<<<<< 28658a7511526bbd0369c543c5af7e37e302e1f6
    if "image_sale_order" in env["product.template"]._fields:
        product_ids = env["product.template"].search([("image_128", "!=", False), ("image_sale_order", "=", False)])
        for i in range(0, len(product_ids), 100):
            product_chunk = product_ids[i : i + 100]
            product_chunk._compute_image_sale_order()
            _logger.info("Recomputed image_sale_order for %d products", i + 100)
||||||| 299d538f3b3932035028c46f68690a10af5f1333
    product_ids = env["product.template"].search([("image_128", "!=", False), ("image_sale_order", "=", False)])
    for i in range(0, len(product_ids), 100):
        product_chunk = product_ids[i : i + 100]
        product_chunk._compute_image_sale_order()
        _logger.info("Recomputed image_sale_order for %d products", i + 100)
=======
    ProductTemplate = env["product.template"]
    product_ids = ProductTemplate.search([("image_128", "!=", False), ("image_sale_order", "=", False)]).ids
    for i in range(0, len(product_ids), 100):
        product_chunk = ProductTemplate.browse(product_ids[i : i + 100])
        product_chunk._compute_image_sale_order()
        # Flush and clear the env cache: otherwise every chunk's images stay in memory.
        env.invalidate_all()
        _logger.info("Recomputed image_sale_order for %d products", min(i + 100, len(product_ids)))
>>>>>>> 1100e156aeb9f78e7c0fa820b6a1debccdab6d1c
