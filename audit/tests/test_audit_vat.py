"""AUDIT-VAT: Lebanese VAT 11% computed independently (synthetic data only; book currency USD, return currency LBP).

The fixed default rate of a new company is 89,500 LBP per USD (observed in the synthetic database); every expected LBP
figure below is the USD figure x 89,500 computed here.
"""
import unittest
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP

from audit_base import D, SyntheticCompanyTest, ZERO
import vat_return  # noqa: E402 (path set by audit_base)

RATE = Decimal("89500")


def vat11(net):
    return (Decimal(net) * Decimal("0.11")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class AuditVatComputation(SyntheticCompanyTest):
    def _vat_of(self, invoice_id):
        with self.db.connect() as c:
            row = c.execute("SELECT subtotal,vat,total FROM invoices WHERE id=?", (invoice_id,)).fetchone()
        return D(row["subtotal"]), D(row["vat"]), D(row["total"])

    def test_01_standard_rate_and_half_up_rounding_edges(self):
        cases = {"0.05": "0.01", "4.50": "0.50", "0.04": "0.00", "999.99": "110.00", "123.45": "13.58", "0.45": "0.05"}
        for index, (net, expected_vat) in enumerate(cases.items()):
            inv = self.sale(f"S-R{index}", "15-01-2026", "Audit VAT Customer",
                            [{"description": "x", "quantity": "1", "unit_price": net, "vat_rate": "11"}])
            sub, vat, total = self._vat_of(inv)
            self.assertEqual(vat, D(expected_vat), f"VAT on {net}")
            self.assertEqual(vat, vat11(net))
            self.assertEqual(total, sub + vat)

    def test_02_multi_line_invoice_vat_is_sum_of_line_vat(self):
        """Documents the rounding basis: VAT is rounded per line, then summed (3 x 0.05 -> 3 x 0.01 = 0.03),
        while VAT on the invoice total would be 0.15 x 11% = 0.0165 -> 0.02. Both stay within 0.005 per line."""
        inv = self.sale("S-ML", "15-01-2026", "Audit VAT Customer",
                        [{"description": f"l{i}", "quantity": "1", "unit_price": "0.05", "vat_rate": "11"} for i in range(3)])
        sub, vat, total = self._vat_of(inv)
        self.assertEqual(sub, Decimal("0.15"))
        self.assertEqual(vat, Decimal("0.03"))
        self.assertLessEqual(abs(vat - vat11(sub)), Decimal("0.005") * 3)

    def test_03_output_and_input_vat_post_to_control_accounts(self):
        self.sale("S-1", "15-01-2026", "Audit VAT Customer", [{"description": "x", "quantity": "1", "unit_price": "1000", "vat_rate": "11"}])
        self.purchase("P-1", "16-01-2026", "Audit VAT Supplier", [{"description": "x", "quantity": "1", "unit_price": "300", "vat_rate": "11"}],
                      vat_use="taxable")
        self.assertEqual(-self.raw_balance("4427"), Decimal("110.00"))
        self.assertEqual(self.raw_balance("44210"), Decimal("33.00"))

    def test_04_zero_rated_and_exempt_sales_carry_no_vat(self):
        inv = self.sale("S-Z", "15-01-2026", "Audit VAT Customer",
                        [{"description": "export", "quantity": "1", "unit_price": "500", "vat_rate": "0"}], vat_treatment="zero_rated")
        self.assertEqual(self._vat_of(inv)[1], ZERO)
        self.assertEqual(self.raw_balance("4427"), ZERO)

    def _credit_note_case(self, **sides):
        original = self.sale("S-CN", "15-01-2026", "Audit VAT Customer",
                             [{"description": "x", "quantity": "1", "unit_price": "1000", "vat_rate": "11"}])
        self.sale("CN-1", "20-01-2026", "Audit VAT Customer",
                  [{"description": "discount", "quantity": "1", "unit_price": "100", "vat_rate": "11"}],
                  doc_subtype="credit_note", linked_invoice_id=original, **sides)
        return original

    def test_05_credit_note_entered_as_the_sales_screen_does_reduces_output_vat(self):
        # the sales screen sends the reversed sides for a credit note (desktop_v22: customer C, VAT D, revenue D)
        original = self._credit_note_case(supplier_side="C", vat_side="D", expense_side="D")
        self.assertEqual(-self.raw_balance("4427"), Decimal("110.00") - Decimal("11.00"))
        self.assertEqual(self.raw_balance("411", prefix=True), Decimal("1110.00") - Decimal("111.00"))
        result = vat_return.build_vat_return(self.db, 2026, 1)
        self.assertEqual(result["totals_lbp"]["sales"], Decimal("99.00") * RATE)
        self.assertTrue(vat_return.ledger_check(self.db, result)["agreed"])
        ageing = sum((D(r["outstanding"]) for r in self.db.aging_report(as_of_date="31-12-2026", kind="customer")), ZERO)
        self.assertEqual(ageing, Decimal("999.00"))
        self.assertIsNotNone(original)

    def test_05b_credit_note_posting_direction_does_not_depend_on_the_client(self):
        """A document stored as a credit note must be booked as a credit note whatever client sends it. Without the
        side fields, the data layer books it like an invoice (GL receivable 1,221.00 / VAT 121.00) while the VAT return,
        ageing and statement treat it as a credit note (999.00 / 99.00): the GL and sub-ledgers disagree by 222.00."""
        self._credit_note_case()
        self.assertEqual(-self.raw_balance("4427"), Decimal("99.00"), "credit note without side fields was booked as a sale")
        self.assertEqual(self.raw_balance("411", prefix=True), Decimal("999.00"))

    def test_06_sales_return_reverses_vat(self):
        inv = self.sale("S-RET", "15-01-2026", "Audit VAT Customer",
                        [{"description": "goods", "quantity": "4", "unit_price": "25", "vat_rate": "11"}])
        with self.db.connect() as c:
            item_id = c.execute("SELECT id FROM invoice_items WHERE invoice_id=?", (inv,)).fetchone()[0]
        self.db.create_invoice_return(inv, [{"invoice_item_id": item_id, "item_id": item_id, "quantity": "1"}], "25-01-2026", self.uid, "audit-ret-1")
        # 1 of 4 returned: net 25.00, VAT 2.75
        self.assertEqual(-self.raw_balance("4427"), Decimal("11.00") - Decimal("2.75"))
        self.assert_every_entry_balances()

    def test_07_quarter_assignment_follows_invoice_date(self):
        self.sale("S-Q1", "31-03-2026", "Audit VAT Customer", [{"description": "x", "quantity": "1", "unit_price": "100", "vat_rate": "11"}])
        self.sale("S-Q2", "01-04-2026", "Audit VAT Customer", [{"description": "x", "quantity": "1", "unit_price": "200", "vat_rate": "11"}])
        q1 = vat_return.build_vat_return(self.db, 2026, 1)
        q2 = vat_return.build_vat_return(self.db, 2026, 2)
        self.assertEqual(q1["totals_lbp"]["sales"], Decimal("11.00") * RATE)
        self.assertEqual(q2["totals_lbp"]["sales"], Decimal("22.00") * RATE)

    def test_08_return_agrees_with_vat_ledger_for_fully_deductible_purchases(self):
        self.sale("S-1", "15-01-2026", "Audit VAT Customer", [{"description": "x", "quantity": "1", "unit_price": "1000", "vat_rate": "11"}])
        self.purchase("P-1", "16-01-2026", "Audit VAT Supplier", [{"description": "x", "quantity": "1", "unit_price": "300", "vat_rate": "11"}],
                      vat_use="taxable")
        result = vat_return.build_vat_return(self.db, 2026, 1)
        check = vat_return.ledger_check(self.db, result)
        self.assertTrue(check["agreed"], check)
        self.assertEqual(result["totals_lbp"]["total_output"], Decimal("110.00") * RATE)
        self.assertEqual(result["totals_lbp"]["total_input"], Decimal("33.00") * RATE)

    def test_09_vat_payable_rounded_up_to_10000_lbp(self):
        self.sale("S-1", "15-01-2026", "Audit VAT Customer", [{"description": "x", "quantity": "1", "unit_price": "1000", "vat_rate": "11"}])
        self.purchase("P-1", "16-01-2026", "Audit VAT Supplier", [{"description": "x", "quantity": "1", "unit_price": "300", "vat_rate": "11"}],
                      vat_use="taxable")
        result = vat_return.build_vat_return(self.db, 2026, 1)
        net = (Decimal("110.00") - Decimal("33.00")) * RATE          # 6,891,500
        expected = (net / 10000).to_integral_value(rounding=ROUND_CEILING) * 10000   # 6,900,000
        self.assertEqual(result["payable_lbp"], expected)

    def test_10_settlement_books_the_rounded_payable_so_4425_reconciles(self):
        """The amount filed and paid is the rounded payable. The settlement voucher should credit 4425 with that amount
        (booking the rounding difference), otherwise paying the declared VAT leaves an unexplained balance in 4425."""
        self.sale("S-1", "15-01-2026", "Audit VAT Customer", [{"description": "x", "quantity": "1", "unit_price": "1000", "vat_rate": "11"}])
        self.purchase("P-1", "16-01-2026", "Audit VAT Supplier", [{"description": "x", "quantity": "1", "unit_price": "300", "vat_rate": "11"}],
                      vat_use="taxable")
        result = vat_return.build_vat_return(self.db, 2026, 1)
        plan = vat_return.settlement_lines(self.db, result)
        self.assertEqual(plan["payable"], result["payable_lbp"],
                         f"settlement credits 4425 with {plan['payable']} LBP but the return payable is {result['payable_lbp']} LBP")


class AuditNonDeductibleVat(SyntheticCompanyTest):
    def test_11_exempt_use_purchase_vat_goes_into_the_expense_cost(self):
        self.purchase("P-EX", "16-01-2026", "Audit Supplier", [{"description": "x", "quantity": "1", "unit_price": "200", "vat_rate": "11"}],
                      vat_use="exempt", expense_account="601100000")
        self.assertEqual(self.raw_balance("601100000"), Decimal("222.00"), "net 200 + non-deductible VAT 22")
        self.assertEqual(self.raw_balance("44210"), ZERO)
        self.assert_every_entry_balances()

    def test_12_non_deductible_line_part_has_no_input_vat(self):
        self.purchase("P-ND", "16-01-2026", "Audit Supplier",
                      [{"description": "x", "quantity": "1", "unit_price": "100", "deductible_subtotal": "100",
                        "non_deductible_subtotal": "40", "vat_rate": "11"}])
        self.assertEqual(self.raw_balance("44210"), Decimal("11.00"))
        self.assertEqual(self.raw_balance("601100001"), Decimal("40.00"))
        self.assertEqual(-self.raw_balance("401", prefix=True), Decimal("151.00"))

    def test_13_utilities_vat_edl_is_non_deductible_on_the_return(self):
        """Budget Law 2026 Art. 30 (as implemented from 10-02-2026): EDL / TEL / CELL / FUEL VAT is not deductible."""
        for number, supplier in (("EDL-1", "EDL"), ("TEL-1", "OGERO TEL"), ("CELL-1", "TOUCH CELL"), ("FUEL-1", "FUEL STATION")):
            self.purchase(number, "20-02-2026", supplier, [{"description": supplier, "quantity": "1", "unit_price": "100", "vat_rate": "11"}],
                          vat_use="utilities")
        result = vat_return.build_vat_return(self.db, 2026, 1)
        self.assertEqual(result["totals_lbp"]["restricted"], Decimal("44.00") * RATE)
        self.assertEqual(result["totals_lbp"]["total_input"], ZERO)

    def test_14_utilities_vat_is_in_the_expense_cost_before_the_quarter_settlement(self):
        """POLICY CHECK (the configured policy stated for this audit): non-deductible VAT on EDL, TEL, CELL and FUEL is part of
        the expense cost. Before the quarter-end settlement, the expense should already carry the VAT and the deductible VAT
        account should not show it as an asset."""
        self.purchase("EDL-2", "20-02-2026", "EDL", [{"description": "electricity", "quantity": "1", "unit_price": "100", "vat_rate": "11"}],
                      vat_use="utilities", expense_account="601100000")
        self.assertEqual(self.raw_balance("44210"), ZERO, "utilities VAT sits in deductible VAT 44210 until the settlement")
        self.assertEqual(self.raw_balance("601100000"), Decimal("111.00"))

    def test_15_utilities_settlement_does_not_book_the_vat_twice(self):
        """Approved policy (F-07): utilities VAT is in the expense when posted, so the quarter settlement adds no 6459 line
        for it, the VAT ledger agrees with the return, and the payable is unaffected by the utilities purchase."""
        self.sale("S-1", "15-02-2026", "Audit VAT Customer", [{"description": "x", "quantity": "1", "unit_price": "1000", "vat_rate": "11"}])
        self.purchase("EDL-3", "20-02-2026", "EDL", [{"description": "electricity", "quantity": "1", "unit_price": "100", "vat_rate": "11"}],
                      vat_use="utilities")
        result = vat_return.build_vat_return(self.db, 2026, 1)
        plan = vat_return.settlement_lines(self.db, result)
        expense_lines = [l for l in plan["lines"] if l["account_code"].startswith("6") and "utilities" in l["description"]]
        self.assertEqual(expense_lines, [])
        self.assertTrue(vat_return.ledger_check(self.db, result)["agreed"])
        self.assertEqual(plan["payable"], result["payable_lbp"])
        self.assertEqual(result["payable_lbp"], Decimal("9850000"))      # 110.00 x 89,500 = 9,845,000 rounded up to 10,000

    def test_15b_utilities_return_and_change_of_use_keep_cost_and_vat_consistent(self):
        inv = self.purchase("EDL-4", "20-02-2026", "EDL", [{"description": "electricity", "quantity": "4", "unit_price": "25", "vat_rate": "11"}],
                            vat_use="utilities", expense_account="601100000")
        with self.db.connect() as c:
            item_id = c.execute("SELECT id FROM invoice_items WHERE invoice_id=?", (inv,)).fetchone()[0]
        self.db.create_invoice_return(inv, [{"invoice_item_id": item_id, "item_id": item_id, "quantity": "1"}], "25-02-2026", self.uid, "audit-edl-ret")
        # 3 of 4 kept: cost 75.00 + VAT 8.25 ; no utilities VAT left in deductible VAT
        self.assertEqual(self.raw_balance("44210"), ZERO)
        self.assertEqual(self.raw_balance("601100000"), Decimal("83.25"))
        self.db.set_vat_classification("invoice", inv, use="taxable", user_id=self.uid)
        # the original becomes deductible again: its 11.00 returns to 44210; the return is still a utilities document, so its
        # 2.75 VAT credit and the reversal of its reclassification cancel out in 44210
        self.assertEqual(self.raw_balance("44210"), Decimal("11.00"))
        self.assert_every_entry_balances()

    def test_16_taxable_advance_splits_vat_out_of_the_receipt(self):
        party = self.db.save_party({"name": "Audit Advance Customer", "kind": "customer", "currency": "USD"}, self.uid)["id"]
        self.db.add_payment({"kind": "customer_receipt", "party_id": party, "payment_date": "10-01-2026", "currency": "USD",
                             "amount": "1110.00", "taxable_advance": True}, self.uid)
        # 1,110.00 / 1.11 = 1,000.00 base; VAT 110.00 on the advance date
        self.assertEqual(-self.raw_balance("4427", prefix=True), Decimal("110.00"))
        self.assertEqual(self.raw_balance("531"), Decimal("1110.00"))
        self.assert_every_entry_balances()


if __name__ == "__main__":
    unittest.main()
