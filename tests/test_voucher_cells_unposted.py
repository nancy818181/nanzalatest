"""Journal Voucher: the marked cell, the arrows and the LBP / USD values by currency; amounts whole in the trial balance and
the statement; the list of entries not posted; and that what is posted - only that - reaches the reports."""
import tests_setup  # noqa: F401  the sample company of the window tests
import gc
import socket
import tempfile
import threading
import time
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

import approvals
import server
from database import Database
from desktop_common import share_width

try:
    import tkinter as tk
    from tkinter import ttk
    from tkinter import font as tkfont
    _probe = tk.Tk(); _probe.destroy(); HAVE_DISPLAY = True
except Exception:
    HAVE_DISPLAY = False

OPTIONS = {"first_column": "USD", "second_column": "LBP", "carry_forward": False, "date_from": "01-01-2026", "date_to": "31-12-2026"}


def voucher(currency="USD", date="10-03-2026"):
    return {"entry_date": date, "description": "Synthetic", "currency": currency, "voucher_type": "01"}


def lines(debit, credit, amount, currency="USD", **extra):
    return [{"account_code": account, "side": side, "amount": amount, "line_currency": currency, **extra} for account, side in ((debit, "D"), (credit, "C"))]


class ShareWidthTest(unittest.TestCase):
    def test_figures_keep_their_width_and_texts_share_the_rest(self):
        widths = share_width(1000, {"amount": 300}, {"name": (100, 200), "detail": (100, 300)})
        self.assertEqual(widths["amount"], 300); self.assertEqual(sum(widths.values()), 1000)
        narrow = share_width(250, {"amount": 300}, {"name": (100, 200)})
        self.assertEqual(narrow, {"amount": 300, "name": 100})  # the table scrolls sideways; nothing is cut


class PostedAndUnpostedTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(self.folder.cleanup)
        self.db = Database(Path(self.folder.name) / "books_2026.db"); self.addCleanup(self.db.release)
        self.db.initialize("SyntheticPass1234"); self.db.selected_fiscal_year = 2026
        with self.db.connect() as connection: self.admin = dict(connection.execute("SELECT id,role FROM users WHERE role='admin'").fetchone())

    def total(self):
        report = self.db.account_report(OPTIONS) if hasattr(self.db, "account_report") else __import__("ledger_reports").build_account_report(self.db, OPTIONS)
        section = report["sections"][0]
        return [Decimal(str(value)) for value in section["rows"][-1][2:8]] if section["total_rows"] else None

    def test_draft_is_listed_and_enters_the_trial_balance_only_when_posted(self):
        self.db.save_journal_voucher(voucher(), lines("512", "101", "100"), self.admin["id"])
        before = self.total()
        draft = self.db.save_journal_voucher(voucher(), lines("512", "101", "40"), self.admin["id"], defer_posting=True)["voucher"]
        rows = approvals.unposted(self.db)
        self.assertEqual([(r["entry_id"], r["amount"], r["status"]) for r in rows], [(draft["id"], 40.0, "Not saved")])
        self.assertEqual(self.total(), before)
        self.assertTrue(approvals.post_draft_voucher(self.db, draft["id"], self.admin, True)["posted"])
        self.assertEqual(approvals.unposted(self.db), [])
        self.assertEqual(self.total()[0], before[0] + 40); self.assertEqual(self.total()[1], before[1] + 40)
        with self.assertRaisesRegex(ValueError, "not saved"): approvals.post_draft_voucher(self.db, draft["id"], self.admin, True)
        with self.db.connect() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM audit_log WHERE action='post' AND entity_id=?", (draft["id"],)).fetchone()[0], 1)

    def test_unposted_and_held_vouchers_show_their_reason(self):
        first = self.db.save_journal_voucher(voucher(), lines("512", "101", "70"), self.admin["id"])["voucher"]
        second = self.db.save_journal_voucher(voucher(), lines("512", "101", "30"), self.admin["id"], defer_posting=True)["voucher"]
        self.db.unpost_manual(first["id"], self.admin, reason="Synthetic"); approvals.hold(self.db, second["id"], self.admin["id"])
        self.assertEqual({r["entry_id"]: (r["amount"], r["status"]) for r in approvals.unposted(self.db)},
                         {first["id"]: (70.0, "Taken out by the administrator"), second["id"]: (30.0, "Waiting for approval")})
        for entry in (first, second):
            with self.assertRaises(ValueError): approvals.post_draft_voucher(self.db, entry["id"], self.admin, True)

    def test_posting_a_draft_respects_approval_and_the_books_lock(self):
        draft = self.db.save_journal_voucher(voucher(), lines("512", "101", "40"), self.admin["id"], defer_posting=True)["voucher"]
        approvals.save_types(self.db, ["journal_vouchers"])
        self.assertFalse(approvals.post_draft_voucher(self.db, draft["id"], self.admin, False)["posted"])
        self.assertEqual(approvals.unposted(self.db)[0]["status"], "Waiting for approval")
        other = self.db.save_journal_voucher(voucher(), lines("512", "101", "5"), self.admin["id"], defer_posting=True)["voucher"]
        with self.db.connect() as connection:
            connection.execute("INSERT INTO app_settings(key,value) VALUES('books_locked_until','2026-06-30') ON CONFLICT(key) DO UPDATE SET value=excluded.value")
        with self.assertRaisesRegex(ValueError, "LOCKED"): approvals.post_draft_voucher(self.db, other["id"], self.admin, True)

    def test_typed_lbp_value_is_the_one_in_the_report(self):
        rate = format(Decimal("111222333.45") / Decimal("1234.57"), "f")
        self.db.save_journal_voucher(voucher(), lines("512", "101", "1234.57", rate_lbp=rate), self.admin["id"])
        self.assertEqual(self.total(), [Decimal("1234.57"), Decimal("1234.57"), Decimal(0), Decimal("111222333.45"), Decimal("111222333.45"), Decimal(0)])


@unittest.skipUnless(HAVE_DISPLAY, "needs a display")
class WindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from client import ApiClient
        cls.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        database = Path(cls.folder.name) / "SaberAccounting" / "saber.db"; database.parent.mkdir(parents=True)
        probe = socket.socket(); probe.bind(("127.0.0.1", 0)); port = probe.getsockname()[1]; probe.close()
        threading.Thread(target=server.run_server, kwargs={"host": "127.0.0.1", "port": port, "database": str(database), "admin_password": "admin12345"}, daemon=True).start()
        cls.url = f"http://127.0.0.1:{port}"
        for _ in range(100):
            try: ApiClient(cls.url).login("admin", "admin12345"); break
            except Exception: time.sleep(0.1)
        cls.api = ApiClient(cls.url); cls.api.login("admin", "admin12345")
        cls.company = cls.api.companies()[0]; cls.year = cls.company["years"][0]["year"]; cls.api.select_company_year(cls.company["id"], cls.year)
        for code, name, kind in (("530000001", "Cash on hand - head office", "asset"), ("601100009", "Purchases of merchandise", "expense")):
            cls.api.save_account({"code": code, "name_en": name, "type": kind})
        for source, target, rate in (("EUR", "USD", "1.10"), ("EUR", "LBP", "98450")):
            cls.api.save_exchange_rate({"date_from": f"01-01-{cls.year}", "date_to": f"31-12-{cls.year}", "from_currency": source, "to_currency": target, "rate": rate})

    @classmethod
    def tearDownClass(cls):
        gc.collect(); cls.folder.cleanup()

    def setUp(self):
        self.messages = []
        for name in ("showerror", "showwarning", "showinfo", "askyesno"):
            patch = mock.patch(f"tkinter.messagebox.{name}", side_effect=lambda *a, n=name, **k: self.messages.append((n, a)) or True)
            patch.start(); self.addCleanup(patch.stop)
        import desktop
        self.addCleanup(gc.collect)
        self.app = desktop.SaberApp(); self.addCleanup(self.app.destroy)
        self.app.server.set(self.url); self.app.password.set("admin12345"); self.app.login()
        self.app.client.select_company_year(self.company["id"], self.year); self.app.current_company = self.company; self.app.current_fiscal_year = int(self.year)
        self.app.main_screen(); self.app.geometry("1366x768+0+0"); self.pump()

    def pump(self, seconds=0.15):
        end = time.time() + seconds
        while time.time() < end: self.app.update(); time.sleep(0.005)

    def new_voucher(self, currency="USD"):
        self.app.go_to_main_tab(self.app.manual_tab); self.app.focus_force(); self.app.new_manual_voucher(confirm=False)
        self.app.manual_currency.set(currency); self.app.voucher_currency_chosen(); self.pump()
        self.sheet = self.app.voucher_sheet; return self.sheet.tree.get_children()

    def type_in(self, iid, key, text):
        self.sheet.edit(iid, key); self.pump(0.05); editor = self.sheet._editor
        if editor is None: return None
        editor.delete(0, "end"); editor.insert(0, text); editor.event_generate("<Escape>"); self.pump(0.05)
        return self.sheet.rows[iid]

    def test_search_keeps_the_line_and_arrows_move_between_cells(self):
        rows = self.new_voucher(); sheet = self.sheet; tree = sheet.tree
        sheet.mark_cell(rows[1], "account"); tree.event_generate("<F2>"); self.pump()
        window = next(w for w in self.app.winfo_children() if isinstance(w, tk.Toplevel) and "Account" in w.title())
        entry = next(w for frame in window.winfo_children() for w in frame.winfo_children() if isinstance(w, tk.Entry))
        entry.delete(0, "end"); entry.insert(0, "530000001"); self.pump(0.05); entry.event_generate("<Return>"); self.pump()
        self.assertEqual(sheet.rows[rows[1]]["account"], "530000001")
        self.assertEqual((tree.focus(), tree.selection(), sheet._focused_key), (rows[1], (rows[1],), "account"))
        self.assertEqual(self.app.focus_get(), tree)
        for key, expected in (("<Right>", (1, "description")), ("<Right>", (1, "line_currency")), ("<Up>", (0, "line_currency")), ("<Up>", (0, "line_currency")),
                              ("<Left>", (0, "description")), ("<Down>", (1, "description"))):
            tree.event_generate(key); self.pump(0.03)
            self.assertEqual((rows.index(tree.focus()), sheet._focused_key), expected, key)
        tree.event_generate("<Return>"); self.pump(0.05)
        self.assertEqual(self.app.focus_get(), sheet._editor)
        sheet._editor.event_generate("<Up>"); self.pump(0.05)  # an arrow leaves the cell being typed
        self.assertEqual((rows.index(tree.focus()), self.app.focus_get()), (0, tree))

    def test_insert_and_duplicate_line(self):
        rows = self.new_voucher()
        for iid, account, side in ((rows[0], "530000001", "D"), (rows[1], "601100009", "C")):
            self.type_in(iid, "account", account); self.type_in(iid, "side", side); self.type_in(iid, "amount", "50")
        tree = self.sheet.tree; self.sheet.mark_cell(rows[0], "account"); self.app.duplicate_manual_item(); self.pump()
        lines_now = self.sheet.ordered()
        self.assertEqual([(row["account"].split(" - ")[0], row["side"], float(row["amount"])) for row in lines_now],
                         [("530000001", "D", 50.0), ("530000001", "D", 50.0), ("601100009", "C", 50.0)])
        self.assertEqual(tree.index(tree.focus()), 1)
        self.type_in(tree.focus(), "amount", "25"); self.assertEqual(float(self.sheet.ordered()[0]["amount"]), 50.0)  # a copy, not the same line
        self.sheet.mark_cell(tree.get_children()[2], "account"); self.app.insert_manual_item(); self.pump()
        self.assertEqual([bool(row.get("account")) for row in self.sheet.ordered()], [True, True, False, True])
        self.sheet.tree.selection_set(tree.get_children()[2]); self.app.remove_manual_item()
        self.type_in(tree.get_children()[2], "amount", "75"); self.app.save_manual_invoice(); self.pump()
        saved = self.app.editing_voucher_id; self.assertIsNotNone(saved, self.messages)
        self.app.duplicate_current_voucher(); self.pump(); self.app.save_manual_invoice(); self.pump()  # Duplicate: the whole voucher again
        self.assertNotEqual(self.app.editing_voucher_id, saved)
        self.assertEqual([line["amount"] for line in self.api.journal_voucher(self.app.editing_voucher_id)["lines"]], [50.0, 25.0, 75.0])

    def test_closing_the_search_without_a_choice_returns_to_the_cell(self):
        rows = self.new_voucher(); self.sheet.mark_cell(rows[1], "account"); self.sheet.tree.event_generate("<F2>"); self.pump()
        window = next(w for w in self.app.winfo_children() if isinstance(w, tk.Toplevel) and "Account" in w.title())
        window.event_generate("<Escape>"); self.pump()
        self.assertEqual((self.sheet.tree.focus(), self.app.focus_get()), (rows[1], self.sheet.tree))

    def test_equivalents_that_can_be_changed_follow_the_line_currency(self):
        for currency, amount, lbp, usd in (("USD", "1234.57", True, False), ("EUR", "1234.57", True, True), ("LBP", "110500000", False, True)):
            with self.subTest(currency=currency):
                rows = self.new_voucher(currency)
                self.assertEqual({row["line_currency"] for row in self.sheet.ordered()}, {currency})
                for iid, account, side in ((rows[0], "530000001", "D"), (rows[1], "601100009", "C")):
                    self.type_in(iid, "account", account); self.type_in(iid, "side", side); self.type_in(iid, "amount", amount)
                    self.assertEqual(self.type_in(iid, "amount_lbp", "111,222,333.45") is not None, lbp)
                    self.assertEqual(self.type_in(iid, "amount_usd", "1,300.125") is not None, usd)
                self.app.save_manual_invoice(); self.pump()
                self.assertIsNotNone(self.app.editing_voucher_id, self.messages)
                for line in self.api.journal_voucher(self.app.editing_voucher_id)["lines"]:
                    if lbp: self.assertEqual(line["amount_lbp"], 111222333.45)
                    if usd: self.assertEqual(line["amount_usd"], 1300.13)  # money is kept to the cent
                    self.assertEqual(line["amount"], float(amount))

    def test_saving_warns_when_the_equivalents_do_not_balance(self):
        rows = self.new_voucher()
        for iid, account, side in ((rows[0], "530000001", "D"), (rows[1], "601100009", "C")):
            self.type_in(iid, "account", account); self.type_in(iid, "side", side); self.type_in(iid, "amount", "100")
        self.type_in(rows[0], "amount_lbp", "9,000,000"); self.messages.clear()
        with mock.patch("tkinter.messagebox.askyesno", return_value=False) as ask: self.app.save_manual_invoice()
        self.assertIn("LBP: 50,000.00", ask.call_args.args[1]); self.assertIsNone(self.app.editing_voucher_id)

    def test_every_amount_fits_its_column_even_after_thirty_lines(self):
        for index in range(33): self.api.save_journal_voucher(voucher(date=f"10-03-{self.year}"), lines("530000001", "601100009", "1.00"))
        self.api.save_journal_voucher(voucher(date=f"20-12-{self.year}"), lines("530000001", "601100009", "987654321.09"))
        self.app.go_to_main_tab(self.app.account_reports_tab); self.pump()
        notebook = self.app.trial_tab.master
        for page, state in ((self.app.trial_tab, self.app.trial_state), (self.app.statement_tab, self.app.statement_state)):
            notebook.select(page); state["vars"]["account_from"].set("530000001"); state["vars"]["account_to"].set("530000001")
            self.app.run_balance_report(state); self.pump(0.4)
            viewer = state["viewer"]; bold = tkfont.Font(self.app, font=("Segoe UI", 9, "bold")); body = tkfont.Font(self.app, font=ttk.Style(viewer).lookup("Treeview", "font"))
            texts = int(state["result"]["sections"][0]["print_text_columns"]) + (0 if state["statement"] else 1)
            for iid in viewer.get_children():
                tags = viewer.item(iid, "tags"); font = bold if "total" in tags else body
                if "section" in tags: continue
                for index, value in enumerate(viewer.item(iid, "values")):
                    if index < texts or not value: continue
                    self.assertLess(font.measure(value) + 8, viewer.column(f"c{index}", "width"), (value, index))
                    self.assertEqual(str(viewer.column(f"c{index}", "anchor")), "e")
            bottom = viewer.winfo_rooty() + viewer.winfo_height()
            page = self.app.account_reports_tab
            self.assertLessEqual(page.winfo_width(), page.master.winfo_width())  # the page itself does not scroll sideways
            self.assertLess(bottom, self.app.winfo_rooty() + self.app.winfo_height())  # its scrollbar stays in the window

    def test_save_edit_and_delete_are_the_only_steps(self):
        draft = self.api.save_journal_voucher(voucher(date=f"11-03-{self.year}"), lines("530000001", "601100009", "77"), force_draft=True)["voucher"]
        self.app.show_unposted(); self.pump(0.3); tree = self.app.unposted_tree
        tree.selection_set(next(i for i, row in self.app.unposted_rows.items() if row["entry_id"] == draft["id"])); self.app.open_unposted(); self.pump()
        self.assertEqual(self.app.editing_voucher_id, draft["id"])
        self.app.save_manual_invoice(); self.pump()  # Save posts a draft
        self.assertEqual(self.api.journal_voucher(draft["id"])["voucher"]["posting_status"], "posted")
        sheet = self.app.voucher_sheet
        for iid in sheet.tree.get_children(): sheet.rows[iid]["amount"] = "88"; self.app.recalculate_voucher_line(sheet.rows[iid])
        self.app.save_manual_invoice(); self.pump()  # and corrects a posted one
        detail = self.api.journal_voucher(draft["id"])
        self.assertEqual((detail["voucher"]["posting_status"], [line["amount"] for line in detail["lines"]]), ("posted", [88.0, 88.0]))
        self.app.duplicate_current_voucher(); self.app.save_manual_invoice(); self.pump()
        self.assertEqual(self.api.journal_voucher(self.app.editing_voucher_id)["voucher"]["posting_status"], "posted")
        for entry_id in (self.app.editing_voucher_id, draft["id"]):
            self.app.open_voucher(entry_id); self.app.delete_current_voucher(); self.pump()
            with self.assertRaises(RuntimeError): self.api.journal_voucher(entry_id)
        def texts(widget): return [str(c.cget("text")) for c in widget.winfo_children() if isinstance(c, tk.Button)] + [t for c in widget.winfo_children() for t in texts(c)]
        for page in (self.app.manual_tab, self.app.journal_tab, self.app.unposted_tab):
            self.assertFalse([text for text in texts(page) if text.startswith(("Post", "Unpost ")) or text == "Unpost"])


if __name__ == "__main__":
    unittest.main()
