"""Shared helpers for the independent audit tests (unittest only, synthetic data only).

Rules followed by every audit test:
  * every database is a fresh synthetic file in a temporary folder - never a company file;
  * expected values are computed here from literal inputs with Decimal, never by calling the Nanza
    function under test;
  * report figures are read with D() which converts via str(); a float that cannot be represented
    exactly therefore shows up as a mismatch instead of being rounded away.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for extra in (str(ROOT), str(ROOT / "tests")):
    if extra not in sys.path:
        sys.path.insert(0, extra)
os.environ.setdefault("SABER_FIRST_COMPANY", "Sample Company SARL|2024")
# Keep the audit-trail HMAC key of the synthetic tests out of any real data folder.
os.environ.setdefault("SABER_AUDIT_KEY", os.path.join(tempfile.gettempdir(), "nanza-audit-tests-audit.key"))

import nanza_paths  # noqa: E402,F401  (puts nanza/* folders on the path, no Tk)
from database import Database  # noqa: E402

PASSWORD = "Synthetic-Audit-Only-2026!"
CENT = Decimal("0.01")
ZERO = Decimal("0")


def D(value) -> Decimal:
    """Exact Decimal of a report value (None/'' -> 0)."""
    if value in (None, ""):
        return ZERO
    return Decimal(str(value))


def money(value) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


class SyntheticCompanyTest(unittest.TestCase):
    """A fresh, isolated synthetic company database per test."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.db_path = Path(self._tmp.name) / "synthetic-audit-company.db"
        self.db = Database(self.db_path)
        self.db.initialize(PASSWORD)
        self.addCleanup(self.db.release)
        token = self.db.login("admin", PASSWORD)["token"]
        self.admin = self.db.user_for_token(token)
        self.uid = self.admin["id"]

    # ---------------------------------------------------------------- independent ledger reads
    def raw_lines(self, posted_only=True):
        """Journal lines straight from SQLite (text amounts -> Decimal), bypassing every report function."""
        sql = ("SELECT e.id entry_id,e.entry_number,e.entry_date,e.currency,e.source_type,e.posting_status,"
               "a.code,a.type,j.debit,j.credit,j.party_id FROM journal_lines j "
               "JOIN journal_entries e ON e.id=j.entry_id JOIN accounts a ON a.id=j.account_id")
        if posted_only:
            sql += " WHERE e.posting_status='posted'"
        with self.db.connect() as c:
            return [dict(r) for r in c.execute(sql + " ORDER BY e.id,j.id")]

    def raw_balance(self, code, currency=None, prefix=False):
        """Debit minus credit of an account from raw lines."""
        total = ZERO
        for line in self.raw_lines():
            if (line["code"].startswith(code) if prefix else line["code"] == code) and (currency is None or line["currency"] == currency):
                total += D(line["debit"]) - D(line["credit"])
        return total

    def assert_every_entry_balances(self):
        per_entry = {}
        for line in self.raw_lines(posted_only=False):
            item = per_entry.setdefault(line["entry_number"], [ZERO, ZERO])
            item[0] += D(line["debit"]); item[1] += D(line["credit"])
        bad = {k: v for k, v in per_entry.items() if v[0] != v[1]}
        self.assertEqual(bad, {}, "entries whose stored debits differ from credits")

    def party_id(self, name):
        with self.db.connect() as c:
            row = c.execute("SELECT id FROM parties WHERE name=?", (name,)).fetchone()
        return row["id"] if row else None

    def sale(self, number, date, party, lines, currency="USD", **extra):
        item = {"invoice_number": number, "invoice_date": date, "party_name": party, "kind": "sales",
                "currency": currency, "status": "posted", **extra}
        return self.db.create_manual_invoice(item, lines, self.uid)

    def purchase(self, number, date, party, lines, currency="USD", **extra):
        item = {"invoice_number": number, "invoice_date": date, "party_name": party, "kind": "purchase",
                "currency": currency, "status": "posted", **extra}
        return self.db.create_manual_invoice(item, lines, self.uid)

    def voucher(self, number, date, lines, currency="USD", **extra):
        return self.db.save_journal_voucher({"entry_number": number, "entry_date": date, "description": f"Audit {number}",
                                             "currency": currency, **extra},
                                            [{"account_code": a, "debit": str(d), "credit": str(c)} for a, d, c in lines],
                                            self.uid)["voucher"]

    def invoice_party(self, invoice_id):
        with self.db.connect() as c:
            return c.execute("SELECT party_id FROM invoices WHERE id=?", (invoice_id,)).fetchone()["party_id"]
