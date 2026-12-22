"""2.9.150 Sales and Purchases screens: account fields show the name only (the number stays behind them), the amount paid
and the balance due stand beside the total, and hidden reports are refreshed when they are opened."""
import tests_setup  # noqa: F401
import unittest
from decimal import Decimal

try: from tests import test_purchase_header_layout as layout
except ImportError: import test_purchase_header_layout as layout


@unittest.skipUnless(layout.HAVE_DISPLAY, "needs a display for the program window")
class InvoiceScreensTest(unittest.TestCase):
    setUpClass = classmethod(layout.PurchaseHeaderLayoutTest.setUpClass.__func__)
    tearDownClass = classmethod(layout.PurchaseHeaderLayoutTest.tearDownClass.__func__)
    open = layout.PurchaseHeaderLayoutTest.open

    def errors(self): return [m for m in self.messages if m[0] in ("showerror", "showwarning")]

    def saved(self, app, number): return next(i for i in app.client.invoices() if i["invoice_number"] == number)

    def fill_purchase(self, app, number, method="Cash"):
        app.new_purchase(); f = app.purchase_form
        f["vars"]["supplier"].set("Paid screen supplier"); f["vars"]["number"].set(number); f["vars"]["currency"].set("USD")
        f["vars"]["taxable"].set("1000"); app.purchase_amounts_changed("taxable"); f["paid_by"].set(method); app.update()
        return f

    def test_account_field_shows_the_name_and_keeps_the_number(self):
        app = self.open(); f = app.purchase_form
        box = f["header_widgets"]["Paid from A/C"]
        name = next(a["name_en"] for a in app.client.accounts() if a["code"] == "531")
        f["paid_by"].set("Cash"); app.update()
        self.assertEqual(f["paid_account"].get().split(" - ")[0], "531")
        self.assertEqual(box.get(), name)
        for key in ("Cost / Asset A/C", "VAT A/C", "Paid from A/C"):
            self.assertNotRegex(f["header_widgets"][key].get(), r"^\d{3,}")
        # typing: a half-typed name is not the old account; a full name, or the number, gives the account
        box.set("no such account at all"); self.assertNotEqual(f["paid_account"].get().split(" - ")[0], "531")
        box.event_generate("<FocusOut>"); app.update()
        bank = next(a for a in app.client.accounts() if a["code"] == "512")
        box.set("512"); box.event_generate("<FocusOut>"); app.update()
        self.assertEqual((box.get(), f["paid_account"].get().split(" - ")[0]), (bank["name_en"], "512"))
        # chosen from the list, every line of the list gives its own account, also when two have the same name
        box.tk.call(box.cget("postcommand")) if box.cget("postcommand") else None
        self.assertEqual(len(set(box["values"])), len(box["values"]))
        for shown in list(box["values"])[:40]:
            box.set(shown); box.event_generate("<<ComboboxSelected>>"); app.update_idletasks()
            code = f["paid_account"].get().split(" - ")[0]
            self.assertIn(code, {a["code"] for a in app.client.accounts()})
            self.assertTrue(shown.startswith(box.get()))

    def test_same_name_accounts_stay_different(self):
        app = self.open()
        for code in ("512100771", "512100772"): app.client.save_account({"code": code, "name_en": "Same Name Bank", "type": "asset"})
        import tkinter as tk
        from desktop_common import account_name_box
        variable = tk.StringVar(app); rows = [a for a in app.client.accounts() if a["code"].startswith("5121007")]
        box = account_name_box(app, app, variable, rows)
        self.assertEqual(sorted(box["values"]), ["Same Name Bank  (512100771)", "Same Name Bank  (512100772)"])
        box.set("Same Name Bank  (512100772)"); box.event_generate("<<ComboboxSelected>>"); app.update()
        self.assertEqual((box.get(), variable.get()), ("Same Name Bank", "512100772 - Same Name Bank"))
        box.event_generate("<FocusOut>"); app.update()
        self.assertEqual(variable.get(), "512100772 - Same Name Bank")
        box.destroy(); variable.set("512100771")  # a closed field no longer follows its variable

    def test_cash_purchase_shows_and_posts_the_amount_paid(self):
        app = self.open()
        f = self.fill_purchase(app, "PAID-FULL")
        self.assertEqual((f["paid_amount"].get(), f["paid_balance"].cget("text")), ("1,110.00", "0.00"))
        f["vars"]["taxable"].set("2000"); app.purchase_amounts_changed("taxable")
        self.assertEqual(f["paid_amount"].get(), "2,220.00")
        app.save_purchase(); app.update(); self.assertFalse(self.errors(), self.messages)
        self.assertEqual(Decimal(str(self.saved(app, "PAID-FULL")["amount_paid"])), Decimal("2220"))
        f = self.fill_purchase(app, "PAID-PART")
        f["paid_amount"].set("1,000.50"); app.purchase_paid_changed(typed=True)
        self.assertEqual(f["paid_balance"].cget("text"), "109.50")
        app.save_purchase(); app.update(); self.assertFalse(self.errors(), self.messages)
        self.assertEqual(Decimal(str(self.saved(app, "PAID-PART")["amount_paid"])), Decimal("1000.50"))
        # reopened: the same amount; Cash changed to Bank follows with the bank account
        f["find"].set(next(label for label in f["find_map"] if label.startswith("PAID-PART |"))); app.purchase_found(); app.update()
        self.assertEqual((f["paid_amount"].get(), f["paid_balance"].cget("text")), ("1,000.50", "109.50"))
        f["paid_by"].set("Bank Transfer"); app.update()
        self.assertEqual(f["paid_account"].get().split(" - ")[0], "512")
        f["paid_by"].set("On Account (Not Cash)"); app.update()
        self.assertEqual((f["paid_amount"].get(), f["paid_account"].get(), f["paid_balance"].cget("text")), ("0.00", "", "1,110.00"))

    def test_sales_balance_and_arabic_cells(self):
        app = self.open("ar"); app.select_main_tab(app.main_tab_pages[app._page_attributes.index("sales_tab")]); app.update()
        app.sales_party.set("Balance customer"); app.sales_currency.set("USD")
        iid = app.add_sales_item({"description": "Line", "quantity": 1, "unit_price": "100", "vat_rate": 11}); app.sales_amount_paid.set("11")
        self.assertEqual(app.sales_balance.cget("text"), "100.00")
        app.sales_amount_paid.set("500"); self.assertEqual(app.sales_balance.cget("text"), "راجع المبلغ")
        app.edit_sales_cell(column_index=1, iid=iid); app.update()
        editor = next(w for w in app.sales_sheet.winfo_children() if w.winfo_class() == "Entry")
        self.assertEqual(editor.winfo_x(), app.sales_sheet.bbox(iid, "description")[0])

    def test_nothing_shows_twice(self):
        app = self.open()
        def labels(widget):
            for child in widget.winfo_children():
                if child.winfo_class() == "Label" and child.winfo_ismapped(): yield str(child.cget("text"))
                yield from labels(child)
        for page in ("purchases_tab", "sales_tab"):
            index = app._page_attributes.index(page); app.select_main_tab(app.main_tab_pages[index]); app.update()
            shown = list(labels(app.purchase_invoice_page if page == "purchases_tab" else app.sales_tab))
            for text in ("Discount", "VAT Treatment", "VAT use", "Amount Paid", "Client Account", "Paid from A/C", "Paid into"):
                self.assertLessEqual(shown.count(text), 1, (page, text))

    def test_hidden_reports_are_fresh_when_opened(self):
        app = self.open(); show = lambda page: (app.select_main_tab(app.main_tab_pages[app._page_attributes.index(page)]), app.update())
        show("journal_tab"); before = len(app.journal_tree.get_children()); show("purchases_tab")
        self.fill_purchase(app, "FRESH-1"); app.save_purchase(); app.update(); self.assertFalse(self.errors(), self.messages)
        show("journal_tab")
        self.assertGreater(len(app.journal_tree.get_children()), before)

    def test_add_item_line_opens_the_item_cell_and_goods_are_goods_sales(self):
        app = self.open(); app.client.save_inventory_item({"sku": "GOODS-1", "name": "Goods", "unit": "pc"})
        app.new_purchase(); f = app.purchase_form; f["header_widgets"]["Supplier Invoice No."].focus_force(); app.update()
        app.purchase_add_line(); app.update()
        editor = next(w for w in f["items_sheet"].tree.winfo_children() if w.winfo_class() in ("Entry", "TCombobox"))
        self.assertTrue(editor.winfo_ismapped()); editor.destroy()
        app.select_main_tab(app.main_tab_pages[app._page_attributes.index("sales_tab")]); app.new_sales_invoice(confirm=False)
        product = next(i for i in app.client.inventory_items() if i["sku"] == "GOODS-1")
        self.assertEqual(app.sales_expense_account.get().split(" - ")[0], "713000001")
        app.apply_sales_inventory_item({}, product)
        self.assertEqual((app.sales_category.get(), app.sales_expense_account.get().split(" - ")[0]), ("Goods", "701100001"))
        app.new_sales_invoice(confirm=False); app.sales_category.set("Services"); app.sales_type_chosen()  # the user's choice stays
        app.apply_sales_inventory_item({}, product); self.assertEqual(app.sales_category.get(), "Services")

    def test_profit_and_loss_says_when_the_stock_is_not_in_the_books(self):
        app = self.open(); app.client.save_inventory_item({"sku": "STOCK-1", "name": "Stock", "unit": "pc"})
        app.client.save_stock_document({"doc_type": "receipt", "doc_date": app.fiscal_today(), "warehouse_id": "MAIN"}, [{"sku": "STOCK-1", "quantity": "2", "unit_cost": "5"}])
        app.select_main_tab(app.main_tab_pages[app._page_attributes.index("pnl_tab")]); app.load_profit_loss(); app.update()
        self.assertIn("Stock on hand", app.pnl_stock_notice.cget("text")); self.assertTrue(app.pnl_stock_notice.winfo_ismapped())

    def test_no_post_button_is_left(self):
        app = self.open(); found = []
        def walk(widget):
            for child in widget.winfo_children():
                if child.winfo_class() == "Button" and str(child.cget("text")).split(" ")[0] in ("Post", "Unpost", "Repost"): found.append(child.cget("text"))
                walk(child)
        for page in app.main_tab_pages: app.select_main_tab(page); app.update(); walk(page)
        self.assertEqual(found, [])


if __name__ == "__main__": unittest.main()
