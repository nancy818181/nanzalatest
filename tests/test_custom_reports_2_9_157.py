"""2.9.157: Custom reports - every option checked with figures worked out by hand (invented companies)."""
import json
import tempfile
import time
import unittest
from decimal import Decimal as D
from pathlib import Path
from unittest import mock

import nanza_paths  # noqa: F401
import custom_layout as engine
from database import Database
from nanza_delivery import custom_report_builder as builder
try: from tests import test_purchase_header_layout as layout
except ImportError: import test_purchase_header_layout as layout


def voucher(db, day, debit, credit, amount, currency="USD"):
    db.save_journal_voucher({"entry_date": day, "currency": currency, "description": "test"}, [{"account_code": debit, "debit": amount}, {"account_code": credit, "credit": amount}], 1)


def books(case, name):
    folder = tempfile.TemporaryDirectory(); case.addCleanup(folder.cleanup); db = Database(Path(folder.name) / name); db.initialize("Custom-report-2026!"); case.addCleanup(db.release)
    have = {a["code"] for a in db.list_accounts()}
    for code, title, kind in (("626340001", "Electricity", "expense"), ("626310001", "Rent", "expense"), ("701100001", "Sales", "income"), ("531", "Cash", "asset")):
        if code not in have: db.save_account({"code": code, "name_en": title, "type": kind}, 1)
    return db


class EngineTest(unittest.TestCase):
    def setUp(self):
        self.db = books(self, "2026.db"); self.old = books(self, "2025.db")
        for day, debit, credit, amount in (("2026-01-10", "531", "701100001", "1000"), ("2026-01-20", "626310001", "531", "300"), ("2026-02-10", "531", "701100001", "1500"),
                                           ("2026-02-20", "626310001", "531", "300"), ("2026-02-21", "626340001", "531", "50")): voucher(self.db, day, debit, credit, amount)
        voucher(self.old, "2025-12-15", "531", "701100001", "800"); voucher(self.old, "2025-01-15", "531", "701100001", "400")

    def run_report(self, **options):
        options = {"version": 2, "kind": "pnl", "date_from": "2026-02-01", "date_to": "2026-02-28", **options}
        return engine.build(self.db, options, previous_books={2025: self.old}.get)

    def cells(self, report): return [[str(v) for v in row] for row in report["rows"]]

    def test_grouping_subtotals_and_comparison_with_the_month_before(self):
        report = self.run_report(group_by=["group", "account"], subtotals=True, compare="previous_period")
        self.assertEqual([(r[0], r[2], *r[5:]) for r in self.cells(report)],
                         [("62", "626310001", "300.00", "300.00", "0.00", "0.00"), ("62", "626340001", "50.00", "0.00", "50.00", ""), ("Total - 62", "", "350.00", "300.00", "50.00", "16.70"),
                          ("70", "701100001", "1500.00", "1000.00", "500.00", "50.00"), ("Total - 70", "", "1500.00", "1000.00", "500.00", "50.00"),
                          ("NET RESULT (income - expenses)", "", "1150.00", "700.00", "450.00", "64.30")])

    def test_a_month_is_its_net_result(self):
        report = self.run_report(date_from="2026-01-01", group_by=["month"], sort_by="amount", descending=True)
        self.assertEqual(self.cells(report), [["2026-02", "USD", "1150.00"], ["2026-01", "USD", "700.00"], ["NET RESULT (income - expenses)", "USD", "1850.00"]])
        self.assertIn("Net (income - expenses)", report["headers"])

    def test_the_year_before_comes_from_its_own_books_and_a_missing_year_is_never_zero(self):
        january = {"date_from": "2026-01-01", "date_to": "2026-01-31", "accounts": ["7"]}
        self.assertEqual(self.cells(self.run_report(compare="previous_period", **january))[-1][3:], ["1000.00", "800.00", "200.00", "25.00"])
        self.assertEqual(self.cells(self.run_report(compare="previous_year", **january))[-1][3:], ["1000.00", "400.00", "600.00", "150.00"])
        alone = engine.build(self.db, {"version": 2, "kind": "pnl", "compare": "previous_year", **january})
        self.assertEqual(self.cells(alone)[-1][3:], ["1000.00", "", "", ""]); self.assertIn("not zero", alone["note"])

    def test_movement_has_its_opening_balance_and_short_account_codes(self):
        report = self.run_report(kind="movement", accounts=["53"])
        self.assertEqual(self.cells(report)[0], ["531", report["rows"][0][1], "USD", "700.00", "1500.00", "350.00", "1850.00"])
        self.assertEqual(self.run_report(kind="balance", accounts=["53"])["totals"], {"USD": D("1850.00")})  # 531 was left out of the old balance layout's total

    def test_accounts_by_beginning_and_by_range(self):
        for wanted, found in ((["6"], {"626310001", "626340001"}), (["6263.4"], {"626340001"}), (["601-62631"], {"626310001"}), (["7", "626340001"], {"701100001", "626340001"})):
            report = self.run_report(accounts=wanted); self.assertEqual({r["dimensions"][0] for r in report["records"] if r}, found, wanted)

    def test_pages_carry_the_same_rows_as_the_whole_report(self):
        options = {"version": 2, "kind": "movement", "date_from": "2026-01-01", "date_to": "2026-12-31", "group_by": ["account", "month"], "subtotals": True}
        whole = engine.build(self.db, options, everything=True); rows, offset, more = [], 0, True
        while more: page = engine.build(self.db, options, limit=2, offset=offset); rows += page["rows"]; offset = page["next_offset"]; more = page["has_more"]
        self.assertEqual(rows, whole["rows"]); self.assertGreater(len(rows), 6)

    def test_wrong_layouts_are_refused(self):
        for wrong in ({"kind": "sql"}, {"accounts": ["6; DROP"]}, {"group_by": ["invoice"]}, {"columns": ["total"]}, {"compare": "x"}, {"sort_by": "party"}, {"filters": {"branch": "1 OR 1"}},
                      {"currencies": ["native", "USD"]}, {"date_to": "2027-01-01"}, {"filters": {"warehouse": "1"}}):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError): self.run_report(**wrong)

    def test_sales_total_holds_invoices_without_lines_and_credit_notes(self):
        def invoice(number, amount, line=True, **more):
            self.db.create_manual_invoice({"kind": "sales", "party_name": "Client A", "invoice_number": number, "invoice_date": "2026-02-05", "currency": "USD", "status": "posted", **more},
                                          [{"description": "goods", "quantity": "2", "unit_price": amount, "vat_rate": "0"}], 1)
        invoice("S1", "100"); invoice("CN1", "10", doc_subtype="credit_note")
        with self.db.connect() as c:
            c.execute("INSERT INTO invoices(invoice_number,kind,invoice_date,currency,subtotal,vat,total,status,created_at) VALUES('S2','sale','2026-02-06','USD','50','0','50','posted','x')")
        report = builder.build_report(self.db, {"date_from": "2026-02-01", "date_to": "2026-02-28"})
        self.assertEqual([(r[1], str(r[-1])) for r in report["rows"]], [("CN1", "-20.00"), ("S1", "200.00"), ("S2", "50.00")]); self.assertEqual(report["totals"], {"USD": D("230.00")})


@unittest.skipUnless(layout.HAVE_DISPLAY, "needs a display for the program window")
class ScreenTest(unittest.TestCase):
    setUpClass = classmethod(layout.PurchaseHeaderLayoutTest.setUpClass.__func__)
    tearDownClass = classmethod(layout.PurchaseHeaderLayoutTest.tearDownClass.__func__)
    open = layout.PurchaseHeaderLayoutTest.open

    def wait(self, app, ready):
        end = time.time() + 10
        while time.time() < end:
            app.update(); time.sleep(.02)
            if ready(): return
        self.fail("the report did not come")

    def check(self, language):
        from desktop_workbench import CustomReportWindow
        app = self.open(language); year = app.current_fiscal_year; client = app.client
        for number, month, amount in (("A", "01", "1000"), ("B", "02", "1500")) if not client.invoices() else ():  # the two languages share one company
            client.create_manual_invoice({"kind": "sales", "party_name": "Client A", "invoice_number": f"{language}{number}", "invoice_date": f"15-{month}-{year}",
                "currency": "USD", "status": "posted"},
                                         [{"description": "goods", "quantity": "1", "unit_price": amount, "vat_rate": "0"}])
        window = CustomReportWindow(app); ready = lambda: window.result is not None and window.pending is None and window.account_matches; self.wait(app, ready)
        window.kind_shown.set(window.word("Profit and loss")); window.kind_picked(); window.period.set(window.word("February")); window.period_picked()
        window.compare.set(window.word("Previous period")); window.subtotals.set(True); self.wait(app, ready)
        self.assertEqual([str(v) for v in window.result["rows"][-1][-4:]], ["1500.00", "1000.00", "500.00", "50.00"])
        name = f"February {language}"
        with mock.patch("desktop_workbench.simpledialog.askstring", return_value=name): window.save_template(); self.wait(app, lambda: name in window.templates)
        window.kind_shown.set(window.word("Account movement")); window.kind_picked(); window.compare.set(window.word("No comparison")); self.wait(app, ready)
        self.assertEqual(window.result["number_columns"], 4)
        window.template.set(name); window.apply_template(); self.wait(app, ready)
        self.assertEqual((window.report_kind.get(), window.subtotals.get(), window.vars["date_from"].get()), ("pnl", True, f"01-02-{year}"))
        self.assertEqual([str(v) for v in window.result["rows"][-1][-4:]], ["1500.00", "1000.00", "500.00", "50.00"])
        with tempfile.TemporaryDirectory() as folder:
            for kind in ("xlsx", "pdf"):
                path = Path(folder) / f"r.{kind}"; window._wb_export_done = False
                with mock.patch("desktop_workbench.filedialog.asksaveasfilename", return_value=str(path)): window.export(kind); self.wait(app, lambda: window._wb_export_done)
                self.assertGreater(path.stat().st_size, 1000)
        window.destroy()

    def test_choose_save_reopen_and_export_in_english(self): self.check("en")
    def test_choose_save_reopen_and_export_in_arabic(self): self.check("ar")


if __name__ == "__main__": unittest.main()
