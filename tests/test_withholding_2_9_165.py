"""2.9.165 (owner): the tax withheld from non-residents (8.5% services, 3.4% goods from 01-04-2024) and from dividends (10%).
Sources: PwC Tax Summaries Lebanon (01-07-2026); Ministry of Finance, deadlines. Every expected figure is worked out by hand."""
import tests_setup  # noqa: F401
import secrets
import socket
import sqlite3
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

import withholding as rules
from client import ApiClient
from database import Database
from server import run_server

ADMIN = {"id": 1, "role": "admin"}
SERVICE = {"kind": "service", "date": "2026-05-10", "party": "Cloud Ltd", "country": "UK", "currency": "USD", "amount": "10,000", "debit_account": "4011"}


class Rules(unittest.TestCase):
    def figures(self, *args, **options):
        found = rules.calculate(*args, **options); return tuple(str(found[key]) for key in ("amount", "tax", "net"))

    def test_the_tax(self):
        self.assertEqual(self.figures("service", "2026-05-10", "10,000"), ("10000.00", "850.00", "9150.00"))
        self.assertEqual(self.figures("goods", "10-05-2026", "10000"), ("10000.00", "340.00", "9660.00"))
        self.assertEqual(self.figures("dividend", "2026-05-10", "5000.55"), ("5000.55", "500.06", "4500.49"))  # 500.055
        self.assertEqual(self.figures("service", "2024-03-31", "10000")[1], "750.00"); self.assertEqual(self.figures("goods", "2024-03-31", "10000")[1], "225.00")
        self.assertEqual(self.figures("service", "2026-05-10", "10000", rate="5")[1], "500.00")  # a treaty
        self.assertEqual(self.figures("service", "2026-05-10", "100", paid_by_company=True), ("109.29", "9.29", "100.00"))  # 100 / 0.915 = 109.2896
        for wrong in (("x", "2026-05-10", "1"), ("service", "2026-05-10", "0"), ("service", "2026-05-10", "-5"), ("service", "2026-05-10", "abc"), ("service", "2026-05-10", "10", "100"),
                      ("service", "2026-05-10", "nan"), ("service", "2026-05-10", "0.01")):
            with self.assertRaises(ValueError, msg=wrong): rules.calculate(*wrong)

    def test_the_last_day_to_pay(self):
        self.assertEqual([rules.due_date("service", day) for day in ("2026-01-01", "2026-06-30", "2026-12-31")], ["2026-04-15", "2026-07-15", "2027-01-15"])
        self.assertEqual([rules.due_date("dividend", day) for day in ("2026-01-31", "2026-05-10", "2026-12-20")], ["2026-02-28", "2026-06-10", "2027-01-20"])


class Books(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup)
        self.db = Database(Path(folder.name) / "wht.db"); self.db.initialize("secret12345"); self.addCleanup(self.db.release)

    def lines(self):
        with self.db.connect() as db:
            return sorted((r["code"], float(r["debit"]), float(r["credit"])) for r in db.execute(
                "SELECT a.code,j.debit,j.credit FROM journal_lines j JOIN accounts a ON a.id=j.account_id JOIN journal_entries e ON e.id=j.entry_id WHERE e.source_type='journal_voucher'"))

    def test_save_edit_delete(self):
        saved = rules.save(self.db, SERVICE, ADMIN); self.assertEqual(self.lines(), [("4011", 850.0, 0.0), ("4411", 0.0, 850.0)])
        row, = rules.records(self.db, 2026); self.assertEqual((row["booked"], row["due"], row["quarter"]), ("850.00", "2026-07-15", 2))
        self.assertEqual(float(row["tax_lbp"]), 76075000)  # 850 x 89,500; self.assertEqual(rules.records(self.db, 2025), [])
        again = rules.save(self.db, {**SERVICE, "id": saved["id"], "amount": "2000"}, ADMIN); self.assertEqual(again["voucher"], saved["voucher"])
        self.assertEqual(self.lines(), [("4011", 170.0, 0.0), ("4411", 0.0, 170.0)])
        with self.assertRaises(PermissionError): rules.delete(self.db, again["id"], {"id": 1, "role": "accountant"})
        with self.assertRaises(PermissionError): rules.save(self.db, {**SERVICE, "id": again["id"]}, {"id": 1, "role": "accountant"})
        rules.delete(self.db, again["id"], ADMIN); self.assertEqual((self.lines(), rules.records(self.db, 2026)), ([], []))

    def test_a_wrong_correction_leaves_the_line_as_it_was(self):
        saved = rules.save(self.db, SERVICE, ADMIN)
        for change in ({"amount": "0"}, {"debit_account": "999999999"}, {"debit_account": "4411"}, {"party": ""}):
            with self.assertRaises(ValueError, msg=change): rules.save(self.db, {**SERVICE, "id": saved["id"], **change}, ADMIN)
        self.assertEqual(self.lines(), [("4011", 850.0, 0.0), ("4411", 0.0, 850.0)]); self.assertEqual(rules.records(self.db, 2026)[0]["entry_number"], saved["voucher"])

    def test_the_voucher_deleted_in_the_journal_takes_the_line_with_it_and_a_locked_period_refuses(self):
        rules.save(self.db, SERVICE, ADMIN); row, = rules.records(self.db, 2026)
        self.db.delete_permanently("journal_voucher", row["entry_id"], ADMIN); self.assertEqual(rules.records(self.db, 2026), [])
        saved = rules.save(self.db, SERVICE, ADMIN); self.db.set_books_lock("2026-05-31", 1)
        for refused in (lambda: rules.save(self.db, SERVICE, ADMIN), lambda: rules.save(self.db, {**SERVICE, "id": saved["id"]}, ADMIN), lambda: rules.delete(self.db, saved["id"], ADMIN)):
            with self.assertRaises((ValueError, sqlite3.Error)): refused()
        self.assertEqual(self.lines(), [("4011", 850.0, 0.0), ("4411", 0.0, 850.0)])

    def test_the_list_of_a_quarter(self):
        for change in ({}, {"kind": "goods", "amount": "1000", "date": "2026-06-30"}, {"kind": "dividend", "amount": "3000", "debit_account": "121", "date": "2026-06-01"}):
            rules.save(self.db, {**SERVICE, **change}, ADMIN)
        tables = {s["heading"]: s["rows"][-1] for s in rules.sections(rules.records(self.db, 2026))}
        self.assertEqual({name: (float(row[6]), float(row[8])) for name, row in tables.items()}, {"Q2 - Non-residents": (11000.0, 884.0), "Q2 - Dividends": (3000.0, 300.0)})  # 850 + 34


@unittest.skipUnless(HAVE_DISPLAY, "needs a display for the program window")
class Window(unittest.TestCase):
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

    def test_the_window_saves_edits_and_deletes(self):
        app = self.app; window = app.open_withholding(); app.update(); tools = window._withholding; fields = tools["fields"]
        self.assertEqual((fields["rate"].get(), fields["tax_account"].get()[:4], fields["date"].get()[-4:]), ("8.5", "4411", str(self.year)) if int(self.year) != 2024 else ("7.5", "4411", "2024"))
        fields["date"].set(f"15-05-{self.year}"); self.assertEqual(fields["rate"].get(), "8.5"); fields["party"].set("Test Supplier"); fields["amount"].set("1,234.57")
        self.assertIn("Tax 104.94 USD", tools["shown"].cget("text")); fields["debit_account"].set("4011"); tools["save"]()  # 1,234.57 x 8.5% = 104.93845
        row, = self.api.withholding()["items"]; self.assertEqual((row["tax"], row["party"]), ("104.94", "Test Supplier")); tools["tree"].selection_set(str(row["id"])); tools["edit"]()
        self.assertEqual((fields["amount"].get(), fields["rate"].get()), ("1234.57", "8.5")); fields["rate"].set("5"); fields["kind"].set("Dividends"); self.assertEqual(fields["rate"].get(), "5")
        self.assertEqual(fields["tax_account"].get()[:3], "443"); tools["save"](); row, = self.api.withholding()["items"]
        self.assertEqual((row["tax"], row["kind"], row["due"]), ("61.73", "dividend", f"{self.year}-06-15"))
        tools["tree"].selection_set(str(row["id"])); tools["delete"](); self.assertEqual(self.api.withholding()["items"], []); self.assertNotIn("showerror", [kind for kind, _ in self.messages])


if __name__ == "__main__": unittest.main()
