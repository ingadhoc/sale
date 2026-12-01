##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
import json
from datetime import timedelta

from odoo.addons.account.tests.common import AccountTestInvoicingHttpCommon
from odoo.addons.sale_price_checker.controllers.main import TOKEN_SCOPE
from odoo.tests import tagged
from odoo.tools.misc import format_amount, hash_sign


@tagged("post_install", "-at_install")
class TestPriceChecker(AccountTestInvoicingHttpCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.company_data["company"]
        cls.tax_included = cls.env["account.tax"].create(
            {
                "name": "Price Checker 21% included",
                "amount_type": "percent",
                "amount": 21.0,
                "type_tax_use": "sale",
                "price_include_override": "tax_included",
                "company_id": cls.company.id,
            }
        )
        cls.tax_excluded = cls.tax_included.copy(
            {
                "name": "Price Checker 21% excluded",
                "price_include_override": "tax_excluded",
            }
        )
        cls.product = cls.env["product.product"].create(
            {
                "name": "Price Checker Product",
                "barcode": "PRICECHECKER01",
                "list_price": 12100.0,
                "sale_ok": True,
                "taxes_id": [(6, 0, cls.tax_included.ids)],
            }
        )

    def _token(self, company_id=None, pricelist_id=None, expiration=None):
        values = {"company_id": company_id or self.company.id, "pricelist_id": pricelist_id}
        return hash_sign(self.env(su=True), TOKEN_SCOPE, values, expiration=expiration or timedelta(hours=1))

    def _lookup(self, barcode="PRICECHECKER01", pricelist_id=None, token=None):
        params = {"barcode": barcode, "token": token or self._token(pricelist_id=pricelist_id)}
        response = self.url_open(
            f"/price-checker/{self.company.id}/lookup",
            data=json.dumps({"jsonrpc": "2.0", "method": "call", "params": params}),
            headers={"Content-Type": "application/json"},
        )
        return response.json()["result"]

    def _formatted(self, amount):
        return format_amount(self.env, amount, self.company.currency_id, lang_code=self.company.partner_id.lang)

    def test_tax_included_in_price(self):
        result = self._lookup()
        self.assertTrue(result["found"])
        self.assertEqual(result["price"], self._formatted(12100.0))
        self.assertEqual(result["price_untaxed"], self._formatted(10000.0))

    def test_tax_excluded_from_price(self):
        self.product.taxes_id = self.tax_excluded
        result = self._lookup()
        self.assertEqual(result["price"], self._formatted(14641.0))
        self.assertEqual(result["price_untaxed"], self._formatted(12100.0))

    def test_without_taxes(self):
        self.product.taxes_id = False
        result = self._lookup()
        self.assertEqual(result["price"], self._formatted(12100.0))
        self.assertFalse(result["price_untaxed"])

    def _create_pricelist(self):
        self.env.ref("base.group_user").sudo().write(
            {"implied_ids": [(4, self.env.ref("product.group_product_pricelist").id)]}
        )
        self.env.transaction.invalidate_ormcache("groups")
        return self.env["product.pricelist"].create(
            {
                "name": "Price Checker 10% off",
                "company_id": self.company.id,
                "currency_id": self.company.currency_id.id,
                "item_ids": [
                    (
                        0,
                        0,
                        {
                            "compute_price": "discount",
                            "price_discount": 10.0,
                            "applied_on": "3_global",
                        },
                    )
                ],
            }
        )

    def test_pricelist_with_tax_included(self):
        pricelist = self._create_pricelist()
        self.company.price_checker_pricelist_id = pricelist
        result = self._lookup()
        self.assertEqual(result["price"], self._formatted(10890.0))
        self.assertEqual(result["price_untaxed"], self._formatted(9000.0))

    def test_pricelist_override_requires_flag(self):
        pricelist = self._create_pricelist()
        self.assertFalse(self._lookup(pricelist_id=pricelist.id)["found"])
        pricelist.show_in_price_checker = True
        result = self._lookup(pricelist_id=pricelist.id)
        self.assertEqual(result["price"], self._formatted(10890.0))

    def test_lookup_requires_valid_token(self):
        self.assertTrue(self._lookup()["found"])
        for token in (
            "not-a-token",
            self._token(company_id=self.company.id + 1),
            self._token(expiration=timedelta(hours=-1)),
        ):
            result = self._lookup(token=token)
            self.assertFalse(result["found"])
            self.assertTrue(result["invalid_token"])

    def test_image_requires_signed_url(self):
        image_url = self._lookup()["image_url"]
        self.assertEqual(self.url_open(image_url).status_code, 200)
        self.assertEqual(self.url_open(f"/price-checker/image/{self.product.id}").status_code, 404)
        other_product = self.product.copy({"barcode": "PRICECHECKER02"})
        forged_url = image_url.replace(f"/image/{self.product.id}?", f"/image/{other_product.id}?")
        self.assertEqual(self.url_open(forged_url).status_code, 404)
