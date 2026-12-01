##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo import http
from odoo.http import request
from odoo.tools.misc import format_amount


class PriceCheckerController(http.Controller):
    def _resolve(self, company_id=None, pricelist_id=None):
        """Return (company, pricelist) or None if any id is invalid/archived.

        When ``company_id`` is ``None`` (bare ``/price-checker`` URL), use the
        frontend company: the current website's one, or the public user's when
        website is not installed.

        ``pricelist`` may be an empty recordset — that's the ``lst_price``
        fallback path downstream. It happens when no override is requested
        and either the company has no default pricelist configured or the
        Pricelists feature is turned off system-wide.

        When ``pricelist_id`` is passed in the URL but the Pricelists
        feature is off, the URL form is rejected (returns ``None``).
        """
        if company_id is None:
            company = request.env(su=True).company.exists()
        else:
            company = request.env["res.company"].sudo().search([("id", "=", company_id)], limit=1)
        if not company:
            return None

        pricelists_enabled = request.env["res.company"].sudo()._price_checker_pricelists_enabled()

        if pricelist_id is None:
            pricelist = (
                company.price_checker_pricelist_id.filtered("active")
                if pricelists_enabled
                else request.env["product.pricelist"].sudo()
            )
        else:
            if not pricelists_enabled:
                return None
            pricelist = (
                request.env["product.pricelist"]
                .sudo()
                .search(
                    [
                        ("id", "=", pricelist_id),
                        ("active", "=", True),
                        ("company_id", "in", (False, company.id)),
                        "|",
                        ("show_in_price_checker", "=", True),
                        ("id", "=", company.price_checker_pricelist_id.id),
                    ],
                    limit=1,
                )
            )
            if not pricelist:
                return None

        return company, pricelist

    @http.route(
        [
            "/price-checker",
            "/price-checker/<int:company_id>",
            "/price-checker/<int:company_id>/<int:pricelist_id>",
            "/price-checker/-/<int:pricelist_id>",
        ],
        type="http",
        auth="public",
        methods=["GET"],
        website=True,
        multilang=False,
    )
    def page(self, company_id=None, pricelist_id=None, **kw):
        resolved = self._resolve(company_id, pricelist_id)
        if not resolved:
            return request.not_found()
        company, pricelist = resolved
        session_info = request.env["ir.http"].get_frontend_session_info()
        return request.render(
            "sale_price_checker.page",
            {
                "company": company,
                "pricelist": pricelist,
                "session_info": session_info,
                "lang": request.env.context.get("lang", "en_US"),
            },
        )

    @http.route(
        "/price-checker/<int:company_id>/lookup",
        type="jsonrpc",
        auth="public",
        methods=["POST"],
    )
    def lookup(self, company_id, barcode=None, pricelist_id=None):
        resolved = self._resolve(company_id, pricelist_id)
        barcode = str(barcode or "").strip()
        if not resolved or not barcode:
            return {"found": False}
        company, pricelist = resolved

        env = request.env(context=dict(request.env.context, allowed_company_ids=[company.id]))
        product = (
            env["product.product"]
            .sudo()
            .search(
                [
                    ("barcode", "=", barcode),
                    ("sale_ok", "=", True),
                    ("product_tmpl_id.show_in_price_checker", "=", True),
                    ("company_id", "in", (False, company.id)),
                ],
                limit=1,
            )
        )
        if not product:
            return {"found": False}

        if pricelist:
            price = pricelist._get_product_price(product, 1.0)
            currency = pricelist.currency_id
        else:
            price = product.lst_price
            currency = company.currency_id

        taxes = product.taxes_id.filtered(lambda t: not t.company_id or t.company_id == company)
        if taxes:
            tax_totals = taxes.compute_all(price, currency, 1.0, product=product)
            total = tax_totals["total_included"]
            total_untaxed = tax_totals["total_excluded"]
        else:
            total = total_untaxed = price

        lang_code = company.partner_id.lang
        return {
            "found": True,
            "name": product.display_name,
            "description_sale": product.description_sale or "",
            "image_url": f"/price-checker/image/{product.id}",
            "price": format_amount(env, total, currency, lang_code=lang_code),
            "price_untaxed": (
                format_amount(env, total_untaxed, currency, lang_code=lang_code)
                if not currency.is_zero(total - total_untaxed)
                else False
            ),
        }

    @http.route(
        "/price-checker/image/<int:product_id>",
        type="http",
        auth="public",
        methods=["GET"],
    )
    def image(self, product_id, **kw):
        product = (
            request.env["product.product"]
            .sudo()
            .search(
                [
                    ("id", "=", product_id),
                    ("sale_ok", "=", True),
                    ("product_tmpl_id.show_in_price_checker", "=", True),
                ],
                limit=1,
            )
        )
        if not product:
            return request.not_found()
        return request.env["ir.binary"]._get_image_stream_from(product, "image_512").get_response()
