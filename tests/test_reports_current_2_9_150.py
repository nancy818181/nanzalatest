"""2.9.150: a report that is not in view shows the new figures when it is opened after a save; report groups; first-year cash flow."""
import tests_setup  # noqa: F401
import time
import unittest

try: from tests import test_purchase_header_layout as layout
except ImportError: import test_purchase_header_layout as layout


@unittest.skipUnless(layout.HAVE_DISPLAY, "needs a display for the program window")
class ReportsCurrentTest(unittest.TestCase):
    setUpClass = classmethod(layout.PurchaseHeaderLayoutTest.setUpClass.__func__)
    tearDownClass = classmethod(layout.PurchaseHeaderLayoutTest.tearDownClass.__func__)
    open = layout.PurchaseHeaderLayoutTest.open

    def show(self, app, name, until=None):
        app.select_main_tab(app.main_tab_container(getattr(app, name))); end = time.monotonic() + 12
        while time.monotonic() < end:
            app.update(); time.sleep(.02)
            if until is None or until(): return True
        return False

    def test_profit_and_loss_ledger_and_dashboard_follow_a_save(self):
        from desktop_common import reports_changed
        app = self.open()
        app.report_from_date.set(f"01-01-{app.current_fiscal_year}"); app.report_to_date.set(f"31-12-{app.current_fiscal_year}")  # as choosing the year does
        for page in ("pnl_tab", "reports_tab", "dashboard_tab", "sales_tab"): self.show(app, page)
        self.show(app, "reports_tab", lambda: getattr(app, "financial_snapshot", None) and not getattr(app, "_financial_loading", False))
        self.show(app, "sales_tab", lambda: not getattr(app, "_financial_loading", False) and not getattr(app, "_dashboard_loading", False))
        lines = len(app.ledger_tree.get_children()); year = app.current_fiscal_year
        account = next(a["code"] for a in app.client.accounts() if a["type"] == "expense" and len(a["code"]) >= 9)
        app.client.save_journal_voucher({"entry_date": f"11-02-{year}", "description": "late cost", "currency": "USD", "voucher_type": "01"},
            [{"account_code": account, "line_currency": "USD", "side": "D", "amount": "4321.09"}, {"account_code": "531", "line_currency": "USD", "side": "C", "amount": "4321.09"}])
        reports_changed(app)
        def profit_rows(): return str([app.pnl_tree.item(i, "values") for i in app.pnl_tree.get_children()])
        self.assertNotIn("4,321.09", profit_rows())  # not loaded for a screen nobody looks at
        self.assertTrue(self.show(app, "pnl_tab", lambda: "4,321.09" in profit_rows()))
        self.assertTrue(self.show(app, "reports_tab", lambda: len(app.ledger_tree.get_children()) == lines + 2))
        self.assertTrue(self.show(app, "dashboard_tab", lambda: any(float(r["expenses"]) >= 4321.09 for r in app.dashboard_rows)))

    def test_reports_are_in_groups_and_only_dated_reports_show_the_dates(self):
        app = self.open(); self.show(app, "reports_tab"); nb = app.financial_notebook; bar = nb._saber_tabbar
        self.assertEqual([caption for caption, _pages in bar.groups], ["Overview", "Financial Statements", "Budget & Projection", "Cash Flow", "Clients & Suppliers", "Analysis"])
        grouped = [page for _caption, pages in bar.groups for page in pages]
        self.assertEqual(sorted(grouped), sorted(nb.tabs()))  # every report is in one group, none is lost
        nb.select(next(t for t in nb.tabs() if nb.tab(t, "text") == "General Ledger")); app.update(); self.assertTrue(app.financial_filter_card.winfo_ismapped())
        nb.select(app.ai_accountant_page); app.update(); self.assertFalse(app.financial_filter_card.winfo_ismapped())
        self.assertEqual(bar.group_of(nb.select()), 5); bar.open_group(1); app.update()
        nb.select(next(t for t in nb.tabs() if nb.tab(t, "text") == "General Ledger")); app.update(); self.assertTrue(app.financial_filter_card.winfo_ismapped())

    def test_quarterly_cash_flow_of_a_first_year_company(self):
        app = self.open(); self.show(app, "reports_tab"); self.messages.clear()
        app.cash_quarter_start_year.set(str(int(app.current_fiscal_year) - 1)); app.load_quarterly_cashflow()
        self.assertFalse([m for m in self.messages if m[0] == "showerror"], self.messages)


if __name__ == "__main__":
    unittest.main()
