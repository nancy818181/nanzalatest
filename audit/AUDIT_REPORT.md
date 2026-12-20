# Nanza Accounting — Independent Financial Audit, Accounting Validation & System Testing

| | |
|---|---|
| Audit dates | 18 and 20 December 2026 |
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
(F-01, F-02, F-04 – F-12, F-14, F-16), each with a regression test. Audit tests: **79 / 94 pass on `main`, 91 / 94 on the
fix branch**; the 3 remaining failures are the two findings left open on purpose (F-03: a presentation decision for the
owner; F-13: low, not in the approved list). The project's own suite: see B.1.

| Dimension | `main` (2.9.149) | Fix branch |
|---|---|---|
| Accounting reliability | Good; F-04/F-05/F-06/F-16 weaknesses | Good; F-03 (native USD trial-balance view) open |
| Technical reliability | Good; saving slows down sharply with volume (F-09, F-17) | Invoices no longer slow down (F-09); receipt numbering still does (F-17) |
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

### B.2 Independent audit tests (unittest, executed)

`audit/tests/`, 94 tests, expected values computed by hand in Decimal from literal inputs. Evidence:
`results/audit_suite/` (on `main` code) and `results/audit_suite_fix_branch/`.

| Test Category | Tests Executed | Passed on `main` | Failed on `main` | Passed on fix branch | Failed on fix branch | Status |
|---|---:|---:|---:|---:|---:|---|
| GL & financial statements reconciliation | 15 | 14 | 1 | 14 | 1 | F-13 open (LOW) |
| Posting, unposting, history, integrity | 21 | 17 | 4 | 21 | 0 | F-01, F-02, F-04 fixed |
| VAT (Lebanon) | 18 | 13 | 5 | 18 | 0 | F-05, F-06, F-07 fixed |
| Multi-currency & precision | 12 | 8 | 4 | 10 | 2 | F-11, F-12 fixed; F-03 open |
| Fixed assets, inventory, payroll | 12 | 12 | 0 | 12 | 0 | Pass |
| Database integrity, atomicity, backup | 6 | 6 | 0 | 6 | 0 | Pass |
| Security & permissions (HTTP) | 8 | 8 | 0 | 8 | 0 | Pass |
| Internal controls | 2 | 1 | 1 | 2 | 0 | F-08 fixed |
| **Total** | **94** | **79** | **15** | **91** | **3** | |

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

Invoices no longer slow down. Receipts still do: a profile at 6,000 receipts shows ~60 % of the time in
`database.py::_next_number` (automatic receipt numbering reads every existing payment number in Python at each save: 2.4 M
string splits for 200 receipts) — new finding **F-17**, open.

---

## C. Audit findings

Status column: **Fixed** = corrected on `fix/audit-findings-20261218` with a passing regression test; **Open** = not changed.

| ID | Severity | Module | Title | Status |
|---|---|---|---|---|
| F-01 | HIGH | Ledger / database | Posted system entries not protected at storage level | Fixed |
| F-02 | HIGH | Sales / purchases | Editing a posted invoice deleted its posting (and orphaned allocations) | Fixed |
| F-03 | MEDIUM (was HIGH) | Multi-currency | Native USD trial balance off by `payment_fx` cents | **Open — owner decision** |
| F-04 | MEDIUM | Ledger | Balance guard tolerated 0.01 | Fixed |
| F-05 | MEDIUM | Sales / purchases | Credit-note direction depended on the client | Fixed |
| F-06 | MEDIUM | VAT | Settlement booked the unrounded payable | Fixed |
| F-07 | MEDIUM | VAT | Utilities VAT not in expense cost until settlement | Fixed |
| F-08 | MEDIUM | Controls | Approval control failed open | Fixed |
| F-09 | MEDIUM | Performance | Save time grows with ledger size | Fixed |
| F-10 | MEDIUM | Tests | 54 core accounting tests not run by unittest | Fixed |
| F-16 | MEDIUM | Income tax | Exempt-income schedule / taxable-income filter ignored void reversals | Fixed |
| F-11 | LOW | Payments | Amounts with more than 2 decimals | Fixed |
| F-12 | LOW | Reports | Float residue in converted balance sheet / cash flow | Fixed (those two reports) |
| F-13 | LOW | Exports | `amount_paid` shows 0 for invoices settled later | Open |
| F-14 | LOW | Tests | `test_ui_design_blocks` failing on main | Fixed |
| F-15 | LOW | Code base | Duplicate / stale / unused code | Open |
| F-17 | MEDIUM | Performance | Automatic payment numbering reads every payment number at each save | Open (found 20-12) |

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
  tampering. A ledger fingerprint in the audit chain would close this fully (recommended, not done).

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

### F-03 — MEDIUM (revised from HIGH) — Native USD trial balance does not balance after `payment_fx` entries — **Open**
- **Evidence:** `test_audit_multicurrency.test_11` (0.01 after one partial LBP receipt), `test_12` (persists after the
  year-end close); volume file: **1,670 `payment_fx` entries → USD trial balance 960,619,008.80 Dr vs 960,618,996.74 Cr
  (12.06)**, while every entry balances; the USD-equivalent totals of the LBP rows and of the USD rows are off by −12.06 / +12.06
  and cancel out over the whole trial balance.
- **Cause:** `db_payments.py::_post_allocation_fx` writes the customer/supplier line as "equivalent only" (its own currency,
  native amount 0); the native trial balance therefore keeps only the USD gain/loss side.
- **Why revised:** the desktop trial balance opens on USD-equivalent columns, which balance (verified on the owner's PC);
  the difference is in the native-currency view and native totals.
- **Why not changed:** a correction was written (show such lines in the entry currency, as DOE vouchers already are) and
  balanced the trial balance, but it broke 12 cases of existing developer tests (`test_fx_book_cents`, `test_audit_20261124`) that
  deliberately keep the party's own-currency balance free of FX cents. That is a design choice; it was reverted.
- **Decision needed (owner):** (a) show the cents in the USD row of the party account (like DOE), or (b) show them on a
  separate "settlement exchange differences" line per currency, or (c) keep as is and print a reconciling note under the
  native trial balance. Compensating control meanwhile: use the USD-equivalent trial balance.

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

### F-12 — LOW — Floating point in report outputs — **Partly fixed**
Converted balance sheet and converted cash flow now add in Decimal (settled receivable showed `2.220446049250313e-15`).
Other float paths remain (161 `CAST … AS REAL`, 210 `float(` before the change); no misstatement was measured in the trial
balance up to 2.36×10¹⁴ LBP. Test `test_09`.

### F-13 — LOW — `amount_paid` shows 0 for invoices settled by later receipts — **Open**
Excel invoice export ("Paid Amount") and the purchase editor read `amount_paid`; the screen list uses `settled_amount`.
Recommendation: export `settled_amount`. Test `test_audit_gl_reconciliation.test_14`.

### F-14 — LOW — Existing test failing on main — **Fixed** (stale tkinter stand-in; modules imported under it are unloaded).

### F-15 — LOW — Duplicate, stale and unused code — **Open**
`nanza/nanza_backup/` (6 snapshots), divergent `nanza_delivery/nanza/` copies of core modules, unused Django files, stale
`VALIDATION_REPORT.md`. Not removed (owner rule: do not remove existing features).

### F-17 — MEDIUM — Receipt / payment numbering slows down with volume — **Open** (found 20-12, not in the approved list)
- **Evidence:** B.3; cProfile of 200 receipts after 6,000: `_next_number` 2.1 s of 3.5 s, 2,439,800 `str.rsplit` calls. On the
  volume file, receipts fell from 42 to 10 per second at 80,000.
- **Recommendation:** keep a counter per numbering series (the program already has a numbering module) or read only the
  highest number through an index, instead of scanning all numbers. Check `next_invoice_number` for the same pattern.

### Improvements (not accounting errors)
- **I-01 Segregation of duties:** approval is off by default; one administrator can post, unpost, edit posted invoices, lock
  books and reopen VAT returns.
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
| Trial balance | Correct per account; native USD view off by `payment_fx` cents (F-03, open) |
| P&L, balance sheet, cash flow, changes in equity | Correct against hand computation; built-in reconciliation checks zero |
| Sales & receivables | Correct; credit-note direction fixed (F-05); invoice edits keep history (F-02) |
| Purchases & payables | Correct; non-deductible parts correct |
| Cash & bank | Receipts/payments correct; bank reconciliation not tested |
| VAT | 11 %, half-up edges, credit notes, returns, quarter by invoice date, payable rounding, ledger check — correct; F-06/F-07 fixed |
| Multi-currency | LBP 2 decimals, EUR rate required, equivalents rounding plug, realized FX, DOE candidates correct; F-03 open |
| Inventory | Moving average, FIFO, negative stock refused, transfers correct |
| Fixed assets | Schedules, residual, posting order, register = GL, disposal correct |
| Payroll | Arithmetic correct (tax, NSSF, ceilings, partial month, posting); legal rates not verified |
| Year-end close | Correct per currency |

## E. Internal control assessment

| Area | Verified strengths | Remaining weaknesses |
|---|---|---|
| Authorization | Admin-only routes; accountant/viewer refused with HTTP 403; company isolation | — |
| Segregation of duties | Optional maker-checker, approver ≠ preparer; now fails closed (F-08) | Off by default (I-01) |
| Posting | Exact balance (F-04); duplicates refused; stale unpost previews refused; repost revision token | — |
| Period closing | Closed-year and books-lock triggers; saved VAT quarter locks | — |
| Audit trail | HMAC chain, edit/delete refused, tampering detected; invoice edits now reversal-based (F-02) | Ledger fingerprint not in the chain |
| Data protection | scrypt passwords, lockout, TLS for LAN mode; posted entries protected against outside changes (F-01) | — |

## F. Missing or incomplete functionality
Unpost by transaction type (I-02); ledger-level fingerprint (F-01 limit); a presentation for equivalent-only FX lines in the
native trial balance (F-03); bank reconciliation, landed costs, production/BOM and OCR accuracy were not tested.

## G. Correction plan

| Priority | Item | Status |
|---|---|---|
| 1 | Merge `fix/audit-findings-20261218` after a Windows installer smoke test | Ready (PR pending GitHub access) |
| 2 | F-03: choose a presentation (a / b / c above) | Owner decision |
| 3 | F-01 follow-up: ledger fingerprint in the audit chain | Recommended |
| 4 | F-17 payment numbering speed | Recommended (MEDIUM) |
| 5 | F-13, F-12 (other float paths), F-15, I-01 | Recommended |

## H. Final professional opinion

**`main` (2.9.149): 4 — CONDITIONALLY READY.** The calculation engine is sound; two HIGH auditability findings (F-01, F-02)
and several MEDIUM control findings require correction.

**With the fix branch merged: 4 — CONDITIONALLY READY**, with F-03 (presentation of the native USD trial balance), F-17
(receipt numbering speed at high volume) and LOW items open. It moves to **5 — PRODUCTION READY within the tested scope** once (1) the owner decides F-03, and (2) the fixed
version is built and smoke-tested on Windows (installer, opening existing company files, the triggers of F-01 being created
on an existing file). Those two steps were not possible from this environment.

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
