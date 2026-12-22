"""Save-speed comparison for finding F-09 (same synthetic workload on two code trees).

Usage: python3.12 audit/tools/perf_compare.py <repository root to test> <N> <out.json>
Saves N sales invoices then N allocated customer receipts in a new synthetic company, in batches of 2,500, and records
the speed of every batch. Run it once on the `main` tree and once on the fix branch, one after the other.
"""
import json, random, sys, tempfile, time
from decimal import Decimal
from pathlib import Path

root = Path(sys.argv[1]).resolve(); N = int(sys.argv[2]); out = Path(sys.argv[3])
sys.path.insert(0, str(root)); sys.path.insert(0, str(root / "tests"))
import os
os.environ.setdefault("SABER_AUDIT_KEY", str(Path(tempfile.gettempdir()) / "nanza-perf-compare.key"))
import nanza_paths  # noqa: F401
from database import Database

rng = random.Random(20261220); batch = 2500
folder = tempfile.mkdtemp(prefix="nanza-compare-"); db = Database(Path(folder) / "synthetic.db"); db.initialize("Synthetic-Compare-2026!")
result = {"root": str(root), "n": N, "batches": []}
ids = []; t = time.perf_counter(); start = t
for n in range(N):
    currency = "LBP" if n % 4 == 0 else "USD"
    price = str(Decimal(rng.randint(100, 500_000)) / 100) if currency == "USD" else str(rng.randint(10_000, 40_000_000))
    ids.append((db.create_manual_invoice({"invoice_number": f"C-{n:06d}", "invoice_date": f"{1 + n % 28:02d}-{1 + n % 12:02d}-2026",
        "party_name": f"Compare Customer {n % 500}", "kind": "sales", "currency": currency, "status": "posted"},
        [{"description": "x", "quantity": "1", "unit_price": price, "vat_rate": "11"}], 1), currency))
    if (n + 1) % batch == 0:
        result["batches"].append({"phase": "invoices", "done": n + 1, "per_second": round(batch / (time.perf_counter() - t), 1)}); t = time.perf_counter()
with db.connect() as c:
    info = {r["id"]: (r["party_id"], r["total"], r["invoice_date"]) for r in c.execute("SELECT id,party_id,total,invoice_date FROM invoices")}
for n, (inv, currency) in enumerate(ids):
    party, total, date = info[inv]
    db.add_payment({"kind": "customer_receipt", "party_id": party, "payment_date": date, "currency": currency, "amount": total,
                    "allocations": [{"invoice_id": inv, "amount": total}]}, 1)
    if (n + 1) % batch == 0:
        result["batches"].append({"phase": "receipts", "done": n + 1, "per_second": round(batch / (time.perf_counter() - t), 1)}); t = time.perf_counter()
result["total_seconds"] = round(time.perf_counter() - start, 1)
out.parent.mkdir(parents=True, exist_ok=True); out.write_text(json.dumps(result, indent=1)); print(json.dumps(result))
