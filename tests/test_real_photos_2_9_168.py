"""2.9.168: faults found on real photographed invoices, repeated with invented ones. Every expected amount is worked out by hand:
3,200.00 x 11% = 352.00, total 3,552.00; 31,900.00 + 3,509.00 = 35,409.00."""
import tests_setup  # noqa: F401
import shutil
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import invoice_checks as checks
import pdf_import

HEAD = "Cedar Works SARL\nInvoice No: 900123\nDate: 21/12/2026\nCurrency: USD\n"


class Amounts(unittest.TestCase):
    def tearDown(self): pdf_import.set_own_company()

    def test_the_total_in_words(self):
        for text, value in (("Forty-One Thousand Three Hundred Sixteen US Dollars and Sixty-Two Cents Only", 41316.62), ("One hundred and five USD and 50/100", 105.5),
                            ("ONLY THIRTY-FIVE THOUSAND FOUR HUNDRED\nTHE SUM OF : TWENTY-SIX AND XX / 100 US DOLLAR", 35426), ("One million two hundred thousand LBP", 1200000),
                            ("twenty boxes", None), ("five", None), ("thousand hundred", None), ("", None)):
            self.assertEqual(checks.amount_in_words(text), value, text)

    def test_one_figure_misread_is_corrected_and_said(self):
        words = "\nTotal USD 38,409.00\nThirty-five thousand four hundred nine US dollars"; found = pdf_import._parse_invoice_text("a.pdf", HEAD + words)
        self.assertEqual((found["total"], found["subtotal"], found["vat"]), (35409, None, None)); self.assertIn("amount in words", " ".join(found["inferred"]))
        right = pdf_import._parse_invoice_text("a.pdf", HEAD + "Subtotal 31,900.00\nVAT 11% 3,509.00" + words.replace("38,409", "35,409"))
        self.assertEqual((right["subtotal"], right["vat"], right["total"]), (31900.0, 3509.0, 35409.0))
        cut = pdf_import._parse_invoice_text("a.pdf", HEAD + "Total USD 35,409.00\nThirty-five thousand US dollars"); self.assertEqual(cut["total"], 35409.0)  # words cut: no conclusion

    def test_the_trio_is_printed_never_calculated(self):
        self.assertEqual(checks.exact_trio(["Amount 3,200.00", "VAT 352.00\nBalance 3,552.00"]), (3200.0, 352.0, 3552.0))
        self.assertIsNone(checks.exact_trio(["3,200.00 352.00"])); self.assertIsNone(checks.exact_trio(["9.00 1.00 10.00"]))
        self.assertIsNone(checks.exact_trio(["3,200.00 352.00 3,552.00", "1,000.00 110.00 1,110.00"]))  # two answers: none is chosen

    def test_small_figures_and_total_after_vat(self):
        found = pdf_import._parse_invoice_text("a.pdf", HEAD + "Items 9 1 10\nFan 5 430.00 2,150.00"); self.assertIsNone(found["total"])
        after = pdf_import._parse_invoice_text("a.pdf", HEAD + "Amount 3,200.00\nTotal After VAT 3,552.00"); self.assertNotEqual(after["vat"], 3552.0)

    def test_the_number_most_readings_agree_on(self):
        self.assertEqual(checks.agreed_number("Invoice no.714100", ["714100", "714200", "714200", "714200", "n0"]), "Invoice no.714200")
        self.assertEqual(checks.agreed_number("Invoice no.714100", ["714100", "714200"]), "Invoice no.714100")

    def test_the_pages_of_one_invoice(self):
        self.assertTrue(checks.continues("Total 10\nPage 3 of 3", "Invoice\nPage 1 of3")); self.assertFalse(checks.continues("Page 1 of 3", "Page 1 of 3"))
        self.assertFalse(checks.continues("Page 2 of 2", "Page 1 of 3")); self.assertFalse(checks.continues("Total", "Page 1 of 3"))

    def test_an_invoice_we_issued_is_a_sale(self):
        text = "Company: Blue Bridge Contracting SARL\nInvoice No: 77\nDate: 21/12/2026\nBill To:\nName: Green Office\nCurrency USD\nSubtotal 1,000.00\nVAT 110.00\nTotal 1,110.00"
        pdf_import.set_own_company("Blue Bridge Contracting SARL"); ours = pdf_import._parse_invoice_text("a.pdf", text)
        self.assertEqual((ours["suggested_type"], ours["party_name"]), ("Sales", "Green Office"))
        pdf_import.set_own_company("Green Office SAL"); self.assertNotEqual(pdf_import._parse_invoice_text("a.pdf", text)["suggested_type"], "Sales")
        pdf_import.set_own_company(); self.assertNotEqual(pdf_import._parse_invoice_text("a.pdf", text)["suggested_type"], "Sales")


@unittest.skipUnless(shutil.which("tesseract"), "needs the local OCR engine")
class APhoto(unittest.TestCase):
    def test_grey_paper_with_a_blue_form(self):
        from PIL import Image, ImageDraw, ImageFilter, ImageFont
        font = next((ImageFont.truetype(name, 22) for name in ("DejaVuSans.ttf", "LiberationSans-Regular.ttf", "arial.ttf") if self.has(ImageFont, name)), None)
        if font is None: self.skipTest("no font to draw with")
        page = Image.new("RGB", (1060, 1500), (176, 172, 168)); draw = ImageDraw.Draw(page); dark, blue = (70, 70, 78), (120, 150, 185)
        for x, y, text in ((90, 80, "CEDAR WORKS CO."), (90, 330, "Invoice 812"), (820, 420, "Currency USD"), (60, 480, "Description of Materials"), (590, 480, "Number"), (800, 480, "Price"),
                           (940, 480, "Total"), (90, 540, "Cement bags"), (600, 540, "800"), (810, 540, "4.0000"), (930, 540, "3,200.00"), (640, 1190, "Amount"), (930, 1190, "3,200.00"),
                           (640, 1260, "VAT"), (950, 1260, "352.00"), (640, 1330, "Total After VAT"), (930, 1330, "3,552.00")): draw.text((x, y), text, font=font, fill=dark)
        for box in ((50, 380, 1040, 460), (50, 470, 1040, 1180), (870, 1180, 1045, 1230), (870, 1250, 1045, 1300), (870, 1320, 1045, 1370)): draw.rectangle(box, outline=blue, width=2)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "photo.jpeg"; page.filter(ImageFilter.GaussianBlur(0.6)).save(path, quality=80); found = pdf_import.read_invoice_pdf_pages(path)[0]
        self.assertEqual((found["subtotal"], found["vat"], found["total"]), (3200.0, 352.0, 3552.0))

    @staticmethod
    def has(fonts, name):
        try: fonts.truetype(name, 22); return True
        except OSError: return False


class AfterAnError(unittest.TestCase):
    def test_the_asset_window_does_not_go_on(self):
        from desktop_asset_register import AssetRegisterMixin
        client = types.SimpleNamespace(create_manual_invoice=mock.Mock(side_effect=[RuntimeError("busy"), {"invoice_id": 5}]), upload_attachment=mock.Mock(), save_asset=mock.Mock())
        screen = types.SimpleNamespace(client=client, load_assets=mock.Mock()); screen.offer_asset_purchase = lambda *a: AssetRegisterMixin.offer_asset_purchase(screen, *a)
        asset = {"id": 1, "asset_code": "PC", "name": "Laptop", "cost": "900", "asset_account": "2262.2", "currency": "USD", "acquired_on": "2026-12-05", "start_on": "2026-12-05"}
        data = {"invoice_number": "L-1", "invoice_date": "05-12-2026", "party_name": "Shop", "currency": "USD", "subtotal": 900.0, "vat": 99.0}
        with tempfile.TemporaryDirectory() as folder, mock.patch("desktop_asset_register.messagebox") as box:
            paper = Path(folder) / "a.pdf"; paper.write_bytes(b"%PDF-1"); box.askyesno.return_value = True
            box.askretrycancel.return_value = True; self.assertEqual(screen.offer_asset_purchase(asset, data, str(paper)), 5)
            client.create_manual_invoice.side_effect = RuntimeError("closed"); box.askretrycancel.return_value = False; self.assertIsNone(screen.offer_asset_purchase(asset, data, str(paper)))
        self.assertIn("closed", box.askretrycancel.call_args.args[1])


if __name__ == "__main__": unittest.main()
