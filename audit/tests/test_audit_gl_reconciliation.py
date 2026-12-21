"""AUDIT-GL: independent reconciliation of a synthetic USD company (FY 2026).

Scenario (literal inputs; expected values worked out by hand below, in Decimal):
  JV-OPEN 01-01-2026  Dr 531 cash 50,000.00 / Cr 1013 capital 50,000.00
  S-1     15-01-2026  Customer A: 3 x 333.33, VAT 11%          -> net 999.99, VAT 110.00 (109.9989), total 1,109.99
  S-2     10-02-2026  Customer B: 1 x 2,500.00, 10% discount    -> net 2,250.00, VAT 247.50, total 2,497.50
  P-1     05-02-2026  Supplier X: 2 x 400.005, VAT 11%          -> net 800.01 (800.010), VAT 88.00 (88.0011), total 888.01
  RV      20-02-2026  Receipt from A 400.00 allocated to S-1
  PV      28-02-2026  Payment to X 888.01 allocated to P-1

Expected (hand computation):
  cash 531            = 50,000.00 + 400.00 - 888.01             = 49,511.99 Dr
  receivables A / B   = 709.99 / 2,497.50                        = 3,207.49 Dr
  input VAT 44210     = 88.00 Dr ; output VAT 4427 = 357.50 Cr
  supplier X          = 0.00
  revenue 713         = 3,249.99 Cr ; purchases 601100000 = 800.01 Dr
  net income          = 2,449.98
  assets 52,807.48    = liabilities 357.50 + equity 50,000.00 + result 2,449.98
"""
import unittest
from decimal import Decimal

from audit_base import D, SyntheticCompanyTest, ZERO

EXP = {
    "cash": Decimal("49511.99"), "ar_a": Decimal("709.99"), "ar_b": Decimal("2497.50"),
    "vat_in": Decimal("88.00"), "vat_out": Decimal("357.50"), "revenue": Decimal("3249.99"),
    "purchases": Decimal("800.01"), "net_income": Decimal("2449.98"), "capital": Decimal("50000.00"),
    "assets": Decimal("52807.48"), "liabilities": Decimal("357.50"),
    "tb_total": Decimal("50000.00") + Decimal("1109.99") + Decimal("2497.50") + Decimal("888.01")
                + Decimal("400.00") + Decimal("888.01"),
}


class AuditGeneralLedgerReconciliation(SyntheticCompanyTest):
    def setUp(self):
        super().setUp()
        self.voucher("JV-OPEN", "01-01-2026", [("531", "50000.00", "0"), ("1013", "0", "50000.00")])
        self.s1 = self.sale("S-1", "15-01-2026", "Audit Customer A",
                            [{"description": "Service", "quantity": "3", "unit_price": "333.33", "vat_rate": "11"}])
        self.s2 = self.sale("S-2", "10-02-2026", "Audit Customer B",
                            [{"description": "Service", "quantity": "1", "unit_price": "2500.00", "vat_rate": "11",
                              "discount_percent": "10"}])
        self.p1 = self.purchase("P-1", "05-02-2026", "Audit Supplier X",
                                [{"description": "Goods", "quantity": "2", "unit_price": "400.005", "vat_rate": "11"}])
        self.cust_a = self.invoice_party(self.s1)
        self.cust_b = self.invoice_party(self.s2)
        self.supp_x = self.invoice_party(self.p1)
        self.db.add_payment({"kind": "customer_receipt", "party_id": self.cust_a, "payment_date": "20-02-2026",
                             "currency": "USD", "amount": "400.00", "allocations": [{"invoice_id": self.s1, "amount": "400.00"}]},
                            self.uid)
        self.db.add_payment({"kind": "supplier_payment", "party_id": self.supp_x, "payment_date": "28-02-2026",
                             "currency": "USD", "amount": "888.01", "allocations": [{"invoice_id": self.p1, "amount": "888.01"}]},
                            self.uid)

    def test_01_every_stored_entry_balances_exactly(self):
        self.assert_every_entry_balances()

    def test_02_invoice_amounts_match_independent_vat_computation(self):
        expected = {self.s1: ("999.99", "110.00", "1109.99"), self.s2: ("2250.00", "247.50", "2497.50"),
                    self.p1: ("800.01", "88.00", "888.01")}
        with self.db.connect() as c:
            for invoice_id, (net, vat, total) in expected.items():
                row = c.execute("SELECT subtotal,vat,total FROM invoices WHERE id=?", (invoice_id,)).fetchone()
                self.assertEqual((D(row["subtotal"]), D(row["vat"]), D(row["total"])), (D(net), D(vat), D(total)))

    def test_03_raw_ledger_balances_match_hand_computation(self):
        self.assertEqual(self.raw_balance("531"), EXP["cash"])
        self.assertEqual(self.raw_balance("44210"), EXP["vat_in"])
        self.assertEqual(-self.raw_balance("4427"), EXP["vat_out"])
        self.assertEqual(-self.raw_balance("713"), EXP["revenue"])
        self.assertEqual(self.raw_balance("601100000"), EXP["purchases"])

    def test_04_trial_balance_totals_and_accounts(self):
        rows = [r for r in self.db.trial_balance(to_date="31-12-2026") if r["currency"] == "USD"]
        debit = sum((D(r["debit"]) for r in rows), ZERO)
        credit = sum((D(r["credit"]) for r in rows), ZERO)
        self.assertEqual(debit, credit, "trial balance debit total must equal credit total")
        self.assertEqual(debit, EXP["tb_total"], "trial balance turnover must equal the sum of all postings")
        by_code = {}
        for r in rows:
            by_code[r["code"]] = by_code.get(r["code"], ZERO) + D(r["balance"])
        self.assertEqual(by_code.get("531"), EXP["cash"])
        self.assertEqual(by_code.get("4427"), -EXP["vat_out"])
        self.assertEqual(by_code.get("44210"), EXP["vat_in"])
        receivables = sum((v for k, v in by_code.items() if k.startswith("411")), ZERO)
        self.assertEqual(receivables, EXP["ar_a"] + EXP["ar_b"])
        payables = sum((v for k, v in by_code.items() if k.startswith("401")), ZERO)
        self.assertEqual(payables, ZERO)

    def test_05_trial_balance_agrees_with_general_ledger_for_every_account(self):
        tb = {}
        for r in self.db.trial_balance(to_date="31-12-2026"):
            if r["currency"] == "USD":
                tb[r["code"]] = tb.get(r["code"], ZERO) + D(r["balance"])
        for code, balance in tb.items():
            gl = self.db.general_ledger(account_code=code, to_date="31-12-2026", currency="USD")
            gl_rows = gl if isinstance(gl, list) else gl.get("items", gl.get("lines", []))
            movement = sum((D(x.get("debit")) - D(x.get("credit")) for x in gl_rows), ZERO)
            self.assertEqual(movement, balance, f"GL movement of {code} differs from trial balance")

    def test_06_profit_and_loss_net_income(self):
        pnl = [r for r in self.db.profit_and_loss(to_date="31-12-2026", currency="USD")]
        income = sum((D(r["amount"]) for r in pnl if r["type"] == "income"), ZERO)
        expense = sum((D(r["amount"]) for r in pnl if r["type"] == "expense"), ZERO)
        self.assertEqual(income, EXP["revenue"])
        self.assertEqual(expense, EXP["purchases"])
        self.assertEqual(income - expense, EXP["net_income"])

    def test_07_balance_sheet_balances_and_matches_hand_totals(self):
        rows = self.db.balance_sheet(to_date="31-12-2026", currency="USD")
        totals = {}
        for r in rows:
            totals[r["type"]] = totals.get(r["type"], ZERO) + D(r["balance"])
        assets = totals.get("asset", ZERO)
        liabilities = -totals.get("liability", ZERO)
        equity = -totals.get("equity", ZERO)
        self.assertEqual(assets, EXP["assets"])
        self.assertEqual(liabilities, EXP["liabilities"])
        # equity rows may or may not include the current result; the statement must balance either way
        result_in_equity = equity - EXP["capital"]
        self.assertIn(result_in_equity, (ZERO, EXP["net_income"]))
        self.assertEqual(assets, liabilities + EXP["capital"] + EXP["net_income"],
                         "assets must equal liabilities + capital + current-year result")

    def test_08_cash_flow_net_equals_change_in_cash(self):
        rows = self.db.cash_flow(from_date="01-01-2026", to_date="31-12-2026", currency="USD")
        net = sum((D(r["net"]) for r in rows), ZERO)
        self.assertEqual(net, EXP["cash"], "cash-flow net movement must equal closing minus opening cash (0)")

    def test_09_customer_statements_agree_with_receivable_ledger(self):
        for party, expected in ((self.cust_a, EXP["ar_a"]), (self.cust_b, EXP["ar_b"])):
            st = self.db.statement_of_account(party, to_date="31-12-2026")
            closing = D(st["items"][-1]["balance"]) if st["items"] else ZERO
            self.assertEqual(closing, expected)
            with self.db.connect() as c:
                account = c.execute("SELECT account_number FROM parties WHERE id=?", (party,)).fetchone()[0]
            self.assertEqual(self.raw_balance(account), expected, "party sub-ledger must equal its GL account")

    def test_10_supplier_statement_is_settled(self):
        st = self.db.statement_of_account(self.supp_x, to_date="31-12-2026")
        closing = D(st["items"][-1]["balance"]) if st["items"] else ZERO
        self.assertEqual(closing, ZERO)

    def test_11_ageing_outstanding_equals_receivable_ledger(self):
        rows = self.db.aging_report(as_of_date="31-12-2026", kind="customer")
        outstanding = sum((D(r["outstanding"]) for r in rows), ZERO)
        self.assertEqual(outstanding, EXP["ar_a"] + EXP["ar_b"])
        by_invoice = {r["invoice_number"]: D(r["outstanding"]) for r in rows}
        self.assertEqual(by_invoice, {"S-1": EXP["ar_a"], "S-2": EXP["ar_b"]})

    def test_12_vat_report_agrees_with_vat_control_accounts(self):
        report = self.db.vat_report(from_date="01-01-2026", to_date="31-03-2026")
        usd = [s for s in report["summary"] if s["currency"] == "USD"][0]
        self.assertEqual(D(usd["sales_vat"]), EXP["vat_out"])
        self.assertEqual(D(usd["purchase_vat"]) + D(usd["expense_vat"]), EXP["vat_in"])
        self.assertEqual(D(usd["vat_payable"]), EXP["vat_out"] - EXP["vat_in"])

    def test_13_invoice_paid_amounts_agree_with_allocations(self):
        a = self.db.get_invoice(self.s1)
        self.assertEqual(D(a["outstanding"]), EXP["ar_a"])
        self.assertEqual(a["payment_status"], "partial")
        p = self.db.get_invoice(self.p1)
        self.assertEqual(D(p["outstanding"]), ZERO)
        self.assertEqual(p["payment_status"], "paid")

    def test_15_statement_of_changes_in_equity_and_built_in_checks(self):
        """Statement of changes in equity (financial_statements.period_data, USD basis): opening equity 0 before the
        1 January capital, closing equity = capital 50,000.00 + result 2,449.98; the program's own reconciliation rows
        (financial position, cash movement, unmapped accounts) must all be zero."""
        import financial_statements as fs
        data = fs.period_data(self.db, "2026-01-01", "2026-12-31", "USD", "2026")
        self.assertEqual(D(data["profit"]), EXP["net_income"])
        self.assertEqual(D(data["equity_close"]), EXP["capital"] + EXP["net_income"])
        checks = {row[0]: D(row[1]) for row in fs.reconciliation_rows([data])}
        self.assertEqual(checks, {k: ZERO for k in checks}, checks)

    def test_14_invoice_amount_paid_field_is_consistent_with_settlement(self):
        """F-13 (owner approved 21-12-2026). amount_paid is the amount paid WITH the invoice (it drives the invoice's own cash
        entry, so it is not overwritten); receipts allocated later are in settled_amount. The invoice list and its Excel
        export must show the settled amount: 400.00 here, not 0."""
        import tempfile, os
        from openpyxl import load_workbook
        from report_export import INVOICE_EXPORT_HEADERS, invoice_export_rows, export_excel
        self.assertEqual(D(self.db.get_invoice(self.s1)["amount_paid"]), ZERO)
        listed = next(r for r in self.db.list_invoices() if r["id"] == self.s1)
        self.assertEqual(D(listed["settled_amount"]), D("400.00"))
        self.assertEqual(D(listed["outstanding"]), D("709.99"))
        self.assertEqual(listed["payment_status"], "partial")
        column = INVOICE_EXPORT_HEADERS.index("Paid Amount")
        row = next(r for r in invoice_export_rows(self.db.list_invoices()) if r[0] == "S-1")
        self.assertEqual(D(row[column]), D("400.00"))
        path = os.path.join(tempfile.mkdtemp(prefix="audit-export-"), "invoices.xlsx")
        export_excel(path, "Invoices", INVOICE_EXPORT_HEADERS, [row])
        sheet = load_workbook(path).active
        self.assertEqual(sheet.cell(4, column + 1).value, "Paid Amount")
        self.assertEqual(D(sheet.cell(5, column + 1).value), D("400.00"))

    def test_14b_invoice_list_amounts_are_exact_for_large_lbp(self):
        """F-12: settled / outstanding of the invoice list are added in Decimal (REAL lost cents above ~10^14 LBP)."""
        inv = self.sale("S-BIG", "10-03-2026", "Audit Big LBP",
                        [{"description": "x", "quantity": "1", "unit_price": "377593196874477.61", "vat_rate": "0"}], currency="LBP")
        party = self.invoice_party(inv)
        self.db.add_payment({"kind": "customer_receipt", "party_id": party, "payment_date": "11-03-2026", "currency": "LBP",
                             "amount": "1236.47", "allocations": [{"invoice_id": inv, "amount": "1236.47"}]}, self.uid)
        listed = next(r for r in self.db.list_invoices() if r["id"] == inv)
        self.assertEqual(D(listed["total"]), D("377593196874477.61"))
        self.assertEqual(D(listed["settled_amount"]), D("1236.47"))
        self.assertEqual(D(listed["outstanding"]), D("377593196873241.14"))

if __name__ == "__main__":
    unittest.main()
