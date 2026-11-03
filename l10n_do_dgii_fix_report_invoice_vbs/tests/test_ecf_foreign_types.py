# -*- coding: utf-8 -*-

from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestEcfForeignNcfTypes(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.company = cls.env.company
        cls.us_country = cls.env.ref("base.us")
        cls.do_country = cls.env.ref("base.do")
        cls.foreign_partner = cls.env["res.partner"].create(
            {
                "name": "Foreign Customer VBS",
                "country_id": cls.us_country.id,
                "l10n_do_dgii_tax_payer_type": "foreigner",
                "vat": "123456789",
            }
        )
        cls.journal = cls.env["account.journal"].search(
            [("company_id", "=", cls.company.id), ("type", "=", "sale")],
            limit=1,
        )
        cls.income_account = cls.env["account.account"].search(
            [("company_id", "=", cls.company.id)],
            limit=1,
        )
        cls.product_goods = cls.env["product.product"].create(
            {
                "name": "Export Goods",
                "type": "consu",
                "list_price": 100.0,
            }
        )
        cls.product_service = cls.env["product.product"].create(
            {
                "name": "Export Service",
                "type": "service",
                "list_price": 100.0,
            }
        )
        cls.doc_e_export = cls.env.ref(
            "l10n_do_dgii_fix_report_invoice_vbs.ecf_export_client"
        )
        cls.doc_e_consumer = cls.env.ref(
            "l10n_do_dgii_fix_report_invoice_vbs.ecf_consumer_supplier"
        )
        cls.doc_e_exterior = cls.env.ref(
            "l10n_do_dgii_fix_report_invoice_vbs.ecf_exterior_supplier"
        )
        cls.doc_b_export = cls.env.ref("l10n_do_accounting.ncf_export_client")
        cls.doc_b_consumer = cls.env.ref("l10n_do_accounting.ncf_consumer_supplier")

    def test_journal_foreigner_includes_ecf_types(self):
        self.company.write(
            {
                "l10n_do_fiscal_sequence_mode": "both",
                "l10n_do_ecf_issuer": True,
            }
        )
        types = self.journal._get_journal_ncf_types(self.foreign_partner)
        self.assertIn("export", types)
        self.assertIn("e-export", types)
        self.assertIn("consumer", types)
        self.assertIn("e-consumer", types)

    def test_e47_number_validates(self):
        number = self.doc_e_exterior._format_document_number("E470000000001")
        self.assertEqual(number, "E470000000001")

    def test_e47_wrong_series_rejected(self):
        with self.assertRaises(UserError):
            self.doc_e_exterior._format_document_number("E320000000001")

    def test_invalid_ecf_pattern_rejected(self):
        with self.assertRaises(UserError):
            self.doc_e_export._format_document_number("E4600000000")

    def test_b_export_number_still_validated_by_stdnum(self):
        number = self.doc_b_export._format_document_number("B160000000001")
        self.assertEqual(number, "B160000000001")

    def test_b_consumer_number_still_validated(self):
        number = self.doc_b_consumer._format_document_number("B020000000001")
        self.assertEqual(number, "B020000000001")

    def _create_foreign_invoice(self, product, document_type):
        return self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.foreign_partner.id,
                "journal_id": self.journal.id,
                "l10n_latam_document_type_id": document_type.id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": product.name,
                            "quantity": 1,
                            "price_unit": 100,
                            "product_id": product.id,
                            "account_id": self.income_account.id,
                        },
                    )
                ],
            }
        )

    def test_e46_goods_foreign_partner_passes_export_constraint(self):
        move = self._create_foreign_invoice(self.product_goods, self.doc_e_export)
        move.write({"state": "posted"})

    def test_e32_service_foreign_partner_passes_consumer_constraint(self):
        move = self._create_foreign_invoice(
            self.product_service, self.doc_e_consumer
        )
        move.write({"state": "posted"})

    def test_e46_rejected_when_consumer_type(self):
        move = self._create_foreign_invoice(self.product_goods, self.doc_e_consumer)
        with self.assertRaises(UserError):
            move.write({"state": "posted"})
