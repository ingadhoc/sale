<<<<<<< HEAD
||||||| MERGE BASE
=======
##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
import logging

from odoo import _, models

_logger = logging.getLogger(__name__)


class StockReturnPicking(models.TransientModel):
    _inherit = "stock.return.picking"

    def action_create_exchanges(self):
        # An exchange restocks the same products: the SO/PO quantities must not change
        self.product_return_moves.to_refund = False
        return super(StockReturnPicking, self.with_context(is_exchange_move=True)).action_create_exchanges()

    def action_create_returns(self):
        self.ensure_one()
        if self._is_return_of_sale_return() and not self.env.context.get("skip_return_of_sale_return_check"):
            return self._action_warn_return_of_sale_return()
        return super().action_create_returns()

    def _is_return_of_sale_return(self):
        """Return True when the picking is itself a customer return of a sale order.

        Sending back to the customer goods that came back through a chain of returns
        can leave the sale order inconsistent in delivered quantities and invoice
        status. It is not blocked: the user is warned and can go on. Exchanges
        (``is_exchange_move``) create their counter-delivery in a controlled way and
        are left out.
        """
        if self.env.context.get("is_exchange_move"):
            return False
        picking = self.picking_id
        # Only moves from or to the customer change the order quantities:
        # returning an internal step of a multi-step delivery is harmless.
        return bool(
            picking.return_id
            and picking.sale_id
            and "customer" in (picking.location_id.usage, picking.location_dest_id.usage)
        )

    def _action_warn_return_of_sale_return(self):
        """Reopen the same wizard showing the non-blocking warning."""
        self.ensure_one()
        _logger.info(
            "Return of a return linked to sale order %s (picking %s): asking the user to confirm.",
            self.picking_id.sale_id.display_name,
            self.picking_id.name,
        )
        return {
            "name": _("Devolución de una devolución"),
            "type": "ir.actions.act_window",
            "res_model": "stock.return.picking",
            "res_id": self.id,
            "view_id": self.env.ref("stock.view_stock_return_picking_form").id,
            "view_mode": "form",
            "target": "new",
            "context": dict(self.env.context, show_return_of_return_warning=True),
        }


class StockReturnPickingLine(models.TransientModel):
    _inherit = "stock.return.picking.line"

    def _prepare_move_default_values(self, new_picking):
        vals = super()._prepare_move_default_values(new_picking)
        if self.env.context.get("is_exchange_move"):
            vals["is_exchange_move"] = True
        return vals

    def _prepare_picking_default_values_based_on(self, picking):
        vals = super()._prepare_picking_default_values_based_on(picking)
        if self.env.context.get("is_exchange_move"):
            vals["is_exchange_move"] = True
        return vals

>>>>>>> FORWARD PORTED
