"""2.9.153: a file with a closed year is brought up to date by a new version, and its reports open."""
import tests_setup  # noqa: F401
import tempfile
import unittest
from pathlib import Path

import cfo_reports
from database import Database


class ClosedYearUpgradeTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(self.folder.cleanup)
        self.db = Database(Path(self.folder.name) / "books.db"); self.db.initialize("Admin-Pass-2026"); self.addCleanup(self.db.release)
        lines = [{"account_code": "531", "side": "D", "amount": "100", "line_currency": "USD"}, {"account_code": "713", "side": "C", "amount": "100", "line_currency": "USD"}]
        self.db.save_journal_voucher({"entry_date": "10-01-2024", "description": "sale", "currency": "USD", "voucher_type": "01"}, lines, 1)
        party = self.db.save_party({"name": "Client", "kind": "customer", "currency": "USD"}, 1)  # a receipt is saved without a branch
        self.db.add_payment({"kind": "customer_receipt", "payment_date": "20-02-2024", "party_id": party["id"] if isinstance(party, dict) else party, "currency": "USD",
                             "amount": "40", "method": "cash", "allocations": []}, 1)
        self.db.close_fiscal_year(2024, 1)
        with self.db.connect() as db:  # as after an older version
            db.execute("DELETE FROM app_settings WHERE key LIKE 'startup_schema%'")
            self.assertTrue(db.execute("SELECT 1 FROM journal_entries WHERE branch_id IS NULL").fetchone(), "an entry without a branch")
            self.before = [tuple(r) for r in db.execute("SELECT * FROM journal_entries ORDER BY id")] + [tuple(r) for r in db.execute("SELECT * FROM journal_lines ORDER BY id")]

    def test_a_closed_year_opens_after_an_update_and_nothing_in_it_changes(self):
        again = Database(self.db.path); self.addCleanup(again.release); again.initialize_if_needed("x" * 24)
        with again.connect() as db:
            after = [tuple(r) for r in db.execute("SELECT * FROM journal_entries ORDER BY id")] + [tuple(r) for r in db.execute("SELECT * FROM journal_lines ORDER BY id")]
            self.assertEqual(self.before, after); self.assertEqual(db.execute("SELECT status FROM fiscal_years WHERE year=2024").fetchone()["status"], "closed")
            with self.assertRaisesRegex(Exception, "FISCAL YEAR CLOSED"): db.execute("UPDATE journal_entries SET description='x'")
        for report in ("summary", "budget", "cash_flow", "forecast", "top_parties"):
            self.assertTrue(cfo_reports.build(again, report, {"year": 2024, "month": 12, "currency": "USD", "date_from": "01-01-2024", "date_to": "31-12-2024"}, None, again)["sections"])


class AccountTypeTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup)
        self.db = Database(Path(folder.name) / "types.db"); self.db.initialize("Admin-Pass-2026"); self.addCleanup(self.db.release)

    def kind(self, code):
        with self.db.connect() as db: return db.execute("SELECT type FROM accounts WHERE code=?", (code,)).fetchone()["type"]

    def buy(self):
        self.db.save_account({"code": "226220001", "name_en": "Computer Equipment", "type": "expense", "parent_code": "2262"}, 1)
        self.db.save_journal_voucher({"entry_date": "10-01-2025", "description": "pc", "currency": "USD", "voucher_type": "01"},
            [{"account_code": "226220001", "side": "D", "amount": "700", "line_currency": "USD"}, {"account_code": "531", "side": "C", "amount": "700", "line_currency": "USD"}], 1)

    def test_a_fixed_asset_is_never_created_as_an_expense(self):
        self.buy(); self.assertEqual(self.kind("226220001"), "asset"); self.assertEqual(self.db.profit_and_loss(), [])
        with self.assertRaisesRegex(ValueError, "type asset"): self.db.rename_account("226220001", "PC", 1, account_type="expense")
        self.db.save_account({"code": "631100009", "name_en": "Fees", "type": "asset", "parent_code": "6311"}, 1); self.assertEqual(self.kind("631100009"), "expense")
        self.db.create_manual_invoice({"kind": "purchases", "party_name": "S", "invoice_number": "P1", "invoice_date": "11-01-2025", "currency": "USD", "status": "posted",
            "expense_account": "223400009"}, [{"description": "wall", "quantity": "1", "unit_price": "100", "vat_rate": "11"}], 1)
        self.assertEqual(self.kind("223400009"), "asset")

    def test_an_existing_file_is_corrected_closed_or_not(self):
        self.buy()
        def spoil():
            with self.db.connect() as db: db.execute("UPDATE accounts SET type='expense' WHERE code='226220001'"); db.execute("DELETE FROM app_settings WHERE key LIKE 'startup_schema%'")
        spoil(); self.assertEqual(self.db.profit_and_loss()[0]["amount"], 700.0)
        self.db.initialize_if_needed("x" * 24); self.assertEqual(self.kind("226220001"), "asset"); self.assertEqual(self.db.profit_and_loss(), [])
        with self.db.connect() as db: self.assertIn("226220001", db.execute("SELECT details FROM audit_log WHERE entity='account_types'").fetchone()["details"])
        self.db.save_journal_voucher({"entry_date": "11-01-2025", "description": "sale", "currency": "USD", "voucher_type": "01"},
            [{"account_code": "531", "side": "D", "amount": "900", "line_currency": "USD"}, {"account_code": "713", "side": "C", "amount": "900", "line_currency": "USD"}], 1)
        spoil(); closed = self.db.close_fiscal_year(2025, 1); self.db.initialize_if_needed("x" * 24)
        self.assertEqual((closed["net_results"]["USD"], self.kind("226220001")), (900.0, "asset"), "the closing never took class 2")

    def test_types_of_the_lebanese_chart(self):
        from account_types import plan_type
        expected = {"1011": "equity", "121": "equity", "1511": "liability", "162000001": "liability", "2234": "asset", "2822": "asset", "311": "asset", "401100001": "liability",
                    "4091": "asset", "411100001": "asset", "4191": "liability", "421100001": "liability", "4281": "asset", "4311": "liability", "438": "asset", "4411": "liability",
                    "44210": "asset", "44216": "asset", "4425.1": "liability", "4426.6": "asset", "4427": "liability", "4431": "liability", "4551": "liability", "472": "asset",
                    "474": "liability", "491": "asset", "512000001": "asset", "5191": "liability", "531": "asset", "6311": "expense", "701100001": "income"}
        self.assertEqual({code: plan_type(code) for code in expected}, expected)
        with self.db.connect() as db: rows = db.execute("SELECT code,type FROM accounts").fetchall()
        self.assertEqual([tuple(r) for r in rows if plan_type(r["code"]) not in ("", r["type"])], [])
        self.assertEqual({r["code"][0] for r in rows if r["type"] in ("income", "expense")}, {"6", "7"})


if __name__ == "__main__": unittest.main()
