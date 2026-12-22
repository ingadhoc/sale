##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from . import models
from . import wizards


def uninstall_hook(env):
    # Otherwise reading a sale order would be left without any company restriction.
    for xml_id in ("sale.sale_order_comp_rule", "sale.sale_order_line_comp_rule"):
        access = env.ref(xml_id, raise_if_not_found=False)
        if access:
            access.operation = "crud"
