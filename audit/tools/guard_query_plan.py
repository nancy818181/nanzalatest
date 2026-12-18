"""Evidence for finding PERF-01: the commit-time balance guard scans every journal line.

Builds a synthetic company with N sales invoices, then times the guard's query as written in database.py
(_refuse_unbalanced_entries) against the same query with a forced join order, checks both return the same rows,
and prints both SQLite query plans. Usage: python3.12 audit/tools/guard_query_plan.py [N=6000]
"""
import sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "audit" / "tests"))
from audit_base import SyntheticCompanyTest  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 6000
CURRENT = ("SELECT e.id, e.entry_number, l.debit, l.credit FROM temp.saber_touched_entries t "
           "JOIN main.journal_entries e ON e.id=t.entry_id JOIN main.journal_lines l ON l.entry_id=e.id")
FORCED = ("SELECT e.id, e.entry_number, l.debit, l.credit FROM temp.saber_touched_entries t "
          "CROSS JOIN main.journal_entries e CROSS JOIN main.journal_lines l WHERE e.id=t.entry_id AND l.entry_id=e.id")
t = SyntheticCompanyTest(); t.setUp()
for i in range(N):
    t.sale(f"S-{i}", "15-01-2026", f"Cust {i % 300}", [{"description": "x", "quantity": "1", "unit_price": "100", "vat_rate": "11"}])
with t.db.connect() as c:
    c.execute("CREATE TEMP TABLE IF NOT EXISTS saber_touched_entries(entry_id INTEGER PRIMARY KEY)")
    c.execute("INSERT OR IGNORE INTO temp.saber_touched_entries VALUES(5)")
    print("journal lines:", c.execute("SELECT COUNT(*) FROM journal_lines").fetchone()[0])
    same = sorted(map(tuple, c.execute(CURRENT).fetchall())) == sorted(map(tuple, c.execute(FORCED).fetchall()))
    print("same rows:", same)
    for name, q in (("current", CURRENT), ("forced join order", FORCED)):
        print(name, "plan:", [tuple(r)[3] for r in c.execute("EXPLAIN QUERY PLAN " + q)])
        t0 = time.perf_counter()
        for _ in range(200): c.execute(q).fetchall()
        print(f"  {name}: {(time.perf_counter() - t0) / 200 * 1000:.3f} ms per commit check")
t.doCleanups()
