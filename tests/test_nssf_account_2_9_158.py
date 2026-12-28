"""2.9.158: the NSSF due is on 4311 (Social Security - Payable Dues), no longer on 4431 (Income Tax on Net Operating Profits). Invented employees."""
import tests_setup  # noqa: F401
import json
import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path
from unittest import mock

import nssf_account
from database import Database
try: from tests import test_purchase_header_layout as layout
except ImportError: import test_purchase_header_layout as layout


class NssfAccount(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup); self.path = Path(folder.name) / "p.db"
        self.db = Database(self.path); self.db.initialize("secret12345"); self.addCleanup(self.db.release); self.db.apply_lebanese_payroll_rules(1)
        self.db.save_exchange_rate({"rate_date": "01-01-2026", "from_currency": "USD", "to_currency": "LBP", "rate": "89500"}, 1)

    def pay(self, name, salary, currency="LBP", month="31-01-2026"):
        person = self.db.save_employee({"employee_number": f"1{len(name):08d}", "full_name": name, "currency": currency, "nationality": "Lebanese", "hire_date": "01-01-2020",
                                        "base_salary": salary}, 1)
        return self.db.post_payroll(self.db.save_payroll({"employee_id": person["id"], "period_date": month}, 1)["id"], 1)

    def on(self, code, field="amount_lbp"):
        """credit - debit, the lines without an LBP value at 89,500 (every rate of this test)."""
        with self.db.connect() as c:
            rows = c.execute("""SELECT l.debit,l.credit,l.amount_lbp,l.amount_usd,COALESCE(l.line_currency,e.currency) currency FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id
                JOIN accounts a ON a.id=l.account_id WHERE a.code=?""", (code,)).fetchall()
        total = D(0)
        for r in rows:
            side = D(r["credit"]) - D(r["debit"]); value = side if r["currency"] == "LBP" else side * 89500
            if r["amount_lbp"] not in (None, ""): value = D(r["amount_lbp"]) * (1 if side > 0 else -1)
            total += value
        return total

    def as_before(self):
        """The settings of a company made by an older version."""
        with self.db.connect() as c:
            c.execute("DELETE FROM app_settings WHERE key='nssf_account_2158'"); c.execute("UPDATE payroll_settings SET nssf_payable_account='4431'")
            for row in c.execute("SELECT id,employee_account_map,manager_account_map FROM payroll_settings").fetchall():
                for column in ("employee_account_map", "manager_account_map"):
                    c.execute(f"UPDATE payroll_settings SET {column}=? WHERE id=?", (json.dumps({**json.loads(row[column] or "{}"), "nssf": "4431"}), row["id"]))

    def test_a_salary_and_its_payment_are_on_4311(self):
        # by hand, 100,000,000 a month: 3% + 8% + 8.5% are on the whole salary
        record = self.pay("Rami", "100000000"); due = sum(D(str(record[k])) for k in ("employee_nssf", "employer_medical", "employer_end_service", "employer_family"))
        self.assertEqual(D(str(record["employee_nssf"])), 3000000); self.assertEqual(D(str(record["employer_end_service"])), 8500000)
        self.assertEqual((self.on("4311"), self.on("4431")), (due, 0))
        self.db.record_nssf_payment({"amount": str(due), "payment_date": "15-02-2026", "cash_account": "531"}, 1); self.assertEqual((self.on("4311"), self.on("4431")), (0, 0))

    def test_an_older_company_posts_to_4311_and_its_entries_stay(self):
        self.as_before(); self.pay("Rami", "100000000"); old = self.on("4431"); self.assertGreater(old, 0); self.assertEqual(self.on("4311"), 0)
        self.db.release(); self.db = Database(self.path); self.db.initialize("secret12345"); self.addCleanup(self.db.release)
        self.assertEqual((self.on("4431"), self.on("4311")), (old, 0)); settings = self.db.payroll_settings_for("2026-02-28")
        self.assertEqual((settings["nssf_payable_account"], settings["employee_account_map"]["nssf"], settings["manager_account_map"]["nssf"]), ("4311",) * 3)
        self.pay("Maya H", "100000000", month="28-02-2026"); self.assertEqual((self.on("4431"), self.on("4311")), (old, old))

    def test_an_account_the_user_chose_is_kept(self):
        with self.db.connect() as c:
            c.execute("DELETE FROM app_settings WHERE key='nssf_account_2158'")
            c.execute("UPDATE payroll_settings SET nssf_payable_account='431500001',employee_account_map='{\"nssf\": \"431500001\"}'")
            nssf_account.upgrade(c); row = c.execute("SELECT nssf_payable_account,employee_account_map FROM payroll_settings").fetchone()
        self.assertEqual((row[0], json.loads(row[1])["nssf"]), ("431500001",) * 2)

    def test_the_old_balance_moves_with_its_values_and_nothing_else(self):
        self.as_before(); self.pay("Rami", "100000000"); self.pay("Maya H", "1000", "USD")
        self.db.record_nssf_payment({"amount": "5000000", "payment_date": "15-02-2026", "cash_account": "531"}, 1); nssf = self.on("4431")
        self.db.save_journal_voucher({"entry_date": "20-02-2026", "currency": "LBP", "description": "Income tax of the company"},
                                     [{"account_code": "531", "debit": "700000"}, {"account_code": "4431", "credit": "700000"}], 1)
        with self.db.connect() as c: c.execute("DELETE FROM app_settings WHERE key='nssf_account_2158'"); nssf_account.upgrade(c)
        self.db.save_exchange_rate({"rate_date": "01-03-2026", "from_currency": "USD", "to_currency": "LBP", "rate": "90000"}, 1)  # a new rate makes no difference
        found = nssf_account.old_balance(self.db, "31-03-2026"); self.assertEqual(found["other"], {"LBP": D(700000)}); self.assertEqual(set(found["nssf"]), {"LBP", "USD"})
        result = nssf_account.move(self.db, "31-03-2026", 1); self.assertEqual(len(result["vouchers"]), 2)
        self.assertEqual(self.on("4431"), 700000); self.assertLess(abs(self.on("4311") - nssf), 1)
        self.assertEqual(nssf_account.old_balance(self.db, "31-03-2026")["nssf"], {})
        with self.assertRaisesRegex(ValueError, "no NSSF balance"): nssf_account.move(self.db, "31-03-2026", 1)

    def test_only_an_administrator_moves_it(self):
        from server import admin_only
        self.assertTrue(admin_only("POST", "/api/payroll/nssf-move"))


@unittest.skipUnless(layout.HAVE_DISPLAY, "needs a display for the program window")
class Button(unittest.TestCase):
    setUpClass = classmethod(layout.PurchaseHeaderLayoutTest.setUpClass.__func__)
    tearDownClass = classmethod(layout.PurchaseHeaderLayoutTest.tearDownClass.__func__)
    open = layout.PurchaseHeaderLayoutTest.open

    def test_it_shows_the_balance_and_saves_only_after_a_yes(self):
        import desktop_payroll
        app = self.open(); client = app.client; year = app.current_fiscal_year; client.apply_lebanese_payroll_rules()
        person = client.request("POST", "/api/employees", {"full_name": "Rami Haddad", "base_salary": "20000000", "currency": "LBP", "hire_date": "01-01-2020", "nationality": "Lebanese"})["employee"]
        settings = client.payroll_settings(f"01-01-{year}"); settings["employee_account_map"]["nssf"] = "4431"; client.save_payroll_settings(settings)
        client.post_payroll(client.save_payroll({"employee_id": person["id"], "period_date": f"31-01-{year}"})["id"])
        settings["employee_account_map"]["nssf"] = "4311"; client.save_payroll_settings(settings)
        def on(code): return round(sum(r["credit"] - r["debit"] for r in client.journal() if r["account_code"] == code), 2)
        due = on("4431"); self.assertGreater(due, 0)
        with mock.patch.object(desktop_payroll, "messagebox") as box, mock.patch("tkinter.simpledialog.askstring", return_value=f"31-12-{year}"):
            box.askyesno.return_value = False; app.move_nssf_balance(); self.assertIn(f"{due:,.2f}", box.askyesno.call_args.args[1]); self.assertEqual((on("4431"), on("4311")), (due, 0))
            box.askyesno.return_value = True; app.move_nssf_balance(); self.assertEqual((on("4431"), on("4311")), (0, due))


if __name__ == "__main__": unittest.main()
