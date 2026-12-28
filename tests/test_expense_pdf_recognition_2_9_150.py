"""2.9.150: a PDF uploaded in Expenses finds its expense: everyday Lebanese expenses, known issuers, Arabic, and an honest
"not certain" when two expenses are possible."""
import tests_setup  # noqa: F401
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pdf_import

try:
    from tests import test_purchase_header_layout as layout
except ImportError:
    import test_purchase_header_layout as layout

DOCUMENTS = {
    "ogero": (("OGERO TELECOM", "Invoice No: 55871", "Date: 05/03/2026", "Fixed line and internet", "Subtotal: 40.00 USD", "VAT 11%: 4.40 USD", "Total: 44.40 USD"), "626150000"),
    "fuel": (("Medco Station Hazmieh", "Receipt No: 991", "Date: 07/03/2026", "Gasoline 95 oct 40 L", "Total: 45.00 USD"), "626120001"),
    "restaurant": (("Al Balad Restaurant SARL", "Invoice No: 71", "Date: 09/03/2026", "Business lunch", "Total: 222.00 USD"), "626410000"),
    "courier": (("DHL Express Lebanon", "Invoice No: BEY1", "Date: 12/03/2026", "Shipping documents to Paris", "Total: 60.00 USD"), "626150000"),
    "cleaning": (("Clean Co SARL", "Invoice No: 12", "Date: 12/03/2026", "Monthly office cleaning", "Total: 111.00 USD"), "626350000"),
    "municipality": (("Municipality of Beirut", "Receipt No: 3", "Date: 01/03/2026", "Municipal tax 2026", "Total: 300.00 USD"), "642000000"),
    "two expenses": (("ABC Services", "Invoice No: 4", "Date: 01/03/2026", "Water delivery", "Office rent", "Total: 300.00 USD"), ""),
    "unknown": (("XYZ Trading", "Invoice No: 3", "Date: 01/03/2026", "Spare parts", "Total: 300.00 USD"), ""),
}


def make_pdf(folder, name, lines):
    from reportlab.pdfgen import canvas
    path = Path(folder) / f"{name}.pdf"; page = canvas.Canvas(str(path)); y = 800
    for line in lines: page.drawString(50, y, line); y -= 24
    page.save(); return str(path)


class ExpenseRecognitionTest(unittest.TestCase):
    def test_everyday_expenses(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, (lines, account) in DOCUMENTS.items():
                with self.subTest(document=name):
                    self.assertEqual(pdf_import.read_invoice_pdf(make_pdf(folder, name.replace(" ", "_"), lines))["suggested_account_9"], account)

    def test_a_year_is_not_the_vat(self):
        read = pdf_import._parse_invoice_text("bill.pdf", "\n".join(DOCUMENTS["municipality"][0]))
        self.assertEqual((read["vat"], read["total"]), (None, 300.0))

    def test_arabic_in_drawn_order_is_read_whole(self):
        lines = ("مؤسسة النور", "فاتورة رقم: 15", "التاريخ: 05/03/2026", "اشتراك مولد كهرباء شهر آذار", "المجموع: 150.00 USD")
        import re
        drawn = [re.sub(r"[0-9A-Za-z.,/]+", lambda m: m.group(0)[::-1], line[::-1]) for line in lines]
        for text in (lines, drawn):
            read = pdf_import._parse_invoice_text("bill.pdf", "\n".join(text))
            self.assertIn("اشتراك مولد كهرباء", read["text"]); self.assertEqual(read["suggested_account_9"], "626340000")


@unittest.skipUnless(layout.HAVE_DISPLAY, "needs a display for the program window")
class ExpenseScreenTest(unittest.TestCase):
    setUpClass = classmethod(layout.PurchaseHeaderLayoutTest.setUpClass.__func__)
    tearDownClass = classmethod(layout.PurchaseHeaderLayoutTest.tearDownClass.__func__)
    open = layout.PurchaseHeaderLayoutTest.open

    def test_each_document_brings_its_own_account(self):
        app = self.open(); app.purchase_notebook.select(3); app.update()
        from desktop_invoice_intake import annotate  # what the review window does to the reading; the window itself waits for the user
        review = mock.patch("desktop_stage3_common.review_handwriting", side_effect=lambda window, _path, data, force=False,direct=False: annotate(window, data))
        review.start(); self.addCleanup(review.stop)
        with tempfile.TemporaryDirectory() as folder:
            form = app.expense_form
            for name, account, note in (("fuel", "626120001", "Vehicle fuel"), ("two expenses", "", "Expense not certain"), ("restaurant", "626410000", "Entertainment"), ("unknown", "", "not recognised")):
                app.new_expense(); path = make_pdf(folder, name.replace(" ", "_"), DOCUMENTS[name][0])
                app.fill_expense_from_reading(path, pdf_import.read_invoice_pdf(path)); app.update()
                self.assertEqual(form["vars"]["account"].get().split(" - ")[0], account, name)
                self.assertIn(note, form["pdf_label"].cget("text"))
        self.assertFalse([m for m in self.messages if m[0] == "showerror"], self.messages)


if __name__ == "__main__": unittest.main()
