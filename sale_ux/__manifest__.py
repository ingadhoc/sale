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
    "name": "Sale UX",
    "version": "20.0.1.10.0",
    "category": "Sales",
    "sequence": 14,
    "summary": "",
    "author": "ADHOC SA",
    "website": "www.adhoc.com.ar",
    "license": "AGPL-3",
    "images": [],
    "depends": [
        "sale",
        "account_ux",
        "sale_management",
    ],
    "data": [
        "wizards/sale_analytic_distribution_wizard_views.xml",
        "security/sale_ux_security.xml",
        "views/account_views.xml",
        "views/sale_order_views.xml",
        "views/sale_order_line_views.xml",
        "views/sale_reports.xml",
        "views/sale_portal_template.xml",
        "views/res_partner_view.xml",
        "views/sale_order_line_lost_reason_views.xml",
        "views/sale_report_views.xml",
        "views/res_config_settings_views.xml",
        "views/account_fiscal_position_views.xml",
        "views/product_template_views.xml",
        "views/product_pricelist_views.xml",
        "views/product_template_pricelist_views.xml",
        "data/ir_config_parameter_data.xml",
        "data/ir_cron.xml",
        "security/ir.access.csv",
    ],
    "assets": {
        "web.assets_backend": [
            "sale_ux/static/src/js/sale_product_field.js",
            "sale_ux/static/src/scss/sale_line_number.scss",
            "sale_ux/static/src/views/sale_template_dropdown.xml",
        ],
        "web.assets_tests": [
            "sale_ux/static/tests/tours/*.js",
        ],
    },
    "demo": [],
    "installable": True,
    "auto_install": False,
    "application": False,
}
