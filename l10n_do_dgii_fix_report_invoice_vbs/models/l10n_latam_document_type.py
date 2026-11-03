# -*- coding: utf-8 -*-

from odoo import _, models
from odoo.exceptions import UserError

from .constants import ECF_NCF_RE


class L10nLatamDocumentType(models.Model):
    _inherit = "l10n_latam.document.type"

    def _get_l10n_do_ncf_types(self):
        selection = super()._get_l10n_do_ncf_types()
        ecf_selection = [
            ("e-fiscal", "31"),
            ("e-consumer", "32"),
            ("e-debit_note", "33"),
            ("e-credit_note", "34"),
            ("e-informal", "41"),
            ("e-minor", "43"),
            ("e-special", "44"),
            ("e-governmental", "45"),
            ("e-export", "46"),
            ("e-exterior", "47"),
        ]
        existing_keys = {key for key, label in selection}
        return selection + [
            item for item in ecf_selection if item[0] not in existing_keys
        ]

    def _l10n_do_ecf_type_digits(self):
        self.ensure_one()
        if not self.l10n_do_ncf_type or not self.l10n_do_ncf_type.startswith("e-"):
            return None
        for key, code in self._get_l10n_do_ncf_types():
            if key == self.l10n_do_ncf_type:
                return code
        return None

    def _format_document_number(self, document_number):
        self.ensure_one()
        do_country = self.env.ref("base.do", raise_if_not_found=False)
        if (
            do_country
            and self.country_id == do_country
            and self.l10n_do_ncf_type
            and self.l10n_do_ncf_type.startswith("e-")
        ):
            if not document_number:
                return False
            ncf = (document_number or "").strip().upper()
            match = ECF_NCF_RE.match(ncf)
            msg = "'%s' " + _("is not a valid value for") + " '%s'.<br/>%s"
            if not match:
                raise UserError(
                    msg
                    % (
                        document_number,
                        self.name,
                        _("Please check the number and try again"),
                    )
                )
            expected = self._l10n_do_ecf_type_digits()
            if expected and match.group(1) != expected:
                raise UserError(
                    msg
                    % (
                        document_number,
                        self.name,
                        _("Please check the number and try again"),
                    )
                )
            return ncf
        return super()._format_document_number(document_number)

