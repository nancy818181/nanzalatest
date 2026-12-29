"""2.9.165 (owner): the laws on the first line of both programs, with an alert when a law is new or not in the payroll settings.
Decree 4021 (Official Gazette 46, 22-10-2026): a quarter of the 20-litre tin; October 2026 2,757,677 / 4 = 689,419 a day; it was 450,000."""
import tests_setup  # noqa: F401
import json
import secrets
import socket
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

try:
    import tkinter as tk
    _probe = tk.Tk(); _probe.destroy(); HAVE_DISPLAY = True
except Exception:
    HAVE_DISPLAY = False

import app_runtime
import law_updates as law
from client import ApiClient
from server import run_server

LATER = {**next(i for i in law.LAWS if i["id"] == "nssf-2026-05"), "id": "test-2027", "date": "2027-03-01", "values": {"family_ceiling": "30000000"}}


class LawAlertRules(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup); self.folder = Path(folder.name)
        self.old = [{"date_from": "2020-01-01", "date_to": None, "transport_daily_exempt": "450000"}]
        self.today = [{"date_from": "2026-10-22", "date_to": None, **{k: v for i in law.LAWS for k, v in i["values"].items()}, "transport_daily_exempt": "689419"}]

    def online(self, *more): return lambda _url: json.dumps({"checked": "2027-03-02", "laws": [*law.LAWS, *more]})

    def test_a_law_not_in_the_settings_is_told_once_and_stays_on_the_button(self):
        found = law.alerts(self.folder, 1, self.old, today="2026-11-15"); self.assertTrue(found["tell"]); self.assertEqual(found["new"], [])
        self.assertIn("transport-4021", [item["id"] for item in found["missing"]]); law.mark_seen(self.folder, 1, found)
        again = law.alerts(self.folder, 1, self.old, today="2026-11-15"); self.assertFalse(again["tell"]); self.assertEqual(again["missing"], found["missing"])
        self.assertTrue(law.alerts(self.folder, 2, self.old, today="2026-11-15")["tell"])  # another company is told too

    def test_a_law_that_comes_later_is_new_and_the_first_check_is_quiet(self):
        law.mark_seen(self.folder, 1, law.alerts(self.folder, 1, None)); self.assertTrue(law.check_daily(self.folder, self.online(LATER), datetime(2027, 3, 2)))
        found = law.alerts(self.folder, 1, None); self.assertEqual(([i["id"] for i in found["new"]], found["missing"], found["tell"]), (["test-2027"], [], True))
        self.assertEqual(law.alerts(self.folder, 1, None, ("VAT",))["new"], [])  # an area the program does not show
        law.mark_seen(self.folder, 1, found); self.assertFalse(law.alerts(self.folder, 1, None)["tell"])

    def test_one_reading_a_day_and_no_error_without_internet(self):
        calls = []
        def offline(_url): calls.append(1); raise OSError("no internet")
        day = datetime(2027, 3, 2); self.assertFalse(law.check_daily(self.folder, offline, day)); self.assertFalse(law.check_daily(self.folder, offline, day)); self.assertEqual(len(calls), 2)
        self.assertTrue(law.check_daily(self.folder, self.online(), day)); self.assertFalse(law.check_daily(self.folder, offline, day)); self.assertEqual(len(calls), 2)
        (self.folder / "law_alerts.json").write_text("not json", encoding="utf-8"); self.assertTrue(law.alerts(self.folder, 1, self.old)["tell"])

    def test_the_transport_of_a_finished_month_is_asked(self):
        due = lambda periods, today, items=law.LAWS: law.transport_due(items, periods, today)
        self.assertEqual([due(self.today, day) for day in ("2026-11-30", "2026-12-01", "2027-01-05")], ["", "11-2026", "12-2026"])
        self.assertEqual(due([*self.today, {"date_from": "2026-11-01"}], "2026-12-29"), ""); self.assertEqual(due([*self.old, {**self.old[0], "date_from": "2027-01-01"}], "2026-12-29"), "")
        listed = {**law.LAWS[0], "date": "2026-11-01", "values": {"transport_daily_exempt": "640000"}}; self.assertEqual(due(self.today, "2026-12-29", [listed]), "")


@unittest.skipUnless(HAVE_DISPLAY, "needs a display for the program window")
class LawButtonAndTransport(unittest.TestCase):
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
        self.addCleanup(lambda folder=app_runtime.data_dir(): (folder / "law_alerts.json").unlink(missing_ok=True))
        (app_runtime.data_dir() / "law_alerts.json").unlink(missing_ok=True)

    def old_transport(self):
        """The company as it was before the decree: 450,000 in every period."""
        for period in self.api.payroll_settings_list():
            self.api.save_payroll_settings({**{k: v for k, v in period.items() if k not in ("id", "created_at", "created_by")}, "transport_daily_exempt": "450000"})

    def test_the_alert_puts_the_law_in_the_settings_with_yes(self):
        self.old_transport(); app = self.app; app.show_law_alert(); app.update()
        self.assertEqual(self.messages[-1][0], "askyesno"); self.assertIn("Decree 4021", self.messages[-1][1][1])
        days = {day: float(self.api.payroll_settings(day)["transport_daily_exempt"]) for day in ("2026-10-21", "2026-10-22", "2027-01-31")}
        self.assertEqual(days, {"2026-10-21": 450000, "2026-10-22": 689419, "2027-01-31": 689419})
        self.assertEqual(float(self.api.payroll_settings("2027-01-31")["family_allowance_spouse"]), 3000000)  # Decree 4506 stays

    def test_no_changes_nothing_and_the_button_stays_red(self):
        self.old_transport(); app = self.app
        with mock.patch("tkinter.messagebox.askyesno", return_value=False) as asked:
            app.show_law_alert(); app.show_law_alert()
        self.assertEqual(asked.call_count, 1); self.assertEqual(float(self.api.payroll_settings("2026-12-31")["transport_daily_exempt"]), 450000)
        self.assertRegex(app.law_button.cget("text"), r"^Law Update \(\d\)$"); self.assertEqual(app.law_button.cget("bg"), "#B42318"); self.assertTrue(app.law_button.winfo_ismapped())

    def test_the_transport_uses_the_new_law_at_once_and_keeps_a_typed_amount(self):
        self.old_transport(); app = self.app; app.load_payroll(); app.payroll_period.set("29-12-2026"); transport = app.payroll_vars["transport"]
        app.payroll_transport_days.set("20"); app.payroll_transport_from_days(); self.assertEqual(transport.get(), "9000000")  # 20 x 450,000
        app.show_law_alert(); app.payroll_transport_days.set("21"); app.payroll_transport_from_days(); self.assertEqual(transport.get(), "14477799")  # 21 x 689,419
        transport.set("10000000"); app.payroll_transport_days.set("20"); app.payroll_transport_from_days(); self.assertEqual(transport.get(), "10000000")
        transport.set("0"); app.payroll_transport_from_days(); self.assertEqual(transport.get(), "13788380")  # 20 x 689,419

    def test_maternity_and_paternity_leave_are_not_annual_leave(self):
        """Law 93/2026 (Official Gazette 55, 17-12-2026): 14 weeks = 98 days; paternity 10 days."""
        import payroll_extras
        from database import Database
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup); db = Database(Path(folder.name) / "leave.db"); db.initialize("secret12345")
        self.addCleanup(db.release); db.save_employee({"full_name": "A", "base_salary": "1000", "currency": "USD", "hire_date": "2020-01-01"}, 1); employee = db.list_employees()[0]["id"]
        before = payroll_extras.leave_balances(db, "2027-12-31"); item = {"employee_id": employee, "date_from": "2027-01-01"}
        payroll_extras.save_leave(db, {**item, "date_to": "2027-04-08", "leave_type": "maternity"}, 1); payroll_extras.save_leave(db, {**item, "date_to": "2027-01-10", "leave_type": "paternity"}, 1)
        self.assertEqual(sorted(float(row["days"]) for row in payroll_extras.list_leave(db)), [10, 98]); self.assertEqual(payroll_extras.leave_balances(db, "2027-12-31"), before)
        with self.assertRaises(ValueError): payroll_extras.save_leave(db, {**item, "date_to": "2027-01-11", "leave_type": "paternity"}, 1)

    def test_after_save_the_figures_stay_and_edit_follows_new_days(self):
        app = self.app; app.load_payroll(); app.payroll_period.set(f"31-12-{self.year}"); app.payroll_transport_days.set("20"); app.payroll_transport_from_days(); app.save_payroll()
        self.assertEqual(app.payroll_status.cget("text"), f"PAY-{self.year}12-000001 saved"); self.assertNotEqual(app.payroll_tiles["net"].cget("text"), "-")
        row = self.api.payroll()[0]; app.payroll_tree.selection_set(str(row["id"])); app.edit_selected_payroll(); app.payroll_transport_days.set("10"); app.payroll_transport_from_days()
        self.assertEqual(float(app.payroll_vars["transport"].get()), float(row["transport"]) / 2)


if __name__ == "__main__": unittest.main()
