"""AUDIT-FA / AUDIT-INV / AUDIT-PAY: fixed assets, inventory and payroll, checked against hand computations.

Payroll: the expected tax applies the CONFIGURED brackets with an independent progressive-tax routine written here. It
verifies the arithmetic, not whether the configured brackets/rates match the law (that is for the tax adviser).
"""
import unittest
from decimal import Decimal, ROUND_HALF_UP

from audit_base import D, SyntheticCompanyTest, ZERO
import fixed_assets  # noqa: E402
import inventory  # noqa: E402


def progressive_tax(annual_taxable, brackets):
    tax = ZERO; lower = ZERO
    for upper, rate in brackets:
        rate = Decimal(str(rate))
        if upper is None or annual_taxable <= Decimal(str(upper)):
            return tax + (annual_taxable - lower) * rate
        tax += (Decimal(str(upper)) - lower) * rate; lower = Decimal(str(upper))
    return tax


class AuditFixedAssets(SyntheticCompanyTest):
    def _asset(self, code="FA-1", cost="1000.00", residual="0", months=7, start="2026-01-01"):
        return fixed_assets.save_asset(self.db, {"asset_code": code, "name": "Audit machine", "acquired_on": start, "start_on": start,
                                                 "cost": cost, "residual": residual, "useful_months": months, "currency": "USD",
                                                 "frequency": "monthly", "asset_account": "2244", "depreciation_account": "6512",
                                                 "accumulated_account": "2824"}, user_id=self.uid)

    def test_01_straight_line_schedule_sums_to_depreciable_amount(self):
        asset = self._asset(cost="1000.00", months=7)
        rows = fixed_assets.schedule(self.db, asset["id"])
        amounts = [D(r["amount"]) for r in rows]
        # 1000/7 = 142.857...; cumulative rounding: 142.86, 142.85, 142.86, 142.86, 142.85, 142.86, 142.86
        self.assertEqual(sum(amounts, ZERO), Decimal("1000.00"))
        self.assertEqual(len(rows), 7)
        self.assertTrue(all(Decimal("142.85") <= a <= Decimal("142.86") for a in amounts))
        self.assertEqual(D(rows[-1]["net_book_value"]), ZERO)

    def test_02_residual_value_is_not_depreciated(self):
        asset = self._asset(code="FA-2", cost="10000.00", residual="1000.00", months=36)
        rows = fixed_assets.schedule(self.db, asset["id"])
        self.assertTrue(all(D(r["amount"]) == Decimal("250.00") for r in rows))
        self.assertEqual(D(rows[-1]["net_book_value"]), Decimal("1000.00"))

    def test_03_posted_depreciation_agrees_with_register_and_ledger(self):
        self.voucher("JV-BUY", "01-01-2026", [("2244", "1000.00", "0"), ("531", "0", "1000.00")])
        asset = self._asset(cost="1000.00", months=7)
        rows = fixed_assets.schedule(self.db, asset["id"])
        for row in rows[:3]:
            fixed_assets.post_period(self.db, asset["id"], row["period_end"], self.uid)
        expected = sum((D(r["amount"]) for r in rows[:3]), ZERO)
        self.assertEqual(self.raw_balance("6512"), expected)
        self.assertEqual(-self.raw_balance("2824"), expected)
        recon = fixed_assets.reconcile_gl(self.db, "2026-03-31")
        self.assertTrue(recon["agreed"], recon)
        with self.assertRaises(ValueError):
            fixed_assets.post_period(self.db, asset["id"], rows[2]["period_end"], self.uid)

    def test_04_disposal_derecognises_cost_and_accumulated_depreciation(self):
        self.voucher("JV-BUY", "01-01-2026", [("2244", "1000.00", "0"), ("531", "0", "1000.00")])
        asset = self._asset(cost="1000.00", months=7)
        rows = fixed_assets.schedule(self.db, asset["id"])
        for row in rows[:2]:
            fixed_assets.post_period(self.db, asset["id"], row["period_end"], self.uid)
        accumulated = sum((D(r["amount"]) for r in rows[:2]), ZERO)
        result = fixed_assets.dispose_asset(self.db, asset["id"], "2026-03-15", self.uid)
        self.assertEqual(D(result["book_value"]), Decimal("1000.00") - accumulated)
        self.assertEqual(self.raw_balance("2244"), ZERO)
        self.assertEqual(self.raw_balance("2824"), ZERO)
        self.assertEqual(self.raw_balance("6812"), Decimal("1000.00") - accumulated)

    def test_05_depreciation_cannot_skip_a_period(self):
        asset = self._asset(cost="1000.00", months=7)
        rows = fixed_assets.schedule(self.db, asset["id"])
        with self.assertRaises(ValueError):
            fixed_assets.post_period(self.db, asset["id"], rows[1]["period_end"], self.uid)


class AuditInventory(SyntheticCompanyTest):
    def setUp(self):
        super().setUp()
        inventory.save_item(self.db, {"name": "Audit widget", "sku": "AUD-W", "unit": "pcs"}, self.uid)
        self.wh = inventory.list_warehouses(self.db)[0]["id"]

    def _doc(self, kind, date, qty, cost="0", warehouse=None, **extra):
        header = {"doc_type": kind, "doc_date": date, "warehouse_id": warehouse or self.wh, **extra}
        return inventory.save_document(self.db, header, [{"sku": "AUD-W", "quantity": qty, "unit_cost": cost}], self.uid)

    def test_06_moving_average_cost_and_quantity(self):
        self._doc("receipt", "05-01-2026", "10", "10.00")
        self._doc("receipt", "06-01-2026", "10", "13.00")
        self._doc("issue", "07-01-2026", "5")
        # average after receipts: (100 + 130) / 20 = 11.50 ; 15 left x 11.50 = 172.50
        state = inventory.run_costing(self.db, "2026-01-31", "average")
        item = next(iter(state.values()))
        self.assertEqual(item["qty"], Decimal("15"))
        self.assertEqual(D(item["value"]).quantize(Decimal("0.01")), Decimal("172.50"))
        self.assertEqual(inventory.stock_value(self.db, "31-01-2026", "average"), Decimal("172.50"))

    def test_07_fifo_cost(self):
        self._doc("receipt", "05-01-2026", "10", "10.00")
        self._doc("receipt", "06-01-2026", "10", "13.00")
        self._doc("issue", "07-01-2026", "12")
        # FIFO: issue 10 @10 + 2 @13 ; remaining 8 @13 = 104.00
        self.assertEqual(inventory.stock_value(self.db, "31-01-2026", "fifo"), Decimal("104.00"))

    def test_08_negative_stock_is_refused(self):
        self._doc("receipt", "05-01-2026", "3", "10.00")
        with self.assertRaises(Exception):
            self._doc("issue", "06-01-2026", "4")

    def test_09_warehouse_transfer_keeps_total_quantity_and_value(self):
        second = inventory.save_warehouse(self.db, {"code": "W2", "name": "Audit second"}, self.uid)
        second_id = second["id"] if isinstance(second, dict) else second
        self._doc("receipt", "05-01-2026", "10", "10.00")
        self._doc("transfer", "06-01-2026", "4", to_warehouse_id=second_id)
        state = next(iter(inventory.run_costing(self.db, "2026-01-31", "average").values()))
        self.assertEqual(state["qty"], Decimal("10"))
        self.assertEqual(state["by_warehouse"].get(second_id), Decimal("4"))
        self.assertEqual(inventory.stock_value(self.db, "31-01-2026", "average"), Decimal("100.00"))


class AuditPayroll(SyntheticCompanyTest):
    def setUp(self):
        super().setUp()
        self.db.apply_lebanese_payroll_rules(self.uid)
        self.settings = self.db.payroll_settings_for("2026-05-31")

    def _independent(self, monthly):
        s = self.settings
        monthly = Decimal(monthly)
        annual_taxable = max(ZERO, monthly * 12 - Decimal(s["single_allowance"]))
        tax = progressive_tax(annual_taxable, s["tax_brackets"]) / 12
        step = Decimal(s["tax_rounding"] or "0")
        if step:
            tax = (tax / step).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * step
        nssf_emp = min(monthly, Decimal(s["employee_ceiling"])) * Decimal(s["employee_nssf_rate"])
        medical = min(monthly, Decimal(s["medical_ceiling"])) * Decimal(s["medical_rate"])
        family = min(monthly, Decimal(s["family_ceiling"])) * Decimal(s["family_rate"])
        end_service = (min(monthly, Decimal(s["end_service_ceiling"])) if Decimal(s["end_service_ceiling"]) else monthly) * Decimal(s["end_service_rate"])
        return {"income_tax": tax, "employee_nssf": nssf_emp, "employer_medical": medical, "employer_family": family,
                "employer_end_service": end_service, "net_salary": monthly - tax - nssf_emp}

    def test_10_monthly_payroll_matches_independent_computation(self):
        for monthly in ("60000000", "200000000"):
            emp = self.db.save_employee({"full_name": f"Audit Emp {monthly}", "base_salary": monthly, "currency": "LBP",
                                         "hire_date": "01-01-2026"}, self.uid)
            calc = self.db.calculate_payroll({"employee_id": emp["id"], "period_date": "31-05-2026"})
            expected = self._independent(monthly)
            for key, value in expected.items():
                self.assertEqual(D(calc[key]).quantize(Decimal("0.01")), value.quantize(Decimal("0.01")), f"{key} for salary {monthly}")

    def test_11_posted_payroll_journal_balances_and_maps_amounts(self):
        emp = self.db.save_employee({"full_name": "Audit Post", "base_salary": "60000000", "currency": "LBP", "hire_date": "01-01-2026"}, self.uid)
        record = self.db.save_payroll({"employee_id": emp["id"], "period_date": "31-05-2026"}, self.uid)
        record_id = record["id"] if isinstance(record, dict) else record
        self.db.post_payroll(record_id, self.uid)
        self.assert_every_entry_balances()
        expected = self._independent("60000000")
        with self.db.connect() as c:
            lines = [dict(r) for r in c.execute("""SELECT a.code,j.debit,j.credit FROM journal_lines j JOIN accounts a ON a.id=j.account_id
                JOIN journal_entries e ON e.id=j.entry_id WHERE e.source_type='payroll'""")]
        credits = {l["code"]: D(l["credit"]) for l in lines if D(l["credit"])}
        self.assertIn(expected["net_salary"].quantize(Decimal("0.01")), [v.quantize(Decimal("0.01")) for v in credits.values()])
        self.assertIn(expected["income_tax"].quantize(Decimal("0.01")), [v.quantize(Decimal("0.01")) for v in credits.values()])
        employer = expected["employer_medical"] + expected["employer_family"] + expected["employer_end_service"]
        self.assertIn((expected["employee_nssf"] + employer).quantize(Decimal("0.01")), [v.quantize(Decimal("0.01")) for v in credits.values()])
        with self.assertRaises(ValueError):
            self.db.post_payroll(record_id, self.uid)

    def test_12_partial_month_prorates_salary_by_calendar_days(self):
        emp = self.db.save_employee({"full_name": "Audit Partial", "base_salary": "31000000", "currency": "LBP",
                                     "hire_date": "11-05-2026"}, self.uid)
        calc = self.db.calculate_payroll({"employee_id": emp["id"], "period_date": "31-05-2026"})
        self.assertEqual(D(calc["salary"]), Decimal("31000000") * 21 / 31)


if __name__ == "__main__":
    unittest.main()
