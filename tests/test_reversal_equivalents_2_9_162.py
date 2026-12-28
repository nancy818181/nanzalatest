"""2.9.162: a cancelled voucher or opening leaves nothing, in its own currency and in LBP / USD, whatever the rate of the day it is cancelled."""
import tests_setup  # noqa: F401
import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path
from unittest import mock

import books_check
import ledger_reports
import year_end
from company_manager import CompanyManager
from database import Database


class Reversals(unittest.TestCase):
    def setUp(self):  # 1,000 USD of capital at 15,000 in February; 89,500 from December
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup)
        master = Database(Path(folder.name) / "master.db"); master.initialize("Reversal-2026"); self.manager = CompanyManager(Path(folder.name) / "master.db")
        self.company = self.manager.create_company({"name": "Reversal", "year": 2026}, master)["id"]; self.old = self.manager.database(self.company, 2026)
        for start, end, rate in (("01-01-2026", "30-11-2026", "15000"), ("01-12-2026", "31-12-2027", "89500")):
            self.old.save_exchange_rate({"date_from": start, "date_to": end, "from_currency": "USD", "to_currency": "LBP", "rate": rate}, 1)
        self.capital = self.voucher("10-02-2026", "USD", "5121", "1013", "1000")

    def voucher(self, day, currency, debit, credit, amount):
        return self.old.save_journal_voucher({"entry_date": day, "description": "x", "currency": currency}, [
            {"account_code": debit, "side": "D", "amount": amount},
            {"account_code": credit, "side": "C", "amount": amount}], 1)["voucher"]["id"]

    def balances(self, year):
        found = {}
        for row in ledger_reports._load_lines(self.manager.database(self.company, year), {"posting_status": "posted"}):
            lbp, usd = found.get(row["code"], (0, 0)); found[row["code"]] = (lbp + row["signed"]["LBP"], usd + row["signed"]["USD"])
        return {code: (D(lbp).quantize(D("1")), D(usd).quantize(D("0.01"))) for code, (lbp, usd) in found.items()}

    EXPECTED = {"5121": (D(15000000), D(1000)), "1013": (D(-15000000), D(-1000))}

    def check(self):
        found = books_check.run(self.manager.database(self.company, 2027), 2027)["results"]
        return next(r["status"] for r in found if r["check"] == "Cancelled vouchers leave nothing")

    def test_refresh_opening(self):
        self.manager.close_and_open_year(self.company, 2026, 1); self.assertEqual(self.balances(2027), self.EXPECTED)
        for _ in range(3): self.manager.refresh_opening(self.company, 2026, 1); self.assertEqual(self.balances(2027), self.EXPECTED)
        self.manager.close_and_open_year(self.company, 2027, 1); self.assertEqual(self.balances(2028), self.EXPECTED)

    def test_an_opening_cancelled_by_an_earlier_version_is_corrected(self):
        self.manager.close_and_open_year(self.company, 2026, 1)
        with mock.patch.object(Database, "_mirrored_lines", lambda self, db, entry: [None] * 50), mock.patch.object(year_end, "cancelled_at_another_rate", return_value=[]):
            self.manager.refresh_opening(self.company, 2026, 1)
        self.assertEqual(self.balances(2027)["1013"], (D(59500000), D(-1000)))  # -15,000,000 + 89,500,000 - 15,000,000: the error
        self.assertEqual(self.check(), "WARNING")
        for _ in range(3):
            self.manager.refresh_opening(self.company, 2026, 1); self.assertEqual(self.balances(2027), self.EXPECTED); self.assertEqual(self.check(), "OK")
        new = self.manager.database(self.company, 2027); self.assertEqual(new.unbalanced_entries(), []); self.assertEqual(self.manager.opening_check(self.company, 2027)["differences"], [])
        self.manager.close_and_open_year(self.company, 2027, 1); self.assertEqual(self.balances(2028), self.EXPECTED)

    def test_a_voucher_cancelled_on_another_day(self):
        self.old.reverse_journal_voucher(self.capital, "15-12-2026", 1); self.assertEqual(set(self.balances(2026).values()), {(D(0), D(0))})

    def test_a_voucher_with_lines_in_two_currencies(self):
        entry = self.old.save_journal_voucher({"entry_date": "10-03-2026", "description": "x", "currency": "USD"}, [
            {"account_code": "5121", "side": "D", "amount": "1500000", "line_currency": "LBP"}, {"account_code": "1013", "side": "C", "amount": "100"}], 1)["voucher"]["id"]
        self.old.reverse_journal_voucher(entry, "15-12-2026", 1); self.assertEqual(self.balances(2026), self.EXPECTED)
        native = {}
        for row in ledger_reports._load_lines(self.old, {"posting_status": "posted"}):
            key = (row["code"], row["account_currency"]); native[key] = native.get(key, 0) + row["signed"]["account"]
        self.assertEqual({k: v for k, v in native.items() if v}, {("5121", "USD"): D(1000), ("1013", "USD"): D(-1000)})  # no LBP left on the bank

    def test_close_again_after_a_refresh_and_a_reopening(self):  # it stopped with "FOREIGN KEY constraint failed"
        self.manager.close_and_open_year(self.company, 2026, 1)
        for steps in ((), ("refresh",), ("refresh", "refresh")):
            self.manager.reopen_year(self.company, 2026, 1)
            for _ in steps: self.manager.refresh_opening(self.company, 2026, 1)
            self.manager.close_and_open_year(self.company, 2026, 1); self.assertEqual(self.balances(2027), self.EXPECTED)

    def test_close_reopen_and_close(self):
        self.voucher("10-02-2026", "USD", "6011", "5121", "100")  # an expense at 15,000
        self.manager.close_and_open_year(self.company, 2026, 1); before = self.balances(2027)
        self.manager.reopen_year(self.company, 2026, 1); self.assertEqual(self.balances(2026)["6011"], (D(1500000), D(100)))  # it was -6,450,000 + ... at 89,500
        self.assertEqual(self.balances(2027).get("1013", (D(0), D(0))), (D(0), D(0)))
        self.manager.close_and_open_year(self.company, 2026, 1); self.assertEqual({k: v for k, v in self.balances(2027).items() if any(v)}, before)


if __name__ == "__main__": unittest.main()
