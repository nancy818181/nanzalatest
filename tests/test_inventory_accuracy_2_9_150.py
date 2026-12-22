"""2.9.150: inventory figures worked out by hand, for the weighted average and for FIFO."""
import tests_setup  # noqa: F401
import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path

import inventory
from database import Database


class InventoryAccuracyTest(unittest.TestCase):
    def new(self, method):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup)
        db = Database(Path(folder.name) / "company_2026.db"); db.initialize("SyntheticPass1234"); db.selected_fiscal_year = 2026
        for source, target, rate in (("USD", "LBP", "89500"), ("EUR", "USD", "1.1"), ("EUR", "LBP", "98450")):
            db.save_exchange_rate({"date_from": "01-01-2026", "date_to": "31-12-2026", "from_currency": source, "to_currency": target, "rate": rate}, 1)
        inventory.save_settings(db, {**inventory.settings(db), "method": method}, 1)
        for sku in "ABCD": inventory.save_item(db, {"sku": sku, "name": f"Item {sku}", "unit": "pc", "reorder_level": "3"}, 1)
        inventory.save_warehouse(db, {"code": "W2", "name": "Second"}, 1); return db

    def invoice(self, db, number, kind, date, currency, lines):
        made = db.create_manual_invoice({"invoice_number": number, "invoice_date": date, "party_name": f"Party {kind}", "kind": kind, "currency": currency,
                                         "status": "posted"}, [{"description": sku, "item_code": sku, "quantity": quantity, "unit_price": price, "vat_rate": 11,
                                                                "discount_percent": discount} for sku, quantity, price, discount in lines], 1)
        return made["id"] if isinstance(made, dict) else made

    def report(self, db, name, **options):
        return inventory.build_report(db, name, {"date_from": "2026-01-01", "date_to": "2026-12-31", **options})["sections"]

    def test_margin_is_net_of_discount_returns_and_in_one_currency(self):
        for method in ("average", "fifo"):
            with self.subTest(method=method):
                db = self.new(method)
                bought = self.invoice(db, "P1", "purchase", "2026-01-05", "USD", [("A", 10, "10", 0), ("B", 10, "10", 0), ("C", 10, "10", 0), ("D", 10, "10", 0)])
                sold = self.invoice(db, "S1", "sales", "2026-02-01", "USD", [("A", 4, "20", 50)])
                self.invoice(db, "S2", "sales", "2026-02-02", "LBP", [("B", 2, "1790000", 0)])
                self.invoice(db, "S3", "sales", "2026-02-03", "EUR", [("C", 1, "20", 0)])
                voided = self.invoice(db, "S4", "sales", "2026-02-04", "USD", [("D", 5, "30", 0)])
                db.create_invoice_return(sold, [{"item_id": db.invoice_detail(sold)["items"][0]["id"], "quantity": "1"}], "2026-02-05", 1, "return-1")
                db.create_invoice_return(bought, [{"item_id": db.invoice_detail(bought)["items"][3]["id"], "quantity": "2"}], "2026-02-06", 1, "return-2")
                db.delete_invoice(voided, 1, reason="test") if hasattr(db, "delete_invoice") else db.cancel_invoice(voided, "test", 1)
                rows = {row[0]: row for row in self.report(db, "margin")[-1]["rows"]}
                self.assertEqual({k: (v[2], v[3], v[4]) for k, v in rows.items() if k != "TOTAL"},
                                 {"A": (D(3), D("30.00"), D("30.00")), "B": (D(2), D("40.00"), D("20.00")), "C": (D(1), D("22.00"), D("10.00"))})
                self.assertEqual(rows["TOTAL"][3:6], [D("92.00"), D("60.00"), D("32.00")])
                issued = {row[0]: row[3] for row in self.report(db, "turnover")[0]["rows"]}
                self.assertEqual(issued, {"A": D(3), "B": D(2), "C": D(1), "D": D(0)})  # goods sent back to the supplier are not sold

    def test_goods_sold_before_they_were_received_do_not_change_the_cost_of_the_stock(self):
        for method in ("average", "fifo"):
            with self.subTest(method=method):
                db = self.new(method); self.invoice(db, "P1", "purchase", "2026-01-05", "USD", [("A", 1, "10", 0)])
                with inventory.negative_stock_allowed(): self.invoice(db, "S1", "sales", "2026-01-06", "USD", [("A", 6, "20", 0)])
                self.invoice(db, "P2", "purchase", "2026-01-07", "USD", [("A", 10, "12", 0)])
                item = next(i for i in inventory.list_items(db) if i["sku"] == "A")
                self.assertEqual((item["quantity"], round(item["average_cost"], 6), round(item["stock_value"], 2)), (5, 12, 60.0))
                margin = self.report(db, "margin")[-1]["rows"][-1]
                self.assertEqual(margin[3:6], [D("120.00"), D("70.00"), D("50.00")])  # 1 x 10 + 5 x 12
                # what was bought = what was sold + what is left
                self.assertEqual(margin[4] + inventory.stock_value(db, "2026-12-31"), D("130.00"))
                self.assertEqual(self.report(db, "ageing")[0]["rows"][-1][1], D("60.00"))
                self.assertEqual(self.report(db, "stock_card", item_id=item["id"])[0]["rows"][-1][-1], D("60.00"))
                inventory.post_monthly_stock_variation(db, "2026-01-31", 1)
                self.assertEqual(inventory.stock_ledger_check(db, "2026-01-31")["difference"], D("0.00"))

    def test_partly_covered_shortage(self):
        for method in ("average", "fifo"):
            with self.subTest(method=method):
                db = self.new(method); self.invoice(db, "P1", "purchase", "2026-01-05", "USD", [("A", 1, "10", 0)])
                with inventory.negative_stock_allowed(): self.invoice(db, "S1", "sales", "2026-01-06", "USD", [("A", 6, "20", 0)])
                self.invoice(db, "P2", "purchase", "2026-01-07", "USD", [("A", 3, "12", 0)])
                state = next(iter(inventory.run_costing(db).values()))
                self.assertEqual((state["qty"], state["value"], sum(state["warehouse_value"].values())), (D(-2), D(-20), D(-20)))

    def test_every_report_follows_the_chosen_warehouse(self):
        for method in ("average", "fifo"):
            with self.subTest(method=method):
                db = self.new(method); self.invoice(db, "P1", "purchase", "2026-01-05", "USD", [("A", 10, "10", 0)])
                inventory.save_document(db, {"doc_type": "transfer", "doc_date": "2026-03-05", "warehouse_id": "MAIN", "to_warehouse_id": "W2"},
                                        [{"sku": "A", "quantity": "2"}], 1)
                second = next(w["id"] for w in inventory.list_warehouses(db) if w["code"] == "W2")
                self.assertEqual(self.report(db, "summary", warehouse_id=second)[0]["rows"][1][1], D("20.00"))
                self.assertEqual(self.report(db, "slow", warehouse_id=second, days=30)[0]["rows"][0][3:5], [D(2), D("20.00")])
                self.assertIn("A", [row[0] for row in self.report(db, "reorder", warehouse_id=second)[0]["rows"]])
                self.assertNotIn("A", [row[0] for row in self.report(db, "reorder")[0]["rows"]])
                cube = self.report(db, "analysis3d", rows="item", columns="warehouse", layers="month")[-1]
                self.assertEqual(cube["headers"][1:], ["MAIN", "W2", "Total"]); self.assertEqual(cube["rows"][0][1:], [D(8), D(2), D(10)])

    def test_the_new_year_keeps_the_details_of_the_items(self):
        old, new = self.new("average"), self.new("average")
        inventory.save_item(old, {"id": 1, "sku": "A", "name": "Item A", "unit": "pc", "brand": "Brand", "subcategory": "Sub", "location": "Shelf 4",
                                  "sales_account": "701100001", "customs_group": "1"}, 1)
        self.invoice(old, "P1", "purchase", "2026-01-05", "USD", [("A", 10, "10", 0)])
        new.selected_fiscal_year = 2027
        inventory.carry_forward(old, new, 2027, 1)
        with new.connect() as db: row = dict(db.execute("SELECT * FROM inventory_items WHERE sku='A'").fetchone())
        self.assertEqual([row[k] for k in ("brand", "subcategory", "location", "sales_account", "customs_group")], ["Brand", "Sub", "Shelf 4", "701100001", "1"])
        self.assertEqual(inventory.stock_value(new, "2027-01-01"), D("100.00"))

    def test_working_account_names_are_replaced_but_not_the_users_own(self):
        db = self.new("average")
        with db.connect() as con:
            con.execute("UPDATE accounts SET name_en='General Expenses - 9 Digit' WHERE code='601100000'"); con.execute("UPDATE accounts SET name_en='My name' WHERE code='601100001'")
        db.initialize("SyntheticPass1234")
        names = {a["code"]: a["name_en"] for a in db.list_accounts()}
        self.assertEqual((names["601100000"], names["601100001"]), ("Purchases of Goods", "My name"))


if __name__ == "__main__": unittest.main()
