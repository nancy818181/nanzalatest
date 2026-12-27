"""2.9.157: rules found with 158 invented bills in English, French and Arabic (text, scan, photo, turned page). Here their texts only."""
import tests_setup  # noqa: F401
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import invoice_text
import pdf_import
try: from tests import test_purchase_header_layout as layout
except ImportError: import test_purchase_header_layout as layout


def read(text):
    pdf_import.set_own_company("CEDARS TRADING SARL", tax_numbers=["3885171-601"]); return pdf_import._parse_invoice_text(Path("x.pdf"), text)


FRENCH = """FACTURE
N° Facture: INV-6368
Date: 01/09/2026
Devise: USD
Etude Khalil et Associes
No. MOF: 3903638-601
Client: CEDARS TRADING SARL
No. MOF: 3885171-601
Designation Qte Prix Unitaire Montant
Honoraires consultation juridique 6 100.00 600.00
Total avant remise 600.00
Remise -50.00
Total HT 550.00
TVA 11% 60.50
Net a payer 610.50050
"""
ARABIC_SCAN = """مكتب المحامي خليل
الرقم المالي: 601-452646 تورة
783/2026 \u200fرقم الفاتورة:\u200e CEDARS TRADING SARL \u200fالسادة:\u200e
14/01/2026 \u200fالتاريخ:\u200e
USD \u200fالعملة:\u200e
البيان الكمية سعر الوحدة المبلغ
أتعاب استشارة قانونية 11 84.78 932.58
المجموع 932.58
الضريبة على القيمة المضافة
%11 10258
1,035.16

المجموع العام USD
"""


class TextTest(unittest.TestCase):
    def setUp(self): self.addCleanup(pdf_import.set_own_company)

    def test_french_bill_with_a_discount(self):
        found = read(FRENCH)
        self.assertEqual([found[k] for k in ("party_name", "party_tax_number", "invoice_number", "invoice_date", "currency", "subtotal", "vat", "total", "suggested_account")],
                         ["Etude Khalil et Associes", "3903638-601", "INV-6368", "01-09-2026", "USD", 550.0, 60.5, 610.5, "6265.3"])

    def test_arabic_scan_with_values_before_their_labels(self):
        found = read(ARABIC_SCAN)
        self.assertEqual([found[k] for k in ("party_name", "party_tax_number", "invoice_number", "invoice_date", "currency", "subtotal", "vat", "total", "suggested_account")],
                         ["مكتب المحامي خليل", "452646-601", "783/2026", "14-01-2026", "USD", 932.58, 102.58, 1035.16, "6265.3"])

    def test_the_supplier_beside_the_invoice_number(self):
        for line in ("Invoice No: INV-71 Pencil House SARL", "Inv. No: 85056 Pencil House SARL", "INV-71 Pencil House SARL"):
            self.assertEqual(read(line + "\nDate: 02/03/2026\nTotal 10.00 USD\n")["party_name"], "Pencil House SARL", line)
        self.assertEqual(read("Inv. No: 85056\nDate: 02/03/2026\nTotal 10.00 USD\n")["invoice_number"], "85056")
        self.assertEqual(invoice_text.arabic_name("العقارية ش.م.م       المرفأ       شركة\n", lambda _t: False), "شركة المرفأ العقارية ش.م.م")

    def test_a_row_with_two_amounts_in_lbp_side_by_side(self):
        rows = pdf_import._line_items("Hinge 4 inch 5 6 25,029,000 150,174,000\nGalvanized pipe 2 inch 4 7 11,124,000 77,868,000")
        self.assertEqual([(r["description"], r["quantity"], r["unit_price"], r["total"]) for r in rows],
                         [("Hinge 4 inch 5", 6.0, 25029000.0, 150174000.0), ("Galvanized pipe 2 inch 4", 7.0, 11124000.0, 77868000.0)])

    def test_devise_is_not_a_quotation(self):
        import invoice_intake
        self.assertEqual([invoice_intake.document_kind(t) for t in ("FACTURE Devise: USD", "DEVIS No 12", "Avoir No 3 facture 12")], ["invoice", "quotation", "credit_note"])

    def test_amounts_that_do_not_agree_are_never_presented_as_sure(self):
        found = read(FRENCH.replace("60.50\n", "90.50\n"))
        import invoice_amounts
        self.assertTrue(found["inferred"] or not invoice_amounts.adds_up(found) or found["review_warnings"])


@unittest.skipUnless(layout.HAVE_DISPLAY, "needs a display for the program window")
class LearningTest(unittest.TestCase):
    setUpClass = classmethod(layout.PurchaseHeaderLayoutTest.setUpClass.__func__)
    tearDownClass = classmethod(layout.PurchaseHeaderLayoutTest.tearDownClass.__func__)
    open = layout.PurchaseHeaderLayoutTest.open

    def test_a_corrected_account_is_used_for_the_next_bill_of_the_supplier(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup); self.addCleanup(pdf_import.set_own_company)
        from pypdf import PdfWriter
        path = Path(folder.name) / "bill.pdf"; writer = PdfWriter(); writer.add_blank_page(width=300, height=400); writer.write(str(path))
        patch = mock.patch("desktop_layout._settings_file", return_value=Path(folder.name) / "layout.json"); patch.start(); self.addCleanup(patch.stop)
        app = self.open(); form = app.expense_form; year = app.current_fiscal_year
        def bill(number): return read(FRENCH.replace("INV-6368", number).replace("2026",
            str(year)).replace("Total avant remise 600.00\nRemise -50.00\nTotal HT 550.00\nTVA 11% 60.50\nNet a payer 610.50050",
                                         "Total HT 600.00\nTVA 11% 66.00\nNet a payer 666.00"))
        with mock.patch("desktop_expenses.messagebox") as box, mock.patch("desktop_stage3_common.messagebox"):
            box.askyesno.return_value = True; box.askyesnocancel.return_value = True
            app.new_expense(); app.fill_expense_from_reading(str(path), bill("A-101")); self.assertTrue(form["vars"]["account"].get().startswith("626530000"))
            form["vars"]["account"].set("626920000 - Subscriptions to unions"); app.save_expense(); self.assertEqual(len(app.client.expenses()), 1, box.mock_calls)
            app.new_expense(); app.fill_expense_from_reading(str(path), bill("A-102")); self.assertTrue(form["vars"]["account"].get().startswith("626920000"), form["vars"]["account"].get())
            asked = []; app.client.confirm_duplicate = lambda text: asked.append(text) or False  # the same bill again
            app.new_expense(); app.fill_expense_from_reading(str(path), bill("A-101")); app.save_expense()
            self.assertEqual(len(app.client.expenses()), 1); self.assertTrue(asked or box.askyesno.called or box.showerror.called)


if __name__ == "__main__": unittest.main()
