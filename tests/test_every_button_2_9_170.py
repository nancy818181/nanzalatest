"""2.9.170: what failed when every button of every screen was pressed in an invented company.
Expected, by hand (rate 89,500): sales 1,000.00 + VAT 110.00 and a purchase 200.00 + VAT 22.00 in USD ->
base of the sales 89,500,000 LBP, base of the purchases 17,900,000 LBP, net VAT 88.00 x 89,500 = 7,876,000, payable 7,880,000 (rounded up to 10,000)."""
import tests_setup  # noqa: F401
import time
import unittest
from unittest import mock

import test_documents_2_9_167 as documents
import vat_return


def lines(debit, credit, amount): return [{"account_code": debit, "debit": amount}, {"account_code": credit, "credit": amount}]


@unittest.skipUnless(documents.HAVE_DISPLAY, "needs a display for the program window")
class EveryButton(unittest.TestCase):
    setUp = documents.FromTheFolderToTheBooks.setUp

    def test_the_filing_worksheet_of_figures_that_came_through_the_data_service(self):
        for kind, who, amount in (("sale", "Test Client", 1000), ("purchase", "Test Supplier", 200)):
            self.api.create_manual_invoice({"invoice_date": "10-02-2026", "party_name": who, "kind": kind, "currency": "USD"}, [{"description": "x", "quantity": 1, "unit_price": amount}])
        result = self.api.vat_return(2026, 1); self.assertEqual({float(d["lbp_rate"]) for d in result["documents"]}, {89500.0})
        _notices, sections = vat_return.filing_worksheet(result, {})
        rows = {row[0]: row for section in sections for row in section["rows"]}
        self.assertEqual((float(rows["A1"][3]), float(rows["F2"][4])), (89500000, 7880000))
        self.assertIn(17900000, [float(rows[ref][3] or 0) for ref in ("C1", "C2", "C3", "C4")])

    def test_auto_calculate_on_an_empty_purchase(self):
        self.assertEqual(self.app.purchase_auto_calculate(), 0.0)

    def test_the_long_hints_are_not_on_the_screen(self):
        shown = []

        def walk(widget):
            for child in widget.winfo_children():
                if child.winfo_class() == "Label": shown.append(str(child.cget("text")))
                walk(child)
        for page in ("journal_tab", "import_tab"):
            self.app.select_main_tab(self.app.main_tab_pages[self.app._page_attributes.index(page)]); self.app.update()
        walk(self.app); self.assertIn("Ctrl+F", shown); self.assertFalse([text for text in shown if "searches every column" in text or text.startswith("Select preview rows")])


    def test_every_report_can_be_hidden_and_comes_back(self):
        import accounting_setup as setup
        app = self.app; page = app.main_tab_pages[app._page_attributes.index("reports_tab")]; app.select_main_tab(page); app.update(); book = app.financial_notebook
        self.assertEqual({book.tab(tab, "text").strip() for tab in book.tabs()}, set(setup.REPORTS))  # each report of the screen is in the list of Settings
        self.assertEqual({book.tab(tab, "state") for tab in book.tabs()}, {"normal"})  # nothing is hidden by itself
        gone = ("Cash Flow Statement", "Cash Flow", "13-Week Cash Forecast", "Cash Flow Outlook", "Cash Budget", "Quarterly Cash Flow", "5-Year Cash Forecast", "CFO Summary")
        self.api.save_accounting_setup({"hidden": [f"report:{name}" for name in gone]}); app.client.select_company_year(app.current_company["id"], 2026)
        import desktop_common
        desktop_common.accounting_setup(app, refresh=True); app.main_screen(); app.update()
        page = app.main_tab_pages[app._page_attributes.index("reports_tab")]; app.select_main_tab(page)
        for _ in range(30): app.update(); time.sleep(0.05)
        book = app.financial_notebook; states = {book.tab(tab, "text").strip(): book.tab(tab, "state") for tab in book.tabs()}
        self.assertEqual({name for name, state in states.items() if state == "hidden"}, set(gone))
        groups = []

        def walk(widget):
            for child in widget.winfo_children():
                if child.winfo_class() == "Label" and child.winfo_manager() and child.master.winfo_ismapped(): groups.append(str(child.cget("text")))
                walk(child)
        walk(page); self.assertIn("Budget & Projection", groups); self.assertNotIn("Cash Flow", groups)


class CashCountedOnce(unittest.TestCase):
    """By hand: capital 10,000 in, rent 200 out, 1,000 moved from the cash box to the bank. In 10,000 - out 200 - net 9,800."""

    def test_a_transfer_is_not_money_in_and_out(self):
        import tempfile
        from pathlib import Path
        from database import Database
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            db = Database(Path(folder) / "t.db"); db.initialize("secret12345")
            for number, (day, debit, credit, amount) in enumerate((("2026-01-05", "531", "1011", "10000"), ("2026-03-10", "601100000", "531", "200"), ("2026-05-01", "512", "531", "1000"))):
                db.save_journal_voucher({"entry_number": f"T-{number}", "entry_date": day, "currency": "USD"}, lines(debit, credit, amount), 1)
            reports = (db.cash_flow("2026-01-01", "2026-12-31", "USD"), db.cash_flow_converted("2026-01-01", "2026-12-31", "USD"),
                       db.cash_flow_monthly("2026-01-01", "2026-12-31", "USD"), db.cash_flow_monthly("2026-01-01", "2026-12-31", "USD", convert=True))
            for rows in reports: self.assertEqual([sum(float(row[key]) for row in rows) for key in ("inflow", "outflow", "net")], [10000, 200, 9800])
            from financial_projection import cash_budget
            flows = {row["month"]: {"inflow": float(row["inflow"]), "outflow": float(row["outflow"])} for row in reports[3]}
            result = cash_budget({int(key[5:]): value for key, value in flows.items()}, 9800, 2026, 2027, 10, 5)  # 11,000 in, 210 out, 9,800 + 10,790
            self.assertEqual([float(row["closing"]) for row in result["rows"]][-1], 20590)


@unittest.skipUnless(documents.HAVE_DISPLAY, "needs a display for the program window")
class OnTheScreen(unittest.TestCase):
    setUp = documents.FromTheFolderToTheBooks.setUp

    def test_choosing_usd_asks_and_the_answer_is_used_in_the_reports(self):
        for who, currency, amount in (("Client A", "USD", 1000), ("Client L", "LBP", 89500000)):
            self.api.create_manual_invoice({"invoice_date": "10-02-2026", "party_name": who, "kind": "sale", "currency": currency}, [{"description": "x", "quantity": 1, "unit_price": amount}])
        app = self.app; app.show_fiscal_year(2026); app.select_main_tab(app.main_tab_pages[app._page_attributes.index("reports_tab")]); app.update()

        def revenue():
            for _ in range(80):
                app.update(); time.sleep(0.03)
                if not app._financial_loading: break
            return round(sum(r["credit"] - r["debit"] for r in app.ledger_rows if r["account_code"].startswith("7")), 2)
        app.view_currency.set("USD"); self.messages.clear(); app.currency_changed(); app.load_financial_reports()  # the stand-in answers Yes
        self.assertEqual([m[0] for m in self.messages], ["askyesno"]); self.assertEqual((app.currency_scope.get(), revenue()), ("all", 2000)); self.assertTrue(app.currency_scope_row.winfo_manager())
        app.currency_scope_buttons[1].invoke(); self.assertEqual((app.currency_scope.get(), revenue(), app.currency_caption()), ("only", 1000, "USD - only the entries in USD"))
        app.load_profit_loss(); self.assertEqual(round(sum(float(r["amount"]) for r in app.pnl_rows if r["type"] == "income"), 2), 1000)
        app.currency_scope.set("all"); app.load_profit_loss(); self.assertEqual(round(sum(float(r["amount"]) for r in app.pnl_rows if r["type"] == "income"), 2), 2000)
        app.view_currency.set("All Currencies"); app.currency_changed(); self.assertEqual(app.currency_scope.get(), ""); self.assertFalse(app.currency_scope_row.winfo_manager())


@unittest.skipUnless(documents.HAVE_DISPLAY, "needs a display for the program window")
class ThePageStopsResizing(unittest.TestCase):
    """Full width: the content is 300 high and needs the bar. Beside the bar it is 60 high and does not need it: the bar came and went for ever."""

    def test_the_bar_that_changes_the_height_it_is_needed_for(self):
        import _tkinter
        import tkinter as tk
        from desktop_final import FinalFeaturesMixin
        root = tk.Tk(); self.addCleanup(root.destroy); root.geometry("400x200")
        outer, inner = FinalFeaturesMixin.scrollable_page(None, root, fit_width=True); outer.pack(fill="both", expand=True)
        content = tk.Frame(inner, height=60); content.pack(fill="x"); content.bind("<Configure>", lambda e: content.configure(height=300 if e.width >= 398 else 60))
        for count in range(20000):
            if not root.tk.dooneevent(_tkinter.DONT_WAIT): break
        self.assertLess(count, 19999)


class DollarsAndPoundsInOneCashBox(unittest.TestCase):
    """By hand: LBP 895,000,000 at 89,500 = 10,000.00 and 90,000,000 paid at 90,000 = 1,000.00 -> carried 9,000.00; 805,000,000 left at 90,000 = 8,944.44."""

    def test_the_usd_doe_lists_the_pounds_of_the_cash_box(self):
        import tempfile
        from decimal import Decimal
        from pathlib import Path
        from database import Database
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            db = Database(Path(folder) / "t.db"); db.initialize("secret12345")
            for start, end, rate in (("01-01-2026", "31-08-2026", "89500"), ("01-09-2026", "31-12-2026", "90000")):
                db.save_exchange_rate({"date_from": start, "date_to": end, "from_currency": "USD", "to_currency": "LBP", "rate": rate}, 1)
            entries = (("2026-01-05", "USD", "531", "1011", "50000"), ("2026-01-06", "LBP", "531", "1011", "895000000"), ("2026-10-10", "LBP", "1011", "531", "90000000"))
            for number, (day, currency, debit, credit, amount) in enumerate(entries):
                db.save_journal_voucher({"entry_number": f"T-{number}", "entry_date": day, "currency": currency}, lines(debit, credit, amount), 1)
            found = db.doe_candidates("31-12-2026", "USD"); self.assertEqual(found["skipped_accounts"], [])
            item = {row["account"]: row for row in found["items"]}["531"]
            self.assertEqual((item["currency"], Decimal(item["balance"]), round(Decimal(item["carrying_usd"]), 2), Decimal(item["suggested_rate"])), ("LBP", 805000000, 9000, 90000))


class SlowAdvancedReader(unittest.TestCase):
    def test_after_one_slow_photo_the_next_one_does_not_wait(self):
        import neural_reader
        with mock.patch.object(neural_reader, "ready", return_value=True), mock.patch.object(neural_reader._WORKER, "alive", return_value=True), \
                mock.patch.object(neural_reader._WORKER, "process", mock.Mock()), mock.patch.object(neural_reader._WORKER, "stop"), \
                mock.patch.object(neural_reader._WORKER, "_receive", side_effect=TimeoutError) as wait, mock.patch.object(neural_reader._WORKER, "slow_until", 0.0):
            self.assertIn("too long", str(neural_reader.enhance("one.jpg", {"text": ""})["review_warnings"]))
            self.assertIn("too slow", str(neural_reader.enhance("two.jpg", {"text": ""})["review_warnings"]))
            self.assertEqual(wait.call_count, 1)


if __name__ == "__main__": unittest.main()
