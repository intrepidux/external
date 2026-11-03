# -*- coding: utf-8 -*-

import logging

from odoo import api, fields, models, _
from odoo.tools.float_utils import float_is_zero, float_round

_logger = logging.getLogger(__name__)


class AccountMove(models.Model):
    _inherit = "account.move"

    # Alias para el reporte l10n_do_accounting (usa l10n_do_electronic_stamp en QWeb).
    l10n_do_electronic_stamp = fields.Char(
        related="itx_dgii_electronic_stamp",
        string="Electronic Stamp (DGII QR)",
        readonly=True,
    )

    def _l10n_do_ecf_document_type(self, ncf_type):
        return self.env["l10n_latam.document.type"].search([
            ("country_id.code", "=", "DO"),
            ("code", "=", "E"),
            ("l10n_do_ncf_type", "=", ncf_type),
        ], limit=1)

    def _reverse_move_vals(self, default_values, cancel=True):
        res = super()._reverse_move_vals(default_values=default_values, cancel=cancel)
        if self.l10n_latam_country_code == "DO" and self.is_ecf_invoice and self.move_type == "out_invoice":
            document_type = self._l10n_do_ecf_document_type("e-credit_note")
            if document_type:
                res["l10n_latam_document_type_id"] = document_type.id
        return res

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("is_ecf_invoice") or not vals.get("journal_id") or not vals.get("move_type"):
                continue

            journal = self.env["account.journal"].browse(vals["journal_id"])
            if not journal.l10n_latam_use_documents:
                continue

            document_type = False
            if vals["move_type"] in ("out_refund", "in_refund"):
                document_type = self.env.ref(
                    "l10n_do_dgii_fix_report_invoice_vbs.ecf_credit_note_client",
                    raise_if_not_found=False,
                )
            elif vals.get("is_debit_note") and vals["move_type"] in ("out_invoice", "in_invoice"):
                document_type = self.env.ref(
                    "l10n_do_dgii_fix_report_invoice_vbs.ecf_debit_note_client",
                    raise_if_not_found=False,
                )

            if document_type:
                vals["l10n_latam_document_type_id"] = document_type.id

        return super().create(vals_list)

    @api.model
    def _vbs_dgii_resolve_origin_move(self, invoice):
        """Resolve the posted origin invoice for E33/E34 without searching non-stored NCF fields."""
        Move = self.env["account.move"].sudo()
        empty = Move.browse()

        if invoice.move_type == "out_refund" and invoice.reversed_entry_id:
            return invoice.reversed_entry_id
        if invoice.move_type == "out_debit" and getattr(invoice, "debit_origin_id", False):
            return invoice.debit_origin_id

        origin_ncf = (getattr(invoice, "l10n_do_origin_ncf", None) or "").strip()
        if not origin_ncf:
            return empty

        domain = [
            ("company_id", "=", invoice.company_id.id),
            ("state", "=", "posted"),
        ]
        for field_name in ("ref", "name"):
            move = Move.search(domain + [(field_name, "=", origin_ncf)], limit=1)
            if move:
                return move

        if "l10n_do_fiscal_number" in Move._fields:
            move = Move.search(
                domain + [("l10n_do_fiscal_number", "=", origin_ncf)],
                limit=1,
            )
            if move:
                return move

        # Last resort (same as fe_base when links are missing).
        move = Move.search(
            domain + [("l10n_latam_document_number", "=", origin_ncf)],
            limit=1,
        )
        return move or empty

    @api.model
    def _vbs_dgii_origin_ncf_date_str(self, invoice):
        origin = self._vbs_dgii_resolve_origin_move(invoice)
        if not origin:
            return ""
        doc_date = origin.invoice_date or origin.date
        return doc_date.strftime("%Y-%m-%d") if doc_date else ""

    def _get_dgii_ecf_modification_code(self, invoice, ignore_manual=False):
        if invoice.move_type not in ("out_refund", "out_debit"):
            return ""

        if not ignore_manual:
            manual = getattr(invoice, "l10n_do_ecf_modification_code", None)
            if manual not in (None, False, ""):
                sm = str(manual).strip()
                try:
                    n = int(sm)
                except (ValueError, TypeError):
                    n = None
                if n is not None and 1 <= n <= 5:
                    return str(n)

        original_invoice = self._vbs_dgii_resolve_origin_move(invoice)
        if not original_invoice:
            _logger.warning(
                "Cannot determine modification code: no original invoice found for %s",
                invoice.name,
            )
            if invoice.move_type == "out_debit" and (
                getattr(invoice, "l10n_do_origin_ncf", None) or ""
            ).strip():
                return "3"
            return ""

        if invoice.move_type == "out_debit":
            return "3"

        epsilon = 0.01
        current_amount = abs(invoice.amount_total)
        original_amount = abs(original_invoice.amount_total)
        if abs(current_amount - original_amount) < epsilon:
            return "1"
        return "3"

    def _vbs_dgii_build_impuestos_adicionales(self, invoice):
        """Collect every Tabla I additional tax on each line (one pass per effective tax)."""
        currency = invoice.currency_id
        prec = currency.decimal_places
        is_refund = invoice.move_type in ("out_refund", "in_refund")
        additional_taxes = {}

        lines = invoice.invoice_line_ids.filtered(
            lambda line: line.display_type not in ("line_section", "line_note")
        )
        for line in lines:
            if not line.tax_ids:
                continue
            price_unit_disc = line.price_unit * (
                1.0 - (line.discount or 0.0) / 100.0
            )
            for tax in self._dgii_effective_line_taxes(line):
                if tax.amount < 0:
                    continue
                tg_u = (tax.tax_group_id.name or "").upper() if tax.tax_group_id else ""
                if "ITBIS" in tg_u and tax.amount in (18, 16, 0):
                    continue
                if abs(float(tax.amount) - 1.8) < 1e-9 and "ITBIS" in tg_u:
                    continue

                cod_tabla = invoice._dgii_normalize_codigo_tabla_impuesto(tax, tg_u)
                if not cod_tabla:
                    continue

                com_all = tax.compute_all(
                    price_unit_disc,
                    currency=currency,
                    quantity=line.quantity,
                    product=line.product_id,
                    partner=invoice.partner_id,
                    is_refund=is_refund,
                )
                amt = 0.0
                for row in com_all.get("taxes", []):
                    if row["id"] == tax.id:
                        amt = float(row.get("amount") or 0.0)
                        break
                if float_is_zero(amt, precision_rounding=prec):
                    continue

                tasa = float(tax.amount or 0.0)
                rk = (cod_tabla, "%.10g" % float_round(tasa, precision_digits=6))
                if rk not in additional_taxes:
                    additional_taxes[rk] = {
                        "tipo": cod_tabla,
                        "tasa": tasa,
                        "monto": 0.0,
                        "bucket": invoice._dgii_impuesto_adicional_xml_bucket(
                            cod_tabla, tax
                        ),
                    }
                additional_taxes[rk]["monto"] += amt

        impuestos = []
        for rk in sorted(
            additional_taxes.keys(),
            key=lambda key: (
                additional_taxes[key]["tipo"],
                additional_taxes[key]["tasa"],
            ),
        ):
            adata = additional_taxes[rk]
            rm = float_round(adata["monto"], precision_digits=prec)
            if float_is_zero(rm, precision_rounding=prec):
                continue
            row = {
                "tipo": adata["tipo"],
                "tasa": adata["tasa"],
                "monto": rm,
            }
            bucket = adata["bucket"]
            if bucket == "especifico":
                row["monto_isc_especifico"] = rm
            elif bucket == "advalorem":
                row["monto_isc_advalorem"] = rm
            else:
                row["otros_impuestos"] = rm
            impuestos.append(row)
        return impuestos

    def _prepare_tax_summary_for_dgii_api(self, invoice=None):
        summary = super()._prepare_tax_summary_for_dgii_api(invoice=invoice)
        inv = invoice or self
        inv.ensure_one()
        summary["impuestos_adicionales"] = self._vbs_dgii_build_impuestos_adicionales(
            inv
        )
        return summary

    def _prepare_invoice_data_for_api(self, invoice):
        payload = super()._prepare_invoice_data_for_api(invoice)
        origin_date = self._vbs_dgii_origin_ncf_date_str(invoice)
        if origin_date and payload.get("record") is not None:
            payload["record"]["l10n_do_origin_ncf_date"] = origin_date
        return payload
