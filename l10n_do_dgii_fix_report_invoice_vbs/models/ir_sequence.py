# -*- coding: utf-8 -*-

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .constants import L10N_DO_NCF_TYPES_WITH_EXPIRATION


class IrSequence(models.Model):
    _inherit = "ir.sequence"

    @api.onchange("l10n_latam_document_type_id", "expiration_date")
    def onchange_compute_expiration_ncf(self):
        for seq in self:
            seq.compute_expiration = False
            if seq.l10n_latam_document_type_id:
                ncf_type = seq.l10n_latam_document_type_id.l10n_do_ncf_type
                if (
                    ncf_type not in L10N_DO_NCF_TYPES_WITH_EXPIRATION
                    and seq.expiration_date
                ):
                    raise UserError(
                        _(
                            "No puede asignar fecha de vencimiento a este comprobante (%s). "
                            "Los unico admitidos para asignar fecha de vencimiento son: "
                            "Credito fiscal, Exportacion, ND, Regimen especial y guvernamental",
                            seq.name,
                        )
                    )

    @api.depends(
        "l10n_latam_document_type_id",
        "expiration_date",
        "number_next_actual",
    )
    def compute_expiration_ncf(self):
        for seq in self:
            seq.compute_expiration = False
            if not seq.l10n_latam_document_type_id:
                continue
            ncf_type = seq.l10n_latam_document_type_id.l10n_do_ncf_type
            if ncf_type in L10N_DO_NCF_TYPES_WITH_EXPIRATION and not seq.expiration_date:
                seq.expiration_date = fields.Date.end_of(
                    fields.Date.today().replace(
                        year=fields.Date.today().year + 2
                    ),
                    "year",
                )
                seq.compute_expiration = True
            elif (
                ncf_type not in L10N_DO_NCF_TYPES_WITH_EXPIRATION
                and seq.expiration_date
            ):
                seq.expiration_date = False
                seq.compute_expiration = True
