"""2.9.156: item rows, the supplier's MOF number, the supplier created by Save, and a closed document that comes back.
Invented companies and figures."""
import tests_setup  # noqa: F401
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import invoice_amounts
import pdf_import
try: from tests import test_purchase_header_layout as layout
except ImportError: import test_purchase_header_layout as layout

INVOICE = """NORTHLINE S.A.R.L
Tel:+ 961 1 000 000
MOF No.: 1234567-601
                INVOICE
 Acct. No :  C-000001    MOF No. :  7654321                   No         :      00417
 Name     :  CEDARS TRADING SARL                              Date       :      14/11/24
                                                              Currency   :      USD
 Barcode        Description                      Qty        Price     Disc      Total
 2410000001     WOOD PALLET 120*80CM GRADE A     200  PC     5.00      0.00     1,110.00
                                                LL                 USD
 Gross Value                          89,500,000.00           1,000.00
 Total                                89,500,000.00           1,000.00
 VAT (11%)                             9,845,000.00             110.00
 Net Due                              99,345,000.00           1,110.00
"""


class ReadingTest(unittest.TestCase):
    def setUp(self): self.addCleanup(pdf_import.set_own_company)

    def read(self, text, company="CEDARSE TRADING SARL", own=()):
        pdf_import.set_own_company(company, tax_numbers=own); return pdf_import._parse_invoice_text(Path("x.pdf"), text)

    def test_row_with_unit_discount_and_total_with_vat(self):
        for text in (INVOICE, INVOICE.replace("200  PC", "     PC")):  # the quantity of some PDFs is not in their text
            row, = self.read(text)["items"]
            self.assertEqual((row["description"], row["quantity"], row["unit_price"], row["total"]), ("WOOD PALLET 120*80CM GRADE A", 200.0, 5.0, 1000.0))

    def test_rows_that_do_not_make_the_invoice_are_not_used(self):
        self.assertEqual(self.read(INVOICE.replace("200  PC     5.00", "200  PC     5.50"))["items"], [])
        self.assertEqual(invoice_amounts.unit_rows("2410000001 WOOD PALLET 200 PC 5.00 0.00 1,110.00", 900), [])

    def test_mof_number_of_the_supplier_never_the_buyer(self):
        for own in ((), ("7654321-601",)):
            self.assertEqual(self.read(INVOICE, own=own)["party_tax_number"], "1234567-601")
        without = INVOICE.replace("MOF No.: 1234567-601\n", "")
        for own in ((), ("7654321-601",)): self.assertNotIn("party_tax_number", self.read(without, own=own))
        footer = without + "\nwww.northline.test   VAT N° 1234567/601"
        self.assertEqual(self.read(footer, own=("7654321",))["party_tax_number"], "1234567-601")
        self.assertNotIn("party_tax_number", self.read(footer + "\nVAT: 2222222-601", own=("7654321",)))  # two left: none is chosen


@unittest.skipUnless(layout.HAVE_DISPLAY, "needs a display for the program window")
class SupplierTest(unittest.TestCase):
    setUpClass = classmethod(layout.PurchaseHeaderLayoutTest.setUpClass.__func__)
    tearDownClass = classmethod(layout.PurchaseHeaderLayoutTest.tearDownClass.__func__)
    open = layout.PurchaseHeaderLayoutTest.open

    def setUp(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup); self.path = Path(folder.name) / "northline.pdf"
        from pypdf import PdfWriter
        writer = PdfWriter(); writer.add_blank_page(width=300, height=400); writer.write(str(self.path))
        for target, value in (("desktop_layout._settings_file", Path(folder.name) / "layout.json"), ("desktop_purchases.notify_new_items", [])):
            patch = mock.patch(target, return_value=value); patch.start(); self.addCleanup(patch.stop)
        patch = mock.patch("desktop_purchases.resolve_item", side_effect=lambda _app, name, unit, *_a: {"sku": "", "name": name, "unit": unit}); patch.start(); self.addCleanup(patch.stop)
        patch = mock.patch("desktop_stage3_common.review_handwriting", side_effect=lambda _app, _path, data, force=False,direct=False: data); patch.start(); self.addCleanup(patch.stop)

    def upload(self, app, **changes):
        data = {"invoice_number": "00417", "invoice_date": "14-11-2024", "party_name": "NORTHLINE S.A.R.L", "party_tax_number": "1234567-601", "currency": "USD", "subtotal": 1000.0,
                "vat": 110.0, "total": 1110.0, "items": [{"description": "Pallet", "quantity": 200, "unit_price": 5.0, "total": 1000.0, "unit": "pc"}], **changes}
        app.new_purchase(); app._apply_purchase_pdf(str(self.path), data)

    def suppliers(self, app, word="LINE"):
        return {p["name"]: p.get("mof_number") for p in app.client.parties() if p["kind"] == "supplier" and word in p["name"].upper() and "NORTH" in p["name"].upper()}

    def test_supplier_is_created_once_with_its_number(self):
        app = self.open(); form = app.purchase_form
        self.upload(app); self.assertIn("NEW supplier NORTHLINE S.A.R.L (MOF 1234567-601)", form["pdf_label"].cget("text")); self.assertEqual(self.suppliers(app), {})
        app.new_purchase(); self.assertEqual(self.suppliers(app), {})  # nothing is left by an upload that is not saved
        self.upload(app); app.save_purchase(); self.assertEqual(self.suppliers(app), {"NORTHLINE S.A.R.L": "1234567-601"}, self.messages[-2:])
        self.assertIn("New supplier created: NORTHLINE S.A.R.L - MOF 1234567-601", str(self.messages[-1]))
        # the next invoice prints the name another way: same number, same supplier
        self.upload(app, invoice_number="00418", party_name="North Line sarl", party_tax_number="1234567")
        self.assertTrue(form["vars"]["supplier"].get().startswith("NORTHLINE S.A.R.L |")); app.save_purchase()
        self.assertEqual(self.suppliers(app), {"NORTHLINE S.A.R.L": "1234567-601"})
        # another number on the PDF: said, the kept one is not changed
        self.upload(app, invoice_number="00419", party_tax_number="9999999-601"); self.assertIn("CHECK: MOF 9999999-601", form["pdf_label"].cget("text"))
        app.save_purchase(); self.assertEqual(self.suppliers(app), {"NORTHLINE S.A.R.L": "1234567-601"})

    def test_number_of_the_pdf_is_not_put_on_another_supplier(self):
        app = self.open(); app.client.save_party({"kind": "supplier", "name": "NORTHERN STAR", "currency": "USD"}); app.load_purchases()
        self.upload(app, invoice_number="00500", party_tax_number="5555555-601"); label = next(n for n in app.purchase_form["supplier_map"] if n.startswith("NORTHERN STAR"))
        app.purchase_form["vars"]["supplier"].set(label); app.save_purchase(); self.assertFalse(self.suppliers(app, "STAR")["NORTHERN STAR"])

    def test_closed_document_comes_back(self):
        app = self.open(); self.upload(app, party_name="VIEWPOINT SARL", party_tax_number="3333333-601")
        settle = lambda: [(app.update(), time.sleep(0.02)) for _ in range(12)]; settle()
        pane = app._document_pane; self.assertTrue(pane.frame.winfo_ismapped()); pane.close(); settle()
        self.assertFalse(pane.frame.winfo_ismapped()); self.assertTrue(pane.strip.winfo_ismapped())
        pane.strip.invoke(); settle(); self.assertTrue(pane.frame.winfo_ismapped()); self.assertFalse(pane.strip.winfo_ismapped())
        pane.close(); self.upload(app, party_name="VIEWPOINT SARL", party_tax_number="3333333-601"); settle(); self.assertTrue(pane.frame.winfo_ismapped())  # a new upload is always shown
        # View PDF: before Save, and when the saved purchase is found again later
        pane.close(); app.purchase_attachments(); settle(); self.assertTrue(pane.frame.winfo_ismapped()); pane.close()
        app.purchase_form["vars"]["number"].set("VIEW-1"); app.save_purchase(); settle(); self.assertFalse(pane.frame.winfo_ismapped() or pane.strip.winfo_ismapped())
        form = app.purchase_form; form["find"].set(next(label for label in form["find_map"] if "VIEW-1" in label)); app.purchase_found(); settle()
        self.assertTrue(pane.strip.winfo_ismapped()); app.purchase_attachments(); settle(); self.assertTrue(pane.frame.winfo_ismapped())
        app.new_purchase(); settle(); self.assertFalse(pane.frame.winfo_ismapped() or pane.strip.winfo_ismapped())


if __name__ == "__main__": unittest.main()
