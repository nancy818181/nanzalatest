"""2.9.164 (owner): Save, Edit and Delete only - no separate posting - and a lock for the period on the first line of the program.
Every expected figure is worked out by hand in the comments."""
import tests_setup  # noqa: F401
import re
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

from client import ApiClient
from server import run_server

POSTING = re.compile(r"\b(un)?post(ed|ing|s)?\b|\bposted\b|\breview documents\b|\bdraft\b", re.I)


@unittest.skipUnless(HAVE_DISPLAY, "needs a display for the program window")
class OneSaveAndLock(unittest.TestCase):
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

    def documents(self, day):
        """One new document of each kind on `day`: {kind: refused or saved}"""
        lines = [{"account_code": "601100001", "line_currency": "USD", "side": "D", "amount": "3", "description": "t"},
                 {"account_code": "531", "line_currency": "USD", "side": "C", "amount": "3", "description": "t"}]
        invoice = lambda kind, party: self.api.create_manual_invoice({"invoice_number": f"{kind}{day}", "invoice_date": day, "party_name": party, "kind": kind,
            "currency": "USD", "status": "posted"}, [{"description": "x", "quantity": 1, "unit_price": "100", "vat_rate": 11}])
        makers = {"purchase": lambda: invoice("purchase", "Test Supplier"), "sale": lambda: invoice("sale", "Test Customer"),
            "payment": lambda: self.api.add_payment({"kind": "supplier_payment", "party_id": self.supplier["id"], "payment_date": day, "currency": "USD",
                                                     "amount": 5, "method": "Cash", "cash_account": "531"}),
            "expense": lambda: self.api.add_expense({"expense_date": day, "currency": "USD", "with_vat_subtotal": "0", "without_vat_subtotal": "10", "vat": "0",
                "total": "10", "description": "x", "category": "Other", "payment_method": "Cash", "cash_account": "531"}),
            "voucher": lambda: self.api.save_journal_voucher({"entry_date": day, "description": "t", "currency": "USD", "voucher_type": "01"}, lines),
            "payroll": lambda: self.api.save_payroll({"employee_id": self.employee["id"], "period_date": day, "post": True})}
        result = {}
        for kind, make in makers.items():
            try: make(); result[kind] = "saved"
            except RuntimeError as exc: result[kind] = "locked" if "PERIOD LOCKED" in str(exc) else str(exc)
        return result

    def test_the_lock_on_the_first_line(self):
        app = self.app; self.assertEqual(app.lock_button.cget("text"), "Lock Period")
        window = app.open_period_lock(); window.period_lock["chosen"].set(f"31-03-{self.year}   (quarter 1)"); window.period_lock["lock"]()
        self.assertIn(f"31-03-{self.year}", app.lock_button.cget("text"))
        kinds = ("purchase", "sale", "payment", "expense", "voucher", "payroll")
        self.assertEqual(self.documents(f"10-02-{self.year}"), dict.fromkeys(kinds, "locked"))
        self.assertEqual(self.api.payroll(), [])  # the refused payroll left nothing behind
        self.assertEqual(self.documents(f"10-05-{self.year}"), dict.fromkeys(kinds, "saved"))
        payment = next(p for p in self.api.payments())  # an open document cannot be moved into the locked period, nor deleted once its period is locked
        with self.assertRaisesRegex(RuntimeError, "PERIOD LOCKED"): self.api.update_payment(payment["id"], {**payment, "payment_date": f"10-02-{self.year}"})
        self.api.set_books_lock(f"31-05-{self.year}")
        with self.assertRaisesRegex(RuntimeError, "PERIOD LOCKED"): self.api.delete_payment(payment["id"])
        app.client.clear_cache(); window = app.open_period_lock(); window.period_lock["unlock"](); self.assertEqual(app.lock_button.cget("text"), "Lock Period")
        self.api.delete_payment(payment["id"]); self.assertEqual(self.api.payments(), [])

    def test_save_payroll_is_in_the_books_at_once(self):
        """150m x 12 = 1,800m less 450 + 225 + 2 x 45 = 1,035m; 2% of 360m + 4% of 540m + 7% of 135m = 38.25m, / 12 = 3,187,500
        (January 2024: before the rounding of Decision 1195). Employee NSSF 3% of the ceiling 45m = 1.35m; family allowance 0.6m + 2 x 0.33m = 1.26m:
        net 150 - 3.1875 - 1.35 + 1.26 = 146.7225m."""
        self.assertEqual(int(self.year), 2024)
        app = self.app; app.go_to_main_tab(app.payroll_tab); app.payroll_notebook.select(1); app.update()
        app.payroll_employee.set(next(iter(app.payroll_employee_map))); app.payroll_period.set(f"31-01-{self.year}"); app.payroll_vars["salary"].set("150000000")
        app.save_payroll(); row = self.api.payroll()[0]
        self.assertEqual((row["status"], float(row["income_tax"]), float(row["employee_nssf"]), float(row["net_salary"])), ("posted", 3187500.0, 1350000.0, 146722500.0))
        self.assertTrue([line for line in self.api.journal() if line["entry_number"] == row["entry_number"]] if row.get("entry_number") else row["journal_entry_id"])
        self.assertEqual(app.payroll_tree.set(app.payroll_tree.get_children()[0], "status"), "Saved"); self.assertFalse(app.payroll_draft_button.winfo_manager())

    def test_no_screen_speaks_of_posting(self):
        app = self.app; app.build_pending_pages(); app.update(); found = set()
        def walk(widget):
            yield widget
            for child in widget.winfo_children(): yield from walk(child)
        for widget in walk(app):
            for option in ("text", "values"):
                try: text = str(widget.cget(option))
                except tk.TclError: continue
                if option == "values" and "Capital" in text: continue  # the list of accounts: "Post & Telecommunication Charges" is the name of 6262
                if POSTING.search(text): found.add(text[:120])
        allowed = {text for text in found if "Include draft payroll" in text or "drafts" in text}  # an old draft payroll can still be shown in a report
        self.assertEqual(found - allowed, set())

    def test_the_first_save_makes_no_other_page(self):
        app = self.app; app.last_activity = time.monotonic() + 9999; app.main_screen(); app.last_activity = time.monotonic() + 9999
        app.go_to_main_tab(app.transactions_tab); app.update(); waiting = len(app._pending_builders); self.assertGreater(waiting, 3)
        form = app.payment_forms["supplier_payment"]; app.new_payment(form); label = next(k for k, p in form["party_map"].items() if p["id"] == self.supplier["id"])
        form["vars"]["party"].set(label); form["vars"]["amount"].set("1234567.89"); app.save_payment(form)
        self.assertEqual((float(self.api.payments()[0]["amount"]), len(app._pending_builders)), (1234567.89, waiting))

    def test_the_allocation_line_follows_the_amount(self):
        self.api.create_manual_invoice({"invoice_number": "A1", "invoice_date": f"10-01-{self.year}", "party_name": "Test Supplier", "kind": "purchase",
            "currency": "USD", "status": "posted"}, [{"description": "x", "quantity": 1, "unit_price": "100", "vat_rate": 11}])
        app = self.app; app.go_to_main_tab(app.transactions_tab); app.update(); app.client.clear_cache(); app.load_transactions()
        form = app.payment_forms["supplier_payment"]; app.new_payment(form)
        form["vars"]["party"].set(next(k for k, p in form["party_map"].items() if p["id"] == self.supplier["id"])); app.payment_party_chosen(form)
        form["vars"]["amount"].set("250.75"); self.assertIn("Allocated: 0.00 of 250.75   Unallocated (on account): 250.75", form["alloc_info"].cget("text"))


class Rules(unittest.TestCase):
    def test_an_older_company_gets_the_family_allowances_of_2027(self):
        """Married with two children: December 2026 2,100,000 + 2 x 1,155,000 = 4,410,000; January 2027 3,000,000 + 2 x 1,600,000 = 6,200,000.
        The ceiling of the family branch stays 28,000,000. A company with its own amounts keeps them."""
        import lebanese_payroll
        from database import Database
        for own in (False, True):
            folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup); path = Path(folder.name) / "old.db"
            with mock.patch.object(lebanese_payroll, "PERIODS", lebanese_payroll.PERIODS[:-1]): old = Database(path); old.initialize("secret12345")
            if own: old.save_payroll_settings({**old.payroll_settings_for("2026-12-31"), "date_from": "01-10-2026", "date_to": None, "family_allowance_child": "2000000"}, 1)
            with old.connect() as db: db.execute("DELETE FROM app_settings WHERE key IN ('startup_schema_version','family_allowances_2027')")
            new = Database(path); new.initialize_if_needed("secret12345"); self.addCleanup(new.release)
            person = new.save_employee({"full_name": "A", "base_salary": "100000000", "currency": "LBP", "hire_date": "01-01-2020", "marital_status": "married",
                                        "children": 2, "nationality": "Lebanese"}, 1)
            paid = [new.calculate_payroll({"employee_id": person["id"], "period_date": day})["family_allowance"] for day in ("31-12-2026", "31-01-2027")]
            self.assertEqual(paid, [6100000.0, 6100000.0] if own else [4410000.0, 6200000.0]); self.assertEqual(float(new.payroll_settings_for("2027-01-31")["family_ceiling"]), 28000000)

    def test_two_decimals_in_every_document_and_both_equivalents(self):
        """At 89,500: 300,000 LBP is 3.35 USD and 100,000 LBP is 1.12, three times 3.36: the cent goes on the largest line, 3.36 = 3 x 1.12.
        1,234.5678 USD is 1,234.57 in a voucher and in an expense (1,234.57 x 89,500 = 110,494,015.00 LBP); 1,234,567.89 LBP keeps its cents."""
        from decimal import Decimal as D
        from cfo_reports import _amount
        from database import Database
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup)
        db = Database(Path(folder.name) / "d.db"); db.initialize("secret12345"); self.addCleanup(db.release)
        db.save_exchange_rate({"rate_date": "01-01-2026", "from_currency": "USD", "to_currency": "LBP", "rate": "89500"}, 1)
        def entry(number):
            with db.connect() as c:
                return [tuple(r) for r in c.execute("SELECT debit,credit,amount_lbp,amount_usd FROM journal_lines WHERE entry_id=? ORDER BY id", (number,))]
        def voucher(currency, debit, *credits):
            lines = [("531", "D", debit), *(("601100001", "C", credit) for credit in credits)]
            db.save_journal_voucher({"entry_date": "10-02-2026", "description": "t", "currency": currency, "voucher_type": "01"},
                                    [{"account_code": a, "side": side, "amount": amount, "line_currency": currency} for a, side, amount in lines], 1)
            with db.connect() as c: return entry(c.execute("SELECT MAX(id) FROM journal_entries").fetchone()[0])
        self.assertEqual([r[3] for r in voucher("LBP", "300000", *["100000"] * 3)], ["3.36", "1.12", "1.12", "1.12"])
        self.assertEqual(voucher("USD", "1234.5678", "1234.5678")[0], ("1234.57", "0.00", "110494015.00", "1234.57"))
        self.assertEqual(voucher("LBP", "1234567.89", "1234567.89")[0], ("1234567.89", "0.00", "1234567.89", "13.79"))
        db.add_expense({"expense_date": "10-02-2026", "description": "x", "currency": "USD", "with_vat_subtotal": "1234.5678", "vat": "0"}, 1)
        with db.connect() as c: last = c.execute("SELECT MAX(id) FROM journal_entries").fetchone()[0]
        self.assertEqual([(D(r[0]), D(r[1])) for r in entry(last)], [(D("1234.57"), 0), (0, D("1234.57"))])
        self.assertEqual((_amount(D("89500.40"), "LBP"), _amount(D("7654321.9"), "USD")), ("89,500.40", "7,654,321.90"))

    def test_the_vulnerable_part_of_pillow_is_not_used_nor_packed(self):
        root = Path(__file__).resolve().parents[1]; build = (root / ".github/workflows/build-windows-installer.yml").read_text(encoding="utf-8")
        self.assertEqual(build.count("--exclude-module PIL.ImageMath --exclude-module PIL._imagingmath"), 2)
        self.assertEqual([p.name for p in (root / "nanza").rglob("*.py") if "ImageMath" in p.read_text(encoding="utf-8")], [])


if __name__ == "__main__": unittest.main()
