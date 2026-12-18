# Phase 1 — System inventory (Nanza Accounting 2.9.149, commit 8ab043b)

Sources: the repository code, a freshly initialised synthetic company file, and the owner's data-folder listing
(`C:\Users\User\SaberAccounting`, file names only; no company file was opened). Menu-level detail is taken from the
module structure, not from walking every screen.

## 1. Architecture
- **Desktop program** (Tk/customtkinter, `run_desktop.py`, `nanza/ui`, 49 modules, ~27,500 lines) talks over HTTP to a
  **private local data service** (`nanza/core/server.py`, started per session on `127.0.0.1` with a random port and a
  per-session `X-Saber-Key`). Shared-network mode requires TLS (verified, `test_audit_security_http.test_08`).
- **Storage:** SQLite, WAL mode, foreign keys on. One **master file** (users, companies) and **one file per company and
  fiscal year** (`companies/<company>/<company>_<year>.db`); automatic backups per company/year.
- **Packages:** `core` (28 files, 11.8k lines: database, journal, invoices, payments, rates, reports, VAT, payroll storage,
  server, client, audit chain), `accounting` (22 / 10.7k: chart, posting rules, inventory, fixed assets, settlements,
  year end, bank reconciliation, numbering), `tax` (4 / 1.5k: VAT return, VAT ledgers, tax review), `payroll` (10 / 2.6k),
  `reports` (15 / 5.9k), `documents` (14 / 4.1k: PDF import, OCR, Azure reader), `ai_accountant` (13 / 1.6k, local),
  `ocr` (5), `nanza_delivery` (ageing, board dashboard, custom report builder, WhatsApp summary text).

## 2. Functional modules and transaction types
| Area | Documents / operations | Journal `source_type` |
|---|---|---|
| General ledger | Journal vouchers (types 01 general, 05 closing, 06 system, 07 DOE revaluation), opening vouchers, reversal, unpost / repost / correct date (admin) | `journal_voucher`, `opening`, `year_close` |
| Sales | Invoices, credit notes, debit notes, returns, cancel, void, duplicate, quotations/orders (commercial documents) | `invoice`, `invoice_void`, `invoice_payment` |
| Purchases | Purchase / expense / asset invoices, supplier credit & debit notes, landed costs, non-deductible VAT | `invoice`, `vat_reclass` |
| Cash & bank | Customer receipts, supplier payments, allocations, taxable advances, bank commission, exchange differences, bank statement matching | `payment`, `payment_fx` |
| Expenses | Expense documents with attachments | `expense` |
| VAT | Quarterly return, adjustments, partial deduction (Art. 31), utilities / passenger-car restriction (2026 Art. 30), settlement, reopen (admin) | settlement as `journal_voucher` |
| Inventory | Items, warehouses, receipts, issues, transfers, adjustments, physical counts, BOM / production, average & FIFO costing, periodic stock variation | `stock` (stock documents) |
| Fixed assets | Register, straight-line / rate schedules, monthly/yearly posting, disposal, carry forward, GL reconciliation | `journal_voucher` (type 06) |
| Payroll | Employees, Lebanese tax brackets & NSSF, partial months, retro, allowances, posting, salary payments, CNSS forms | `payroll` |
| Year end | Close classes 6/7 to 138/139 per currency, reopen, carry forward | `year_close` |

## 3. Reports
Trial balance (with USD/LBP equivalents, comparative), general ledger, journal, balance sheet, P&L, cash flow (monthly,
converted), financial statements package (position, performance, **changes in equity**, cash flows, notes, built-in
reconciliation checks), statements of account, ageing (customer/supplier), VAT report, VAT return / worksheets / official
form, inventory reports, fixed-asset register & roll-forward, payroll reports, management pack, executive & board
dashboards, analytic study, 13-week cash forecast, financial projection, custom report builder.

## 4. Database
62 tables and 21 triggers in a new company file; 63 declared foreign keys; `PRAGMA integrity_check` = ok, no FK violations.
Monetary values are stored as **TEXT** (exact decimals). Triggers: posted manual voucher immutability (5), closed fiscal
year (6), books lock (6), audit-log protection & chaining (4). A Python commit hook refuses unbalanced entries
(tolerance 0.01 — F-04).

## 5. Posting and unposting mechanisms
- Documents post on save (or wait for approval when maker-checker is on).
- Manual vouchers: immutable once posted; correction by reversal; administrator unpost (single, selected, date range with
  preview token), repost with revision token, posting-date correction.
- Invoices: void (reversal entries + stock reversal, admin, reason), cancel, credit note; edit of a posted invoice by the
  administrator replaces it physically (F-02).
- Payments: void (admin, reason), allocations.
- Period controls: closed fiscal year (triggers), books lock up to a date (triggers), saved VAT quarter lock (application).

## 6. Users, roles, permissions
Roles `admin`, `accountant`, `viewer`; per-user company access; module permissions (`payroll`, `vat`, `delete`, `approve`);
administrator-only routes in one registry (`ADMIN_ONLY`). Passwords: scrypt N=2¹⁷ (verified); login lockout (verified).

## 7. Automated calculations
VAT per line (half-up), invoice/line discounts, rounding to cents, USD/LBP equivalents frozen at posting with an
equivalent-rounding plug, realized exchange differences on settlement, DOE candidates, VAT payable rounding to LBP 10,000,
partial-deduction ratio, payroll tax (annualised progressive) and NSSF with ceilings, depreciation schedules, inventory
costing, ageing buckets, year-end closing.

## 8. Integrations / external services
- `api.frankfurter.app` — optional download of public exchange rates (no company data sent). EUR→LBP derived with a fixed
  89,500 LBP/USD (I-04).
- Microsoft Azure Document Intelligence — optional, the company's own key, only on "Read with Azure".
- GitHub — update check / release download. Hugging Face URLs referenced by the local reader.
- Mobile Flutter client (`mobile/`), Django files (unused, F-15).

## 9. Existing tests
207 files in `tests/`; 199 `test_*.py` modules executed by unittest: 1,410 tests (1,405 passed, 3 errors, 2 Windows-only
skips). 5 modules contain 54 pytest-style test functions that unittest does not run (F-10); `test_f1_payment_void` runs
its pytest-style functions through a unittest wrapper. CI: `tests.yml` (unittest +
Xvfb), `accounting-golden-certification.yml` and `accounting-safety-net.yml` (pytest), `build-windows-installer.yml`.

## 10. Duplicate / unused / incomplete
See F-15 (backup snapshots, divergent `nanza_delivery/nanza` copies, Django files, stale `VALIDATION_REPORT.md`),
I-02 (no unpost by transaction type).
