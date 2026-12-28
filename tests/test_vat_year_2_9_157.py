"""2.9.157: the VAT defects found by the four-quarter check (invented documents, expected figures worked out by hand)."""
import tests_setup  # noqa: F401
import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path

import vat_return
from database import Database


class VatYearTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup)
        self.db = Database(Path(folder.name) / "v.db"); self.db.initialize("secret12345"); self.addCleanup(self.db.release)
        self.db.save_exchange_rate({"rate_date": "01-01-2026", "from_currency": "USD", "to_currency": "LBP", "rate": "89500"}, 1)

    def invoice(self, number, kind, day, base, **more):
        return self.db.create_manual_invoice({"kind": kind, "party_name": "Customer X" if kind == "sales" else "Supplier Y", "invoice_number": number, "invoice_date": day,
            "currency": "USD", "status": "posted", **more}, [{"description": "x", "quantity": "1", "unit_price": str(base), "vat_rate": "11"}], 1)

    def voucher(self, day, *lines):
        with self.db.connect() as c: c.execute("INSERT OR IGNORE INTO accounts(code,name_en,type) VALUES('626150000','Telephone','expense')")
        return self.db.save_journal_voucher({"entry_date": day, "description": "by hand", "currency": "USD", "voucher_type": "01"},
                                            [{"account_code": a, "side": s, "amount": str(m), "line_currency": "USD"} for a, s, m in lines], 1)

    def check(self, quarter):
        result = vat_return.build_vat_return(self.db, 2026, quarter); return result, vat_return.ledger_check(self.db, result)

    def test_a_telephone_bill_by_voucher_is_not_deducted(self):
        self.voucher("09-02-2026", ("626150000", "D", 100), ("44216", "D", 11), ("531", "C", 111)); self.assertEqual(self.check(1)[0]["totals_lbp"]["total_input"], 984500)
        self.voucher("10-02-2026", ("626150000", "D", 100), ("44216", "D", 11), ("531", "C", 111)); result, check = self.check(1)
        self.assertEqual((result["totals_lbp"]["total_input"], result["totals_lbp"]["restricted"], check["agreed"]), (984500, 984500, True))

    def test_a_passenger_car_agrees_with_the_books_and_is_closed(self):
        self.invoice("S1", "sales", "05-07-2026", 100000); self.invoice("CAR", "purchases", "15-08-2026", 50000, vat_use="passenger_car", entry_type="assets", expense_account="226220001")
        result, check = self.check(3)  # VAT 5,500 USD, allowed on 30,000 of 50,000: 3,300
        self.assertEqual((result["totals_lbp"]["total_input"], result["totals_lbp"]["restricted"]), (D(3300) * 89500, D(2200) * 89500))
        self.assertTrue(check["agreed"]); self.assertTrue(check["notes"][-1])
        vat_return.save_return(self.db, 2026, 3, 1); plan = vat_return.post_settlement(self.db, 2026, 3, 1)
        self.assertEqual(plan["payable"], D("689150000"))  # (11,000 - 3,300) x 89,500

    def test_a_deleted_invoice_is_not_a_difference(self):
        self.invoice("P0", "purchases", "02-04-2026", 100); number = self.invoice("P1", "purchases", "02-04-2026", 1000)
        self.db.mark_invoice_deleted(number, 1, reason="test", role="admin"); result, check = self.check(2)
        self.assertEqual((result["totals_lbp"]["total_input"], check["agreed"], check["documents_to_check"]), (984500, True, 0))

    def test_a_supplier_credit_note_without_deduction_gives_its_vat_back_to_the_cost(self):
        self.invoice("P1", "purchases", "02-04-2026", 1000, vat_use="exempt"); self.invoice("C1", "purchases", "03-04-2026", 400, vat_use="exempt", doc_subtype="credit_note")
        expense = self.db.add_expense({"expense_date": "04-04-2026", "description": "rent", "currency": "USD", "with_vat_subtotal": "100", "vat": "11", "expense_account": "6263.1",
                                       "payment_account": "531", "vat_use": "exempt"}, 1)
        result, check = self.check(2); self.assertEqual((result["totals_lbp"]["total_input"], check["ledger_input"], check["agreed"]), (0, 0, True))
        self.db.set_vat_classification("expense", expense, use="mixed", user_id=1); result, check = self.check(2)
        self.assertEqual((result["totals_lbp"]["total_input"], check["ledger_input"], check["agreed"]), (984500, 984500, True))
        self.db.set_vat_classification("expense", expense, use="exempt", user_id=1); self.assertEqual(self.check(2)[1]["ledger_input"], 0)

    def test_a_voucher_with_vat_is_refused_in_a_saved_quarter(self):
        self.invoice("S1", "sales", "31-03-2026", 1000); vat_return.save_return(self.db, 2026, 1, 1)
        with self.assertRaisesRegex(ValueError, "VAT return is saved"): self.voucher("31-03-2026", ("626150000", "D", 100), ("44216", "D", 11), ("531", "C", 111))
        self.voucher("31-03-2026", ("626150000", "D", 100), ("531", "C", 100)); self.voucher("01-04-2026", ("626150000", "D", 100), ("44216", "D", 11), ("531", "C", 111))
        vat_return.post_settlement(self.db, 2026, 1, 1)  # the settlement itself is accepted


if __name__ == "__main__": unittest.main()
