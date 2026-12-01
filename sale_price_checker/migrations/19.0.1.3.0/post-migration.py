##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################


def migrate(cr, version):
    """Keep the company default price checker pricelists allowed in the URL."""
    cr.execute(
        """
        UPDATE product_pricelist pl
           SET show_in_price_checker = TRUE
          FROM res_company c
         WHERE c.price_checker_pricelist_id = pl.id
        """
    )
