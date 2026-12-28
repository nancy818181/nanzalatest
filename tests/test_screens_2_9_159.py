"""2.9.159: what the test on the installed program showed - the rate of a voucher follows its date, the oldest invoice is paid first, a list
field keeps its value in view, and a list waiting for its refresh gets it."""
import tests_setup  # noqa: F401
import unittest
from unittest import mock

try: from tests import test_purchase_header_layout as layout
except ImportError: import test_purchase_header_layout as layout


@unittest.skipUnless(layout.HAVE_DISPLAY, "needs a display for the program window")
class Screens(unittest.TestCase):
    setUpClass = classmethod(layout.PurchaseHeaderLayoutTest.setUpClass.__func__)
    tearDownClass = classmethod(layout.PurchaseHeaderLayoutTest.tearDownClass.__func__)
    open = layout.PurchaseHeaderLayoutTest.open

    def voucher(self):
        app = self.open(); year = int(app.current_fiscal_year); client = app.client
        for start, end, rate in ((f"01-01-{year}", f"31-01-{year}", "15000"), (f"01-02-{year}", f"31-12-{year}", "89500")):
            client.save_exchange_rate({"date_from": start, "date_to": end, "from_currency": "USD", "to_currency": "LBP", "rate": rate})
        if "voucher_sheet" not in app.__dict__: app.go_to_main_tab(app.manual_tab)
        app.update(); app.voucher_rates.clear(); app.new_manual_voucher(confirm=False); app.manual_date.set(f"20-06-{year}")
        return app, year

    def rows(self, app): return app.voucher_sheet.ordered()

    def test_the_rate_of_a_voucher_is_the_rate_of_its_date(self):
        app, year = self.voucher(); sheet = app.voucher_sheet
        first, second = list(sheet.tree.get_children())[:2]
        app.voucher_cell_changed(first, "amount", "1000"); app.voucher_cell_changed(second, "rate_lbp", "80000"); app.voucher_cell_changed(second, "amount", "1000")
        self.assertEqual([float(r["rate_lbp"]) for r in self.rows(app)], [89500.0, 80000.0])
        app.manual_date.set(f"15-01-{year}")
        a, b = self.rows(app)
        self.assertEqual((float(a["rate_lbp"]), a["amount_lbp"], a["due_date"]), (15000.0, 15000000.0, f"15-01-{year}"))
        self.assertEqual((float(b["rate_lbp"]), b["amount_lbp"]), (80000.0, 80000000.0))  # typed by hand: not touched

    def test_a_saved_voucher_opens_with_its_own_rate_and_its_copy_takes_the_rate_of_the_new_date(self):
        app, year = self.voucher(); app.manual_date.set(f"15-01-{year}")
        for iid, account, side in zip(app.voucher_sheet.tree.get_children(), ("531", "1013"), "DC"):
            for key, value in (("account", account), ("side", side), ("amount", "1000")): app.voucher_cell_changed(iid, key, value)
        app.save_manual_invoice()
        saved = max(app.client.journal(), key=lambda r: r["entry_id"])["entry_id"]
        app.new_manual_voucher(confirm=False); app.open_voucher(saved)
        self.assertEqual([r["amount_lbp"] for r in self.rows(app)], [15000000.0] * 2)
        with mock.patch.object(app, "fiscal_today", return_value=f"20-06-{year}"): app.duplicate_current_voucher()
        self.assertEqual([(float(r["rate_lbp"]), r["amount_lbp"]) for r in self.rows(app)], [(89500.0, 89500000.0)] * 2)

    def test_oldest_first_is_by_date(self):
        app = self.open(); year = app.current_fiscal_year; client = app.client
        for number, day in (("LATE", f"22-12-{year}"), ("EARLY", f"15-11-{year}"), ("FIRST", f"02-03-{year}")):
            client.create_manual_invoice({"invoice_number": number, "invoice_date": day, "party_name": "Oldest client", "kind": "sales", "currency": "USD", "status": "posted"},
                                         [{"description": "x", "quantity": 1, "unit_price": "100", "vat_rate": 0}])
        party = next(p for p in client.parties() if p["name"] == "Oldest client")
        self.assertEqual([d["invoice_number"] for d in client.open_documents(party["id"])], ["FIRST", "EARLY", "LATE"])

    def test_a_list_field_in_focus_can_be_read(self):
        from tkinter import ttk
        app = self.open(); style = ttk.Style(app)
        for option in ("foreground", "selectforeground"):
            self.assertNotIn(str(style.lookup("TCombobox", option, ("readonly", "focus"))).lower(), ("#ffffff", "white"), option)

    def test_an_unknown_item_code_is_said_once(self):
        app = self.open(); app.new_purchase(); iid = app.purchase_item_line()
        before = len(self.messages); answer = app.purchase_item_changed(iid, "item_code", "NO-SUCH-CODE")
        self.assertEqual(len(self.messages), before + 1); self.assertIsNot(answer, False); self.assertEqual(app.purchase_form["items_sheet"].rows[iid]["item_code"], "")

    def test_a_list_waits_until_its_page_is_in_view(self):
        import desktop_common
        app = self.open(); app.go_to_main_tab(app.inventory_tab); app.update(); app.go_to_main_tab(app.purchases_tab); app.update()
        page = app.inventory_tab; seen = page.winfo_viewable
        with mock.patch.object(app, "load_inventory") as load:
            desktop_common.refresh_when_shown(app, "load_inventory", "inventory_tab", "items_tree"); load.assert_not_called()
            answers = [False, False]  # Windows: 'shown' arrives a moment before the page is in view
            page.winfo_viewable = lambda: answers.pop() if answers else seen()
            app.go_to_main_tab(app.inventory_tab)
            import time
            end = time.time() + 3
            while time.time() < end and not load.call_count: app.update(); time.sleep(0.01)
            self.assertEqual(load.call_count, 1)


if __name__ == "__main__": unittest.main()
