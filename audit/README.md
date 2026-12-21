# Audit folder (18-12-2026)

Independent financial audit and test evidence for Nanza Accounting 2.9.149 (commit `8ab043b`).
Nothing in this folder is part of the program. On the branch `audit/full-financial-audit-20261218` no application file was
changed; the corrections approved by the owner are on `fix/audit-findings-20261218` (see AUDIT_REPORT.md, section C).

| Path | Content |
|---|---|
| `AUDIT_REPORT.md` | The audit report: executive summary, results, findings F-01…F-17, corrections, opinion |
| `SYSTEM_INVENTORY.md` | Phase 1 inventory: modules, tables, controls, tests, integrations |
| `tests/` | New independent `unittest` audit tests (synthetic data only) |
| `tools/run_existing_suite.py` | Runs a test folder one module per interpreter and writes JSON evidence |
| `tools/perf_benchmark.py` | Volume benchmark (80,000 sales + receipts, 25,000 purchases + payments) |
| `tools/guard_query_plan.py` | Evidence for F-09 (balance-guard query plan) |
| `tools/perf_reports_on_file.py` | Report timings and integrity on the volume file |
| `tools/perf_compare.py` | Same save workload on two code trees (F-09 before / after) |
| `results/existing_suite/` | The project's own tests on `main` (summary + one log per module) |
| `results/fix_branch_existing_suite/` | The project's own tests on the fix branch |
| `results/audit_suite/`, `results/audit_suite_fix_branch/` | Audit tests on `main` code / on the fix branch |
| `results/fix_branch_existing_suite_20261221/` | The project's own tests on the fix branch after the 21-12 corrections |
| `results/audit_suite_fix_branch_20261221/` | The 108 audit tests on the fix branch (21-12); the same run on `main` code is in the audit branch, `results/audit_suite_main_20261221/` |
| `results/perf_compare_fix_f17.json` | Save speed after F-17 (same workload as `perf_compare_main.json` / `perf_compare_fix.json`) |
| `results/performance*.json`, `results/performance_batches.log` | Measured volume benchmark and report timings |

## Running (Linux, from the repository root)

```
ln -s Assets assets            # as AI_RULES.md §3 requires on Linux; never commit it
xvfb-run -a python3.12 audit/tools/run_existing_suite.py audit/results/existing_suite
xvfb-run -a python3.12 audit/tools/run_existing_suite.py audit/results/audit_suite audit/tests
python3.12 -m unittest discover -s audit/tests -t audit/tests -p "test_audit_*.py"   # plain run
python3.12 audit/tools/perf_benchmark.py audit/results/performance.json              # ~1-2 h
```

On Windows: `py -3.12 -m unittest discover -s audit\tests -t audit\tests -p "test_audit_*.py"`.

## Rules followed
- `unittest` only; Decimal for every expected value; expected values computed from literal inputs, never by calling the
  function under test.
- Every database is a new synthetic file in a temporary folder; the audit-trail key of the tests is kept in the temp folder.
- A failing audit test is **deliberate**: it reproduces an open finding in `AUDIT_REPORT.md` (on the fix branch: F-03 and
  F-13 only). None is skipped or marked as an expected failure.
- `audit/tests` is not under `tests/`, so the project's own `python -m unittest discover -s tests` run is unchanged.
