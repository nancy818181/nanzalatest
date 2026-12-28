"""2.9.151: CFO reports, automatic VAT / year closing, automatic bank reconciliation, searchable help."""
import tests_setup  # noqa: F401
import tempfile
import time
import unittest
from decimal import Decimal
from pathlib import Path

import bank_rec
import cfo_reports as cfo
import vat_ledgers
import vat_return
import year_end
from database import Database

try: from tests import test_purchase_header_layout as layout
except ImportError: import test_purchase_header_layout as layout

Y = 2025


class Books(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup)
        self.db = Database(Path(folder.name) / "b.db"); self.db.initialize("secret12345"); self.addCleanup(self.db.release)

    def jv(self, date, debit, credit, amount, text="x", currency="USD", reference=""):
        return self.db.save_journal_voucher({"entry_date": date, "description": text, "currency": currency, "voucher_type": "01"},
            [{"account_code": debit, "line_currency": currency, "side": "D", "amount": str(amount), "description": text, "reference": reference},
             {"account_code": credit, "line_currency": currency, "side": "C", "amount": str(amount), "description": text, "reference": reference}], 1)["voucher"]

    def invoice(self, kind, party, number, date, amount, currency="USD"):
        return self.db.create_manual_invoice({"kind": kind, "party_name": party, "invoice_number": number, "invoice_date": date, "currency": currency, "status": "posted"},
                                             [{"description": "g", "quantity": "1", "unit_price": str(amount), "vat_rate": "11"}], 1)

    def report(self, name, **options): return cfo.build(self.db, name, {"year": Y, "currency": "USD", **options})

    @staticmethod
    def row(section, name): return next(r for r in section["rows"] if name in r[:2])


class CfoReportsTest(Books):
    def test_budget_performance_agrees_with_the_ledger_and_the_budget(self):
        for month in (1, 2, 3): self.jv(f"10-{month:02d}-{Y}", "531", "713", 1000 * month); self.jv(f"12-{month:02d}-{Y}", "6011", "531", 400)
        self.db.save_budget({"year": Y, "currency": "USD", "lines": [{"account_code": "713", "annual": 24000}, {"account_code": "6011", "annual": 3600}]}, 1)
        result = self.report("budget", month=3); table = result["sections"][0]
        revenue = self.row(table, "Revenue"); net = self.row(table, "NET PROFIT")
        self.assertEqual(revenue[1:4], [3000.0, 2000.0, 1000.0]); self.assertEqual(revenue[5:8], [6000.0, 6000.0, 0.0])
        self.assertEqual(revenue[9:12], [24000.0, 24000.0, 0.0])  # 6,000 actual + 9 months of 2,000
        profit = {r["type"]: r["amount"] for r in self.db.profit_and_loss_converted(f"{Y}-01-01", f"{Y}-03-31", "USD")}
        self.assertEqual(net[5], round(profit["income"] - profit["expense"], 2))
        cost = next(r for s in result["sections"] if s.get("short") == "Year to date" for r in s["rows"] if r[0] == "Cost of sales"); self.assertEqual(cost[-1], "Unfavourable")
        average = self.report("budget", month=3, forecast="average"); self.assertEqual(self.row(average["sections"][0], "Revenue")[9], 24000.0)

    def test_without_a_budget_nothing_is_invented(self):
        self.jv(f"10-01-{Y}", "531", "713", 500); result = self.report("budget", month=2)
        self.assertEqual(self.row(result["sections"][0], "Revenue")[2], ""); self.assertTrue(any("No company budget" in m for m in result["meta"]))
        with self.assertRaises(ValueError): cfo.build(self.db, "budget", {"year": Y - 3, "currency": "USD"})

    def test_cash_flow_statement_ends_on_the_ledger_balance(self):
        self.jv(f"02-01-{Y}", "531", "101", 10000); self.jv(f"05-01-{Y}", "531", "411", 3000); self.jv(f"06-02-{Y}", "401", "531", 1200)
        self.jv(f"07-02-{Y}", "6311", "531", 700); self.jv(f"08-02-{Y}", "2261", "531", 2500); self.jv(f"09-02-{Y}", "6263.1", "531", 89500 * 10, currency="LBP")
        table = self.report("cash_flow", month=2)["sections"][0]; rows = {r[0]: r[1:] for r in table["rows"]}
        self.assertEqual(rows["Capital, partners and loans"][0], 10000.0); self.assertEqual(rows["Received from customers"][0], 3000.0)
        self.assertEqual((rows["Paid to suppliers"][1], rows["Salaries and NSSF"][1], rows["Fixed assets bought / sold"][1]), (-1200.0, -700.0, -2500.0))
        ledger = sum(r["balance"] for r in self.db.balance_sheet_converted(f"{Y}-02-28", "USD") if str(r["code"]).startswith("53"))
        self.assertAlmostEqual(rows["CLOSING CASH AND BANKS"][1], ledger, 2)
        self.assertAlmostEqual(rows["OPENING CASH AND BANKS"][1] + rows["NET CHANGE IN CASH"][1], rows["CLOSING CASH AND BANKS"][1], 2)

    def test_forecast_uses_the_budget_then_the_average_and_the_plan(self):
        for month in range(1, 13): self.jv(f"10-{month:02d}-{Y}", "531", "713", 1000); self.jv(f"12-{month:02d}-{Y}", "6311", "531", 300)
        self.db.save_budget({"year": Y + 1, "currency": "USD", "lines": [{"account_code": "713", "annual": 24000}]}, 1)
        result = self.report("forecast", month=12, tax=0, plan={"investments": [0, 500]}); months = result["months"]
        self.assertEqual({m["basis"] for m in months}, {"Budget"}); self.assertEqual(months[0]["closing"], 8400 + 2000); self.assertEqual(months[1]["closing"], 8400 + 4000 - 500)
        mid = self.report("forecast", month=6, tax=0)["months"]; self.assertEqual([m["basis"] for m in mid][5:7], ["Average", "Budget"]); self.assertEqual(mid[0]["net"], 700)
        self.assertLess(result["scenarios"]["Pessimistic"][-1]["closing"], result["scenarios"]["Optimistic"][-1]["closing"])

    def test_top_parties_ht_plus_vat_in_both_currencies(self):
        self.invoice("sales", "Client A", "S1", f"10-01-{Y}", 1000)
        self.invoice("sales", "Client B", "S2", f"11-01-{Y}", 89500000, "LBP"); self.invoice("purchases", "Supplier", "P1", f"12-01-{Y}", 50)
        result = self.report("top_parties", date_from=f"01-01-{Y}", date_to=f"31-12-{Y}", top=1); clients, suppliers = result["sections"]
        for section in (clients, suppliers):
            for row in section["rows"]:
                self.assertEqual(row[3] + row[4], row[5]); self.assertEqual(row[6] + row[7], row[8])
        self.assertEqual([r[1] for r in clients["rows"]][-2:], ["Others (1)", "TOTAL"]); self.assertEqual(self.row(clients, "TOTAL")[3], sum(r[3] for r in clients["rows"][:-1]))
        import business_reports
        same = business_reports.build(self.db, "top_clients", {"date_from": f"01-01-{Y}", "date_to": f"31-12-{Y}", "basis": "USD"})["sections"][0]["rows"][-1]
        self.assertEqual(list(self.row(clients, "TOTAL")[3:6]), list(same[3:6]))
        self.assertEqual(self.row(suppliers, "Supplier")[3:6], [Decimal("50.00"), Decimal("5.50"), Decimal("55.50")])

    def test_summary_says_what_is_wrong(self):
        self.jv(f"10-01-{Y}", "531", "713", 100); self.jv(f"12-01-{Y}", "6311", "531", 900); result = self.report("summary", month=1)
        self.assertTrue(any("loss of 800.00 USD" in a for a in result["alerts"])); self.assertTrue(any("negative" in a for a in result["alerts"])); self.assertEqual(len(result["tiles"]), 6)


class ClosingTest(Books):
    def test_the_vat_closes_in_one_step_and_only_once(self):
        self.invoice("sales", "Client A", "S1", f"10-01-{Y}", 1000); self.invoice("purchases", "Supplier", "P1", f"12-01-{Y}", 400)
        self.assertEqual(vat_return.open_quarters(self.db, Y), [1]); first = vat_return.close_quarter(self.db, Y, 1, 1)
        again = vat_return.close_quarter(self.db, Y, 1, 1); self.assertEqual(first["settlement"]["voucher"], again["settlement"]["voucher"])
        self.assertEqual(vat_return.open_quarters(self.db, Y), [])
        left = {r["code"]: r["signed"]["LBP"] for r in __import__("ledger_reports")._load_lines(self.db, {"posting_status": "posted"}) if vat_return.vat_account_role(r["code"])}
        totals = {}
        for r in __import__("ledger_reports")._load_lines(self.db, {"posting_status": "posted"}):
            if r["code"] in left: totals[r["code"]] = totals.get(r["code"], 0) + r["signed"]["LBP"]
        self.assertTrue(all(abs(v) < 1 for v in totals.values()), totals)

    def test_automatic_only_when_chosen(self):
        self.invoice("sales", "Client A", "S1", f"10-01-{Y}", 1000)
        self.assertEqual(vat_return.close_open_quarters(self.db, Y, 1), [])
        vat_ledgers.save_settings(self.db, {"auto_close": True}); self.assertEqual([c["quarter"] for c in vat_return.close_open_quarters(self.db, Y, 1)], [1])

    def test_result_account_chosen_by_the_company(self):
        import accounting_setup
        self.db.save_account({"code": "120000001", "name_en": "Result carried", "type": "equity"}, 1)
        accounting_setup.save_setup(self.db, {"defaults": {"result_profit": "120000001"}}, 1); self.jv(f"10-01-{Y}", "531", "713", 100)
        self.assertEqual(year_end.closing_preview(self.db, Y)["USD"]["lines"][-1][0], "120000001")
        with self.assertRaises(ValueError): accounting_setup.save_setup(self.db, {"defaults": {"result_profit": "531"}}, 1)

    def test_opening_that_is_no_longer_current_is_found(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup)
        new = Database(Path(folder.name) / "n.db"); new.initialize("secret12345"); self.addCleanup(new.release)
        self.jv(f"10-01-{Y}", "531", "713", 100); self.assertEqual(year_end.opening_differences(self.db, new, Y + 1), [])
        year_end.post_opening(self.db, new, Y + 1, 1); self.assertEqual(year_end.opening_differences(self.db, new, Y + 1), [])
        self.jv(f"11-01-{Y}", "531", "713", 50); found = year_end.opening_differences(self.db, new, Y + 1)
        self.assertEqual({(d["account"], d["opening"], d["balance"]) for d in found}, {("531", 100.0, 150.0), ("138", -100.0, -150.0)})


class BankTest(Books):
    def lines(self, *rows):
        bank_rec.add_statement_lines(self.db, "512", "USD", [{"date": d, "description": t, "reference": r, "amount": a} for d, t, r, a in rows], 1)

    def run_auto(self): return bank_rec.auto_reconcile(self.db, "512", "USD", f"{Y}-03-01", f"{Y}-03-31", 1)

    def test_number_amount_and_several_lines(self):
        self.jv(f"05-01-{Y}", "401", "512", 750, "Cheque 004512 Supplier"); self.jv(f"10-03-{Y}", "512", "411", 300, "Client A"); self.jv(f"10-03-{Y}", "401", "512", 300, "Supplier B")
        self.jv(f"14-03-{Y}", "512", "411", 120, "Receipt C"); self.jv(f"15-03-{Y}", "512", "411", 80.5, "Receipt D")
        self.lines((f"02-03-{Y}", "CHQ 4512", "", "-750"), (f"11-03-{Y}", "TRANSFER", "", "300"), (f"16-03-{Y}", "CASH DEPOSIT", "", "200.50"), (f"20-03-{Y}", "TRF UNKNOWN", "", "999"))
        result = self.run_auto(); self.assertEqual(result["methods"], {"number": 1, "amount": 1, "several": 1}); self.assertEqual([l["description"] for l in result["left"]], ["TRF UNKNOWN"])
        self.assertEqual(self.run_auto()["matched"], 0)  # a second time changes nothing

    def test_two_possible_groups_are_left_to_the_user(self):
        for amount in (50, 50, 60, 40): self.jv(f"10-03-{Y}", "512", "411", amount)
        self.lines((f"10-03-{Y}", "DEPOSIT", "", "100")); self.assertEqual(self.run_auto()["matched"], 0)

    def test_a_draft_is_not_in_the_books(self):
        self.db.save_journal_voucher({"entry_date": f"10-03-{Y}", "description": "x", "currency": "USD", "voucher_type": "01"},
            [{"account_code": "512", "line_currency": "USD", "side": "D", "amount": "70"}, {"account_code": "411", "line_currency": "USD", "side": "C", "amount": "70"}], 1, defer_posting=True)
        self.assertEqual(bank_rec.book_lines(self.db, "512", "USD", f"{Y}-01-01", f"{Y}-12-31"), [])

    def test_charges_are_proposed_and_a_taught_line_is_booked(self):
        self.lines((f"03-03-{Y}", "COMM. SWIFT 88123", "", "-12"), (f"04-03-{Y}", "HOSTING FEE ABC 03/25", "", "-20"), (f"05-03-{Y}", "TRANSFER X", "", "-5"))
        result = self.run_auto(); self.assertEqual(result["booked"], []); self.assertEqual({l["description"]: l["account"] for l in result["left"]}["COMM. SWIFT 88123"], "673900000")
        bank_rec.save_rule(self.db, "HOSTING FEE ABC 02/25", "-20", "6263.1", 1); bank_rec.save_rule(self.db, "TRANSFER", "-1", "6263.1", 1)
        result = self.run_auto(); self.assertEqual([b["account"] for b in result["booked"]], ["6263.1"])
        self.assertIn("TRANSFER X", [l["description"] for l in result["left"]])  # one common word is not enough


@unittest.skipUnless(layout.HAVE_DISPLAY, "needs a display for the program window")
class ScreensTest(unittest.TestCase):
    setUpClass = classmethod(layout.PurchaseHeaderLayoutTest.setUpClass.__func__)
    tearDownClass = classmethod(layout.PurchaseHeaderLayoutTest.tearDownClass.__func__)
    open = layout.PurchaseHeaderLayoutTest.open

    def wait(self, app, until, seconds=15):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.update(); time.sleep(.02)
            if until(): return True
        return False

    def test_reports_are_ready_when_their_tab_is_opened(self):
        app = self.open(); year = app.current_fiscal_year
        app.client.save_journal_voucher({"entry_date": f"11-01-{year}", "description": "sale", "currency": "USD", "voucher_type": "01"},
            [{"account_code": "531", "line_currency": "USD", "side": "D", "amount": "500"}, {"account_code": "713", "line_currency": "USD", "side": "C", "amount": "500"}])
        app.select_main_tab(app.main_tab_container(app.reports_tab))
        self.assertTrue(self.wait(app, lambda: app.cfo["summary"]["result"]), self.messages)
        for key in ("top_parties", "budget", "cash_flow", "forecast"):
            app.financial_notebook.select(app.cfo[key]["page"]); self.assertTrue(self.wait(app, lambda: app.cfo[key]["result"]), key); app.update()
            tree = app.cfo[key]["viewer"]; self.assertIn("headings", str(tree.cget("show"))); self.assertTrue(tree.get_children())
        from desktop_final import show_book
        book = app.cfo["budget"]["viewer"]; before = [str(book.item(i, "values")) for i in book.get_children()]
        show_book(book, app.cfo["budget"]["result"]["sections"], 1); self.assertNotEqual(before, [str(book.item(i, "values")) for i in book.get_children()])
        self.assertFalse([m for m in self.messages if m[0] == "showerror"], self.messages)

    def test_help_finds_and_opens_the_bank_reconciliation(self):
        import desktop_help
        for text in ("bank", "wayn l bank reconciliation", "reconcilation", "تسوية"): self.assertEqual(desktop_help.search(text)[0][0], "Bank reconciliation", text)
        self.assertEqual(desktop_help.search("zzzz"), []); app = self.open(); window = app.open_help(); app.update(); window._help["text"].set("bank"); app.update()
        self.assertIn("Payment & Receipt", window._help["where"].cget("text")); window._help["take"](); app.update()
        notebooks = [w for w in self.widgets(app.main_tab_container(app.transactions_tab)) if w.winfo_class() == "TNotebook"]
        self.assertTrue(any(n.tab(n.select(), "text") == "Bank Reconciliation" for n in notebooks))

    def widgets(self, parent):
        for child in parent.winfo_children(): yield child; yield from self.widgets(child)

    def test_only_one_menu_item_is_lit_when_windows_forgets_the_leave_event(self):
        import desktop_layout
        app = self.open(); first, second = [b for b in app.tab_buttons if b.cget("bg") == desktop_layout.MENU_BG][:2]
        first.event_generate("<Enter>"); second.event_generate("<Enter>"); app.update()
        self.assertEqual((first.cget("bg"), second.cget("bg")), (desktop_layout.MENU_BG, desktop_layout.MENU_HOVER))


if __name__ == "__main__":
    unittest.main()
