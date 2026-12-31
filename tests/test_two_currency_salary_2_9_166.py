"""2.9.166 (owner): one employee paid partly in USD and partly in LBP. Rate 89,500. Every expected figure is worked out by hand.
1,000 USD + LBP 50,000,000 = LBP 139,500,000 a month; single: 1,674,000,000 - 450,000,000 = 1,224,000,000 a year:
360M x 2% + 540M x 4% + 324M x 7% = 51,480,000, a month 4,290,000. Employee NSSF 3% of the 120,000,000 ceiling = 3,600,000."""
import tests_setup  # noqa: F401
import secrets
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

try:
    import tkinter as tk
    _probe = tk.Tk(); _probe.destroy(); HAVE_DISPLAY = True
except Exception:
    HAVE_DISPLAY = False

import payroll_extras
import payroll_payments
from client import ApiClient
from database import Database
from server import run_server

PERSON = {"full_name": "Two Parts", "base_salary": "1000", "currency": "USD", "second_salary": "50000000", "second_currency": "LBP",
          "hire_date": "2025-01-01", "marital_status": "single"}


class Rules(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup)
        self.db = Database(Path(folder.name) / "two.db"); self.db.initialize("secret12345"); self.addCleanup(self.db.release); self.db.apply_lebanese_payroll_rules(1)

    def employee(self, **change):
        self.db.save_employee({**PERSON, **change}, 1); return self.db.list_employees()[-1]["id"]

    def test_the_tax_and_the_nssf_are_those_of_the_whole_salary_in_lbp(self):
        found = self.db.calculate_payroll({"employee_id": self.employee(), "period_date": "2026-11-30"})
        self.assertEqual((found["salary"], found["income_tax_lbp"], found["employee_nssf_lbp"]), (1558.66, 4290000.0, 3600000.0))  # 50,000,000 / 89,500 = 558.66
        self.assertEqual((found["net_salary"], found["net_main"], found["second_amount"], found["second_currency"]), (1470.51, 911.85, 50000000.0, "LBP"))  # - 47.93 - 40.22
        person = self.employee(full_name="B", base_salary="50000000", currency="LBP", second_salary="1000", second_currency="USD")
        other = self.db.calculate_payroll({"employee_id": person, "period_date": "2026-11-30"})
        self.assertEqual((other["salary"], other["income_tax_lbp"], other["net_salary"], other["net_main"], other["second_amount"]),
                         (139500000.0, 4290000.0, 131610000.0, 42110000.0, 1000.0))
        person = self.employee(full_name="C", base_salary="139500000", currency="LBP", second_salary="", second_currency="")
        plain = self.db.calculate_payroll({"employee_id": person, "period_date": "2026-11-30"})
        self.assertEqual((plain["income_tax_lbp"], plain["employee_nssf_lbp"], plain["net_salary"], plain["second_currency"]), (4290000.0, 3600000.0, 131610000.0, ""))

    def test_a_year_and_a_correction_keep_the_same_tax(self):
        person = self.employee(hire_date="2026-01-01")
        for month, last in ((10, 31), (11, 30), (12, 31)):
            saved = self.db.save_payroll({"employee_id": person, "period_date": f"2026-{month}-{last}", "post": True}, 1); saved = self.db.post_payroll(saved["id"], 1)
        rows = self.db.list_payroll(); self.assertEqual([float(row["income_tax_lbp"]) for row in rows], [4290000.0] * 3)
        self.db.save_employee({**PERSON, "id": person, "hire_date": "2026-01-01", "second_salary": "10000000"}, 1)
        october = next(row for row in rows if row["period_date"] == "2026-10-31")
        self.db.correct_payroll(october["id"], {**october, "allowances": {}, "allowance_accounts": {}}, 1)
        self.assertEqual([(row["second_amount"], float(row["income_tax_lbp"])) for row in self.db.list_payroll()], [("50000000.0", 4290000.0)] * 3)  # saved months keep their part

    def test_each_part_is_paid_in_its_currency_and_the_payable_is_zero(self):
        person = self.employee(); saved = self.db.save_payroll({"employee_id": person, "period_date": "2026-11-30"}, 1); self.db.post_payroll(saved["id"], 1)
        pay = lambda **change: payroll_payments.record(self.db, {"payroll_id": saved["id"], "payment_date": "2026-11-30", "method": "Cash", "cash_account": "531", **change}, 1)
        with self.assertRaises(ValueError): pay(amount="50000001", pay_currency="LBP")
        with self.assertRaises(ValueError): pay(amount="5", pay_currency="EUR")
        part = pay(amount="50000000", pay_currency="LBP"); self.assertEqual(part["remaining"], "911.85"); self.assertEqual(pay(amount="911.85")["remaining"], "0.00")

        def balances():
            with self.db.connect() as db:
                rows = db.execute("""SELECT a.code,COALESCE(j.line_currency,e.currency) c,ABS(CAST(COALESCE(j.amount,j.debit+j.credit) AS REAL))
                    * CASE WHEN CAST(j.debit AS REAL)>0 THEN 1 ELSE -1 END value FROM journal_lines j
                    JOIN accounts a ON a.id=j.account_id JOIN journal_entries e ON e.id=j.entry_id WHERE a.code LIKE '421%' OR a.code='531'""")
                total = {}
                for row in rows: total[row["code"][:3], row["c"]] = round(total.get((row["code"][:3], row["c"]), 0) + row["value"], 2)
                return {key: (value,) for key, value in total.items()}
        found = balances(); self.assertEqual((found[("531", "LBP")][0], found[("531", "USD")][0], found[("421", "USD")][0]), (-50000000.0, -911.85, 0.0))
        payroll_payments.reverse(self.db, part["payment_id"], "2026-11-30", 1); found = balances()
        self.assertEqual((found[("531", "LBP")][0], found[("421", "USD")][0]), (0.0, -558.66))
        with self.db.connect() as db:
            for row in db.execute("""SELECT entry_id,SUM(CASE WHEN CAST(debit AS REAL)>0 THEN CAST(amount_lbp AS REAL)
                                     ELSE -ABS(CAST(amount_lbp AS REAL)) END) d FROM journal_lines
                WHERE entry_id IN (SELECT entry_id FROM salary_payments UNION SELECT reversal_entry_id FROM salary_payments) AND amount_lbp IS NOT NULL GROUP BY entry_id"""):
                self.assertAlmostEqual(row["d"], 0, delta=0.05)

    def test_the_payslip_the_leave_and_the_refusals(self):
        person = self.employee(); saved = self.db.save_payroll({"employee_id": person, "period_date": "2026-11-30"}, 1); self.db.post_payroll(saved["id"], 1)
        section, = payroll_extras.payslip_sections(self.db, "2026-11-30"); lines = {row[0]: row[1] for row in section["rows"]}
        self.assertEqual((float(lines["Paid in USD"]), float(lines["Paid in LBP (amount in LBP)"])), (911.85, 50000000.0))
        self.assertEqual([section["rows"][i][0] for i in section["total_rows"]], ["GROSS SALARY", "NET SALARY"])
        leave = payroll_extras.leave_balances(self.db, "2026-12-31")["rows"][0]; self.assertEqual(float(leave["value"]), 779.33)  # 15 days x 1,558.66 / 30
        for wrong in ({"second_currency": "USD"}, {"second_currency": ""}, {"second_currency": "EUR"}, {"second_salary": "-1"}):
            with self.assertRaises(ValueError, msg=wrong): self.employee(**wrong)


@unittest.skipUnless(HAVE_DISPLAY, "needs a display for the program window")
class Screen(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup)
        password = secrets.token_urlsafe(24); database = Path(folder.name) / "SaberAccounting" / "saber.db"; database.parent.mkdir(parents=True)
        probe = socket.socket(); probe.bind(("127.0.0.1", 0)); port = probe.getsockname()[1]; probe.close()
        threading.Thread(target=run_server, daemon=True,
                         kwargs={"host": "127.0.0.1", "port": port, "database": str(database), "admin_password": password}).start()
        self.api = ApiClient(f"http://127.0.0.1:{port}")
        for _ in range(100):
            try: self.api.login("admin", password); break
            except Exception: time.sleep(0.1)
        company = self.api.companies()[0]; self.year = company["years"][0]["year"]; self.api.select_company_year(company["id"], self.year)
        self.supplier = self.api.save_party({"name": "Test Supplier", "kind": "supplier", "currency": "USD"})
        self.employee = self.api.save_employee({"full_name": "Test Employee", "base_salary": "150000000", "currency": "LBP", "hire_date": "01-01-2020",
                                                "nationality": "Lebanese", "marital_status": "married", "children": 2})
        self.api.apply_lebanese_payroll_rules()
        self.messages = []
        for name in ("showerror", "showwarning", "showinfo", "askyesno"):
            patch = mock.patch(f"tkinter.messagebox.{name}", side_effect=lambda *a, n=name, **k: self.messages.append((n, a)) or True)
            patch.start(); self.addCleanup(patch.stop)
        import desktop
        import gc; self.addCleanup(gc.collect)
        self.app = desktop.SaberApp(); self.addCleanup(self.app.destroy)
        self.app.server.set(self.api.base_url); self.app.password.set(password); self.app.login()
        self.app.client.select_company_year(company["id"], self.year); self.app.current_company = company; self.app.current_fiscal_year = int(self.year)
        self.app.main_screen(); self.app.update()

    def test_the_salary_of_the_month_is_filled_and_the_two_payments_are_proposed(self):
        self.api.save_employee({**PERSON, "hire_date": f"01-01-{self.year}"}); app = self.app; app.load_payroll()
        app.payroll_employee.set(next(key for key, value in app.payroll_employee_map.items() if value["full_name"] == "Two Parts"))
        app.payroll_period.set(f"31-12-{self.year}"); app.payroll_employee_chosen()
        self.assertEqual(app.payroll_vars["salary"].get(), "1558.66")
        app.payroll_vars["salary"].set("1600"); app.payroll_salary_auto(); self.assertEqual(app.payroll_vars["salary"].get(), "1600")
        app.payroll_employee_chosen(); app.save_payroll(); self.assertRegex(app.payroll_breakdown.cget("text"), r"PAID: [\d,.]+ USD \+ 50,000,000.00 LBP")
        row = next(r for r in self.api.payroll() if r["full_name"] == "Two Parts")
        app.payroll_tree.selection_set(str(row["id"])); app.salary_payment_dialog(); app.update()
        window = [w for w in app.winfo_children() if isinstance(w, tk.Toplevel)][-1]

        def boxes(widget):
            for child in widget.winfo_children(): yield child; yield from boxes(child)
        self.assertIn(("USD", "LBP"), [tuple(b.cget("values")) for b in boxes(window) if b.winfo_class() == "TCombobox"]); window.destroy()

    def test_the_payroll_sheet_of_the_month_shows_and_saves_the_whole_salary(self):
        import desktop_payroll_sheet
        self.api.save_employee({**PERSON, "hire_date": f"01-01-{self.year}"}); app = self.app
        with mock.patch.object(desktop_payroll_sheet, "datetime") as now:
            now.now.return_value.strftime.return_value = f"12-{self.year}"; window = app.open_payroll_sheet()
        self.assertEqual([m for m in self.messages if m[0] == "showerror"], [])

        def texts(widget):
            for child in widget.winfo_children():
                if child.winfo_class() == "Treeview": yield from (str(v) for i in child.get_children() for v in child.item(i, "values"))
                yield from texts(child)
        self.assertIn("1,558.66", list(texts(window)))
        button = next(w for w in window.winfo_children()[0].winfo_children() if isinstance(w, tk.Button) and w.cget("text") == "Save All"); button.invoke()
        row = next(r for r in self.api.payroll() if r["full_name"] == "Two Parts"); window.destroy()
        self.assertEqual((row["status"], float(row["salary"]), float(row["second_amount"]), row["second_currency"]), ("posted", 1558.66, 50000000.0, "LBP"))


if __name__ == "__main__": unittest.main()
