"""2.9.155: invoices laid out like real supplier invoices (invented companies and figures)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import nanza_paths  # noqa: E402,F401
import invoice_amounts  # noqa: E402
import pdf_import  # noqa: E402


def read(text): return pdf_import._parse_invoice_text(Path("x.pdf"), text)


class SupplierLayouts(unittest.TestCase):
    def setUp(self):
        self.addCleanup(pdf_import.set_own_company); pdf_import.set_own_company("CEDARSE TRADING SARL")

    def amounts(self, result): return tuple(result[key] for key in ("subtotal", "vat", "total"))

    def test_lbp_column_beside_the_usd_column(self):
        result = read("""NORTHLINE S.A.R.L
 INVOICE
 Name      :   CEDARS TRADING SARL            No             :            00417
 Address   :   BEIRUT                         Date          :   14/11/24
                                              Currency :                  USD
                                                LL                 USD
 Gross Value                          17,900,000.00             200.00
 Discount (0.00 %)                             0.00               0.00
 Total                                17,900,000.00             200.00
 VAT (11%)                             1,969,000.00              22.00
 Net Amount                           19,869,000.00             222.00
""")
        self.assertEqual(self.amounts(result), (200.0, 22.0, 222.0)); self.assertEqual(result["currency"], "USD")
        self.assertEqual(result["invoice_number"], "00417"); self.assertEqual(result["party_name"], "NORTHLINE S.A.R.L")

    def test_vat_registration_number_and_lines_without_vat(self):
        result = read("""Tax Invoice 512345   Date 14/11/2025
Sold To: CEDARS INTERNATIONAL FZE   Deliver To: CEDARS TRADING SARL
VAT N° 1234567/601
Total $ 10,000.00
Total VAT $ 550.00
Total VAT LBP 49,225,000.00
Total Due $ 10,550.00
MIDLAND SUPPLIES SAL - Capital LBP 90,000,000
""")
        self.assertEqual(self.amounts(result), (10000.0, 550.0, 10550.0)); self.assertEqual(result["currency"], "USD")
        self.assertEqual(result["party_name"], "MIDLAND SUPPLIES SAL")

    def test_vat_in_lbp_of_a_receipt_proves_the_amounts(self):
        result = read("""Blue Spring Water s.a.l.
CASH Invoice
Document # 700112233445
Date & Time 2025-05-03
Gross Amount 100.00 USD
UAT 11 #11.00 USD (984500 LBP)
""")
        self.assertEqual(self.amounts(result), (100.0, 11.0, 111.0)); self.assertEqual(result["currency"], "USD")
        self.assertIn("total", result["inferred"]); self.assertEqual(result["invoice_number"], "700112233445")

    def test_arabic_labels_after_the_figures(self):
        result = read("""شركة النور للتجارة ش م م
السادة : CEDARS TRADING SARL
5550123 : رقم الفاتورة
14/12/2024 : تاريخ الفاتورة
1,500.00 المجموع بعد الحسم
165.003 القيمة المضافة المحتسبة 11 %
1,665.003 الصافي بعد الحسم ومع القيمة المضافة
دولار أميركي
""")
        self.assertEqual(self.amounts(result), (1500.0, 165.0, 1665.0)); self.assertEqual(result["invoice_number"], "5550123")
        self.assertEqual(result["currency"], "USD"); self.assertNotIn("CEDARS", result["party_name"])

    def test_figures_that_add_up_are_never_changed(self):
        result = {"subtotal": 100.0, "vat": 11.0, "total": 111.0, "currency": "USD"}
        self.assertEqual(invoice_amounts.settle(result, "Total 500.00\nVAT 55.00\nTotal due 555.00"), [])
        self.assertEqual(result["total"], 111.0)
        lbp = {"subtotal": 17900000.0, "vat": 1969000.0, "total": 19869000.0, "currency": "LBP"}
        invoice_amounts.settle(lbp, "Total 200.00\nVAT 22.00\nTotal due 222.00"); self.assertEqual(lbp["total"], 19869000.0)


if __name__ == "__main__": unittest.main()
