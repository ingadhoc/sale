from odoo import Command
from odoo.addons.sale_product_pack.tests.common import TestSaleProductPackBase


class TestSaleStockProductPackUx(TestSaleProductPackBase):
    # Odoo 20 runs each test as _test_user: delivering a pack needs the stock side too
    _test_user_groups = TestSaleProductPackBase._test_user_groups + ("stock.group_stock_user",)

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.pack.type = "consu"
        cls.component1.is_storable = True
        cls.component2.is_storable = True
        cls.warehouse = cls.env["stock.warehouse"].search([("company_id", "=", cls.env.company.id)], limit=1)
        # One-step delivery: the test assumes a single outgoing picking.
        cls.warehouse.delivery_steps = "ship_only"
        cls.env["stock.quant"]._update_available_quantity(cls.component1, cls.warehouse.lot_stock_id, 20)
        cls.env["stock.quant"]._update_available_quantity(cls.component2, cls.warehouse.lot_stock_id, 20)

    def _create_return_moves(self, delivery_moves, qty_by_product):
        # Return moves built by hand: the wizard depends on the warehouse route.
        return_picking = self.env["stock.picking"].create(
            {
                "picking_type_id": delivery_moves[:1].picking_id.picking_type_id.id,
                "location_id": delivery_moves[:1].location_dest_id.id,
                "location_dest_id": delivery_moves[:1].location_id.id,
            }
        )
        for move in delivery_moves:
            qty = qty_by_product.get(move.product_id, 0.0)
            if not qty:
                continue
            self.env["stock.move"].create(
                {
                    "product_id": move.product_id.id,
                    "product_uom_qty": qty,
                    "quantity": qty,
                    "uom_id": move.uom_id.id,
                    "picking_id": return_picking.id,
                    "location_id": move.location_dest_id.id,
                    "location_dest_id": move.location_id.id,
                    "sale_line_id": move.sale_line_id.id,
                    "origin_returned_move_id": move.id,
                    "to_refund": True,
                    "state": "done",
                    "picked": True,
                }
            )
        return return_picking

    def test_quantity_returned_pack_after_component_return(self):
        """Returning a pack's components must update the pack line's own
        'quantity_returned', with no forced recompute."""
        pack_line = self._add_so_line()
        pack_line.product_uom_qty = 2
        sale = self.sale_order
        # sale_exception can turn action_confirm() into a no-op.
        if "ignore_exception" in sale._fields:
            sale.ignore_exception = True
        sale.action_confirm()
        self.assertEqual(sale.state, "sale", "action_confirm did not confirm the order.")
        picking = sale.picking_ids
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty
        picking.move_ids.picked = True
        picking.button_validate()
        self.assertEqual(
            picking.state,
            "done",
            "Delivery picking did not complete (button_validate likely "
            "returned a wizard action instead of validating directly).",
        )

        self.assertEqual(pack_line.quantity_returned, 0.0)

        # Return exactly 1 pack's worth of both components (proportional).
        delivery_moves = picking.move_ids.filtered(lambda m: m.state == "done")
        self.assertTrue(delivery_moves, "No completed delivery moves found to return.")
        self._create_return_moves(delivery_moves, {self.component1: 2.0, self.component2: 1.0})

        # No explicit invalidate/recompute call here: this must reflect the
        # return through normal field dependency tracking alone.
        self.assertEqual(pack_line.quantity_returned, 1.0)

    def test_quantity_returned_pack_with_service_component(self):
        """A consumable pack whose only component is a service is returned
        through its own moves: the component must not reset it to 0."""
        service = self.env["product.product"].create(
            {"name": "Pack service component", "type": "service", "company_id": self.company.id}
        )
        pack = self.env["product.product"].create(
            {
                "name": "Consumable pack with service",
                "company_id": self.company.id,
                "type": "consu",
                "pack_ok": True,
                "pack_type": "detailed",
                "pack_component_price": "totalized",
                "pack_line_ids": [Command.create({"product_id": service.id, "quantity": 1.5})],
            }
        )
        pack_line = self._add_so_line(product=pack)
        sale = self.sale_order
        # sale_exception can turn action_confirm() into a no-op.
        if "ignore_exception" in sale._fields:
            sale.ignore_exception = True
        sale.action_confirm()
        self.assertEqual(sale.state, "sale", "action_confirm did not confirm the order.")
        self.assertEqual(pack_line.pack_child_line_ids.product_id, service)
        picking = sale.picking_ids
        self.assertEqual(picking.move_ids.product_id, pack)
        picking.move_ids.quantity = 1
        picking.move_ids.picked = True
        picking.button_validate()
        self.assertEqual(picking.state, "done")

        self._create_return_moves(picking.move_ids, {pack: 1.0})

        self.assertEqual(pack_line.quantity_returned, 1.0)

    def _deliver_packs(self, qty_by_component):
        """Confirm 3 packs that create no move of their own and deliver part
        of their components, leaving the rest in a backorder."""
        self.pack.dont_create_move = True
        pack_line = self._add_so_line()
        pack_line.product_uom_qty = 3
        sale = self.sale_order
        # sale_exception can turn action_confirm() into a no-op.
        if "ignore_exception" in sale._fields:
            sale.ignore_exception = True
        sale.action_confirm()
        picking = sale.picking_ids
        self.assertEqual(picking.move_ids.product_id, self.component1 | self.component2)
        for move in picking.move_ids:
            move.quantity = qty_by_component[move.product_id]
        picking.move_ids.picked = True
        picking.with_context(skip_backorder=True).button_validate()
        self.assertEqual(picking.state, "done")
        # the pack's delivered qty is set when its components are recomputed, which reading them triggers
        self.assertEqual(
            {line.product_id: line.qty_delivered for line in pack_line.pack_child_line_ids}, qty_by_component
        )
        self.assertEqual(pack_line.qty_delivered, 1.0)
        return pack_line

    def _assert_cancelled(self, pack_line, qty_by_component):
        self.assertEqual(pack_line.product_uom_qty, 1.0)
        self.assertEqual(pack_line.qty_delivered, 1.0)
        for component in pack_line.pack_child_line_ids:
            self.assertEqual(component.product_uom_qty, qty_by_component[component.product_id])
        self.assertFalse(
            self.sale_order.picking_ids.move_ids.filtered(lambda m: m.state not in ("done", "cancel")),
            "Nothing should be left to deliver.",
        )

    def test_cancel_remaining_pack_line(self):
        """Cancelling the remaining qty of a detailed pack keeps the pack at
        what was delivered and does not order its components again."""
        delivered = {self.component1: 2.0, self.component2: 1.0}
        pack_line = self._deliver_packs(delivered)
        pack_line.button_cancel_remaining()
        self._assert_cancelled(pack_line, delivered)

    def test_cancel_remaining_pack_with_its_components(self):
        """The order's wizard selects the pack together with its components:
        the result is the same as cancelling the pack alone."""
        delivered = {self.component1: 2.0, self.component2: 1.0}
        pack_line = self._deliver_packs(delivered)
        self.sale_order.order_line.button_cancel_remaining()
        self._assert_cancelled(pack_line, delivered)

    def test_cancel_remaining_pack_with_uneven_components(self):
        """A component delivered beyond the delivered packs keeps what it
        delivered: the pack's qty is not spread back to its components."""
        delivered = {self.component1: 4.0, self.component2: 1.0}
        pack_line = self._deliver_packs(delivered)
        pack_line.button_cancel_remaining()
        self._assert_cancelled(pack_line, delivered)
