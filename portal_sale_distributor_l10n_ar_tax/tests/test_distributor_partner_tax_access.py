##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo.tests.common import TransactionCase


class TestDistributorPartnerTaxAccess(TransactionCase):
    """Al elegir el cliente se recalculan las percepciones, y `_l10n_ar_get_fp_tax_taxes`
    lee `l10n_ar_partner_perception_ids` del contacto sin `sudo`. Sin lectura sobre ese
    modelo el distribuidor no puede elegir un cliente que tenga percepciones."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.ref("base.main_company")
        cls.distributor = cls.env["res.users"].create(
            {
                "name": "Distribuidor test",
                "login": "distributor_partner_tax_access_test",
                "company_id": cls.company.id,
                "group_ids": [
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
        cls.partner_tax = cls.env["l10n_ar.partner.tax"].create(
            {
                "partner_id": cls.distributor.partner_id.id,
                "tax_id": tax.id,
                "company_id": cls.company.id,
            }
        )

    def test_distributor_reads_the_partner_perceptions(self):
        # la caché de la transacción devuelve lo que creó setUpClass sin chequear el acceso
        self.env.invalidate_all()
        # un AccessError acá es el fallo que estamos cubriendo
        found = self.env["l10n_ar.partner.tax"].with_user(self.distributor).search([("id", "=", self.partner_tax.id)])
        self.assertEqual(found.partner_id, self.distributor.partner_id)
