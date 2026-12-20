"""Measure report times and integrity on an existing SYNTHETIC benchmark file (the one perf_benchmark.py built).

Used because the volume benchmark reached its 2-hour limit before its report phase.
Usage: python3.12 audit/tools/perf_reports_on_file.py <synthetic.db> <out.json>
"""
import json, resource, sys, time
from decimal import Decimal
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "audit" / "tests"))
import audit_base  # noqa
from database import Database  # noqa
import vat_return  # noqa

db = Database(Path(sys.argv[1])); out = Path(sys.argv[2]); results = {"file": sys.argv[1], "reports": {}}
with db.connect() as c:
    results["row_counts"] = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                             for t in ("invoices", "payments", "journal_entries", "journal_lines", "parties", "audit_log")}
    results["by_kind"] = [dict(r) for r in c.execute("SELECT kind, COUNT(*) n FROM invoices GROUP BY kind")]
    results["payments_by_kind"] = [dict(r) for r in c.execute("SELECT kind, COUNT(*) n FROM payments GROUP BY kind")]
results["file_size_mb"] = round(Path(sys.argv[1]).stat().st_size / 1048576, 1)

def timed(label, fn, *a):
    t0 = time.perf_counter()
    try: value = fn(*a); err = None
    except Exception as exc: value = None; err = f"{type(exc).__name__}: {exc}"
    results["reports"][label] = {"seconds": round(time.perf_counter() - t0, 3), **({"error": err} if err else {})}
    print(label, results["reports"][label], flush=True)
    out.write_text(json.dumps(results, indent=1, default=str)); return value

tb = timed("trial_balance_full_year", db.trial_balance, None, "31-12-2026")
timed("balance_sheet_usd", db.balance_sheet, "31-12-2026", "USD")
timed("profit_and_loss_usd", db.profit_and_loss, None, "31-12-2026", "USD")
timed("cash_flow_usd", db.cash_flow, "01-01-2026", "31-12-2026", "USD")
timed("general_ledger_cash_531", db.general_ledger, "531", None, "31-12-2026")
timed("aging_customers", db.aging_report, "31-12-2026", "customer")
timed("aging_suppliers", db.aging_report, "31-12-2026", "supplier")
timed("statement_one_customer", db.statement_of_account, 1, None, "31-12-2026")
timed("vat_report_q1", db.vat_report, "01-01-2026", "31-03-2026")
timed("vat_return_q1_build", vat_return.build_vat_return, db, 2026, 1)
timed("dashboard", db.dashboard)
timed("list_invoices", db.list_invoices)
timed("list_payments", db.list_payments)
db.backup_folder = Path(sys.argv[1]).parent / "backups"
timed("backup_manual", db.backup, "manual")
per = {}
for r in tb or []:
    p = per.setdefault(r["currency"], [Decimal(0), Decimal(0), Decimal(0), Decimal(0)])
    p[0] += Decimal(str(r["debit"])); p[1] += Decimal(str(r["credit"]))
    p[2] += Decimal(str(r.get("usd_debit") or 0)); p[3] += Decimal(str(r.get("usd_credit") or 0))
results["integrity_trial_balance"] = {k: {"debit": str(v[0]), "credit": str(v[1]), "difference": str(v[0] - v[1]),
                                          "usd_equivalent_difference": str(v[2] - v[3])} for k, v in per.items()}
with db.connect() as c:
    sums = {}
    for r in c.execute("SELECT entry_id,debit,credit FROM journal_lines"):
        s = sums.setdefault(r["entry_id"], [Decimal(0), Decimal(0)]); s[0] += Decimal(r["debit"]); s[1] += Decimal(r["credit"])
    results["integrity_unbalanced_entries"] = sum(1 for v in sums.values() if v[0] != v[1])
    results["payment_fx_entries"] = c.execute("SELECT COUNT(*) FROM journal_entries WHERE source_type='payment_fx'").fetchone()[0]
results["peak_rss_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
out.write_text(json.dumps(results, indent=1, default=str)); print("DONE", flush=True)
