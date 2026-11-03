# Changelog

## 1.4 (2026-11-03)

- Fix E33/E34 API payload: resolve origin invoice via `reversed_entry_id` / `debit_origin_id` and stored NCF fields (`ref`, `name`, `l10n_do_fiscal_number`) instead of relying on non-stored `l10n_latam_document_number` search for origin date and modification code.
- Fix Tabla I additional taxes: rebuild `impuestos_adicionales` per effective line tax so multiple codes (e.g. 004 + 002) on one line are all sent in `tax_summary`.
- Add `TransactionCase` tests for credit note, debit note, and dual additional taxes.
