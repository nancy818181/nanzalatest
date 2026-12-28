"""2.9.161: the supplier of an item in the new year, and the fixed assets a closing of an earlier version left behind."""
import tests_setup  # noqa: F401
import tempfile
import unittest
from pathlib import Path

import books_check
import fixed_assets
import inventory
from company_manager import CompanyManager
from database import Database


class NewYear(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup)
        master = Database(Path(folder.name) / "master.db"); master.initialize("New-year-2026"); self.manager = CompanyManager(Path(folder.name) / "master.db")
        self.company = self.manager.create_company({"name": "New Year", "year": 2026}, master)["id"]; self.old = self.year(2026)

    def year(self, year): return self.manager.database(self.company, year)

    def buy(self, db, supplier, item, day):
        party = next((p for p in db.list_parties() if p["name"] == supplier), None) or db.save_party({"name": supplier, "kind": "supplier", "currency": "USD"}, 1)
        found = next((i for i in inventory.list_items(db) if i["name"] == item), None) or inventory.save_item(db, {"name": item, "unit": "pc"}, 1)
        inventory.save_document(db, {"doc_type": "receipt", "doc_date": day, "warehouse_id": inventory.list_warehouses(db)[0]["id"], "party_id": party["id"]},
                                [{"item_id": found["id"], "quantity": 1, "unit_cost": 5}], 1)

    def suppliers(self, db): return {i["name"]: i["supplier_name"] for i in inventory.list_items(db)}

    def test_the_last_supplier_follows_the_item(self):
        self.buy(self.old, "First", "Bolt", "01-02-2026"); self.buy(self.old, "Second", "Bolt", "01-03-2026")
        self.manager.create_year(self.company, 2027, 1); self.assertEqual(self.suppliers(self.year(2027)), {"Bolt": "Second"})
        self.buy(self.year(2027), "January", "Nut", "05-01-2027"); self.buy(self.old, "December", "Screw", "20-12-2026")
        self.manager.close_and_open_year(self.company, 2026, 1)
        self.assertEqual(self.suppliers(self.year(2027)), {"Bolt": "Second", "Nut": "January", "Screw": "December"})
        self.manager.close_and_open_year(self.company, 2027, 1)  # one more year without a purchase
        self.assertEqual(self.suppliers(self.year(2028)), {"Bolt": "Second", "Nut": "January", "Screw": "December"})
        self.buy(self.year(2028), "Third", "Bolt", "05-01-2028"); self.assertEqual(self.suppliers(self.year(2028))["Bolt"], "Third")  # a new purchase comes first

    def found(self, year): return {r["check"]: r["status"] for r in books_check.run(self.year(year), year, True)["results"]}.get("Fixed assets of the year before")

    def test_assets_left_behind_are_said_and_can_be_brought(self):
        asset = fixed_assets.save_asset(self.old, {"asset_code": "VAN", "name": "Van", "acquired_on": "01-12-2026", "start_on": "01-12-2026", "currency": "USD", "cost": "1200",
            "residual": "0", "useful_months": 12, "frequency": "monthly", "asset_account": "2251", "depreciation_account": "6512", "accumulated_account": "2825"})["id"]
        self.manager.close_and_open_year(self.company, 2026, 1)  # December is not posted
        self.assertEqual(self.found(2027), "WARNING"); self.assertIsNone(self.found(2026))
        self.manager.reopen_year(self.company, 2026, 1); self.assertIsNone(self.found(2027))  # still open: the closing brings them
        fixed_assets.post_period(self.year(2026), asset, "31-12-2026", 1); self.manager.close_and_open_year(self.company, 2026, 1)
        self.assertEqual(self.found(2027), "OK"); self.assertEqual([a["asset_code"] for a in fixed_assets.list_assets(self.year(2027))], ["VAN"])


if __name__ == "__main__": unittest.main()
