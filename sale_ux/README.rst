.. |company| replace:: ADHOC SA

.. |company_logo| image:: https://raw.githubusercontent.com/ingadhoc/maintainer-tools/master/resources/adhoc-logo.png
   :alt: ADHOC SA
   :target: https://www.adhoc.com.ar

.. |icon| image:: https://raw.githubusercontent.com/ingadhoc/maintainer-tools/master/resources/adhoc-icon.png

.. image:: https://img.shields.io/badge/license-AGPL--3-blue.png
   :target: https://www.gnu.org/licenses/agpl
   :alt: License: AGPL-3

=======
Sale UX
=======

Several Improvements to sales:

#. Make sale quotations menu not visible.
#. Add filters in the sale order view
#. Make sale orders menu show all sale records (quotations, and confirmed ones). Make that, by default, links to sale orders shows "sale" data and not only "quotation" data.
#. Add option in settings to show "Customer Reference" field on Sale Order tree view and in the main section of the form view.
#. Add a menu item on Orders for "Sale Order Lines" and improve views with more fields.
#. Allow cancel sales orders in locked state. The order stays locked after cancelling.
#. Fix in button "Create invoice" in sale orders, to create a refund invoice if the sale order amount it's zero and the line's quantities are negative (because of a return). Without this fix, when the OV is $0.00 and the refund is made, it proposes to make an FA instead of an NC.
#. Block cancellation of a sale order if there is a related invoice in a state different from "draft" or "cancel".
   Customer invoices (out_invoice) are excluded if they have been reversed.
   Customer debit notes (out_debit) are excluded if they are fully paid.
#. Apply those same cancellation checks to the "Cancel" action of the sale orders list view. The standard mass cancel wizard cancelled the orders without running them, so confirmed orders with posted invoices (or, with sale_stock_ux, done deliveries) could be cancelled from the list.
#. In sale.order.form, we rename the field price_subtotal and price_total of the sale order lines to "Subtotal" and "Total" respectively.
#. Add selection field to force "Invoiced" status of a sale order, available only for admin with tec features.
#. Add options in settings to allow any user as salesman and sales teams member (portal or internal)
#. Add a setting to create an analytic account without company when confirming the sale (requires enabling analytics accounting)
#. Add the field "Internal Notes" in the sales order form and the setting to allow propagating the "Internal Notes / terms & conditions" to invoices.
#. Do not use fiscal positions on prices. By default, when using fiscal position and taxes included on the price on sale orders, the price used on the sale line will be the price without the tax being replaced. We added the possibility to take that functionality, or not, with the setting "deduct price-included taxes" in fiscal positions. There are some issues where this is already discussed in odoo standard. For eg. https://github.com/odoo/odoo/issues/66875
#. Keeps the "Update Prices" button on the sale order, visible to all users, and logs in the chatter that the prices were recomputed. Odoo 20 recomputes prices only when the pricelist changes, and here prices change daily with the exchange rate.
#. Add a setting to choose the size (50, 100 or 150 px) of the product image shown on the quotation report. The image itself is shown with the Odoo company setting "Display Product Images".
#. Add a setting for automatic cancellation of quotations
#. Modifying the discount and changing the price list of a blocked sales order is prevented. This error occurs when working in the same form view in more than one tab at the same time. Adding lines to a blocked sales order is not prevented.
#. Add setting to automatically select all available documents from PDF Quote Builder.
#. Add the field "Amount to Invoice" and "Un-invoiced" in the sale order list view.
#. When duplicating a Sale Order, a message is logged in the new order indicating the origin.
#. Allows selecting default values to assign price lists by companies and by user with the field `specific_property_product_pricelist`. It also ensures that when creating a contact, if it is not defined, it will not be set for the company you are currently on (we consider this to be an Odoo bug).
#. Add the field "Un-invoiced" (amount_uninvoiced) in the sale order to show the uninvoiced amount.
#. Prevents writing in certain fields in blocked sales orders.
#. Deleting price lists with confirmed sale orders is not permitted.
#. Prevents deleting sale orders when they have associated invoices, preserving traceability.
#. Add an action to assign an analytic account to sale order lines. Since v19 the analytic account is no longer a sale order header field: it lives in each line's analytic distribution, and the distribution widget does not allow creating analytic accounts inline. Select one or more sale orders in the list (or open one) and, in the actions menu, look for 'Set analytic account on lines'. A wizard lists the order lines (sections and notes excluded) with a checkbox per line plus a 'Select All' toggle, lets you pick or create an analytic account (the plan field feeds the quick-create), and assigns it at 100% to the selected lines.
#. Add the optional column "Price per Product Unit" on the sale order lines (hidden by default): for lines sold in another unit of the same reference (e.g. a packaging), it shows the unit price in the product unit, for instance per kg, with the same tax criteria as the printed quotation. It is editable both ways and keeps a manual price, so a quantity change does not reset it. Localizations set the tax criteria by implementing `_get_report_price_unit()` on the sale order line.
#. Add the setting "Show Product Unit on Quotations & Invoices": on the quotation PDF and the online quotation, lines sold in another unit of the same reference show quantity and unit price in the product unit, with the line unit as a secondary detail. With the setting enabled that price is also the one that rules: it is rounded to the decimals of "Product Price" and the unit price of the line follows it, so the quantity and the price of the printed document multiply into the subtotal of the line. Those lines are also invoiced in the unit of the product, so the invoice states the same price the quotation printed; a quantity that does not convert into the decimals of an invoice line, such as 7 bags of 1/3 kg, is invoiced in the unit of the line instead. Without the setting the unit price of the line rules, and the price per product unit carries four decimals so that quantity x unit price still matches the subtotal.
#. Add a "Prices" tab on the product form listing every pricelist (those with "Show in products" enabled) with the price it gives for that product. Each row has a button that opens the rules of that pricelist applying to the product, so the price can be edited without going to the pricelist. The list uses the domain of the pricing engine, so it also shows the global and category rules that set the price and are not loaded on the product, ordered most specific first. Creating a rule from there already comes with the pricelist and the product set.
#. With the company setting "Line Numbers" on, number only the lines with a product: sections, subsections and notes get no number, as in 19. The summary rows of a section with "Collapse Composition" get none either, so the numbers of the form, the report and the online quotation match. It applies to the order form, the quotation report and the online quotation.
#. Add a setting to restrict the delivery address of a sales order to the addresses of the customer (and of its parent company). Odoo offers every contact of the database, so on a customer with branches the salesperson has to find the right one among all of them, and can pick the address of another customer by mistake. The setting is off by default, because delivering to a third party (drop shipping, a building site) is a valid case.
#. Turn on the "Mandatory Product" setting when the module is installed, so a sale order line cannot be confirmed without a product, and show the "Product Variant" column on the order lines by default, so the line can be searched by variant. Both are defaults: the setting can be turned off in Sales settings, and a user who hides or shows that column keeps their own choice.
#. Add the setting "Print only the description on documents": with it on, the lines with a product of the quotation, the sale order and the customer invoice print only the description of the line, on the PDF and on the online document. The description can be the one written by the salesperson or the one the product carries. A line without a description keeps printing the product name, and a line without a product is printed as always. Rental lines are left out, because Odoo writes the rented period in their description and the customer would not see what is being rented; an order can mix rental lines with ordinary ones, so it is decided line by line. The setting is for the whole database and does not change what the line stores, so nothing changes for accounting, stock or the localizations that report the invoice.

Installation
============

To install this module, you need to:

#. Only need to install the module

Configuration
=============

To configure this module, you need to:

#. Nothing to configure

Usage
=====

To use this module, you need to:

#. To view Sale Orders Lines, go to: Sales/Sales/Sale Lines

.. image:: https://odoo-community.org/website/image/ir.attachment/5784_f2813bd/datas
   :alt: Try me on Runbot
   :target: http://runbot.adhoc.com.ar/

Bug Tracker
===========

Bugs are tracked on `GitHub Issues
<https://github.com/ingadhoc/sale/issues>`_. In case of trouble, please
check there if your issue has already been reported. If you spotted it first,
help us smashing it by providing a detailed and welcomed feedback.

Credits
=======

Images
------

* |company| |icon|

Contributors
------------

Maintainer
----------

|company_logo|

This module is maintained by the |company|.

To contribute to this module, please visit https://www.adhoc.com.ar.
