# -*- coding: utf-8 -*-

import re

# B-series types that require sequence expiration (DGII), plus e-CF counterparts.
L10N_DO_NCF_TYPES_WITH_EXPIRATION = (
    "fiscal",
    "debit_note",
    "export",
    "special",
    "governmental",
    "e-fiscal",
    "e-debit_note",
    "e-export",
    "e-special",
    "e-governmental",
)

B_TO_ECF_NCF_TYPE = {
    "fiscal": "e-fiscal",
    "consumer": "e-consumer",
    "debit_note": "e-debit_note",
    "credit_note": "e-credit_note",
    "informal": "e-informal",
    "minor": "e-minor",
    "special": "e-special",
    "governmental": "e-governmental",
    "export": "e-export",
    "exterior": "e-exterior",
}

ECF_NCF_RE = re.compile(r"^E(31|32|33|34|41|43|44|45|46|47)(\d{10})$")
