# Nanza Accounting — Independent Financial Audit, Accounting Validation & System Testing

| | |
|---|---|
| Audit dates | 18, 20 and 21 December 2026 |
| Source audited | `nancy818181/nanzalatest`, branch `main`, commit `8ab043b` (15-12-2026), version 2.9.149 (`installer.iss`) |
| Branches | `audit/full-financial-audit-20261218` (audit only) → `fix/audit-findings-20261218` (audit + approved corrections) |
| Environment | Linux cloud container, Python 3.12.3, SQLite, Xvfb for Tk. Desktop checks on the owner's Windows PC (installed 2.9.149) |
| Data | Synthetic companies only for every test that writes. Real companies: read-only on screen (owner's approval) |
| Framework | `unittest` only (pytest not used) |
| Version | Not changed (owner's instruction) |

---

## A. Executive summary

**Overall assessment.** The accounting engine of Nanza is substantially correct. On independent, hand-computed scenarios,
double entry, VAT at 11 %, partial payments, statements, ageing, trial balance, general ledger, P&L, balance sheet, cash flow,
statement of changes in equity, LBP two-decimal precision, EUR conversion, realized exchange differences, fixed-asset
depreciation, inventory costing (average and FIFO) and payroll arithmetic all agreed with the expected values to the cent,
also at volume (192,532 entries / 496,305 lines: every entry balanced). Manual-voucher posting controls are strong.

On `main` the audit found **no CRITICAL defect, 2 HIGH, 10 MEDIUM and 5 LOW findings** (F-01…F-17) plus improvements.
The two HIGH findings concern auditability, not calculation:

1. **F-02** — editing a posted invoice **physically deleted** its original journal entry (and left its payment
   allocations pointing to a deleted invoice).
2. **F-01** — posted invoice, receipt and other system entries were **not protected at storage level**; a balanced edit of
   the SQLite file was accepted.

**Corrections.** With the owner's approval (18-12-2026), 13 findings were corrected on `fix/audit-findings-20261218`
(F-01, F-02, F-04 – F-12, F-14, F-16). On 21-12-2026 the owner approved the rest, corrected on the same branch: **F-17**
(numbering through an index), **F-03** (his choice 1: a "Settlement exchange differences" memo line per currency),
**F-12** (remaining floating-point money paths that post, allocate or feed tax schedules), **F-13**, **F-15** and **I-01**.
Every finding now has a regression test. Audit tests: **81 / 108 pass on `main`, 108 / 108 on the fix branch**. The
project's own suite on the fix branch: 0 failures (B.1). The owner declined the F-01 follow-up (ledger fingerprint).

| Dimension | `main` (2.9.149) | Fix branch |
|---|---|---|
| Accounting reliability | Good; F-03/F-04/F-05/F-06/F-16 weaknesses | Good; each currency of the native trial balance balances (F-03) |
| Technical reliability | Good; saving slows down sharply with volume (F-09, F-17) | Invoices and receipts save at a flat speed (F-09, F-17) |
| Auditability | Strong audit trail; ledger history lost on invoice edits (F-02); partial storage immutability (F-01) | History kept by reversal; all posted entries protected against outside changes |
| Operational readiness | **Conditionally ready** | **Conditionally ready**, nearer to production-ready (see H) |

---

## B. Test results

### B.1 Existing project test suite (unittest, executed)

Each `tests/test_*.py` module runs in its own interpreter under Xvfb (`audit/tools/run_existing_suite.py`).

| Test Category | Tests Executed | Passed | Failed | Skipped | Status |
|---|---:|---:|---:|---:|---|
| `main` — 199 modules (18-12, `results/existing_suite/`) | 1,410 | 1,405 | 3 (errors) | 2 | F-14 (stale stub); 2 Windows-only skips |
| `main` — 54 pytest-style functions | **0** | — | — | — | Not executed by unittest (F-10) |
| Fix branch — 200 modules incl. pytest-style (20-12, `results/fix_branch_existing_suite/`) | 1,593 | 1,562 | 0 | 2 | **All pass**; 2 Windows-only skips; 29 expected failures (below) |
| Fix branch after the 21-12 corrections (`results/fix_branch_existing_suite_20261221/`) | 1,593 | 1,562 | 0 | 2 | **All pass**; 2 Windows-only skips; 29 expected failures; 0 unexpected successes |

The 29 expected failures are the developers' own strict `xfail` markers in the formerly unexecuted pytest-style files —
known open items they declared (e.g. `POST-IMMUTABILITY-001` for changes made *through* a program connection, `DOC-LOCK-*`
invoice/payment/expense rows, `RPT-DRAFTS-001`). They now run under unittest; if one starts passing, the run fails
(unexpected success) and the marker must be removed, as the project already does.

Existing tests changed on the fix branch, and why (none was loosened):
- `test_ui_design_blocks` — its tkinter stand-in completed (F-14); its assertions unchanged.
- `test_books_check` — damages a file on purpose through a raw connection; that connection now identifies itself as a program
  writer, since F-01 blocks outside changes. Its detection checks unchanged.
- `test_balance_guard.test_rounding_up_to_one_cent_is_accepted` → `test_a_one_cent_difference_is_refused`: the owner approved
  exact balancing (F-04); a different number of decimals for equal amounts is still accepted.
- `test_v2_9_97`, `test_v2_9_79` — 4425 now equals the payable filed (rounded up to LBP 10,000) and the rounding is on 6459
  (F-06, owner approved).
- `tests/pytest_compat.py` + new `test_pytest_style_under_unittest.py` — the 54 pytest-style tests now run under unittest
  (183 expanded cases, strict xfail kept) (F-10).
- `test_network_multiuser` (21-12) — five users saving at the same time: the test company is now created with
  `approval_types: []`, because a new company starts with approval on (I-01) and the accountants' vouchers would wait for
  approval. The first run after I-01 failed exactly for that reason (6262 = 1,309.00 = the administrator's vouchers only),
  which also shows the approval default working. Its concurrency checks are unchanged.

### B.2 Independent audit tests (unittest, executed)

`audit/tests/`, 108 tests (94 on 18/20-12, 14 added on 21-12), expected values computed by hand in Decimal from literal
inputs. Evidence (21-12, same tests on both trees): `results/audit_suite_main_20261221/` (on `main` code, run in the audit
branch's tree, copied to both branches) and `results/audit_suite_fix_branch_20261221/`; the 18/20-12 runs are kept in `results/audit_suite*/`.

| Test Category | Tests Executed | Passed on `main` | Failed on `main` | Passed on fix branch | Failed on fix branch | Status |
|---|---:|---:|---:|---:|---:|---|
| GL & financial statements reconciliation | 16 | 14 | 2 | 16 | 0 | F-13, F-12 (invoice list) fixed |
| Posting, unposting, history, integrity | 21 | 17 | 4 | 21 | 0 | F-01, F-02, F-04 fixed |
| VAT (Lebanon) | 18 | 13 | 5 | 18 | 0 | F-05, F-06, F-07 fixed |
| Multi-currency & precision | 18 | 8 | 10 | 18 | 0 | F-03, F-11, F-12 fixed |
| Automatic numbering | 7 | 3 | 4 | 7 | 0 | F-17 fixed |
| Fixed assets, inventory, payroll | 12 | 12 | 0 | 12 | 0 | Pass |
| Database integrity, atomicity, backup | 6 | 6 | 0 | 6 | 0 | Pass |
| Security & permissions (HTTP) | 8 | 8 | 0 | 8 | 0 | Pass |
| Internal controls | 2 | 0 | 2 | 2 | 0 | F-08, I-01 fixed |
| **Total** | **108** | **81** | **27** | **108** | **0** | |

No audit test is skipped or marked as an expected failure. Mistakes found in the audit tests themselves during the work
(wrong API use, a one-sided tamper caught by a different control, native balances added across currencies, an expected value
miscalculated) were corrected and are not counted as findings.

### B.3 Performance (measured, synthetic file, Linux container — not the owner's PC)

Volume run (`tools/perf_benchmark.py`, `results/performance*.json`, `results/performance_batches.log`), `main` code, every
document saved through the same methods the data service calls. The run reached its 2-hour limit during the last phase.

| Phase | Documents | Time | Speed at start → at end |
|---|---:|---:|---|
| Sales invoices (USD + LBP, 2,000 customers) | 80,000 | 17.0 min | 197 → 46 per second |
| Customer receipts (allocated, 1/3 partial) | 80,000 | 83.4 min | 42 → 10 per second |
| Purchase invoices (300 suppliers) | 25,000 | 14.6 min | 29 → 27 per second |
| Supplier payments | 5,862 of 25,000 | 4.2 min (stopped) | 20 per second |

Resulting file: 255 MB, 192,532 entries, 496,305 lines, 297,533 audit lines; every entry balanced.

| Report on that file (`main`) | Seconds |
|---|---:|
| Trial balance, full year | 8.8 |
| Balance sheet USD | 1.3 |
| Profit & loss USD | 0.3 |
| Cash flow USD | 0.3 |
| General ledger, cash 531 | 1.4 |
| Ageing customers / suppliers | 3.7 / 2.5 |
| Statement of one customer | 0.05 |
| VAT report Q1 / VAT return Q1 build | 0.3 / 5.1 |
| Dashboard | 0.6 |
| Invoice list / payment list | 2.8 / 0.8 |
| Manual backup | 3.6 |

Peak memory: 418 MB (report run). Desktop on the owner's PC (rough, timed from screenshots): login screen ≈ 10–14 s after
launch; company + dashboard ≈ 7 s; trial balance of a real company (34 accounts) ≈ 4 s.

**F-09 before / after** (`tools/perf_compare.py`, same workload: 15,000 sales invoices then 15,000 allocated receipts,
run one after the other on the same machine; `results/perf_compare_main.json`, `results/perf_compare_fix.json`):

| | `main` | Fix branch |
|---|---|---|
| Invoices per second, batch 1 → batch 6 | 165 → 109 | 172 → 177 (flat) |
| Receipts per second, batch 1 → batch 6 | 95 → 40 | 159 → 50 |
| Total time | 402.7 s | 285.5 s (−29 %) |

Invoices no longer slow down. Receipts still did: a profile at 6,000 receipts showed ~60 % of the time in
`database.py::_next_number` (automatic receipt numbering read every existing payment number in Python at each save: 2.4 M
string splits for 200 receipts) — finding **F-17**, fixed on 21-12:

| Same workload, fix branch with F-17 (21-12, `results/perf_compare_fix_f17.json`) | |
|---|---|
| Invoices per second, batch 1 → batch 6 | 224 → 219 (flat) |
| Receipts per second, batch 1 → batch 6 | 222 → 231 (flat) |
| Total time | 131.7 s (−67 % against `main`, −54 % against the fix branch before F-17) |
| One automatic number with 60,000 payments in the file (`test_audit_numbering.test_04`) | `main` 31 ms → 0.05 ms |
| "Number already used" check, same file | 0.004 ms (index) |

The runs were made one after the other on the same container; container speed varies a little between runs, so compare
the shape (flat or falling) more than the absolute numbers.

---

## C. Audit findings

Status column: **Fixed** = corrected on `fix/audit-findings-20261218` with a passing regression test; **Open** = not changed.

| ID | Severity | Module | Title | Status |
|---|---|---|---|---|
| F-01 | HIGH | Ledger / database | Posted system entries not protected at storage level | Fixed |
| F-02 | HIGH | Sales / purchases | Editing a posted invoice deleted its posting (and orphaned allocations) | Fixed |
| F-03 | MEDIUM (was HIGH) | Multi-currency | Native USD trial balance off by `payment_fx` cents | Fixed (owner's choice 1, 21-12) |
| F-04 | MEDIUM | Ledger | Balance guard tolerated 0.01 | Fixed |
| F-05 | MEDIUM | Sales / purchases | Credit-note direction depended on the client | Fixed |
| F-06 | MEDIUM | VAT | Settlement booked the unrounded payable | Fixed |
| F-07 | MEDIUM | VAT | Utilities VAT not in expense cost until settlement | Fixed |
| F-08 | MEDIUM | Controls | Approval control failed open | Fixed |
| F-09 | MEDIUM | Performance | Save time grows with ledger size | Fixed |
| F-10 | MEDIUM | Tests | 54 core accounting tests not run by unittest | Fixed |
| F-16 | MEDIUM | Income tax | Exempt-income schedule / taxable-income filter ignored void reversals | Fixed |
| F-11 | LOW | Payments | Amounts with more than 2 decimals | Fixed |
| F-12 | LOW | Reports | Floating point in money outputs | Fixed (paths listed below; display-only paths remain) |
| F-13 | LOW | Exports | `amount_paid` shows 0 for invoices settled later | Fixed (21-12) |
| F-14 | LOW | Tests | `test_ui_design_blocks` failing on main | Fixed |
| F-15 | LOW | Code base | Duplicate / stale / unused code | Fixed — moved to `archive/` (21-12) |
| F-17 | MEDIUM | Performance | Automatic payment numbering reads every payment number at each save | Fixed (21-12) |

### F-01 — HIGH — Storage-layer immutability covered manual vouchers only — **Fixed**
- **Evidence (main):** `test_audit_posting_integrity.test_11` — a balanced change of a posted invoice entry (revenue 100→80,
  receivable 111→91) through SQLite was accepted; `test_12` — a posted receipt's entry could be deleted. Developers tracked it
  as `POST-IMMUTABILITY-001`.
- **Impact:** anyone with the company `.db` file and a SQLite tool could change posted amounts with no ledger trace.
- **Correction:** five triggers (`posted_system_entry_*`, `posted_system_line_*`) refuse any change to a posted entry of any
  source, or to its lines, unless the connection is the program's own (it registers `nanza_ledger_writer()`; an outside tool
  gets an error). Inside the program, changes still follow its rules (administrator, reason, reversal, audit trail). Manual
  vouchers keep their stricter triggers.
- **Limit:** a person who knows the function name can register it in a script; the HMAC audit chain still detects audit-log
  tampering. A ledger fingerprint in the audit chain would close this fully; the owner decided on 21-12-2026 not to add it.

### F-02 — HIGH — Editing a posted invoice deleted its original posting — **Fixed**
- **Evidence (main):** `test_13`: after an administrator edits a posted invoice (100 → 80), the original entry is gone, no
  reversal exists; only the audit-log JSON keeps the lines. Also found: `payment_allocations.invoice_id` has no foreign key, so
  the receipts of a partly paid invoice were left allocated to the deleted id.
- **Correction:** `replace_manual_invoice` now gives each posted entry of the original (invoice, paid-on-the-spot, VAT reclass)
  an opposite `invoice_void` entry on the same date (`reversal_of` set), marks the original `void` with
  "Edited: replaced by invoice #<new>", moves its allocations to the replacement and writes a `replace_void` audit line.
  The original is not shown in the everyday invoice list (it stays openable, in the ledger and the audit trail).
  Drafts are still replaced physically, as before.
- **Test:** `test_13` (partly paid invoice: original entry + reversal kept, receivable 38.80, allocation moved).

### F-03 — MEDIUM (revised from HIGH) — Native USD trial balance did not balance after `payment_fx` entries — **Fixed (owner's choice 1, 21-12-2026)**
- **Evidence (main):** `test_audit_multicurrency.test_11` (0.01 after one partial LBP receipt), `test_12` (persists after the
  year-end close); volume file: **1,670 `payment_fx` entries → USD trial balance 960,619,008.80 Dr vs 960,618,996.74 Cr
  (12.06)**, while every entry balances; the USD-equivalent totals of the LBP rows and of the USD rows were off by −12.06 /
  +12.06 and cancelled out over the whole trial balance. The desktop "account currency" trial balance showed the same
  (USD section 0.01 Dr / 0.00 Cr in the test case).
- **Cause:** `db_payments.py::_post_allocation_fx` writes the customer/supplier line as "equivalent only" (its own currency,
  native amount 0), so the party's own-currency balance stays free of FX cents. That design is kept (developer tests
  `test_fx_book_cents`, `test_audit_20261124` still pass unchanged).
- **Correction (presentation only — nothing is written to the books, no account is added):** the trial balance
  (`db_reports.py::trial_balance`) and the account-currency trial balance (`ledger_reports.py::build_account_report`, 1st
  column "account currency") show one memo line per currency, code `FX-SETTLE`, "Settlement exchange differences":
  in the entry currency (USD) the party lines' amount and equivalents (e.g. 0.01 Cr), in the party currency (LBP) only the
  opposite equivalents (native 0). Each currency then balances on its own, natively and in its equivalent columns; every
  account row and the grand totals of the equivalent views are unchanged; the USD/LBP-equivalent view has no memo line.
  The memo line is not shown in a report of chosen accounts (account / From–To filter), so account balances asked for one
  account are unchanged. Double-clicking it opens nothing (it is not an account).
- **Tests:** `test_11`, `test_12` (now pass), `test_13` (each currency balances natively and in equivalents; customer and
  supplier side; customer's LBP balance unchanged 7,332,995.77), `test_14` (every view: account currency alone, with USD or
  LBP equivalents, currency filter USD, carried-forward opening, chapters; equivalent view without memo line), `test_15`
  (opening/closing by period; no entry, line or account written).

### F-04 — MEDIUM — Balance guard tolerated a one-cent difference — **Fixed**
`BALANCE_TOLERANCE` 0.01 → exact. Evidence `test_19b` (10.00 / 9.99 was saved). Existing `test_balance_guard` updated (see B.1).

### F-05 — MEDIUM — Credit-note direction depended on the client — **Fixed**
Without side fields a credit note was booked as an invoice (GL receivable 1,221.00 / VAT 121.00 vs VAT return, ageing and
statement 999.00 / 99.00). Now the data layer gives a credit note its own sides and refuses a credit note whose party side is
the invoice side. Tests `test_05`, `test_05b`.

### F-06 — MEDIUM — VAT settlement booked the unrounded payable — **Fixed (owner approved)**
Return payable 6,900,000 LBP vs 4425 credited 6,891,500. The settlement now books the rounding (under 10,000 LBP only) to the
non-deductible VAT account (6459 by default), so 4425 equals the amount filed. A larger gap is left visible. Test `test_10`.

### F-07 — MEDIUM — Utilities VAT (EDL, TEL, CELL, FUEL) — **Fixed (owner approved policy)**
Before: VAT stayed in 44210 (asset) until the quarter settlement, then went to 6459. Now, for documents with use `utilities`
dated from 10-02-2026 and still recoverable, the same `VATND-INV/EXP-<id>` reclassification the program uses for
non-deductible VAT is posted with the document (Dr its expense account / Cr its VAT account; reversed for credit notes),
kept in step on edit, approval, return and change of use. The return still reports that VAT as restricted (Art. 30); the
settlement no longer books it twice; the VAT ledger check now agrees. Tests `test_14`, `test_15`, `test_15b`.

### F-08 — MEDIUM — Approval control failed open — **Fixed**
`_approval_required` returned False on any error; now True (held for approval) and logged. Test `test_audit_internal_controls.test_01`.

### F-09 — MEDIUM — Save time grows with the size of the ledger — **Fixed**
The commit-time balance guard query was planned as `SCAN l` (every journal line) at every save. Forced join order
(`CROSS JOIN`) → `SEARCH l (entry_id=?)`, identical rows. Measured effect in B.3.

### F-10 — MEDIUM — Core accounting tests not run by unittest — **Fixed**
54 pytest-style functions in 5 files ran 0 tests under `unittest discover` (golden ledger, safety net, VAT/rounding gaps). Now
run under unittest (183 cases, strict xfail semantics kept). Note: `test_f1_payment_void` was already wrapped and running.

### F-16 — MEDIUM — Income-tax exemption reports ignored void reversals — **Fixed** (found while correcting F-02)
`exempt_income()` and the taxable-income ledger filter only read `invoice` entries, not their `invoice_void` reversals: for a
voided (or now edited) exempt invoice, the schedule kept the income and the taxable ledger subtracted the reversal. Both
now include reversals. Covered by `test_accounting_review_controls`.

### F-11 — LOW — Receipts kept more than 2 decimals — **Fixed**
Payment amount, bank commission and exchange difference are rounded half-up to cents at entry. Test `test_10`.

### F-12 — LOW — Floating point in money outputs — **Fixed (scope below)**
On 18/20-12 the converted balance sheet and converted cash flow were moved to Decimal (`test_09`). On 21-12 (owner
approved) the remaining money paths that **post, allocate, or feed a tax schedule or a check** were moved to exact Decimal
from the stored text (REAL lost cents above about 10^14 LBP; example used in the tests: 377,593,196,874,477.61 − 1,236.47
gave …241.10 instead of …241.14):
- `db_accounts.transfer_balance` — the balance moved by the journal voucher (`test_16`).
- `db_payments.open_documents` — the open amount Auto Allocate applies (`test_18`); `exempt_income`,
  `non_deductible_expenses` — tax schedules.
- `db_invoices.list_invoices` — amount paid, allocated, settled, outstanding, payment status, debit/credit
  (`test_14b`); the edited-invoice return value.
- `db_reports.cash_flow` and `cash_flow_monthly` (`test_17`).
- `books_check` — trial balance per currency, invoice lines = subtotal, invoice = entry (same 0.01 tolerance as before).
- `DSUM(CAST(x AS REAL))` → `DSUM(x)` (exact input) in bank reconciliation, ageing / business reports, audit report,
  approvals list, cash forecast, accounting setup check, invoice returns, VAT/sales summaries; admin drafts total.
Values are returned as numbers when a float holds them exactly, otherwise as exact decimals (the reports' existing rule,
`_report_number`). **Remaining (display only, not changed):** the dashboard tiles' invoice sums, the AI-accountant query
builder and `CAST … AS REAL` used only to compare or sort. Cost: +0.37 s for an 80,000-invoice list (4.6 µs per row).

### F-13 — LOW — "Paid Amount" showed 0 for invoices settled by later receipts — **Fixed (21-12)**
`amount_paid` is the amount paid **with** the invoice (it drives the invoice's own cash entry); receipts allocated later are in
`settled_amount`, which the screen list already showed. The Excel export of the invoice list now writes the settled amount
in "Paid Amount" (`report_export.invoice_export_rows`, used by `desktop_invoices.export_invoices_excel`). The purchase
editor's "paid amount" field was **not** changed on purpose: it is the paid-with-invoice input, and filling it with later
receipts would post the cash a second time on save. Test `test_audit_gl_reconciliation.test_14` rewritten accordingly (it
first asserted `amount_paid` = 400, which was the wrong field): list settled 400.00 / outstanding 709.99 / partial, export
row and the written .xlsx cell 400.00.

### F-14 — LOW — Existing test failing on main — **Fixed** (stale tkinter stand-in; modules imported under it are unloaded).

### F-15 — LOW — Duplicate, stale and unused code — **Fixed (moved, nothing deleted, 21-12)**
Moved with `git mv` to `archive/` (with `archive/README.md`): `nanza/nanza_backup/` (70 files), the diverging
`nanza_delivery/nanza/` copies (45 files) and the unused Django files (`nanza/django_*.py`, `nanza/templates/`,
`nanza/templatetags/`). Kept in place because the program or a test uses them: `nanza_delivery/*.py` (imported by the
workbench and the server, packaged by the build), `nanza/locale/` (checked against `translations.json` by
`test_audit_fixes`). `free_accounts._active_source` also skips `archive/`. The whole existing suite passes after the move
(B.1); the Windows build was not run here.

### F-17 — MEDIUM — Receipt / payment numbering slowed down with volume — **Fixed (21-12, owner approved)**
- **Evidence (main):** B.3; cProfile of 200 receipts after 6,000: `_next_number` 2.1 s of 3.5 s, 2,439,800 `str.rsplit`
  calls; on the volume file receipts fell from 42 to 10 per second at 80,000. `test_audit_numbering.test_04`: 31 ms per
  number with 60,000 payments.
- **Correction:** new indexes `idx_payments_number` (the "number already used" check) and `(length(number), upper(number))`
  on payments, expenses, journal entries and invoices (created on the next opening of each file, like every index of the
  program). `database.py::_highest_sequence` finds the highest PREFIX-YEAR-number with one index seek per number length
  (same case-insensitive matching as the former `LIKE`); used by `_next_number` and `next_invoice_number`.
- **Accepted difference (owner, 21-12):** only plain digits 0-9 after PREFIX-YEAR- move the sequence. A hand-typed number
  with anything else there — an extra dash (`RV-2026-12-000040`, formerly counted as 40) or Arabic-Indic digits (formerly
  counted, since Python's `isdigit` accepts them) — is still saved and still checked for duplicates, it just no longer
  pushes the next automatic number (`test_05`, `test_03`). No duplicate can result: such a number is a different string.
- **Result:** B.3 — receipts and invoices at a flat speed; 0.05 ms per number at 60,000 payments. Tests `test_01`–`test_07`.

### Improvements (not accounting errors)
- **I-01 Segregation of duties — done (21-12, owner approved):** a company **created** in the program now starts with
  approval on for every kind of document (invoices, journal vouchers, receipts/payments, expenses), so a user without "Can
  approve" prepares and another user approves; the administrator may still approve (one-person office, as designed).
  Existing company files keep their setting; Accounting Setup > Approval changes it; `approval_types: []` creates a company
  without (`company_manager.create_company`). Test `test_audit_internal_controls.test_02`. Still true: one administrator can
  post, unpost, edit posted invoices, lock books and reopen VAT returns.
- **I-02** Unpost by period/selection covers manual vouchers only (by design); no "unpost by transaction type".
- **I-03** Several existing tests compute expected values with application code; 2 have no assertion at all.
- **I-04** USD→LBP 89,500 seeded automatically; downloaded EUR→LBP derived from a hard-coded 89,500.
- **I-05** Owner's log: "Comparative trial balance failed — Historical data for FY 2023 unavailable".
- **I-06 Owner's books (read-only observation, ECOLOGE LEBANON SARL 2025):** cash 530000001 shows a credit balance of
  501,544.18 (negative cash); the two client accounts carry 2.25 M of debits with no receipts; supplier UNIFORIUM 545.00 /
  545.01. Data to review with the accountant, not program defects.

---

## D. Accounting accuracy assessment (from executed tests)

| Module | Result |
|---|---|
| General ledger / double entry | Correct (every entry balanced, also at 496,305 lines) |
| Trial balance | Correct per account; each currency balances natively and in equivalents (F-03 memo line) |
| P&L, balance sheet, cash flow, changes in equity | Correct against hand computation; built-in reconciliation checks zero |
| Sales & receivables | Correct; credit-note direction fixed (F-05); invoice edits keep history (F-02) |
| Purchases & payables | Correct; non-deductible parts correct |
| Cash & bank | Receipts/payments correct; bank reconciliation not tested |
| VAT | 11 %, half-up edges, credit notes, returns, quarter by invoice date, payable rounding, ledger check — correct; F-06/F-07 fixed |
| Multi-currency | LBP 2 decimals, EUR rate required, equivalents rounding plug, realized FX, DOE candidates correct; F-03 fixed |
| Inventory | Moving average, FIFO, negative stock refused, transfers correct |
| Fixed assets | Schedules, residual, posting order, register = GL, disposal correct |
| Payroll | Arithmetic correct (tax, NSSF, ceilings, partial month, posting); legal rates not verified |
| Year-end close | Correct per currency |

## E. Internal control assessment

| Area | Verified strengths | Remaining weaknesses |
|---|---|---|
| Authorization | Admin-only routes; accountant/viewer refused with HTTP 403; company isolation | — |
| Segregation of duties | Maker-checker, approver ≠ preparer; fails closed (F-08); on by default for new companies (I-01) | Existing companies keep their setting |
| Posting | Exact balance (F-04); duplicates refused; stale unpost previews refused; repost revision token | — |
| Period closing | Closed-year and books-lock triggers; saved VAT quarter locks | — |
| Audit trail | HMAC chain, edit/delete refused, tampering detected; invoice edits now reversal-based (F-02) | Ledger fingerprint not in the chain (owner declined) |
| Data protection | scrypt passwords, lockout, TLS for LAN mode; posted entries protected against outside changes (F-01) | — |

## F. Missing or incomplete functionality
Unpost by transaction type (I-02); ledger-level fingerprint (F-01 limit, owner declined); bank reconciliation, landed costs,
production/BOM and OCR accuracy were not tested.

## G. Correction plan

| Priority | Item | Status |
|---|---|---|
| 1 | Build and smoke-test the Windows installer from `fix/audit-findings-20261218`, then merge into `main` | Ready (PR pending GitHub access) |
| 2 | F-03, F-12, F-13, F-15, F-17, I-01 | Done 21-12 (owner approved) |
| 3 | F-01 follow-up: ledger fingerprint in the audit chain | Owner declined (21-12) |
| 4 | F-12 display-only float paths (dashboard tiles, AI query builder) | Optional |

## H. Final professional opinion

**`main` (2.9.149): 4 — CONDITIONALLY READY.** The calculation engine is sound; two HIGH auditability findings (F-01, F-02)
and several MEDIUM control findings require correction.

**With the fix branch merged: 4 — CONDITIONALLY READY → 5 — PRODUCTION READY within the tested scope** once the fixed
version is built and smoke-tested on Windows (installer; opening an existing company file, which creates the F-01 triggers
and the F-17 indexes; saving; editing a posted invoice; the quarterly VAT settlement; the trial balance in account currency).
Every finding is corrected or decided by the owner; that Windows step was not possible from this environment.

**Evidence:** sections B–E; every finding is reproduced by a test in `audit/tests/`.

## What was and was not tested
**Tested:** see B–E; desktop: startup, dashboard, trial balance of a real company (read-only), creation of a test company
"AUDIT TEST" (left on the PC). **Not tested:** the Windows installer and Windows-only code (2 skipped tests); GUI screens
beyond the existing Tk tests (posting on screen was stopped because the Claude panel covered the grid's amount column —
nothing was saved); OCR/Azure; bank reconciliation; landed costs; production/BOM; legal payroll rates; real data beyond
read-only viewing. Performance was measured on a 2-CPU Linux container.

## Delivery
GitHub could not be written from this session (no GitHub account linked). Both branches are delivered as a git bundle and
patch files; they are pushed and a pull request is opened into `main` as soon as access is available.
