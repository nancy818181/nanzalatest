"""2.9.156: the expense is what the item lines say, not what every invoice prints (telephone, bank charges, shipping terms).
Invented companies and figures."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import nanza_paths  # noqa: E402,F401
import pdf_import  # noqa: E402


def invoice(name, *lines, foot="Payment by bank transfer. Bank charges on the customer."):
    rows = "\n".join(f"{line}   1   100.00   100.00" for line in lines); base = 100.0 * len(lines)
    return (f"{name}\nBeirut   Telephone: +961 1 234567  Mobile: 03 123456\nINVOICE No: 1045   Date: 14/11/2026\nBill to: CEDARS TRAVEL SARL\n"
            f"Description   Qty   Price   Total\n{rows}\nSubtotal {base:,.2f} USD\nVAT 11% {base * .11:,.2f}\nTotal {base * 1.11:,.2f} USD\n{foot}\n")


class ExpenseSubject(unittest.TestCase):
    def category(self, text):
        found = pdf_import._parse_invoice_text(Path("x.pdf"), text)
        return found["expense_category"], found["suggested_account_9"] or found["suggested_account"]

    def test_each_expense_has_its_account(self):
        for name, line, account in (
                ("North Estate SAL", "Office rent November", "626310000"), ("CoolAir SARL", "AC maintenance", "626200000"), ("Cedar Insurance SAL", "Fire insurance policy", "626800000"),
                ("Book Corner", "A4 paper", "626940000"), ("Haddad Law Firm", "Contract review", "626530000"), ("City Taxi", "Taxi to the airport", "626120000"),
                ("Net SAL", "DSL Internet 200GB", "626150000"), ("Dora Station", "Diesel 40 L", "626120001"), ("Pure SARL", "Office cleaning", "626350000"),
                ("Card Shop", "Recharge card", "626150000"), ("Metro Lab", "Calibration of weights", "626200000"), ("Sea Lines", "Sea freight 40 ft", "626110000")):
            self.assertEqual(self.category(invoice(name, line))[1], account, line)

    def test_every_category_is_an_account_of_the_lebanese_chart(self):
        import lebanese_accounts
        from invoice_classification import EXPENSE_CATEGORIES
        chart = {row[0]: row for row in lebanese_accounts.LEBANESE_ACCOUNTS}
        for name, parent, nine, _label, _words in EXPENSE_CATEGORIES:
            self.assertIn(parent, chart, name); self.assertEqual(chart[parent][4], "expense", name)
            self.assertTrue(len(nine) == 9 and nine.startswith(parent.replace(".", "")), name)

    def test_staff_costs_fines_and_interest_have_their_own_account(self):
        for name, line, account in (("Cedar Insurance SAL", "Group medical insurance", "631940000"), ("Food Corner", "Staff meals November", "626430000"), ("Work SARL", "Manpower supply", "626510000"),
                                    ("City Police", "Traffic violation", "685130000"), ("Red Hands", "Donation 2026", "685110000"), ("Cedar Insurance SAL", "Motor insurance", "626800000")):
            self.assertEqual(self.category(invoice(name, line))[1], account, line)

    def test_what_every_invoice_prints_is_not_an_expense(self):
        terms = "Prices exclude freight, insurance and clearance.\nShipping:\nBank charges on the customer.\nFollow us on Facebook"
        self.assertEqual(self.category(invoice("Bolt Trading", "Steel bolts M8", foot=terms)), ("", ""))
        self.assertEqual(self.category("شركة النور\nهاتف: 01/234567\nالبيان   الكمية   السعر   المبلغ\n"
                                       "أكياس نايلون   1   100.00   100.00\nالمجموع 100.00 USD"), ("", ""))

    def test_a_lone_word_away_from_the_items_leaves_the_choice(self):
        found = pdf_import.expense_classification(invoice("Bolt Trading", "Steel bolts M8", foot="LAND FREIGHT"))
        self.assertEqual((found["status"], found["category"], found["candidates"][0]["category"][0]), ("ambiguous", None, "Transport"))

    def test_a_telephone_bill_is_still_one(self):
        self.assertEqual(self.category(invoice("Line SAL", "Telephone bill November"))[0], "Telecom")

    def test_hotel_tax_line_is_not_the_vat(self):
        found = pdf_import._parse_invoice_text(Path("x.pdf"), "Sea Hotel\nDescription   Qty   Price   Total\n"
                                                "Room charge   1   100.00   100.00\nHotel tax   1   100.00   100.00\nSubtotal 200.00 USD\nTotal 200.00 USD")
        self.assertEqual((found["vat"], found["total"], found["expense_category"]), (None, 200.0, "Travel"))


if __name__ == "__main__": unittest.main()
