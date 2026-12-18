# Audit folder (18-12-2026)

Independent financial audit and test evidence for Nanza Accounting 2.9.149 (commit `8ab043b`).
Nothing in this folder is part of the program; no application file was changed.

| Path | Content |
|---|---|
| `AUDIT_REPORT.md` | The audit report: executive summary, results, findings F-01…F-15, opinion |
| `SYSTEM_INVENTORY.md` | Phase 1 inventory: modules, tables, controls, tests, integrations |
| `tests/` | New independent `unittest` audit tests (synthetic data only) |
| `tools/run_existing_suite.py` | Runs a test folder one module per interpreter and writes JSON evidence |
| `tools/perf_benchmark.py` | Volume benchmark (80,000 sales + receipts, 25,000 purchases + payments) |
| `tools/guard_query_plan.py` | Evidence for F-09 (balance-guard query plan) |
| `results/existing_suite/` | Results of the project's own 1,410 tests (summary + one log per module) |
| `results/audit_suite/` | Results of the audit tests |
| `results/performance.json` | Measured volume benchmark |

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
- Failing tests are **deliberate**: each one reproduces a finding in `AUDIT_REPORT.md` and should pass once the finding is
  corrected. None is skipped or marked as an expected failure.
- `audit/tests` is not under `tests/`, so the project's own `python -m unittest discover -s tests` run is unchanged.
