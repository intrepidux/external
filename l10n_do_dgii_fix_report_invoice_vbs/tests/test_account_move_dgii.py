# -*- coding: utf-8 -*-

from datetime import date

from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestL10nDoDgiiFixReportInvoiceVbs(TransactionCase):
    """Payload fixes for E33/E34 origin date and Tabla I additional taxes."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.company = cls.env.company
        cls.partner = cls.env["res.partner"].create({"name": "VBS DGII Test Partner"})
        cls.journal = cls.env["account.journal"].search(
            [("company_id", "=", cls.company.id), ("type", "=", "sale")],
            limit=1,
        )
        cls.income_account = cls.env["account.account"].search(
            [
                ("company_id", "=", cls.company.id),
                ("internal_type", "=", "other"),
                ("deprecated", "=", False),
            ],
            limit=1,
        )
        if not cls.income_account:
            cls.income_account = cls.env["account.account"].search(
                [("company_id", "=", cls.company.id)],
                limit=1,
            )

        Tax = cls.env["account.tax"]
        cls.tax_itbis = Tax.create(
            {
                "name": "VBS Test ITBIS 18%",
                "amount": 18,
                "amount_type": "percent",
                "type_tax_use": "sale",
                "company_id": cls.company.id,
            }
        )
        cls.tax_isc = Tax.create(
            {
                "name": "VBS Test ISC Telecom 10%",
                "amount": 10,
                "amount_type": "percent",
                "type_tax_use": "sale",
                "company_id": cls.company.id,
                "dgii_codigo_tabla_impuesto": "004",
            }
        )
        cls.tax_cdt = Tax.create(
            {
                "name": "VBS Test CDT Telecom 2%",
                "amount": 2,
                "amount_type": "percent",
                "type_tax_use": "sale",
                "company_id": cls.company.id,
                "dgii_codigo_tabla_impuesto": "002",
            }
        )

    def _invoice_line_vals(self, taxes):
        return {
            "name": "Telecom service",
            "quantity": 1.0,
            "price_unit": 1000.0,
            "account_id": self.income_account.id,
            "tax_ids": [(6, 0, taxes.ids)],
        }

    def test_credit_note_origin_date_from_reversed_entry(self):
        Move = self.env["account.move"]
        origin = Move.create(
            {
                "move_type": "out_invoice",
                "partner_id": self.partner.id,
                "journal_id": self.journal.id,
                "invoice_date": date(2026, 1, 10),
                "ref": "E310000000001",
                "invoice_line_ids": [
                    (0, 0, self._invoice_line_vals(self.tax_itbis)),
                ],
            }
        )
        origin.write({"state": "posted"})

        credit = Move.create(
            {
                "move_type": "out_refund",
                "partner_id": self.partner.id,
                "journal_id": self.journal.id,
                "invoice_date": date(2026, 2, 1),
                "reversed_entry_id": origin.id,
                "l10n_do_origin_ncf": "E310000000001",
                "invoice_line_ids": [
                    (0, 0, self._invoice_line_vals(self.tax_itbis)),
                ],
            }
        )

        self.assertEqual(
            Move._vbs_dgii_origin_ncf_date_str(credit),
            "2026-01-10",
        )
        mod_code = Move._get_dgii_ecf_modification_code(credit)
        self.assertIn(mod_code, ("1", "3"))

    def test_debit_note_origin_date_from_debit_origin(self):
        if "debit_origin_id" not in self.env["account.move"]._fields:
            self.skipTest("debit_origin_id not available (l10n_do_debit_note)")

        Move = self.env["account.move"]
        origin = Move.create(
            {
                "move_type": "out_invoice",
                "partner_id": self.partner.id,
                "journal_id": self.journal.id,
                "invoice_date": date(2026, 3, 5),
                "ref": "E310000000002",
                "invoice_line_ids": [
                    (0, 0, self._invoice_line_vals(self.tax_itbis)),
                ],
            }
        )
        origin.write({"state": "posted"})

        debit = Move.new(
            {
                "move_type": "out_debit",
                "company_id": self.company.id,
                "partner_id": self.partner.id,
                "debit_origin_id": origin,
                "l10n_do_origin_ncf": "E310000000002",
            }
        )

        self.assertEqual(
            Move._vbs_dgii_origin_ncf_date_str(debit),
            "2026-03-05",
        )

    def test_two_additional_taxes_on_one_line_in_tax_summary(self):
        Move = self.env["account.move"]
        invoice = Move.create(
            {
                "move_type": "out_invoice",
                "partner_id": self.partner.id,
                "journal_id": self.journal.id,
                "invoice_date": date(2026, 4, 1),
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        self._invoice_line_vals(
                            self.tax_itbis | self.tax_isc | self.tax_cdt
                        ),
                    ),
                ],
            }
        )

        summary = invoice._prepare_tax_summary_for_dgii_api(invoice)
        tipos = {row["tipo"] for row in summary["impuestos_adicionales"]}
        self.assertIn("004", tipos)
        self.assertIn("002", tipos)
        by_tipo = {row["tipo"]: row for row in summary["impuestos_adicionales"]}
        self.assertAlmostEqual(by_tipo["004"]["monto"], 100.0, places=2)
        self.assertAlmostEqual(by_tipo["002"]["monto"], 20.0, places=2)
