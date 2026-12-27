"""2.9.157: a payroll year of invented employees against a calculation written apart (Decimal, from the law), the example of the employer
guide of the Ministry of Finance (2019, p. 49-51), NSSF declarations, and Edit / Delete of a month already in the accounts."""
import tests_setup  # noqa: F401
import calendar
import sqlite3
import tempfile
import unittest
from decimal import ROUND_CEILING, Decimal as D
from pathlib import Path

import payroll_extras
import payroll_payments
import payroll_reports
from database import Database

BANDS = ((360, 2), (540, 4), (900, 7), (1800, 11), (3600, 15), (6300, 20), (None, 25))  # Law 324/2024: width in millions of LBP, percent


def yearly_tax(taxable, months=D(12)):
    left = max(D(0), taxable); total = D(0)
    for width, percent in BANDS:
        part = left if width is None else min(left, D(width) * 1000000 * months / 12); total += part * percent / 100; left -= part
    return total


class PayrollYear(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup)
        self.db = Database(Path(folder.name) / "p.db"); self.db.initialize("secret12345"); self.addCleanup(self.db.release)
        self.db.apply_lebanese_payroll_rules(1); self.count = 0

    def employee(self, **fields):
        self.count += 1
        return self.db.save_employee({"employee_number": f"1000{self.count:05d}", "full_name": f"Person {self.count}", "currency": "LBP", "nationality": "Lebanese",
                                      "hire_date": "01-01-2020", **{k: str(v) for k, v in fields.items()}}, 1)

    def month(self, employee, month, year=2026, **pay):
        day = f"{calendar.monthrange(year, month)[1]:02d}-{month:02d}-{year}"
        saved = self.db.save_payroll({"employee_id": employee["id"], "period_date": day, **{k: str(v) for k, v in pay.items()}}, 1)
        return self.db.post_payroll(saved["id"], 1)

    def lines(self):
        with self.db.connect() as c:
            return sorted(tuple(r) for r in c.execute("""SELECT e.entry_number,a.code,l.debit,l.credit,l.amount_lbp,l.amount_usd FROM journal_lines l
                JOIN journal_entries e ON e.id=l.entry_id JOIN accounts a ON a.id=l.account_id"""))


class OfficialExampleTest(PayrollYear):
    def test_example_of_the_ministry_of_finance_guide(self):
        brackets = [[6000000, .02], [15000000, .04], [30000000, .07], [60000000, .11], [120000000, .15], [225000000, .20], [None, .25]]
        with self.db.connect() as c: c.execute("DELETE FROM payroll_settings")
        self.db.save_payroll_settings({"date_from": "01-01-2019", "tax_brackets": brackets, "single_allowance": "7500000", "spouse_allowance": "2500000",
            "child_allowance": "500000", "employee_nssf_rate": "0.03", "medical_rate": "0.08", "end_service_rate": "0.085", "family_rate": "0.06",
            "employee_ceiling": "2500000", "medical_ceiling": "2500000", "family_ceiling": "1500000", "end_service_ceiling": "0", "transport_daily_exempt": "8000",
            "tax_rounding": "0"}, 1)
        # the spouse deduction starts on 15 April (16 of 30 days), a child is born on 6 June (25 of 30 days)
        person = self.employee(base_salary=1000000, hire_date="01-01-2018", marital_status="married", marriage_date="15-04-2019", children=1, children_birth_dates="06-06-2019")
        transport = (200000, 168000, 160000, 184000, 160000, 136000, 160000, 184000, 144000); extra = {1: 450000, 6: 600000, 8: 200000}
        printed = (23000, 5000, 5000, 3778, 3334, 14638, 2500, 6500, 2500)
        taxable = D(0)
        for month, (ride, tax) in enumerate(zip(transport, printed), 1):
            saved = self.month(person, month, 2019, transport=ride, transport_days=ride // 8000, overtime=extra.get(month, 0)); taxable += D(str(saved["taxable_salary"]))
            self.assertAlmostEqual(float(saved["income_tax_lbp"]), tax, delta=1.5, msg=month)
        self.assertAlmostEqual(float(taxable), 3312501, delta=1.5)


class FullYearTest(PayrollYear):
    def test_twelve_months_four_quarters_and_the_year(self):
        people = {  # fields, {month: pay}, income of the year, family deduction of the year, months worked - each worked out by hand
            "single": (dict(base_salary=100000000), {}, D(1200000000), D(450000000), D(12)),
            "both work, 2 children": (dict(base_salary=150000000, marital_status="married", children=2, spouse_works=1), {}, D(1800000000), D(495000000), D(12)),
            "married 15-03, birth 06-06": (dict(base_salary=150000000, marital_status="married", children=1, marriage_date="15-03-2026", children_birth_dates="06-06-2026"), {},
                D(1800000000), D(450000000) + D(225000000) * 286 / 360 + D(45000000) * 205 / 360, D(12)),
            "hired 1 July": (dict(base_salary=150000000, hire_date="01-07-2026"), {}, D(900000000), D(225000000), D(6)),
            "left 10 September": (dict(base_salary=90000000, leave_date="10-09-2026"), {}, D(750000000), D(450000000) * 250 / 360, D(250) / 30),
            "raise in July": (dict(base_salary=80000000), {m: dict(salary=160000000) for m in range(7, 13)}, D(1440000000), D(450000000), D(12)),
            "one month with a bonus": (dict(base_salary=60000000, leave_date="31-01-2026"), {1: dict(bonus=100000000)}, D(160000000), D(37500000), D(1)),
            "one large commission": (dict(base_salary=60000000), {1: dict(commission=900000000)}, D(1620000000), D(450000000), D(12)),
            "no family, no end of service": (dict(base_salary=130000000, nssf_no_end_service=1, nssf_no_family=1), {}, D(1560000000), D(450000000), D(12))}
        ids = {}
        for name, (fields, pay, *_rest) in people.items():
            person = self.employee(**fields); ids[person["id"]] = name; first = int(fields.get("hire_date", "01-01-2026")[3:5]); last = int(fields.get("leave_date", "31-12-2026")[3:5])
            for month in range(first, last + 1): saved = self.month(person, month, **pay.get(month, {}))
            if name == "one large commission": self.assertTrue(any("return it to the employee" in note for note in __import__("json").loads(saved["compliance_notes"])))
        records = self.db.list_payroll()
        for item in self.db.yearly_tax_check(2026, records):
            name = ids[item["employee_id"]]; _f, _p, income, deduction, months = people[name]
            with self.subTest(name):
                self.assertEqual((item["income"], round(item["deduction"], 6)), (income, round(deduction, 6)))
                due = yearly_tax(income - deduction, months); self.assertAlmostEqual(item["due"], due, 4)
                self.assertAlmostEqual(sum(float(r["taxable_salary"]) for r in records if r["employee_id"] == item["employee_id"]), float(income - deduction), delta=0.05)
                if name == "one large commission": self.assertGreater(item["difference"], D(80000000))  # withheld at once, more than the year: shown, never hidden
                else: self.assertEqual(item["withheld"], (due / 10000).to_integral_value(ROUND_CEILING) * 10000)
        audit = payroll_reports.build_payroll_report(self.db, "AUDIT", "yearly", 2026); self.assertFalse(audit["ok"])
        self.assertEqual([row[1] for row in audit["sections"][3]["rows"][:-1] if not row[-1].startswith("OK")], ["Person 8"])
        for report, section, column in (("NSSF", 0, 11), ("R10_BOXES", 0, -1)):
            total = lambda kind, index: payroll_reports.build_payroll_report(self.db, report, kind, 2026, index)["sections"][section]["rows"][-1][column]
            year = total("yearly", 1); self.assertGreater(year, 0)
            self.assertEqual([sum(total("quarterly", q) for q in range(1, 5)), sum(total("monthly", m) for m in range(1, 13))], [year, year])
        balance = {}
        for number, _code, debit, credit, *_x in self.lines(): balance[number] = balance.get(number, D(0)) + D(debit) - D(credit)
        self.assertEqual((len(balance), set(balance.values())), (len(records), {D(0)}))

    def test_a_branch_the_employee_is_not_in_is_not_declared(self):
        self.month(self.employee(base_salary=100000000), 1); self.month(self.employee(base_salary=100000000, nssf_no_end_service=1, nssf_no_family=1), 1)
        self.month(self.employee(base_salary=100000000, birth_date="01-01-1955"), 1)  # over 64
        got = payroll_reports.build_payroll_report(self.db, "NSSF", "monthly", 2026, 1)["summary"]
        self.assertEqual([got[k] for k in ("sick_base", "employee", "employer_sick", "family_base", "family", "eos_base", "eos")],
                         [300000000, 9000000, 24000000, 36000000, 2160000, 100000000, 8500000])

    def test_family_allowance_of_2027(self):
        person = self.employee(base_salary=100000000, marital_status="married", children=6)
        self.assertEqual([self.month(person, m, y)["family_allowance"] for y, m in ((2026, 4), (2026, 12), (2027, 1))], ["4500000.0", "7875000.0", "11000000.0"])

    def test_a_salary_in_usd_declares_round_lbp_amounts(self):
        self.db.save_exchange_rate({"rate_date": "01-01-2026", "from_currency": "USD", "to_currency": "LBP", "rate": "89500"}, 1)
        self.month(self.employee(base_salary="2000.55", currency="USD", marital_status="married", children=1), 6)
        got = payroll_reports.build_payroll_report(self.db, "NSSF", "monthly", 2026, 6)["summary"]
        self.assertEqual([got[k] for k in ("allowance", "employee", "employer_sick", "family")], [3255000, 3600000, 9600000, 1680000])

    def test_a_tax_already_round_is_not_rounded_again(self):
        # 487,000,000 a month, both work, 4 children (deduction 540,000,000): 545,400,000 on 5,304,000,000 a year = 45,450,000 a month exactly, every month
        person = self.employee(base_salary=487000000, marital_status="married", children=4, spouse_works=1)
        self.assertEqual({self.month(person, m)["income_tax_lbp"] for m in range(1, 13)}, {"45450000.0"})

    def test_payslip_adds_up_and_end_of_service_keeps_everyone(self):
        person = self.employee(base_salary=100000000, marital_status="married", children=1, nssf_no_end_service=0)
        self.db.post_payroll(self.db.save_payroll({"employee_id": person["id"], "period_date": "31-01-2026", "allowances": {"cost_of_living": "5000000"}}, 1)["id"], 1)
        rows = payroll_extras.payslip_sections(self.db, "2026-01-31")[0]["rows"]; names = [r[0] for r in rows]; gross, net = names.index("GROSS SALARY"), names.index("NET SALARY")
        self.assertEqual((sum(r[1] for r in rows[:gross]), sum(r[1] for r in rows[gross:net])), (rows[gross][1], rows[net][1])); self.assertEqual(rows[gross][1], 105000000)
        self.assertEqual(len(payroll_extras.eos_provision(self.db, "2026-01-31")["rows"]), 1)


class EditDeleteTest(PayrollYear):
    def setUp(self):
        super().setUp(); self.person = self.employee(base_salary=100000000)
        for month in range(1, 7): self.month(self.person, month)
        self.rows = {int(r["period_date"][5:7]): r for r in self.db.list_payroll()}

    def tax(self): return sum(D(r["income_tax_lbp"]) for r in self.db.list_payroll())

    def test_edit_recalculates_the_later_months(self):
        before = self.lines(); self.db.correct_payroll(self.rows[2]["id"], {"salary": "100000000"}, 1); self.assertEqual(self.lines(), before)  # nothing changed
        result = self.db.correct_payroll(self.rows[2]["id"], {"salary": "160000000"}, 1); self.assertEqual(len(result["months"]), 5)
        self.assertEqual(self.tax(), yearly_tax(D(660000000) - 225000000, D(6))); self.assertEqual({r["status"] for r in self.db.list_payroll()}, {"posted"})
        self.db.correct_payroll(self.rows[2]["id"], {"salary": "100000000"}, 1); self.assertEqual(self.lines(), before)

    def test_delete_and_enter_again(self):
        before = self.lines(); self.db.correct_payroll(self.rows[3]["id"], None, 1)
        self.assertEqual(len(self.db.list_payroll()), 5); self.assertEqual(len({l[0] for l in self.lines()}), 5)
        with self.assertRaisesRegex(ValueError, "later payroll"): self.db.save_payroll({"employee_id": self.person["id"], "period_date": "31-03-2026"}, 1)
        self.db.correct_payroll(None, {"employee_id": self.person["id"], "period_date": "31-03-2026", "post": True}, 1); self.assertEqual(self.lines(), before)

    def test_a_paid_month_is_not_deleted_and_a_locked_one_not_touched(self):
        payment = payroll_payments.record(self.db, {"payroll_id": self.rows[6]["id"], "payment_date": "2026-07-01", "method": "Cash", "amount": "1000", "cash_account": "531"}, 1)
        with self.assertRaisesRegex(ValueError, "paid"): self.db.correct_payroll(self.rows[6]["id"], None, 1)
        payroll_payments.reverse(self.db, payment["payment_id"], "2026-07-02", 1); self.db.correct_payroll(self.rows[6]["id"], None, 1)
        self.assertEqual(payroll_payments.history(self.db, self.rows[6]["id"]), [])
        before = self.lines(); self.db.set_books_lock("31-03-2026", 1)
        with self.assertRaisesRegex(sqlite3.IntegrityError, "PERIOD LOCKED"): self.db.correct_payroll(self.rows[2]["id"], {"salary": "1"}, 1)
        self.assertEqual(self.lines(), before)


if __name__ == "__main__": unittest.main()
