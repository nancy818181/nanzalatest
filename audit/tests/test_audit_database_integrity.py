"""AUDIT-DB: SQLite integrity, atomicity, concurrent writers and backup/restore fidelity (synthetic files only)."""
import sqlite3
import threading
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

from audit_base import D, PASSWORD, SyntheticCompanyTest, ZERO
from database import Database  # noqa: E402


class AuditDatabaseIntegrity(SyntheticCompanyTest):
    def setUp(self):
        super().setUp()
        self.db.backup_folder = Path(self._tmp.name) / "backups"

    def _tb_signature(self, db):
        return sorted((r["code"], r["currency"], str(D(r["debit"])), str(D(r["credit"]))) for r in db.trial_balance(to_date="31-12-2026"))

    def test_01_schema_integrity_and_foreign_keys(self):
        self.sale("S-1", "15-01-2026", "Audit Customer", [{"description": "x", "quantity": "1", "unit_price": "10", "vat_rate": "11"}])
        with self.db.connect() as c:
            self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(c.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_02_invoice_save_is_atomic_when_a_late_step_fails(self):
        """Force a failure after the journal entry is written (the audit-log insert of the invoice): nothing may remain."""
        original = self.db._store_invoice_format
        with mock.patch.object(type(self.db), "_store_invoice_format", side_effect=RuntimeError("simulated crash")):
            with self.assertRaises(RuntimeError):
                self.sale("S-CRASH", "15-01-2026", "Audit Crash", [{"description": "x", "quantity": "1", "unit_price": "10", "vat_rate": "11"}])
        with self.db.connect() as c:
            self.assertIsNone(c.execute("SELECT 1 FROM invoices WHERE invoice_number='S-CRASH'").fetchone())
            self.assertEqual(c.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0], 0)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM invoice_items").fetchone()[0], 0)
        self.assertIsNotNone(original)

    def test_03_payment_save_is_atomic_when_allocation_fails(self):
        inv = self.sale("S-1", "15-01-2026", "Audit Customer", [{"description": "x", "quantity": "1", "unit_price": "10", "vat_rate": "0"}])
        with self.assertRaises(Exception):
            self.db.add_payment({"kind": "customer_receipt", "party_id": self.invoice_party(inv), "payment_date": "16-01-2026",
                                 "currency": "USD", "amount": "5", "allocations": [{"invoice_id": inv, "amount": "50"}]}, self.uid)
        with self.db.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM payments").fetchone()[0], 0)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM journal_entries WHERE source_type='payment'").fetchone()[0], 0)

    def test_04_two_writers_on_the_same_file_lose_nothing(self):
        second = Database(self.db_path); self.addCleanup(second.release)
        errors = []

        def write(db, prefix):
            try:
                for n in range(40):
                    db.save_journal_voucher({"entry_number": f"{prefix}-{n:03d}", "entry_date": "10-01-2026", "description": "c",
                                             "currency": "USD"},
                                            [{"account_code": "531", "debit": "1.25"}, {"account_code": "1013", "credit": "1.25"}], self.uid)
            except Exception as exc:  # recorded and asserted below
                errors.append(f"{prefix}: {type(exc).__name__}: {exc}")
        threads = [threading.Thread(target=write, args=(self.db, "JV-A")), threading.Thread(target=write, args=(second, "JV-B"))]
        for t in threads: t.start()
        for t in threads: t.join(120)
        self.assertEqual(errors, [])
        self.assertEqual(self.raw_balance("531"), Decimal("1.25") * 80)
        self.assert_every_entry_balances()

    def test_05_backup_and_restore_reproduce_the_books_exactly(self):
        self.sale("S-1", "15-01-2026", "Audit Customer", [{"description": "x", "quantity": "3", "unit_price": "33.33", "vat_rate": "11"}])
        self.voucher("JV-1", "16-01-2026", [("531", "100.00", "0"), ("1013", "0", "100.00")])
        before = self._tb_signature(self.db)
        name = Path(self.db.backup("manual")).name
        self.voucher("JV-2", "17-01-2026", [("531", "5.00", "0"), ("1013", "0", "5.00")])
        self.assertNotEqual(self._tb_signature(self.db), before)
        self.db.restore_backup(name, self.uid)
        self.assertEqual(self._tb_signature(self.db), before)
        with self.db.connect() as c:
            self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertIsNotNone(c.execute("SELECT 1 FROM audit_log WHERE action='restore'").fetchone())

    def test_06_backup_file_is_a_valid_independent_copy(self):
        self.voucher("JV-1", "16-01-2026", [("531", "100.00", "0"), ("1013", "0", "100.00")])
        path = Path(self.db.backup("manual"))
        with sqlite3.connect(path) as c:
            self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(c.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
