"""Audit performance benchmark on a SYNTHETIC company (never a real company file).

Volumes (defaults, as requested for the audit): 80,000 sales invoices + 80,000 customer receipts,
25,000 purchase invoices + 25,000 supplier payments, USD and LBP, 2,000 customers and 300 suppliers, dates across 2026.
Every document goes through the same Database methods the data service calls (create_manual_invoice, add_payment).

Measured: wall-clock per batch (to show degradation), report generation times, backup time, peak RSS,
and integrity at the end (every entry balanced, trial balance balanced per currency).

Usage:  python3.12 audit/tools/perf_benchmark.py <out.json> [sales] [purchases]
"""
import json
import os
import random
import resource
import sys
import tempfile
import time
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "audit" / "tests"))
import audit_base  # noqa: E402,F401
from database import Database  # noqa: E402
import vat_return  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "audit/results/performance.json")
SALES = int(sys.argv[2]) if len(sys.argv) > 2 else 80_000
PURCHASES = int(sys.argv[3]) if len(sys.argv) > 3 else 25_000
BATCH = 5_000
rng = random.Random(20261218)
results = {"volumes": {"sales_invoices": SALES, "customer_receipts": SALES, "purchase_invoices": PURCHASES,
                       "supplier_payments": PURCHASES}, "batches": [], "reports": {}, "notes": []}


def save():
    results["peak_rss_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(results, indent=1, default=str), encoding="utf-8")


def day():
    d = rng.randint(1, 360)
    month = min(12, 1 + (d - 1) // 30); dom = min(28, 1 + (d - 1) % 30)
    return f"{dom:02d}-{month:02d}-2026"


def timed(label, fn, *args, **kwargs):
    t0 = time.perf_counter()
    try:
        value = fn(*args, **kwargs); error = None
    except Exception as exc:  # recorded, never hidden
        value = None; error = f"{type(exc).__name__}: {exc}"
    results["reports"][label] = {"seconds": round(time.perf_counter() - t0, 3), **({"error": error} if error else {})}
    print(label, results["reports"][label], flush=True); save()
    return value


def main():
    folder = tempfile.mkdtemp(prefix="nanza-perf-")
    path = Path(folder) / "synthetic-perf-company.db"
    t0 = time.perf_counter()
    db = Database(path); db.initialize(audit_base.PASSWORD)
    results["initialize_seconds"] = round(time.perf_counter() - t0, 3)
    uid = 1
    sales_ids = []
    t_batch = time.perf_counter()
    for n in range(SALES):
        currency = "LBP" if n % 4 == 0 else "USD"
        price = str(Decimal(rng.randint(100, 500_000)) / 100) if currency == "USD" else str(rng.randint(10_000, 40_000_000))
        inv = db.create_manual_invoice({"invoice_number": f"PS-{n:06d}", "invoice_date": day(), "party_name": f"Perf Customer {n % 2000:04d}",
                                        "kind": "sales", "currency": currency, "status": "posted"},
                                       [{"description": "Synthetic service", "quantity": str(rng.randint(1, 5)), "unit_price": price, "vat_rate": "11"}], uid)
        sales_ids.append((inv, currency))
        if (n + 1) % BATCH == 0:
            elapsed = time.perf_counter() - t_batch
            results["batches"].append({"phase": "sales_invoices", "done": n + 1, "batch_seconds": round(elapsed, 2), "per_second": round(BATCH / elapsed, 1)})
            print(results["batches"][-1], flush=True); save(); t_batch = time.perf_counter()
    with db.connect() as c:
        info = {r["id"]: (r["party_id"], r["total"], r["invoice_date"]) for r in c.execute("SELECT id,party_id,total,invoice_date FROM invoices")}
    t_batch = time.perf_counter()
    for n, (inv, currency) in enumerate(sales_ids):
        party, total, date = info[inv]
        amount = Decimal(total) if n % 3 else (Decimal(total) / 2).quantize(Decimal("0.01"))
        db.add_payment({"kind": "customer_receipt", "party_id": party, "payment_date": date, "currency": currency, "amount": str(amount),
                        "allocations": [{"invoice_id": inv, "amount": str(amount)}]}, uid)
        if (n + 1) % BATCH == 0:
            elapsed = time.perf_counter() - t_batch
            results["batches"].append({"phase": "customer_receipts", "done": n + 1, "batch_seconds": round(elapsed, 2), "per_second": round(BATCH / elapsed, 1)})
            print(results["batches"][-1], flush=True); save(); t_batch = time.perf_counter()
    t_batch = time.perf_counter()
    purchase_ids = []
    for n in range(PURCHASES):
        currency = "LBP" if n % 5 == 0 else "USD"
        price = str(Decimal(rng.randint(100, 300_000)) / 100) if currency == "USD" else str(rng.randint(10_000, 20_000_000))
        inv = db.create_manual_invoice({"invoice_number": f"PP-{n:06d}", "invoice_date": day(), "party_name": f"Perf Supplier {n % 300:03d}",
                                        "kind": "purchase", "currency": currency, "status": "posted", "vat_use": "taxable"},
                                       [{"description": "Synthetic goods", "quantity": "1", "unit_price": price, "vat_rate": "11"}], uid)
        purchase_ids.append((inv, currency))
        if (n + 1) % BATCH == 0:
            elapsed = time.perf_counter() - t_batch
            results["batches"].append({"phase": "purchase_invoices", "done": n + 1, "batch_seconds": round(elapsed, 2), "per_second": round(BATCH / elapsed, 1)})
            print(results["batches"][-1], flush=True); save(); t_batch = time.perf_counter()
    with db.connect() as c:
        info = {r["id"]: (r["party_id"], r["total"], r["invoice_date"]) for r in c.execute("SELECT id,party_id,total,invoice_date FROM invoices WHERE kind='purchase'")}
    t_batch = time.perf_counter()
    for n, (inv, currency) in enumerate(purchase_ids):
        party, total, date = info[inv]
        db.add_payment({"kind": "supplier_payment", "party_id": party, "payment_date": date, "currency": currency, "amount": total,
                        "allocations": [{"invoice_id": inv, "amount": total}]}, uid)
        if (n + 1) % BATCH == 0:
            elapsed = time.perf_counter() - t_batch
            results["batches"].append({"phase": "supplier_payments", "done": n + 1, "batch_seconds": round(elapsed, 2), "per_second": round(BATCH / elapsed, 1)})
            print(results["batches"][-1], flush=True); save(); t_batch = time.perf_counter()
    results["file_size_mb"] = round(path.stat().st_size / 1048576, 1)
    with db.connect() as c:
        results["row_counts"] = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                                 for t in ("invoices", "payments", "journal_entries", "journal_lines", "parties", "audit_log")}
    save()
    # ---- reports (each through the Database method the data service calls)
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
    timed("professional_dashboard", db.professional_dashboard)
    timed("list_invoices", db.list_invoices)
    timed("list_payments", db.list_payments)
    timed("backup_manual", db.backup, "manual")
    # ---- integrity at volume
    if tb:
        per = {}
        for r in tb:
            p = per.setdefault(r["currency"], [Decimal(0), Decimal(0)])
            p[0] += Decimal(str(r["debit"])); p[1] += Decimal(str(r["credit"]))
        results["integrity_trial_balance"] = {k: {"debit": str(v[0]), "credit": str(v[1]), "balanced": v[0] == v[1]} for k, v in per.items()}
    t0 = time.perf_counter()
    with db.connect() as c:
        rows = c.execute("SELECT entry_id,debit,credit FROM journal_lines").fetchall()
    sums = {}
    for r in rows:
        s = sums.setdefault(r["entry_id"], [Decimal(0), Decimal(0)])
        s[0] += Decimal(r["debit"]); s[1] += Decimal(r["credit"])
    results["integrity_unbalanced_entries"] = sum(1 for v in sums.values() if v[0] != v[1])
    results["integrity_check_seconds"] = round(time.perf_counter() - t0, 2)
    results["notes"].append("Measured in a Linux cloud container (Python 3.12, SQLite), not on the user's Windows PC. GUI timings are not included.")
    save(); db.release()
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
