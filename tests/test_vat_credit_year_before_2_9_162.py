"""2.9.162: Q1 begins with the VAT credit of Q4 of the year before, also in the Books Health Check and in the answers of the AI Accountant."""
import tests_setup  # noqa: F401
import tempfile
import unittest
from datetime import date
from pathlib import Path

import books_check
from company_manager import CompanyManager
from database import Database
from nanza.ai_accountant import books_answers


class CreditOfTheYearBefore(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup)
        master = Database(Path(folder.name) / "master.db"); master.initialize("Vat-credit-2026"); self.manager = CompanyManager(Path(folder.name) / "master.db")
        self.company = self.manager.create_company({"name": "Vat Credit", "year": 2026}, master)["id"]
        for year, number, amount in ((2026, "A", "100"), (2027, "B", "50")):
            if year == 2027: self.manager.close_and_open_year(self.company, 2026, 1)
            db = self.year(year); db.save_exchange_rate({"date_from": f"01-01-{year}", "date_to": f"31-12-{year}", "from_currency": "USD", "to_currency": "LBP", "rate": "89500"}, 1)
            db.create_manual_invoice({"kind": "purchase", "party_name": "Supplier", "invoice_number": number, "invoice_date": f"10-{'12' if year == 2026 else '01'}-{year}", "currency": "USD",
                                      "status": "posted"}, [{"description": "x", "quantity": 1, "unit_price": amount, "vat_rate": 11}], 1)

    def year(self, year): return self.manager.database(self.company, year)

    def check(self, year): return next(r["status"] for r in books_check.run(self.year(year), year)["results"] if r["check"] == "Saved VAT returns unchanged")

    def test_the_health_check(self):
        self.manager.close_and_open_year(self.company, 2027, 1)
        self.assertEqual((self.check(2026), self.check(2027)), ("OK", "OK"))
        with self.year(2027).connect() as db: db.execute("UPDATE vat_returns SET net_lbp='0' WHERE quarter=1")  # a real difference is still said
        self.assertEqual(self.check(2027), "ERROR")

    def test_the_ai_answer(self):  # 100 x 11% x 89,500 = 984,500 brought forward + 50 x 11% x 89,500 = 492,250
        row = books_answers.vat_summary(self.year(2027), {"date_from": "2027-01-01", "date_to": "2027-03-31"}, date(2027, 3, 31), None)["tables"][0]["rows"][0]
        self.assertEqual((float(row[3]), float(row[4]), float(row[5])), (984500.0, 0.0, 1476750.0))


if __name__ == "__main__": unittest.main()
