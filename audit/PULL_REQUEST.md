# Audit 18-12-2026: independent audit + approved corrections

**Base:** `main` (`8ab043b`, 2.9.149). **Version not changed** (owner's instruction).
Full report: `audit/AUDIT_REPORT.md`. Evidence: `audit/results/`.

## What this changes in the program (owner approved 18-12-2026)

| Finding | Change | Files |
|---|---|---|
| F-01 HIGH | Posted entries of every source are protected against changes made outside the program (5 triggers; the program's own connections register `nanza_ledger_writer()`) | `core/database.py` |
| F-02 HIGH | Editing a posted invoice reverses its original posting (linked `invoice_void` entries), keeps the original as void, moves its allocations to the replacement; replaced originals are not listed next to the replacement | `core/db_invoices.py` |
| F-04 | Balance guard exact (was ±0.01) | `core/database.py` |
| F-05 | A credit note is booked as a credit note whatever client sends it; inconsistent party side refused | `core/db_invoices.py` |
| F-06 | VAT settlement books the LBP 10,000 rounding (to 6459 by default) so 4425 = amount filed | `tax/vat_return.py` |
| F-07 | Utilities VAT (EDL/TEL/CELL/FUEL, from 10-02-2026) goes into the expense cost when the document is posted (`VATND-…` reclass); settlement does not book it twice | `core/db_vat.py`, `core/db_invoices.py`, `core/db_payments.py`, `core/db_invoice_returns.py`, `tax/vat_return.py` |
| F-08 | Approval check fails closed | `core/server.py` |
| F-09 | Commit-time balance guard no longer scans every journal line | `core/database.py` |
| F-11 | Payment amount, commission, exchange difference rounded to cents | `core/db_payments.py` |
| F-12 | Converted balance sheet / cash flow add in Decimal | `core/db_reports.py` |
| F-16 | Exempt-income schedule and taxable-income filter include void reversals | `core/db_payments.py`, `reports/ledger_reports.py` |

### Approved 21-12-2026

| Finding | Change | Files |
|---|---|---|
| F-17 | Numbering through indexes: highest PREFIX-YEAR-number by index seeks; "number already used" check indexed. New indexes `idx_payments_number`, `idx_*_number_sequence` (payments, expenses, journal entries, invoices). Only plain digits after PREFIX-YEAR- move the sequence (owner accepted) | `core/database.py`, `core/db_invoices.py` |
| F-03 | Owner's choice 1: memo line "Settlement exchange differences" (`FX-SETTLE`) per currency in the trial balance and the account-currency trial balance; nothing written to the books | `core/db_reports.py`, `reports/ledger_reports.py` |
| F-12 | Exact Decimal for balance transfer, open documents (Auto Allocate), tax schedules, invoice list amounts, cash flow, books check; `DSUM(CAST(x AS REAL))` → `DSUM(x)` | `core/db_accounts.py`, `core/db_payments.py`, `core/db_invoices.py`, `core/db_reports.py`, `accounting/books_check.py`, `accounting/bank_rec.py`, `accounting/accounting_setup.py`, `reports/*.py`, `core/approvals.py`, `core/server.py` |
| F-13 | Invoice Excel export "Paid Amount" = settled amount | `reports/report_export.py`, `ui/desktop_invoices.py` |
| F-15 | Backups, nested `nanza_delivery/nanza/` copies and unused Django files moved to `archive/` (git mv, nothing deleted) | `archive/`, `ai_accountant/free_accounts.py`, `README.md` |
| I-01 | A new company starts with approval on for every kind of document (`approval_types: []` to create one without) | `core/company_manager.py` |

## Tests
- New: `audit/tests/` (108 independent tests; all pass on this branch, 27 fail on `main`).
- New: `tests/test_pytest_style_under_unittest.py` + `tests/pytest_compat.py` — the 54 pytest-style tests now run under unittest (F-10).
- Updated (reason in the report, B.1): `test_ui_design_blocks` (F-14), `test_books_check` (F-01), `test_balance_guard` (F-04),
  `test_v2_9_97` and `test_v2_9_79` (F-06), `test_v2_9_92` (F-07), `test_network_multiuser` (I-01: its company is created
  without approval).

## Not changed
- F-01 follow-up (ledger fingerprint in the audit chain) — the owner decided not to add it.
- F-12 display-only float paths (dashboard tiles, AI query builder).

## Before merging
Build the Windows installer from this branch and open an existing company file once (the F-01 triggers and the F-17
indexes are created on start); check that saving, editing a posted invoice, the quarterly VAT settlement and the trial
balance in account currency behave as described. The build workflow's hidden imports (`nanza_delivery.*`) are unchanged.
