# -*- coding: utf-8 -*-

import logging

from odoo import api, fields, models, _
from odoo.exceptions import RedirectWarning, UserError, ValidationError

from odoo.tools.float_utils import float_is_zero, float_round

from .constants import L10N_DO_NCF_TYPES_WITH_EXPIRATION

_logger = logging.getLogger(__name__)


class AccountMove(models.Model):
    _inherit = "account.move"

    # Alias para el reporte l10n_do_accounting (usa l10n_do_electronic_stamp en QWeb).
    l10n_do_electronic_stamp = fields.Char(
        related="itx_dgii_electronic_stamp",
        string="Electronic Stamp (DGII QR)",
        readonly=True,
    )

    def _vbs_is_dgii_ecf_print(self):
        """True for DGII electronic (E-series) invoice PDF layout."""
        self.ensure_one()
        if self.company_id.country_id.code != "DO":
            return False
        if not getattr(self.journal_id, "is_dgii", False):
            return False
        if getattr(self, "is_ecf_invoice", False):
            return True
        ncf = (self.l10n_latam_document_number or self.ref or "").strip().upper()
        return ncf.startswith("E")

    def _l10n_do_ecf_document_type(self, ncf_type):
        return self.env["l10n_latam.document.type"].search(
            [
                ("country_id.code", "=", "DO"),
                ("code", "=", "E"),
                ("l10n_do_ncf_type", "=", ncf_type),
            ],
            limit=1,
        )

    def _vbs_dgii_report_qr_canonical(self):
        """URL legible del sello DGII (desde API persistida en itx_xml_data)."""
        self.ensure_one()
        import json

        if self.l10n_do_dgii_report_has_qr and self.itx_dgii_electronic_stamp:
            return (self.itx_dgii_electronic_stamp or "").strip()

        xml = self.itx_xml_data_id
        if not xml:
            return ""

        stored = (xml.qr_code or "").strip()
        if stored:
            canonical = xml._canonical_qr_stamp_url()
            if canonical:
                return canonical

        if xml.json_response:
            try:
                payload = json.loads(xml.json_response)
            except (TypeError, ValueError):
                payload = {}
            if isinstance(payload, dict):
                api_stamp = xml._extract_qr_stamp_from_api_response(payload)
                if api_stamp:
                    raw = xml._dgii_qr_to_canonical_url(api_stamp)
                    canonical = xml._normalize_dgii_qr_canonical_url(raw)
                    if canonical:
                        return canonical
        return ""

    def _vbs_dgii_report_qr_barcode_value(self):
        """Valor url-encoded para /report/barcode (?type=QR&amp;value=)."""
        from odoo.tools import urls

        canonical = self._vbs_dgii_report_qr_canonical()
        return urls.url_quote_plus(canonical) if canonical else ""

    def _vbs_dgii_report_qr_img_src(self):
        """PNG embebido (data URI) para PDF — no depende de HTTP /report/barcode."""
        import base64

        canonical = self._vbs_dgii_report_qr_canonical()
        if not canonical:
            return ""
        try:
            png = self.env["ir.actions.report"].barcode(
                "QR",
                canonical,
                width=150,
                height=150,
                barLevel="M",
            )
        except ValueError:
            _logger.warning("Cannot render DGII QR PNG for move %s", self.id)
            return ""
        return "data:image/png;base64," + base64.b64encode(png).decode("ascii")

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

    @api.constrains("state", "line_ids", "partner_id")
    def _check_products_export_ncf(self):
        for rec in self.filtered(
            lambda r: r.company_id.country_id == self.env.ref("base.do")
            and r.l10n_latam_document_type_id
            and r.move_type == "out_invoice"
            and r.state in ("posted", "cancel")
        ):
            if rec.partner_id.country_id and rec.partner_id.country_id.code != "DO":
                export_types = ("export", "e-export")
                consumer_types = ("consumer", "e-consumer")
                if any(
                    p.type != "service"
                    for p in rec.invoice_line_ids.mapped("product_id")
                    if p
                ):
                    if rec.l10n_latam_document_type_id.l10n_do_ncf_type not in export_types:
                        raise UserError(
                            _(
                                "Goods sales to overseas customers must have "
                                "Exportaciones Fiscal Type"
                            )
                        )
                elif (
                    rec.l10n_latam_document_type_id.l10n_do_ncf_type
                    not in consumer_types
                ):
                    raise UserError(
                        _(
                            "Services sales to oversas customer must have "
                            "Consumo Fiscal Type"
                        )
                    )

    @api.depends("journal_id", "l10n_latam_use_documents")
    def _compute_sequence_almost_expired(self):
        super()._compute_sequence_almost_expired()
        self._compute_sequence_almost_expired_ecf()

    def _compute_sequence_almost_expired_ecf(self):
        """Extend base expiration alert to e-CF types with expiration."""
        for invoice in self:
            if invoice.sequence_almost_expired:
                continue
            if not (
                invoice.journal_id.l10n_do_sequence_ids
                and invoice.l10n_latam_use_documents
            ):
                continue
            sequence = invoice.journal_id.l10n_do_sequence_ids.filtered(
                lambda seq: seq.l10n_latam_document_type_id
                == invoice.l10n_latam_document_type_id
            )
            if not sequence or not sequence.expire_ncf or not invoice.ncf_expiration_date:
                continue
            ncf_type = invoice.l10n_ncf_type_name
            if ncf_type not in L10N_DO_NCF_TYPES_WITH_EXPIRATION:
                continue
            if ncf_type in (
                "fiscal",
                "debit_note",
                "export",
                "special",
                "governmental",
            ):
                continue
            today = fields.Date.today()
            if (invoice.ncf_expiration_date - today).days <= sequence.expire_ncf:
                invoice.sequence_almost_expired = True

    def _post(self, soft=True):
        from odoo.addons.l10n_do_accounting.models.account_move import (
            AccountMove as L10nDoAccountMove,
        )
        from odoo.tools.misc import get_lang

        res = super(L10nDoAccountMove, self)._post(soft)
        for move in self:
            if move.auto_post and move.date > fields.Date.today():
                raise UserError(
                    _(
                        "This move is configured to be auto-posted on %s",
                        move.date.strftime(get_lang(self.env).date_format),
                    )
                )

            to_write = {}
            sequence = False
            if move.payment_id.payment_type == "outbound" and (
                move.name in ("/", "/0", False) or move.name == move.partner_id.name
            ):
                sequence = move._get_sequence(outbound=True)
            elif move.payment_id.payment_type == "inbound" and (
                move.name in ("/", "/0", False) or move.name == move.partner_id.name
            ):
                sequence = move._get_sequence(inbound=True)
            elif move.name in ("/", "/0", False) or move.name == move.partner_id.name:
                sequence = move._get_sequence()

            if not sequence and move.name in ("/", "/0", False):
                raise UserError(_("Please define a sequence on your journal."))

            if move.journal_id.active is False and move.name == "/":
                raise UserError(
                    _("This Journal is not active, please change it to one which is active.")
                )

            if (
                (not move.posted_before and move.journal_id.assigned_sequences is True)
                or move.name in ("/", "/0")
            ):
                to_write["name"] = sequence.with_context(
                    ir_sequence_date=move.date
                ).next_by_id()

            to_write["l10n_ncf_type_name"] = move.l10n_ncf_type_name
            move.write(to_write)

            if move.move_type == "out_invoice" and move.payment_reference == "/":
                to_write = {
                    "payment_reference": to_write["name"],
                    "line_ids": [],
                }
                for line in move.line_ids.filtered(
                    lambda line: line.account_id.user_type_id.type
                    in ("receivable", "payable")
                ):
                    to_write["line_ids"].append(
                        (1, line.id, {"name": to_write["payment_reference"]})
                    )
                move.write(to_write)

            for rec in move.filtered(
                lambda x: x.l10n_latam_use_documents and not x.l10n_latam_document_number
            ):
                if not rec.l10n_latam_sequence_id:
                    raise UserError(
                        _("No sequence or document number linked to invoice id %s")
                        % rec.id
                    )
                if rec.move_type in ("in_receipt", "out_receipt"):
                    raise UserError(
                        _("We do not accept the usage of document types on receipts yet. ")
                    )
                rec.l10n_latam_document_number = rec.l10n_latam_sequence_id.next_by_id()

            if move.l10n_latam_use_documents:
                sequence = move.journal_id.l10n_do_sequence_ids.filtered(
                    lambda seq: seq.l10n_latam_document_type_id
                    == move.l10n_latam_document_type_id
                )
                if sequence and sequence.number_next_actual > sequence.max_number_next:
                    raise ValidationError(
                        _(
                            "Los comprobantes el tipo de NCF %s se han agotado,"
                            " el maximo numero disponible actualmente es de %s y el ultimo numeral utilizado fue el "
                            "%s.",
                            move.l10n_latam_document_type_id.name,
                            sequence.max_number_next,
                            sequence.max_number_next,
                        )
                    )
            move._compute_sequence_almost_depleted()

            l10n_do_invoices = self.filtered(
                lambda inv: inv.company_id.country_id == self.env.ref("base.do")
                and inv.l10n_latam_use_documents
            )
            for invoice in l10n_do_invoices.filtered(
                lambda inv: inv.l10n_latam_sequence_id
            ):
                ncf_type = (
                    invoice.l10n_latam_sequence_id.l10n_latam_document_type_id.l10n_do_ncf_type
                )
                if (
                    ncf_type in L10N_DO_NCF_TYPES_WITH_EXPIRATION
                    and not invoice.l10n_latam_sequence_id.expiration_date
                ):
                    raise UserError(
                        _(
                            "Favor de asignar una fecha de expiracion al comprobante %s para poder emitir "
                            "una factura.",
                            invoice.l10n_latam_sequence_id.name,
                        )
                    )
        return res
