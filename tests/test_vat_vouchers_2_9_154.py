"""2.9.154: the VAT of journal vouchers is on the quarterly return, and agrees with the books and the settlement."""
import tests_setup  # noqa: F401
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

import law_updates as law
import vat_return
from database import Database

RATE = 89500


class VatVouchersTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup)
        self.db = Database(Path(folder.name) / "v.db"); self.db.initialize("secret12345"); self.addCleanup(self.db.release)
        self.client = self.db.save_party({"name": "Client A", "kind": "customer", "currency": "USD"}, 1)["account_number"]
        self.supplier = self.db.save_party({"name": "Supplier B", "kind": "supplier", "currency": "USD"}, 1)["account_number"]

    def jv(self, day, *lines, **more):
        return self.db.save_journal_voucher({"entry_date": day, "description": "v", "currency": "USD", "voucher_type": "01", **more},
                                            [{"account_code": a, "side": s, "amount": str(m), "line_currency": "USD"} for a, s, m in lines], 1)

    def total(self, quarter=1, year=2025):
        result = vat_return.build_vat_return(self.db, year, quarter); return result, {key: float(value) / RATE for key, value in result["totals_lbp"].items()}

    def test_sales_and_purchases_by_voucher_agree_with_the_books(self):
        self.jv("10-01-2025", (self.client, "D", 1110), ("713", "C", 1000), ("4427", "C", 110))
        self.jv("12-01-2025", ("6011", "D", 300), ("44210", "D", 33), (self.supplier, "C", 333))
        self.jv("13-01-2025", ("2262", "D", 200), ("44210", "D", 22), (self.supplier, "C", 222)); self.jv("14-01-2025", ("6262", "D", 100), ("44216", "D", 11), ("531", "C", 111))
        result, t = self.total(); self.assertEqual([round(t[k], 2) for k in ("total_output", "purchases", "assets", "expenses", "net")], [110, 33, 22, 11, 44])
        self.assertTrue(vat_return.ledger_check(self.db, result)["agreed"]); plan = vat_return.settlement_lines(self.db, result); self.assertEqual(plan["payable"], result["payable_lbp"])
        self.assertEqual({d["party"] for d in result["documents"] if d["category"] == "sales"}, {"Client A"})
        closed = vat_return.close_quarter(self.db, 2025, 1, 1)["return"]; again, t = self.total()  # the settlement voucher is not a document of the return
        self.assertEqual((round(t["net"], 2), again["changed_since_saved"], len(again["documents"])), (44, False, len(closed["documents"])))

    def test_a_sale_without_vat_is_exempt_unless_the_company_says_export(self):
        self.jv("10-01-2025", (self.client, "D", 1110), ("713", "C", 1000), ("4427", "C", 110)); self.jv("11-01-2025", (self.client, "D", 3000), ("713", "C", 3000))
        self.jv("12-01-2025", ("6011", "D", 300), ("44210", "D", 33), (self.supplier, "C", 333))
        result, t = self.total(); self.assertEqual((result["deduction_ratio"], round(t["sales_exempt"] if "sales_exempt" in t else 0, 2)), (Decimal("0.25"), 0))
        self.assertAlmostEqual(t["net"], 110 - 33 * .25, 1); self.assertTrue(any("without VAT" in w and "exempt" in w for w in result["warnings"]))
        self.db.save_settings({"vat_voucher_treatment": "zero_rated"}, 1); result, t = self.total(); self.assertEqual((result["deduction_ratio"], round(t["net"], 2)), (1, 77))
        with self.assertRaises(ValueError): self.db.save_settings({"vat_voucher_treatment": "x"}, 1)

    def test_one_voucher_with_taxed_and_untaxed_sales(self):
        self.jv("10-01-2025", (self.client, "D", 3110), ("713", "C", 1000), ("701", "C", 2000), ("4427", "C", 110))
        docs = [d for d in self.total()[0]["documents"]]; self.assertEqual([(round(float(d["base"]) / RATE), round(float(d["exempt"]) / RATE), d["treatment"]) for d in docs],
                                                                           [(1000, 0, "standard"), (0, 2000, "exempt")])

    def test_invoices_openings_and_reversals_are_not_counted_twice(self):
        self.db.create_manual_invoice({"kind": "sales", "party_name": "Client A", "invoice_number": "S1", "invoice_date": "05-01-2025", "currency": "USD", "status": "posted"},
                                      [{"description": "g", "quantity": "1", "unit_price": "100", "vat_rate": "11"}], 1)
        self.jv("01-01-2025", ("44210", "D", 50), ("1011", "C", 50), voucher_type="04"); entry = self.jv("06-01-2025", (self.client, "D", 111), ("713", "C", 100), ("4427", "C", 11))
        self.assertEqual(round(self.total()[1]["total_output"], 2), 22); self.db.reverse_journal_voucher(entry["voucher"]["id"], "07-01-2025", 1)
        result, t = self.total(); self.assertEqual((round(t["total_output"], 2), round(t["total_input"], 2)), (11, 0))

    def test_a_credit_by_voucher_goes_to_the_next_quarter(self):
        self.jv("12-01-2025", ("6011", "D", 300), ("44210", "D", 33), (self.supplier, "C", 333)); self.assertEqual(float(self.total(2)[0]["credit_brought_forward_lbp"]) / RATE, 33)


class LawPeriodsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup)
        self.db = Database(Path(folder.name) / "l.db"); self.db.initialize("secret12345"); self.addCleanup(self.db.release); self.db.apply_lebanese_payroll_rules(1)

    def apply(self, item):
        for period in law.periods_with(item, self.db.list_payroll_settings()): self.db.save_payroll_settings(period, 1)

    def daily(self, day): return float(self.db.payroll_settings_for(day)["transport_daily_exempt"])

    def test_transport_of_each_month(self):
        self.apply(next(item for item in law.LAWS if item["id"] == "transport-4021")); self.apply(law.transport_of_month("12-2026", "2,000,000"))
        self.apply(law.transport_of_month("11-2026", "9,000,000"))
        self.assertEqual([self.daily(d) for d in ("2026-09-30", "2026-10-31", "2026-11-30", "2026-12-31", "2027-01-31")], [450000, 689419, 800000, 500000, 500000])
        self.assertEqual(float(self.db.payroll_settings_for("2027-01-31")["family_allowance_spouse"]), 3000000)
        for month, price in (("09-2026", "2757677"), ("x", "2757677"), ("11-2026", "27")):
            with self.assertRaises(ValueError): law.transport_of_month(month, price)

    def test_family_allowance_of_2027(self):
        worker = self.db.save_employee({"full_name": "K", "base_salary": "150000000", "currency": "LBP", "hire_date": "01-01-2020", "marital_status": "married", "children": 2}, 1)
        amounts = [self.db.calculate_payroll({"employee_id": worker["id"], "period_date": d})["family_allowance"] for d in ("31-12-2026", "31-01-2027")]
        self.assertEqual(amounts, [2100000 + 2 * 1155000, 3000000 + 2 * 1600000])


if __name__ == "__main__": unittest.main()
