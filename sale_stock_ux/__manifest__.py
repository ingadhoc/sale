##############################################################################
#
#    Copyright (C) 2015  ADHOC SA  (http://www.adhoc.com.ar)
#    All Rights Reserved.
#
#    This program is free software: you can redistribute it and/or modify
#    it under the terms of the GNU Affero General Public License as
#    published by the Free Software Foundation, either version 3 of the
#    License, or (at your option) any later version.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU Affero General Public License for more details.
#
#    You should have received a copy of the GNU Affero General Public License
#    along with this program.  If not, see <http://www.gnu.org/licenses/>.
#
##############################################################################
{
    "name": "Sale Stock UX",
    "version": "20.0.1.2.0",
    "category": "Sales",
    "sequence": 14,
    "summary": "",
    "author": "ADHOC SA",
    "website": "www.adhoc.com.ar",
    "license": "AGPL-3",
    "images": [],
    "depends": [
        "sale_stock",
        "sale_ux",
        "stock_ux",
        "web",
        "product_stock_by_location",
    ],
    "data": [
        "security/ir.access.csv",
        "security/sale_stock_ux_security.xml",
        "views/sale_order_views.xml",
        "views/sale_order_line_views.xml",
        "views/stock_move_views.xml",
        "views/stock_picking_views.xml",
        "wizards/sale_order_cancel_remaining.xml",
        "wizards/sale_return_close.xml",
        "wizards/account_move_reversal_views.xml",
        "wizards/res_config_settings_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "sale_stock_ux/static/src/widgets/qty_at_date_widget.xml",
        ],
    },
    "demo": [],
    "test": [],
    "uninstall_hook": "uninstall_hook",
    "installable": True,
    "auto_install": ["sale_stock", "sale_ux", "stock_ux", "web"],
    "application": False,
}
