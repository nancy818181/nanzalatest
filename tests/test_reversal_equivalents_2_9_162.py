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

    def spoiled(self):
        """The file of an earlier version: the refresh reversed the old opening at the rate of the day (89,500) and posted a second one."""
        self.manager.close_and_open_year(self.company, 2026, 1)
        def reverse(database, year, user_id):
            with database.connect() as db:
                old = [r["id"] for r in db.execute("SELECT id FROM journal_entries e WHERE source_type='opening' AND NOT EXISTS(SELECT 1 FROM journal_entries r WHERE r.reversal_of=e.id)")]
            for entry in old: database.reverse_journal_voucher(entry, f"01-01-{year}", user_id)
        with mock.patch.object(Database, "_mirrored_lines", lambda self, db, entry: [None] * 50), mock.patch.object(year_end, "remove_openings", reverse):
            self.manager.refresh_opening(self.company, 2026, 1)
        self.assertEqual(self.balances(2027)["1013"], (D(59500000), D(-1000)))  # -15,000,000 + 89,500,000 - 15,000,000: the error
        self.assertEqual(self.check(), "WARNING"); return self.manager.database(self.company, 2027)

    def test_an_opening_cancelled_by_an_earlier_version_goes_with_the_refresh(self):
        new = self.spoiled()
        for _ in range(3):
            self.manager.refresh_opening(self.company, 2026, 1); self.assertEqual(self.balances(2027), self.EXPECTED); self.assertEqual(self.check(), "OK")
            with new.connect() as db: self.assertEqual([(r[0], r[1]) for r in db.execute("SELECT entry_number,source_type FROM journal_entries")], [("OPEN-2027-USD", "opening")])
        self.assertEqual(new.unbalanced_entries(), []); self.assertEqual(self.manager.opening_check(self.company, 2027)["differences"], [])
        self.manager.close_and_open_year(self.company, 2027, 1); self.assertEqual(self.balances(2028), self.EXPECTED)

    def test_an_opening_cancelled_by_an_earlier_version_goes_with_the_void_documents(self):
        new = self.spoiled(); self.assertEqual([(d["kind"], d["number"], d["state"]) for d in new.void_documents()], [("opening", "OPEN-2027-USD", "reversed")])
        result = new.delete_void_documents({"id": 1, "role": "admin"}); self.assertEqual((len(result["deleted"]), result["kept"]), (1, [])); self.assertTrue(Path(result["backup"]).exists())
        self.assertEqual(self.balances(2027), self.EXPECTED); self.assertEqual(self.check(), "OK"); self.assertEqual(new.void_documents(), [])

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

    def test_a_difference_left_in_usd_only_goes_to_the_new_year(self):  # 1,500,000 LBP owed at 15,000 (100 USD), paid at 89,500 (16.76 USD)
        self.voucher("10-02-2026", "LBP", "4111", "7011", "1500000"); self.voucher("10-12-2026", "LBP", "5121", "4111", "1500000")
        self.assertEqual(self.balances(2026)["4111"], (D(0), D("83.24")))
        self.manager.close_and_open_year(self.company, 2026, 1); found = self.balances(2027)
        self.assertEqual(found["4111"], (D(0), D("83.24"))); self.assertEqual(sum(v[1] for v in found.values()), 0)

    def test_a_salary_payment_cancelled_on_another_day(self):
        import payroll_payments
        person = self.old.save_employee({"full_name": "Person", "base_salary": "60000000", "currency": "LBP", "hire_date": "01-01-2024", "nationality": "Lebanese"}, 1)
        month = self.old.save_payroll({"employee_id": person["id"], "period_date": "28-02-2026"}, 1); self.old.post_payroll(month["id"], 1); before = self.balances(2026)
        paid = payroll_payments.record(self.old, {"payroll_id": month["id"], "payment_date": "10-03-2026", "amount": "1500000", "cash_account": "5121", "method": "Cash"}, 1)
        self.assertEqual(self.balances(2026)["5121"], (D(13500000), D(900)))
        payroll_payments.reverse(self.old, paid["payment_id"], "20-12-2026", 1); self.assertEqual(self.balances(2026), before)

    def test_a_doe_can_be_cancelled(self):  # 200 USD owed by a customer since February: 3,000,000 LBP at 15,000 -> 17,900,000 at 89,500
        self.voucher("10-02-2026", "USD", "4111", "7011", "200"); before = self.balances(2026); gain = self.old.default_accounts()["exchange_gain"]
        doe = self.old.save_journal_voucher({"entry_date": "31-12-2026", "description": "DOE", "currency": "LBP", "voucher_type": "07", "doe_basis": "LBP"}, [
            {"account_code": "4111", "debit": "14900000", "native_currency": "USD"}, {"account_code": gain, "credit": "14900000"}], 1)["voucher"]["id"]
        self.assertEqual(self.balances(2026)["4111"], (D(17900000), D(200)))
        self.old.reverse_journal_voucher(doe, "31-12-2026", 1); after = self.balances(2026)
        self.assertEqual({k: v for k, v in after.items() if any(v)}, before)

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
