##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo.tests.common import TransactionCase


class TestDistributorFiscalPositionTaxAccess(TransactionCase):
    """`l10n_ar_sale` recalcula las percepciones de la orden en un onchange y lee
    `fiscal_position_id.l10n_ar_tax_ids` sin `sudo`. Sin lectura sobre ese modelo
    el distribuidor no puede abrir el formulario de una orden con posición fiscal."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.ref("base.main_company")
        cls.distributor = cls.env["res.users"].create(
            {
                "name": "Distribuidor test",
                "login": "distributor_fiscal_position_tax_access_test",
                "company_id": cls.company.id,
                "groups_id": [
                    (
                        6,
                        0,
                        [
                            cls.env.ref("base.group_portal").id,
                            cls.env.ref("portal_backend.group_portal_backend").id,
                            cls.env.ref("portal_sale_distributor.group_portal_backend_distributor").id,
                        ],
                    )
                ],
            }
        )
        tax = cls.env["account.tax"].create(
            {
                "name": "Percepción test",
                "amount_type": "percent",
                "amount": 3.0,
                "type_tax_use": "sale",
                "company_id": cls.company.id,
            }
        )
        fiscal_position = cls.env["account.fiscal.position"].create(
            {"name": "Posición fiscal test", "company_id": cls.company.id}
        )
        cls.fiscal_position_tax = cls.env["account.fiscal.position.l10n_ar_tax"].create(
            {
                "fiscal_position_id": fiscal_position.id,
                "default_tax_id": tax.id,
                "tax_type": "perception",
            }
        )

    def test_distributor_reads_the_fiscal_position_taxes(self):
        # la caché de la transacción devuelve lo que creó setUpClass sin chequear el acceso
        self.env.invalidate_all()
        # un AccessError acá es el fallo que estamos cubriendo
        found = (
            self.env["account.fiscal.position.l10n_ar_tax"]
            .with_user(self.distributor)
            .search([("id", "=", self.fiscal_position_tax.id)])
        )
        self.assertEqual(found.tax_type, "perception")
