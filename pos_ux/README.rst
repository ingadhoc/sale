.. |company| replace:: ADHOC SA

.. |company_logo| image:: https://raw.githubusercontent.com/ingadhoc/maintainer-tools/master/resources/adhoc-logo.png
   :alt: ADHOC SA
   :target: https://www.adhoc.com.ar

.. |icon| image:: https://raw.githubusercontent.com/ingadhoc/maintainer-tools/master/resources/adhoc-icon.png

.. image:: https://img.shields.io/badge/license-AGPL--3-blue.png
   :target: https://www.gnu.org/licenses/agpl
   :alt: License: AGPL-3

================
Point of Sale UX
================

1. Setting "Billing behavior" with billing options:

   a. **Invoice on demand**: the user can check to invoice.

   b. **By default invoice**: invoice is issued by default.
      It is allowed to change to not invoice

   c. **Always Invoice**: invoice is always issued

2. **Adds the contingency mode** for when connection fails. While the session is
   in contingency, the invoice PDF is not downloaded when validating a payment,
   even if the "Download Invoice" setting of the point of sale is on.

3. **Default order customer**: setting that pre-selects a partner on every POS
   order that starts without one, including the empty order the POS reuses when
   it opens. Useful for B2C points of sale where most sales go to a generic
   anonymous customer. It is not the "Default Customer" of the point of sale,
   which Odoo uses for the session closing entries.

4. **Block session close when there are paid orders without invoice**. Only
   applies when the billing behavior is set to "Always Invoice". Use the
   "Generate invoices" button in the session backend to invoice the pending
   orders before closing the session.

5. **Invoiced / Not Invoiced pill in the orders list**. Paid orders show a
   badge in the ticket screen indicating whether they were already invoiced,
   so the cashier can tell at a glance which orders are still pending.


11. **Update of an open register after a database update**. When the database
    is updated with registers open, they keep running the screen they loaded
    before the update and may get stuck. This module adds:

    a. An "Update Register" item in the register menu, next to "Reload Data",
       that does a full reload (local data, cache and service worker), so the
       register comes back with the last version.

    b. A check of the POS files stamp (the ``unique`` of the
       ``point_of_sale.assets_prod`` bundle) on startup, on reconnection, when
       closing the register, and whenever the ``ir.cron`` of this module
       notices the stamp changed and tells the open registers through the bus.
       An outdated register shows a sticky warning and reloads on its own once
       it stays free for a minute.

    Neither of them reloads when there are paid orders that did not reach the
    server, or without connection: the reload deletes the local data.

Installation
============

To install this module, you need to:

#. Nothing, it is installed automatically together with Point of Sale
   (``auto_install``).

Configuration
=============

To configure this module, you need to:

#.

Usage
=====

To use this module, you need to:

#.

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
