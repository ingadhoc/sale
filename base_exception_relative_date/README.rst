.. |company| replace:: ADHOC SA

.. |company_logo| image:: https://raw.githubusercontent.com/ingadhoc/maintainer-tools/master/resources/adhoc-logo.png
   :alt: ADHOC SA
   :target: https://www.adhoc.com.ar

.. |icon| image:: https://raw.githubusercontent.com/ingadhoc/maintainer-tools/master/resources/adhoc-icon.png

.. image:: https://img.shields.io/badge/license-AGPL--3-blue.png
   :target: https://www.gnu.org/licenses/agpl
   :alt: License: AGPL-3

============================
Base Exception Relative Date
============================

Adds a relative date condition to exception rules of type "By domain", so a
user can block, for example, quotations dated more than 10 days ago without
debug mode and without writing the domain by hand.

#. The rule gets a "Relative date" row: a date field of the rule's model, a
   condition, an amount and a unit (days, weeks, months or years). The row
   reads as one phrase, e.g. "Order Date · more than ... ago · 10 · days".
#. The conditions are: more than ... ago, since ... ago, until ... from now
   and more than ... from now.
#. A preview shows the dates the condition covers today, e.g. "Order Date up
   to 12/10/2026".
#. The condition is added to the rule's domain as a relative value
   (``today -10d``), so it moves with the current date and the rule never
   needs to be edited.

Installation
============

To install this module, you need to:

#. Only need to install the module

Configuration
=============

To configure this module, you need to:

#. Open an exception rule of type "By domain".
#. Choose the date field, the condition, the amount and the unit in
   "Relative date". Leave the date field empty to use only the domain.

Usage
=====

To use this module, you need to:

#. The rule is checked like any other exception rule, with the date of the
   moment of the check.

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
