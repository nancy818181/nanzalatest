"""2.9.170: reports compared with figures worked out by hand (an invented company, rate 89,500; from 01-09-2026: 90,000; EUR 1.10, then 1.20)."""
import tests_setup  # noqa: F401
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from database import Database

DAY = "2026-12-31"


class Figures(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup)
        self.db = Database(Path(folder.name) / "t.db"); self.db.initialize("secret12345")
        for start, end, source, target, rate in (("01-01-2026", "31-08-2026", "USD", "LBP", "89500"), ("01-09-2026", "31-12-2026", "USD", "LBP", "90000"),
                                                 ("01-01-2026", "30-06-2026", "EUR", "USD", "1.10"), ("01-07-2026", "31-12-2026", "EUR", "USD", "1.20")):
            self.db.save_exchange_rate({"date_from": start, "date_to": end, "from_currency": source, "to_currency": target, "rate": rate}, 1)

    def invoice(self, kind, who, day, currency, amount):
        return self.db.create_manual_invoice({"invoice_date": day, "party_name": who, "kind": kind, "currency": currency}, [{"description": "x", "quantity": 1, "unit_price": amount}], 1)

    def test_the_13_weeks_count_what_is_really_open(self):
        """Sale 10,000 + 1,100, 6,000 received; purchase 4,000 + 440, 2,000 paid; neither allocated. In 5,100; out 2,440 + VAT (1,100 - 440) 660 = 3,100."""
        import cash_forecast_13_week
        self.invoice("sale", "Client A", "15-01-2026", "USD", 10000); self.invoice("purchase", "Supplier B", "20-02-2026", "USD", 4000)
        party = {p["name"]: p["id"] for p in self.db.list_parties()}
        for kind, who, amount in (("customer_receipt", "Client A", "6000"), ("supplier_payment", "Supplier B", "2000")):
            self.db.add_payment({"kind": kind, "party_id": party[who], "payment_date": "2026-03-15", "amount": amount, "currency": "USD", "account_code": "531"}, 1)
        rows = [r for r in cash_forecast_13_week.build(self.db, date(2026, 12, 31))["rows"] if r["currency"] == "USD"]
        self.assertEqual((sum(r["cash_in"] for r in rows), sum(r["cash_out"] for r in rows), rows[0]["opening"], rows[-1]["closing"]), (5100, 3100, 4000, 6000))

    def test_the_ageing_of_the_pack_is_the_balance_sheet(self):
        """EUR 1,110 at 1.10 = 1,221.00 and EUR 555 at 1.20 = 666.00: 1,887.00 in the ageing and in the balance sheet."""
        import management_pack
        self.invoice("sale", "Client C", "10-03-2026", "EUR", 1000); self.invoice("sale", "Client C", "12-08-2026", "EUR", 500)
        pack = management_pack.build(self.db, DAY, "USD")
        customers = [row for section in pack["sections"] for row in section["rows"] if row[0] == "Customers"]
        self.assertEqual((customers[0][1], customers[1][6]), (1887.0, 1887.0))

    def test_two_equal_lines_of_one_bank_statement(self):
        import bank_rec
        rows = [{"date": "14-07-2026", "description": "ATM", "amount": "-100"}] * 2 + [{"date": "31-07-2026", "description": "Charges", "amount": "-12"}]
        self.assertEqual((bank_rec.add_statement_lines(self.db, "512", "USD", rows, 1), bank_rec.add_statement_lines(self.db, "512", "USD", rows, 1)), (3, 0))

    def test_r5_r6_r10_of_a_salary_in_usd(self):
        """2,000 USD = 179,000,000 LBP. Employee 3% of 120,000,000 = 3,600,000; employer 9,600,000 + 1,680,000 + 15,215,000 = 26,495,000. Service 2 years: 360,000,000."""
        import payroll_extras
        import payroll_reports
        self.db.apply_lebanese_payroll_rules(1)
        worker = self.db.save_employee({"full_name": "Test U", "hire_date": "01-01-2025", "currency": "USD", "base_salary": "2000"}, 1)
        self.db.post_payroll(self.db.save_payroll({"employee_id": worker["id"], "period_date": "31-05-2026"}, 1)["id"], 1)
        for report, period, index in (("R10", "quarterly", 2), ("R5", "yearly", 1), ("R6", "yearly", 1)):
            total = payroll_reports.build_payroll_report(self.db, report, period, 2026, index)["summary"]["employee"]
            self.assertEqual((total["employee_nssf"], total["employer_nssf"]), (3600000, 26495000), report)
        service = payroll_extras.eos_provision(self.db, DAY)["rows"][0]
        self.assertEqual((service["years"], service["indemnity_lbp"]), (Decimal("2.00"), 360000000))


class OneCurrency(Figures):
    """USD 10,000 + 1,100 sale; EUR 1,000 + 110 sale at 1.10; LBP 9,000,000 rent at 90,000 = 100.00. In USD: customers 12,321.00, revenue 11,100.00, rent 100.00."""

    def test_every_report_with_every_currency_in_usd_or_only_the_usd(self):
        self.invoice("sale", "Client A", "15-01-2026", "USD", 10000); self.invoice("sale", "Client C", "10-03-2026", "EUR", 1000)
        self.db.save_journal_voucher({"entry_number": "R-1", "entry_date": "2026-10-10", "currency": "LBP"},
                                     [{"account_code": "601100000", "debit": "9000000"}, {"account_code": "531", "credit": "9000000"}], 1)
        db = self.db; days = ("2026-01-01", DAY)

        def total(rows, start, field, code="account_code"): return round(sum(float(r[field]) for r in rows if str(r[code]).startswith(start)), 2)
        for convert, customers, revenue, rent, vat in ((True, 12321, 11100, 100, 1221), (False, 11100, 10000, 0, 1100)):
            ledger = (db.general_ledger_converted(None, *days, "USD") if convert else db.general_ledger(None, *days, "USD"))["items"]
            self.assertEqual((total(ledger, "411", "debit"), total(ledger, "7", "credit"), total(ledger, "6", "debit")), (customers, revenue, rent))
            last = {r["account_code"]: r["balance"] for r in ledger}; self.assertEqual(round(sum(v for k, v in last.items() if k.startswith("411")), 2), customers)
            compared = db.comparative_reports(*days, "USD", convert=convert)["items"]
            self.assertEqual((total(compared, "7", "current", "code"), total(compared, "6", "current", "code")), (revenue, rent))
            balance = db.comparative_trial_balance(*days, "USD", convert=convert)["items"]
            self.assertEqual((total(balance, "411", "current_closing", "code"), round(sum(float(r["current_closing"]) for r in balance), 2)), (customers, 0))
            summary = (db.vat_report_converted if convert else db.vat_report)(*days, "USD")["summary"][0]; self.assertEqual(round(summary["vat_payable"], 2), vat)


class YearsOfService(unittest.TestCase):
    def test_complete_years_and_days(self):
        from payroll_extras import _years
        for start, end, expected in (("2025-01-01", "2026-12-31", 2), ("2026-01-01", "2026-12-31", 1), ("2024-02-29", "2025-02-28", 1), ("2026-07-01", "2026-06-01", 0)):
            self.assertEqual(_years(start, end), expected, start)
        self.assertEqual(_years("2026-01-01", "2026-01-31"), Decimal(31) / 365)


if __name__ == "__main__": unittest.main()
