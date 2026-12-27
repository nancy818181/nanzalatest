"""2.9.157: Lebanese bills (invented figures): no VAT recovery on utilities, sure readings without the window, LBP rates the right way round."""
import tests_setup  # noqa: F401
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

import desktop_stage3_common as common
import invoice_amounts
import pdf_import
from database import Database
from invoice_classification import vat_not_recovered
try: from tests import test_purchase_header_layout as layout
except ImportError: import test_purchase_header_layout as layout

EDL = """ELECTRICITE DU LIBAN
www.edl.gov.lb
Nom de l'abonné CEDARS TRADING SARL
No. Facture 40558812
Date 15/10/2026
Tranche 1 100 8,970 897,000
TOTAL TRANCHES 300 5,740,800
Total 6,503,250
TVA 11% 715,358
Timbre 100,000
Total a payer L.L. 7,319,000
"""
OGERO = """OGERO - أوجيرو  هيئة
الفاتورة  رقم 2026109934
التاريخ 01/11/2026
البيان.ل .ل  المبلغ
شهري  هاتف  اشتراك 1,816,000
DSL انترنت  اشتراك 184,000
المجموع 2,000,000
%11 المضافة  القيمة  على  الضريبة 220,000
العام  المجموع 2,220,000
"""


def read(text):
    pdf_import.set_own_company("CEDARS TRADING SARL"); return pdf_import._parse_invoice_text(Path("x.pdf"), text)


class BillsTest(unittest.TestCase):
    def setUp(self): self.addCleanup(pdf_import.set_own_company)

    def test_electricity_bill(self):
        found = read(EDL)
        self.assertEqual((found["taxable_subtotal"], found["exempt_subtotal"], found["vat"], found["total"]), (6503250.0, 100392.0, 715358.0, 7319000.0))
        self.assertEqual((found["party_name"], found["expense_category"], found["suggested_account"]), ("Electricité du Liban (EDL)", "Electricity", "6263.4"))

    def test_telephone_bill_with_words_in_drawn_order(self):
        found = read(OGERO)
        self.assertEqual((found["invoice_number"], found["currency"], found["subtotal"], found["vat"], found["total"]), ("2026109934", "LBP", 2000000.0, 220000.0, 2220000.0))
        self.assertEqual((found["party_name"], found["expense_category"]), ("OGERO", "Telecom"))

    def test_what_article_30_covers(self):
        for text, category, day, expected in (
                ("Electricity", "Electricity", "2026-10-15", True), ("Electricity", "Electricity", "2026-02-09", False), ("Mobile line", "Telecom", "2026-03-01", True),
                ("Courier shipment", "Telecom", "2026-03-01", False), ("Unleaded 95 oct", "Vehicle fuel", "2026-03-01", True), ("Diesel 40 L", "Vehicle fuel", "2026-03-01", False),
                ("Eaux de Beyrouth", "Water", "2026-03-01", True), ("Mineral water gallon", "Water", "2026-03-01", False), ("Office rent", "Rent", "2026-03-01", False)):
            self.assertEqual(vat_not_recovered(text, category, day), expected, (text, day))

    def test_rows_of_a_scan(self):
        text = "Description Qty Unit Price Total\nMonthly fee | 31 12.00 36.00\nRoaming 11 22.181 22.18\nSubtotal 58.18"
        self.assertEqual([(r["description"], r["quantity"], r["unit_price"]) for r in invoice_amounts.scanned_rows(text, 58.18)], [("Monthly fee", 3.0, 12.0), ("Roaming", 1.0, 22.18)])
        self.assertEqual(invoice_amounts.scanned_rows(text, 60.0), [])

    def test_the_buyer_is_known_when_ocr_joins_the_words(self):
        pdf_import.set_own_company("CEDARS TRADING SARL"); self.assertTrue(pdf_import._looks_own("CEDARSTRADINGSARL")); self.assertFalse(pdf_import._looks_own("CEDAR INSURANCE SAL"))


class RateTest(unittest.TestCase):
    def test_a_rate_typed_upside_down(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup)
        db = Database(Path(folder.name) / "r.db"); db.initialize("secret12345"); self.addCleanup(db.release)
        with db.connect() as c:
            c.execute("DELETE FROM exchange_rates"); c.execute("INSERT INTO exchange_rates(rate_date,from_currency,to_currency,rate,created_at) VALUES('31-12-2025','LBP','USD','89500','x')")
        self.assertEqual(db._converted_amount(100000000, "LBP", "USD", "2025-12-31").quantize(Decimal("0.01")), Decimal("1117.32"))
        self.assertEqual(db._converted_amount(100, "USD", "LBP", "2025-12-31"), 8950000)
        db.save_exchange_rate({"rate_date": "01-01-2026", "from_currency": "LBP", "to_currency": "USD", "rate": 90000}, 1)
        self.assertEqual([(r["from_currency"], r["to_currency"], r["rate"]) for r in db.list_exchange_rates(refresh=False)], [("USD", "LBP", 90000.0), ("USD", "LBP", 89500.0)])


@unittest.skipUnless(layout.HAVE_DISPLAY, "needs a display for the program window")
class ScreenTest(unittest.TestCase):
    setUpClass = classmethod(layout.PurchaseHeaderLayoutTest.setUpClass.__func__)
    tearDownClass = classmethod(layout.PurchaseHeaderLayoutTest.tearDownClass.__func__)
    open = layout.PurchaseHeaderLayoutTest.open

    def setUp(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup); self.path = Path(folder.name) / "bill.pdf"
        from pypdf import PdfWriter
        writer = PdfWriter(); writer.add_blank_page(width=300, height=400); writer.write(str(self.path)); self.addCleanup(pdf_import.set_own_company)
        patch = mock.patch("desktop_layout._settings_file", return_value=Path(folder.name) / "layout.json"); patch.start(); self.addCleanup(patch.stop)

    def test_window_only_when_the_reading_is_not_sure(self):
        app = self.open(); sure = read(OGERO)
        self.assertIn("Save", common.direct_reading(app, self.path, sure)["read_note"])
        for change in ({"ocr_used": True}, {"total": 2220100.0}, {"invoice_number": ""}, {"vat": None}, {"inferred": ["vat"]}, {"review_warnings": ["Could not reliably read total"]}):
            self.assertIsNone(common.direct_reading(app, self.path, {**sure, **change}), change)
        self.assertIsNone(common.direct_reading(app, Path("photo.jpg"), sure))

    def test_telephone_bill_goes_to_the_entry_without_recovery_and_the_next_one_starts_clean(self):
        app = self.open(); form = app.expense_form; app.new_expense(); app.fill_expense_from_reading(str(self.path), read(OGERO))
        self.assertEqual(common.PURCHASE_USES[form["use"].get()], "utilities"); self.assertTrue(form["vars"]["account"].get().startswith("626150000"))
        app.new_expense(); self.assertEqual(common.PURCHASE_USES[form["use"].get()], "mixed")

    def test_typed_by_hand_it_is_asked_once(self):
        app = self.open(); form = app.expense_form; app.new_expense()
        for answer, going, use in ((None, False, "mixed"), (False, True, "mixed"), (True, True, "utilities")):
            form["utilities_answer"] = None; form["use"].set("Mixed (partial deduction)")
            with mock.patch("desktop_stage3_common.messagebox.askyesnocancel", return_value=answer) as asked:
                self.assertEqual(common.ask_utilities_use(app, form, "626340000 - Electricity", 11.0, "15-10-2026"), going)
                self.assertEqual(common.PURCHASE_USES[form["use"].get()], use)
                if answer is not None: common.ask_utilities_use(app, form, "626340000", 11.0, "15-10-2026"); self.assertEqual(asked.call_count, 1)
        form["use"].set("Mixed (partial deduction)"); form["utilities_answer"] = None
        with mock.patch("desktop_stage3_common.messagebox.askyesnocancel", side_effect=AssertionError):
            self.assertTrue(common.ask_utilities_use(app, form, "626340000", 11.0, "15-10-2025")); self.assertTrue(common.ask_utilities_use(app, form, "626310000", 11.0, "15-10-2026"))


if __name__ == "__main__": unittest.main()
