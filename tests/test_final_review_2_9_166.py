"""2.9.166: found in the review of 2.9.165 on Windows: Enter on an account number with several matches, and the month of transport in Law Update."""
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

import law_updates
from client import ApiClient
from desktop_common import bind_account_suggestions
from server import run_server


@unittest.skipUnless(HAVE_DISPLAY, "needs a display for the program window")
class FinalReview(unittest.TestCase):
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

    def press(self, typed, undecided):
        window = tk.Toplevel(self.app); self.addCleanup(window.destroy); box = tk.Entry(window); box.pack(); chosen = []
        accounts = [{"code": code, "name_en": name} for code, name in (("401100001", "Supplier A"), ("401100002", "Supplier B"), ("530000001", "Cash"))]
        original = tk.Misc._substitute

        def with_char(widget, *args):  # Linux gives no character when a key is released, Windows does
            event, = original(widget, *args)
            if event.type == tk.EventType.KeyRelease: event.char = event.keysym
            return (event,)
        with mock.patch.object(tk.Misc, "_substitute", with_char): select, _close = bind_account_suggestions(box, lambda: accounts, chosen.append, undecided=undecided)
        box.insert(0, typed[:-1]); box.focus_force(); self.app.update()
        box.icursor("end"); box.event_generate("<KeyPress>", keysym=typed[-1]); box.event_generate("<KeyRelease>", keysym=typed[-1]); self.app.update(); select(); return chosen

    def test_enter_opens_the_search_when_several_accounts_match(self):
        opened = []; self.assertEqual(self.press("4011", lambda: opened.append("search")), []); self.assertEqual(opened, ["search"])
        self.assertEqual(self.press("5300", lambda: opened.append("search")), ["530000001"]); self.assertEqual(opened, ["search"])  # one match: taken at once

    def test_the_window_says_which_month_of_transport_is_missing(self):
        def texts(widget):
            for child in widget.winfo_children():
                if child.winfo_class() == "Label": yield str(child.cget("text"))
                yield from texts(child)
        for month, expected in (("11-2026", True), ("", False)):
            with mock.patch.object(law_updates, "transport_due", return_value=month):
                self.app.open_rule_updates(); self.app.update(); window = [w for w in self.app.winfo_children() if isinstance(w, tk.Toplevel)][-1]
            self.assertEqual(any("transport of 11-2026 is not entered" in text for text in texts(window)), expected); window.destroy()


if __name__ == "__main__": unittest.main()
