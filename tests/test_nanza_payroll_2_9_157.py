"""2.9.157: Nanza Payroll, the second program - its own name and data, no accounting on its screens, the figures of the law."""
import tests_setup  # noqa: F401
import os
import re
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import app_runtime

try:
    import tkinter as tk
    _probe = tk.Tk(); _probe.destroy(); HAVE_DISPLAY = True
except Exception:
    HAVE_DISPLAY = False
if HAVE_DISPLAY:
    import payroll_product as product
    from desktop_common import flow_toolbar
ROOT = Path(__file__).resolve().parent.parent
ACCOUNTING = re.compile(r"(?i)journal|ledger|trial balance|chart of accounts|\bVAT\b|posting|\baccounting\b|\bDr \d|\bCr \d|invoice")


@unittest.skipUnless(HAVE_DISPLAY, "needs a display for the program window")
class NanzaPayroll(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup); self.home = Path(folder.name)
        environment = mock.patch.dict(os.environ, {"NANZA_PAYROLL_DATA_DIR": str(self.home / "NanzaPayroll"), "SABER_DATA_DIR": str(self.home / "Accounting")})
        environment.start(); self.addCleanup(environment.stop)
        os.environ.pop("SABER_FIRST_COMPANY", None)  # the other tests start with a company
        product.use(); self.addCleanup(product.undo)

    def test_its_name_and_data_are_its_own(self):
        self.assertEqual(app_runtime.data_dir(), self.home / "NanzaPayroll"); self.assertEqual(app_runtime.main_database_path().name, "nanza_payroll.db")
        product.undo(); self.assertEqual(app_runtime.data_dir(), self.home / "Accounting"); self.assertEqual(app_runtime.PRODUCT_NAME, "Nanza Accounting")
        with mock.patch.dict(os.environ):
            del os.environ["NANZA_PAYROLL_DATA_DIR"]; product.use(); self.assertEqual(app_runtime.data_dir(), Path.home() / "NanzaPayroll")

    def test_the_words(self):
        self.assertEqual(product.say("Save Selected to Accounting"), "Approve Selected")
        self.assertEqual(product.say("Salary month 02/2026: JV-2026-000001"), "Salary month 02/2026: payment recorded")
        self.assertEqual(product.say("Payment voucher JV-7 saved: Dr NSSF payable / Cr cash 5.00 LBP"), "Payment JV-7 saved: 5.00 LBP"); self.assertEqual(product.say("Base Salary"), "Base Salary")

    def start(self, language):
        import run_desktop
        from server import run_server
        ready, stop = threading.Event(), {}
        database = app_runtime.main_database_path(); database.parent.mkdir(parents=True)
        threading.Thread(target=run_server, kwargs=dict(host="127.0.0.1", port=0, database=str(database), admin_password="Payroll-test-2026!",
            on_ready=lambda port: (stop.update(port=port), ready.set())), daemon=True).start()
        self.assertTrue(ready.wait(60)); self.assertTrue(callable(run_desktop.run))
        with mock.patch.object(app_runtime, "LOCAL_URL", f"http://127.0.0.1:{stop['port']}"): app = product.PayrollApp()
        self.addCleanup(app.destroy); app.withdraw(); app.password.set("Payroll-test-2026!"); app.language.set(language); app.login()
        window = app.create_company_dialog(); window._payroll_fields["name"].set("Cedars Bakery SARL"); window._payroll_fields["year"].set("2026"); window._create()
        next(w for w in product.walk(app) if product._text(w) == product._translated("Open Company")).invoke(); app.update()
        return app

    def check(self, language):
        with mock.patch("tkinter.messagebox._show", return_value="yes") as box:
            app = self.start(language); client = app.client; client.apply_lebanese_payroll_rules()
            employee = client.request("POST", "/api/employees", {"full_name": "Rami Haddad", "base_salary": "150000000", "currency": "LBP", "hire_date": "01-01-2024", "nationality": "Lebanese",
                                                                    "marital_status": "married", "children": 2})["employee"]
            saved = client.post_payroll(client.save_payroll({"employee_id": employee["id"], "period_date": "31-01-2026"})["id"]); app.load_payroll(); app.update()
            # by hand: 150m x 12 = 1,800m less 450 + 225 + 2 x 45 = 1,035m; 2% of 360m + 4% of 540m + 7% of 135m = 38.25m a year, 3,187,500 a month, rounded up to 10,000
            row = next(r for r in client.payroll() if r["employee_id"] == employee["id"]); self.assertEqual(float(row["income_tax"]), 3190000.0, saved)
            self.assertEqual(app.payroll_tree.set(app.payroll_tree.get_children()[0], "status"), product._translated("approved"))
            self.assertEqual(len(app.main_tab_pages), 2); self.assertEqual(len(app.payroll_menu_buttons), len(app.payroll_notebook.tabs())); self.assertTrue(app.title().startswith("Nanza Payroll"))
            # 2.9.162: another page opens from its top, and the buttons of the reports stay on one or two lines however narrow their row was made at first
            outer = app.payroll_notebook
            while not (isinstance(outer, tk.Canvas) and outer.cget("yscrollcommand")): outer = outer.master
            app.payroll_notebook.select(1); app.update(); outer.yview_moveto(1); app.payroll_notebook.select(3); app.update(); self.assertEqual(outer.yview()[0], 0.0)
            flow_toolbar(app.nssf_pay_button.master); app.update(); app.update()
            places = [w.winfo_y() for w in app.nssf_pay_button.master.winfo_children()]; self.assertLess(max(places) - min(places), 60)
            app.payroll_notebook.select(1); app.payroll_tree.selection_set(str(row["id"])); app.salary_payment_dialog(); app.employee_dialog(employee); app.update()
            deadline = time.time() + 5
            while time.time() < deadline and not all(getattr(w, "_payroll_words", False) for w in app.winfo_children() if isinstance(w, tk.Toplevel)): app.update()
            law = app.open_rule_updates(); app.update()  # the salary tax and the NSSF, no VAT
            self.assertFalse([w for w in product.walk(law) if "VAT" in product._text(w) or "القيمة المضافة" in product._text(w)]); law.destroy()
            app.go_to_main_tab(app.settings_tab); app.update()
            self.assertEqual(len(app.settings_notebook.tabs()) - sum(str(app.settings_notebook.tab(t, "state")) == "hidden" for t in app.settings_notebook.tabs()), 6)
            if language == "en":
                hidden = {str(app.nametowidget(t)) for t in app.settings_notebook.tabs() if str(app.settings_notebook.tab(t, "state")) == "hidden"}
                shown = [product._text(w) for w in product.walk(app) if w.winfo_manager() and not any(str(w).startswith(page) for page in hidden)
                         and not str(w).startswith(str(app._hidden_pages_holder)) and "standard posting" not in product._text(w).lower()]
                said = {text for text in shown if ACCOUNTING.search(text)}; self.assertEqual(said, set())
            self.assertFalse([call for call in box.call_args_list if "Nanza Accounting" in str(call)]); self.assertFalse((self.home / "Accounting").exists())

    def test_the_screens_in_english(self): self.check("en")
    def test_the_screens_in_arabic(self): self.check("ar")


class Packaging(unittest.TestCase):
    def test_the_installer_is_beside_the_accounting(self):
        payroll, accounting = ((ROOT / name).read_text(encoding="utf-8") for name in ("installer_payroll.iss", "installer.iss")); identity = re.compile(r"AppId=\{\{([^}]+)\}")
        self.assertNotEqual(identity.search(payroll).group(1), identity.search(accounting).group(1)); self.assertNotIn("NanzaAccounting.exe", payroll); self.assertNotIn("NanzaPayroll", accounting)
        workflow = (ROOT / ".github/workflows/build-windows-installer.yml").read_text(encoding="utf-8")
        for needed in ("run_payroll.py", "installer_payroll.iss", "NanzaPayrollSetup.exe"): self.assertIn(needed, workflow)


if __name__ == "__main__": unittest.main()
