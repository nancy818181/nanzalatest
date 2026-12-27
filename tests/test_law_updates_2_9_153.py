"""2.9.153: the Law Update list - dated laws, compared with the payroll periods, refreshed online, applied only by the user."""
import tests_setup  # noqa: F401
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

import law_updates as law
import management_pack
from database import Database


class LawUpdatesTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup); self.folder = Path(folder.name)

    def online(self, **changes):
        return lambda _url: json.dumps({"checked": "2027-02-01", "laws": [{**i, **(changes if i["id"] == "pension-319" else {})} for i in law.LAWS] + [ {"id": "bad", "status": "in_force"}]})

    def test_the_file_online_is_the_list_of_the_program(self):
        data = json.loads((Path(__file__).resolve().parents[1] / "docs" / "law_updates.json").read_text(encoding="utf-8"))
        self.assertEqual((data["checked"], data["laws"]), (law.CHECKED, law.LAWS)); self.assertEqual(len(law.valid(law.LAWS)), len(law.LAWS))

    def test_a_text_not_in_force_can_never_be_applied(self):
        forced = {**next(i for i in law.LAWS if i["id"] == "pension-319"), "date": "2027-01-01", "values": {"end_service_rate": "0.1"}}; item = law.valid([forced])[0]
        self.assertEqual((item["values"], law.state(item, [])), ({}, "announced"))
        with self.assertRaises(ValueError): law.periods_with(item, [{"date_from": "2026-01-01"}])

    def test_what_comes_from_outside_is_checked(self):
        good = next(i for i in law.LAWS if i["id"] == "nssf-2026-05")
        for change in ({"url": "http://x"}, {"date": "2026-13-01"}, {"area": "x"}, {"values": {"medical_rate": "8"}},
            {"values": {"family_ceiling": "-1"}}): self.assertEqual(law.valid([{**good, **change}]), [])
        self.assertNotIn("salary_account", law.valid([{**good, "values": {"salary_account": "1", "family_ceiling": "5"}}])[0]["values"])
        with self.assertRaises(ValueError): law.refresh(self.folder, lambda _url: "[]")

    def test_the_program_has_the_figures_of_every_law_and_a_new_one_is_added_as_a_period(self):
        db = Database(self.folder / "law.db"); db.initialize("secret12345"); self.addCleanup(db.release); db.apply_lebanese_payroll_rules(1); periods = db.list_payroll_settings()
        self.assertEqual({law.state(item, periods) for item in law.LAWS if item["values"] and item["area"] != "Payroll"}, {"applied"})
        items, checked, new = law.refresh(self.folder, self.online(status="in_force", date="2027-02-01", values={"end_service_rate": "0.09"}))
        self.assertEqual((checked, new, len(items)), ("2027-02-01", ["pension-319"], len(law.LAWS))); self.assertEqual(law.current(self.folder)[1], "2027-02-01")
        item = next(i for i in items if i["id"] == "pension-319"); self.assertEqual(law.state(item, periods), "missing"); db.save_payroll_settings(law.periods_with(item, periods)[0], 1)
        self.assertEqual(law.state(item, db.list_payroll_settings()), "applied"); before, after = (db.payroll_settings_for(day) for day in ("2027-01-31", "2027-02-28"))
        self.assertEqual((float(before["end_service_rate"]), float(after["end_service_rate"]), after["family_ceiling"], after["employee_account_map"]),
                         (0.085, 0.09, before["family_ceiling"], before["employee_account_map"]))

    def test_management_pack_with_an_amount_kept_exact(self):
        db = Database(self.folder / "pack.db"); db.initialize("secret12345"); self.addCleanup(db.release)
        row = {"currency": "USD", "code": "4411", "name_en": "Tax", "type": "liability", "debit": 0.0, "credit": 0.1, "balance": Decimal("-0.1117318435754189944134")}
        with mock.patch.object(Database, "balance_sheet_converted", return_value=[row]): self.assertTrue(management_pack.build(db, "2026-01-31", "USD")["sections"])


if __name__ == "__main__": unittest.main()
