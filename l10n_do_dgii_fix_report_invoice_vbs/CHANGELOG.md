# Changelog

## 1.5.6 (2026-11-03)

- Unify e-CF PDF typography (13px, aligned with tax totals) and force report `t-lang` to `es_DO` for line headers.

## 1.5.5 (2026-11-03)

- e-CF invoice PDF: force `es_DO` on DGII electronic print, reorganize header/customer/QR layout, Spanish payment reference text.

## 1.5 (2026-11-03)

- e-CF E46/E47/E32 with foreign partners: extend NCF type selection, E-series regex validation (without weakening B-series stdnum checks), export/consumer constraints, journal NCF mappings with e- counterparts, and expiration-date rules for e-fiscal/e-export/e-special/e-governmental/e-debit_note.
- TransactionCase coverage for foreign export/service invoices, E47 validation, and unchanged B16/B02 behavior.

## 1.4 (2026-11-03)

- Fix E33/E34 API payload: resolve origin invoice via `reversed_entry_id` / `debit_origin_id` and stored NCF fields (`ref`, `name`, `l10n_do_fiscal_number`) instead of relying on non-stored `l10n_latam_document_number` search for origin date and modification code.
- Fix Tabla I additional taxes: rebuild `impuestos_adicionales` per effective line tax so multiple codes (e.g. 004 + 002) on one line are all sent in `tax_summary`.
- Add `TransactionCase` tests for credit note, debit note, and dual additional taxes.
