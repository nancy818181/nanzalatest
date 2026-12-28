"""2.9.160: the next year is opened in January and the old one is closed months later. What each year received in between keeps its own identity:
a customer's balance opens on that customer, an item's stock on that item, an employee's end of service on that employee."""
import tests_setup  # noqa: F401
import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path
from unittest import mock

import fixed_assets
import inventory
import year_carry
from company_manager import CompanyManager
from database import Database


class TwoOpenYears(unittest.TestCase):
    """old_files=True: the years were numbered by a version before 2.9.160 (each one alone, nothing remembered about the copy)."""

    def tearDown(self): mock.patch.stopall()

    def make(self, old_files):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup)
        master = Database(Path(folder.name) / "master.db"); master.initialize("Two-years-2026"); self.manager = CompanyManager(Path(folder.name) / "master.db")
        self.company = self.manager.create_company({"name": "Two Years", "year": 2026}, master)["id"]; self.old = self.manager.database(self.company, 2026)
        mock.patch.stopall()
        if old_files:
            for name, value in (("highest_elsewhere", 0), ("number_elsewhere", None)):
                patch = mock.patch.object(year_carry, name, return_value=value); patch.start()
        self.sale(self.old, "Shared Client", "S0", "02-01-2026", "10"); self.receive(self.old, "SHARED", "02-01-2026", 4, 5)
        self.employee(self.old, "Shared Person"); self.manager.create_year(self.company, 2027, 1); self.new = self.manager.database(self.company, 2027)
        if old_files:
            with self.new.connect() as db: db.execute("DELETE FROM app_settings WHERE key=?", (year_carry.MAP_KEY,))

    def sale(self, db, who, number, day, amount):
        db.create_manual_invoice({"kind": "sales", "party_name": who, "invoice_number": number, "invoice_date": day, "currency": "USD", "status": "posted"},
                                 [{"description": "x", "quantity": 1, "unit_price": amount, "vat_rate": 0}], 1)

    def receive(self, db, name, day, quantity, cost):
        item = next((i for i in inventory.list_items(db) if i["name"] == name), None) or inventory.save_item(db, {"name": name, "unit": "pc"}, 1)
        warehouse = inventory.list_warehouses(db)[0]["id"]
        inventory.save_document(db, {"doc_type": "receipt", "doc_date": day, "warehouse_id": warehouse}, [{"item_id": item["id"], "quantity": quantity, "unit_cost": cost}], 1)
        return item

    def employee(self, db, name): return db.save_employee({"full_name": name, "base_salary": "60000000", "currency": "LBP", "hire_date": "01-01-2024", "nationality": "Lebanese"}, 1)

    def stock(self, db): return {i["name"]: (i["quantity"], D(str(i["stock_value"])).quantize(D("0.01"))) for i in inventory.list_items(db)}

    def opening(self):
        names = {p["account_number"]: p["name"] for p in self.new.list_parties()}
        net = {}  # a refreshed opening leaves the old voucher and its reversal
        for r in self.new.journal():
            if r["source_type"] != "invoice" and r["account_code"] in names: net[names[r["account_code"]]] = net.get(names[r["account_code"]], 0) + r["debit"] - r["credit"]
        return {name: amount for name, amount in net.items() if amount}

    def test_new_records_of_both_years(self):
        for old_files in (True, False):
            with self.subTest(old_files=old_files):
                self.make(old_files)
                self.sale(self.new, "January Client", "J1", "05-01-2027", "70"); self.receive(self.new, "January Item", "05-01-2027", 3, 7); self.employee(self.new, "January Person")
                self.sale(self.old, "December Client", "D1", "20-12-2026", "1000"); self.receive(self.old, "December Item", "20-12-2026", 5, 100)
                late = self.employee(self.old, "December Person"); self.old.post_payroll(self.old.save_payroll({"employee_id": late["id"], "period_date": "31-12-2026"}, 1)["id"], 1)
                numbers = [next(p["account_number"] for p in db.list_parties() if p["name"] == name) for db, name in ((self.old, "December Client"), (self.new, "January Client"))]
                self.assertEqual(numbers[0] == numbers[1], old_files)  # the clash of the versions before; it does not happen any more
                first = self.manager.refresh_opening(self.company, 2026, 1); result = self.manager.close_and_open_year(self.company, 2026, 1)
                self.assertEqual(self.opening(), {"Shared Client": 10.0, "December Client": 1000.0})
                self.assertEqual(self.stock(self.new), {"SHARED": (4, D("20.00")), "December Item": (5, D("500.00")), "January Item": (3, D("21.00"))})
                people = {e["full_name"]: D(str(e["eos_paid_before"])) for e in self.new.list_employees()}
                self.assertEqual({k: bool(v) for k, v in people.items()}, {"Shared Person": False, "January Person": False, "December Person": True})
                self.assertEqual(bool(first["notes"]), old_files); self.assertEqual(any("December Client" in n for n in result["notes"]), False)  # said once
                self.assertEqual(self.manager.opening_check(self.company, 2027)["differences"], []); self.assertEqual(self.new.unbalanced_entries(), [])

    def test_a_customer_renamed_in_the_new_year_is_still_the_same(self):
        for old_files, name in ((False, "Completely Different"), (True, "Shared Client SARL")):
            with self.subTest(name=name):
                self.make(old_files); party = next(p for p in self.new.list_parties() if p["name"] == "Shared Client")
                self.new.save_party({**party, "name": name}, 1); self.manager.close_and_open_year(self.company, 2026, 1)
                self.assertEqual(self.opening(), {name: 10.0}); self.assertEqual(len(self.new.list_parties()), 1)

    def test_an_opening_made_by_an_earlier_version_is_said_and_corrected(self):
        import year_end
        self.make(True); self.sale(self.new, "January Client", "J1", "05-01-2027", "70"); self.sale(self.old, "December Client", "D1", "20-12-2026", "1000")
        year_end.post_opening(self.old, self.new, 2027, 1)  # as before: by the number only
        self.assertEqual(self.opening(), {"Shared Client": 10.0, "January Client": 1000.0})
        found = self.manager.opening_check(self.company, 2027)["differences"]; self.assertTrue(any("December Client" in d["account"] and d["balance"] == 1000.0 for d in found), found)
        self.manager.refresh_opening(self.company, 2026, 1)
        self.assertEqual(self.opening(), {"Shared Client": 10.0, "December Client": 1000.0}); self.assertEqual(self.manager.opening_check(self.company, 2027)["differences"], [])

    def test_the_supplier_of_an_item_and_a_rate_added_later(self):
        self.make(True); self.new.save_party({"name": "January Supplier", "kind": "supplier", "currency": "USD"}, 1)
        supplier = self.old.save_party({"name": "December Supplier", "kind": "supplier", "currency": "USD"}, 1); inventory.save_item(self.old, {"name": "Bolt", "unit": "pc", "supplier_id": supplier["id"]}, 1)
        for db, day in ((self.new, "10-01-2027"), (self.old, "15-12-2026")):
            db.save_exchange_rate({"date_from": day, "date_to": day, "from_currency": "USD", "to_currency": "LBP", "rate": "90000"}, 1)
        self.manager.close_and_open_year(self.company, 2026, 1)
        self.assertEqual(next(i["supplier_name"] for i in inventory.list_items(self.new) if i["name"] == "Bolt"), "December Supplier")
        with self.new.connect() as db: self.assertEqual(db.execute("SELECT COUNT(*) FROM exchange_rates WHERE rate='90000'").fetchone()[0], 2)

    def test_assets_bought_after_the_new_year_was_opened(self):
        self.make(False)
        def asset(code, months): return fixed_assets.save_asset(self.old, {"asset_code": code, "name": code, "acquired_on": f"01-{months}-2026", "start_on": f"01-{months}-2026", "currency": "USD",
            "cost": "1200", "residual": "0", "useful_months": 12, "frequency": "monthly", "asset_account": "2251", "depreciation_account": "6512", "accumulated_account": "2825"})["id"]
        done = asset("DONE", "12"); fixed_assets.post_period(self.old, done, "31-12-2026", 1); asset("OPEN", "11")
        notes = self.manager.close_and_open_year(self.company, 2026, 1)["notes"]
        self.assertEqual([a["asset_code"] for a in fixed_assets.list_assets(self.new)], ["DONE"]); self.assertTrue(any("OPEN" in n and "not brought" in n for n in notes), notes)

    def test_who_is_the_same(self):
        def same(a, b, mof=("", "")): return year_carry.same_party({"name": a, "mof_number": mof[0]}, {"name": b, "mof_number": mof[1]})
        self.assertTrue(same("ABC", "A.B.C SARL") or same("ABC", "ABC SARL")); self.assertTrue(same("Hadad Trading", "Haddad Trading")); self.assertTrue(same("One", "Two", ("123", "123")))
        for pair in (("Client A", "Client B"), ("Supplier 1", "Supplier 2"), ("Rami", "Maya")): self.assertFalse(same(*pair), pair)
        self.assertFalse(same("ABC", "ABC SARL", ("123", "456")))


if __name__ == "__main__": unittest.main()
