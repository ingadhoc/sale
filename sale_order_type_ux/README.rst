.. |company| replace:: ADHOC SA

.. |company_logo| image:: https://raw.githubusercontent.com/ingadhoc/maintainer-tools/master/resources/adhoc-logo.png
   :alt: ADHOC SA
   :target: https://www.adhoc.com.ar

.. |icon| image:: https://raw.githubusercontent.com/ingadhoc/maintainer-tools/master/resources/adhoc-icon.png

.. image:: https://img.shields.io/badge/license-AGPL--3-blue.png
   :target: https://www.gnu.org/licenses/agpl
   :alt: License: AGPL-3

===================
Sale Order Type Ux
===================

* This module adds in the list view of sale.order.type the field sequence to be able to sort by that field.
* We also make type field on sale orders readonly on states different from draft and sent.
* Also add tracking to same field.
* Add new behavior to the onchage sale type in invoice, to change the company.
* Set in Invoice view form the field "Sale Type" readonly to states different than "draft".
* Add fiscal position on sale types.
* Allows select journal from another company.
* Allows select a warehouse from another company, as the sale order does in Odoo 20. It is
  what makes it possible for a company to sell the stock of another one without choosing
  the warehouse by hand on every order. The operation type still has to belong to that
  warehouse.
* Add an operation type on sale types, limited to the delivery operation types of the
  warehouse of the type. The deliveries of the orders with that type use it, so it is
  possible to choose, for instance, the delivery slip book from the sale order type.
  With deliveries in two or three steps only the last step, the one that goes to the
  customer, uses it. If it is empty the behaviour is the usual one.
* When the order type invoices in another company, the invoice gets the fiscal position
  of that company and its taxes, instead of keeping the ones of the company that sells.
  Unless the order type already has a fiscal position, which is kept as it is.
* When the invoice company of the type is not active in the company selector, the form
  shows a warning next to the invoice journal: its journals cannot be loaded until that
  company is activated.
* Integration between Portal and Sale Order Type module:

 - New access record to sale type model for portal users
 - Make invisible sale order type for portal users.

* If installed after some sales have been confirmed, it sets the "Default" sales order type on them.

Installation
============

To install this module, you need to:

#. Only need to install the module.

Configuration
=============

To configure this module, you need to:

#. Nothing to configure

Usage
=====

To use this module, you need to:

#. Just usage.

.. image:: https://odoo-community.org/website/image/ir.attachment/5784_f2813bd/datas
   :alt: Try me on Runbot
   :target: http://runbot.adhoc.com.ar/

Bug Tracker
===========

Bugs are tracked on `GitHub Issues
<https://github.com/ingadhoc/{project_repo}/issues>`_. In case of trouble, please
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
