"""Owner decision 28-12-2026: no reversal and nothing void. An opening, a closing, a DOE, a VAT settlement and a stock variation are deleted
and made again; Delete removes a document with every entry it made; what an earlier version left void is listed and deleted.
Every expected figure is worked out by hand in the comments."""
import tests_setup  # noqa: F401
import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path

import books_check
import fixed_assets
import inventory
import vat_return
from company_manager import CompanyManager
from database import Database

ADMIN = {"id": 1, "role": "admin"}; CLERK = {"id": 2, "role": "accountant"}


class RealDelete(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup)
        master = Database(Path(folder.name) / "master.db"); master.initialize("RealDelete-2026"); self.manager = CompanyManager(Path(folder.name) / "master.db")
        self.company = self.manager.create_company({"name": "Real delete", "year": 2026}, master)["id"]; self.db = self.manager.database(self.company, 2026)
        self.db.save_exchange_rate({"date_from": "01-01-2026", "date_to": "31-12-2027", "from_currency": "USD", "to_currency": "LBP", "rate": "89500"}, 1)

    def voucher(self, day, currency, debit, credit, amount, **more):
        return self.db.save_journal_voucher({"entry_date": day, "description": "x", "currency": currency, **more}, [
            {"account_code": debit, "side": "D", "amount": amount}, {"account_code": credit, "side": "C", "amount": amount}], 1)["voucher"]["id"]

    def invoice(self, number, kind, price, day="10-02-2026", **more):
        return self.db.create_manual_invoice({"invoice_number": number, "invoice_date": day, "party_name": "Test " + kind, "kind": kind, "currency": "USD", "status": "posted", **more},
                                             [{"description": "Service", "quantity": 1, "unit_price": price, "vat_rate": 11}], 1)

    def party(self, name): return next(p["id"] for p in self.db.list_parties() if p["name"] == name)

    def entries(self, db=None):
        with (db or self.db).connect() as c: return [(r[0], r[1]) for r in c.execute("SELECT entry_number,description FROM journal_entries ORDER BY id")]

    def usd(self, db=None):
        return {r["code"]: D(str(r["closing_balance"])) for r in (db or self.db).trial_balance() if r["currency"] == "USD" and D(str(r["closing_balance"]))}

    def nothing_reversed(self, db=None):
        with (db or self.db).connect() as c: self.assertEqual(c.execute("SELECT COUNT(*) FROM journal_entries WHERE reversal_of IS NOT NULL OR description LIKE 'Reversal%'").fetchone()[0], 0)

    # ---- opening and closing
    def test_opening_and_closing_are_made_again_without_a_trace(self):
        self.voucher("10-02-2026", "USD", "5121", "1013", "1000"); self.voucher("11-02-2026", "USD", "6011", "5121", "300")
        for turn in range(3):  # bank 1,000 - 300 = 700; capital 1,000; loss 300 on 139
            result = self.manager.close_and_open_year(self.company, 2026, 1); new = self.manager.database(self.company, 2027)
            self.assertEqual((result["opening_vouchers"], self.usd(new)), (["OPEN-2027-USD"], {"5121": D(700), "1013": D(-1000), "139": D(300)}))
            self.assertEqual([n for n, d in self.entries() if d.startswith("CLOSING")], ["JV-2026-000003"]); self.nothing_reversed(); self.nothing_reversed(new)
            reopened = self.manager.reopen_year(self.company, 2026, 1)
            self.assertEqual((reopened["removed_closing_entries"], reopened["removed_opening_entries"], self.entries(new)), (1, 1, []))
            self.assertEqual(self.usd(), {"5121": D(700), "1013": D(-1000), "6011": D(300)})
        self.manager.refresh_opening(self.company, 2026, 1)
        for _ in range(2): self.manager.refresh_opening(self.company, 2026, 1); self.assertEqual([n for n, _d in self.entries(new)], ["OPEN-2027-USD"])
        self.assertEqual(self.usd(new), {"5121": D(700), "1013": D(-1000), "139": D(300)})

    # ---- DOE
    def doe(self, day, difference, account="4111"):
        gain = self.db.default_accounts()["exchange_gain"]
        return self.db.save_journal_voucher({"entry_date": day, "description": "DOE", "currency": "LBP", "voucher_type": "07", "doe_basis": "LBP"}, [
            {"account_code": account, "debit": difference, "native_currency": "USD"}, {"account_code": gain, "credit": difference}], 1)["voucher"]

    def test_doe_is_deleted_and_made_again(self):
        # 200 USD owed by a customer at 89,500 = 17,900,000. At 90,000 the DOE is 100,000; made again at 91,000 it is 300,000
        self.voucher("10-02-2026", "USD", "4111", "7011", "200")
        carrying = lambda: D(next(i for i in self.db.doe_candidates("31-03-2026")["items"] if i["account"] == "4111")["carrying_lbp"])
        self.assertEqual(carrying(), D(17900000)); first = self.doe("31-03-2026", "100000"); later = self.doe("30-06-2026", "50000"); self.assertEqual(carrying(), D(18000000))
        found = self.db.doe_vouchers("31-03-2026"); self.assertEqual(([v["number"] for v in found["same"]], [v["number"] for v in found["later"]]), ([first["entry_number"]], [later["entry_number"]]))
        self.assertEqual(self.db.doe_vouchers("31-03-2026", "USD"), {"same": [], "later": []})
        with self.assertRaises(PermissionError): self.db.remove_doe("31-03-2026", "LBP", CLERK)
        self.assertEqual(self.db.remove_doe("31-03-2026", "LBP", ADMIN), {"deleted": [first["entry_number"]]}); self.assertEqual(carrying(), D(17900000))
        self.doe("31-03-2026", "300000"); self.assertEqual(carrying(), D(18200000)); self.nothing_reversed()

    # ---- VAT settlement and stock variation
    def test_vat_settlement_made_again(self):
        # sale 1,000 (VAT 110), purchase 400 (VAT 44): 66 x 89,500 = 5,907,000, rounded up to 10,000 (MoF decision 1195) = 5,910,000; with a
        # second purchase of 100 (VAT 11): 55 x 89,500 = 4,922,500 = 4,930,000
        self.invoice("S-1", "sales", 1000); self.invoice("P-1", "purchases", 400)
        def settle():
            vat_return.save_return(self.db, 2026, 1, 1); plan = vat_return.post_settlement(self.db, 2026, 1, 1)
            names = [n for n, d in self.entries() if d in (plan["description"], plan["closing_description"])]
            return plan, names
        def owed(plan): return sum(D(str(r["lbp_closing_balance"])) for r in self.db.trial_balance() if r["code"] == "4425")
        plan, names = settle(); self.assertEqual(owed(plan), D(-5910000)); count = len(names)
        vat_return.reopen_return(self.db, 2026, 1, 1); self.invoice("P-2", "purchases", 100)
        for _ in range(2): plan, names = settle(); self.assertEqual((owed(plan), len(names)), (D(-4930000), count))
        self.nothing_reversed()

    def test_stock_variation_made_again(self):
        inventory.save_item(self.db, {"sku": "A", "name": "Item A"}, 1); wh = inventory.save_warehouse(self.db, {"name": "W"}, 1)["code"]
        def receive(quantity, day): inventory.save_document(self.db, {"doc_type": "receipt", "doc_date": day, "warehouse_id": wh}, [{"sku": "A", "quantity": quantity, "unit_cost": "5"}], 1)
        receive("10", "05-01-2026"); inventory.post_stock_variation(self.db, 2026, 1); self.assertEqual(self.usd().get("37"), D(50))  # 10 x 5
        receive("4", "05-02-2026")
        for _ in range(2): inventory.post_stock_variation(self.db, 2026, 1); self.assertEqual(self.usd().get("37"), D(70)); self.assertEqual(len(self.entries()), 1)  # 14 x 5
        self.nothing_reversed()

    # ---- fixed assets
    def test_depreciation_and_disposal_vouchers_free_the_register(self):
        # 1,200 over 12 months from 1 January = 100 a month
        asset = fixed_assets.save_asset(self.db, {"asset_code": "FA-1", "name": "PC", "acquired_on": "01-01-2026", "start_on": "01-01-2026", "currency": "USD", "cost": "1200", "residual": "0",
            "useful_months": 12, "annual_rate": "100", "asset_account": "2261", "depreciation_account": "681", "accumulated_account": "2826"}, user_id=1)
        asset_id = asset["id"] if isinstance(asset, dict) else asset
        made = [fixed_assets.post_period(self.db, asset_id, day, 1)["voucher"]["id"] for day in ("2026-01-31", "2026-02-28")]
        self.assertEqual(self.usd(), {"681": D(200), "2826": D(-200)})
        with self.assertRaisesRegex(ValueError, "2026-02-28 first"): self.db.delete_permanently("journal_voucher", made[0], ADMIN)
        self.db.delete_permanently("journal_voucher", made[1], ADMIN); self.assertEqual(self.usd(), {"681": D(100), "2826": D(-100)})
        fixed_assets.post_period(self.db, asset_id, "2026-02-28", 1)  # the month is open again in the register
        fixed_assets.dispose_asset(self.db, asset_id, "10-03-2026", 1)
        with self.db.connect() as c:
            disposal = c.execute("SELECT disposal_entry_id FROM fixed_assets").fetchone()[0]
            february = c.execute("SELECT entry_id FROM fixed_asset_postings ORDER BY period_end DESC").fetchone()[0]
        with self.assertRaisesRegex(ValueError, "disposal first"): self.db.delete_permanently("journal_voucher", february, ADMIN)
        self.db.delete_permanently("journal_voucher", disposal, ADMIN); self.assertEqual(self.usd(), {"681": D(200), "2826": D(-200)})
        with self.db.connect() as c: self.assertEqual(tuple(c.execute("SELECT status,disposed_on,disposal_entry_id FROM fixed_assets").fetchone()), ("active", None, None))

    # ---- edit
    def test_edit_of_an_invoice_and_of_a_receipt_leaves_one_document(self):
        invoice = self.invoice("S-1", "sales", 1000)  # 1,110 with VAT
        customer = self.party("Test sales"); receipt = self.db.add_payment({"kind": "customer_receipt", "party_id": customer, "payment_date": "15-02-2026", "currency": "USD", "amount": "500"}, 1)
        self.db.save_allocations(receipt, [{"invoice_id": invoice, "amount": "500"}], 1)
        new = self.db.replace_manual_invoice(invoice, {"invoice_date": "10-02-2026", "party_name": "Test sales", "kind": "sales", "currency": "USD", "status": "posted"},
                                             [{"description": "Service", "quantity": 1, "unit_price": 800, "vat_rate": 11}], 1)  # 888
        receipt = self.db.update_payment(receipt, {"party_id": customer, "payment_date": "16-02-2026", "currency": "USD", "amount": "600", "allocations": [{"invoice_id": new, "amount": "600"}]}, 1)
        self.assertEqual([(r["id"], r["invoice_number"], r["outstanding"]) for r in self.db.list_invoices()], [(new, "S-1", 288.0)])  # 888 - 600
        self.assertEqual([(r["payment_number"], r["amount"], r["status"]) for r in self.db.list_payments()], [("RV-2026-000001", 600, "Active")])
        self.assertEqual(len(self.entries()), 2); self.nothing_reversed()
        self.assertEqual(sum(v for k, v in self.usd().items() if k.startswith("411")), D(288))
        self.assertEqual(D(str(vat_return.build_vat_return(self.db, 2026, 1)["per_currency"]["USD"]["total_output"]["vat"])), D(88))

    # ---- what an earlier version left void
    def as_an_earlier_version(self):
        """A void invoice with its opposite entry, a void receipt whose entry stayed, an edited (reversed) receipt, a voucher reversed on its own day and one on another day."""
        invoice = self.invoice("S-VOID", "sales", 100); keep = self.invoice("S-KEEP", "sales", 50)
        customer = self.party("Test sales")
        receipts = [self.db.add_payment({"kind": "customer_receipt", "party_id": customer, "payment_date": "15-02-2026", "currency": "USD", "amount": a}, 1) for a in ("70", "80")]
        same, other = self.voucher("01-03-2026", "USD", "6011", "5121", "20"), self.voucher("31-03-2026", "USD", "6011", "5121", "30")
        self.db.reverse_journal_voucher(same, "01-03-2026", 1); self.db.reverse_journal_voucher(other, "01-04-2026", 1)
        with self.db.connect() as c:
            def opposite(kind, record, number):
                entry = c.execute("SELECT * FROM journal_entries WHERE source_type=? AND source_id=?", ("invoice" if kind == "invoice_void" else "payment", record)).fetchone()
                new = c.execute("INSERT INTO journal_entries(entry_number,entry_date,description,source_type,source_id,currency,"
                                "created_by,created_at,posting_status,reversal_of) VALUES(?,?,?,?,?,?,1,'x','posted',?)",
                                (number, entry["entry_date"], "Void", kind, record, entry["currency"], entry["id"])).lastrowid
                for line in c.execute("SELECT * FROM journal_lines WHERE entry_id=?", (entry["id"],)).fetchall():
                    c.execute("INSERT INTO journal_lines(entry_id,account_id,party_id,debit,credit) VALUES(?,?,?,?,?)", (new, line["account_id"], line["party_id"], line["credit"], line["debit"]))
            opposite("invoice_void", invoice, "VOID-INV-1"); c.execute("UPDATE invoices SET status='void',voided_at='x' WHERE id=?", (invoice,))
            opposite("payment_reversal", receipts[1], "REV-RV-2"); c.execute("UPDATE payments SET voided_at='x',reversal_entry_number='REV-RV-2' WHERE id=?", (receipts[1],))
            c.execute("UPDATE payments SET voided_at='x' WHERE id=?", (receipts[0],))
        return keep, other

    def test_void_documents_of_an_earlier_version(self):
        keep, _other = self.as_an_earlier_version()
        self.assertEqual([(d["kind"], d["number"], D(str(d["amount"])), d["state"]) for d in self.db.void_documents()],
                         [("invoice", "S-VOID", D(111), "void"), ("payment", "RV-2026-000001", D(70), "void"), ("payment", "RV-2026-000002", D(80), "void"),
                             ("journal_voucher", "JV-2026-000001", D(20), "reversed")])
        check = next(r for r in books_check.run(self.db, 2026)["results"] if r["check"] == "No void document in the books"); self.assertEqual((check["status"], len(check["items"])), ("WARNING", 4))
        with self.assertRaises(PermissionError): self.db.delete_void_documents(CLERK)
        result = self.db.delete_void_documents(ADMIN); self.assertEqual((len(result["deleted"]), result["kept"]), (4, [])); self.assertTrue(Path(result["backup"]).exists())
        # what stays: the invoice of 55.50 and the voucher of March with its reversal of April (an accrual, not a void)
        self.assertEqual([r["id"] for r in self.db.list_invoices()], [keep]); self.assertEqual(self.db.list_payments(), []); self.assertEqual(len(self.entries()), 3)
        self.assertEqual(sum(v for k, v in self.usd().items() if k.startswith("411")), D("55.5")); self.assertEqual({k: v for k, v in self.usd().items() if k.startswith(("5", "6"))}, {})
        self.assertEqual((self.db.void_documents(), self.db.unbalanced_entries()), ([], []))
        self.assertEqual(next(r["status"] for r in books_check.run(self.db, 2026)["results"] if r["check"] == "No void document in the books"), "OK")
        self.assertEqual(self.db.delete_void_documents(ADMIN), {"deleted": [], "kept": [], "backup": None})

    def test_void_documents_go_although_the_vat_return_is_saved(self):
        """A void document is in no return: its sale of 11 VAT and the opposite entry are both in the quarter. A live one is still refused."""
        keep, _other = self.as_an_earlier_version(); vat_return.save_return(self.db, 2026, 1, 1); before = vat_return.build_vat_return(self.db, 2026, 1)["payable_lbp"]
        result = self.db.delete_void_documents(ADMIN); self.assertEqual((len(result["deleted"]), result["kept"]), (4, []))
        after = vat_return.build_vat_return(self.db, 2026, 1); self.assertEqual((after["payable_lbp"], bool(after["changed_since_saved"])), (before, False))
        self.assertTrue(vat_return.ledger_check(self.db, after)["agreed"])
        with self.assertRaisesRegex(ValueError, "VAT return is saved"): self.db.delete_permanently("invoice", keep, ADMIN)

    def test_a_void_document_that_still_moves_a_saved_quarter_stays(self):
        self.as_an_earlier_version()  # the opposite entry was dated in the next quarter: deleting it would change both quarters
        with self.db.connect() as c: c.execute("UPDATE journal_entries SET entry_date='10-04-2026' WHERE entry_number='VOID-INV-1'")
        vat_return.save_return(self.db, 2026, 1, 1); result = self.db.delete_void_documents(ADMIN)
        self.assertEqual([(d["number"], "VAT return is saved" in d["reason"]) for d in result["kept"]], [("S-VOID", True)])

    def test_a_lock_keeps_the_void_documents_it_protects(self):
        self.as_an_earlier_version(); self.db.set_books_lock("28-02-2026", 1)
        result = self.db.delete_void_documents(ADMIN); self.assertEqual([d["number"] for d in result["deleted"]], ["JV-2026-000001"])
        self.assertEqual([(d["number"], "PERIOD LOCKED" in d["reason"]) for d in result["kept"]], [("S-VOID", True), ("RV-2026-000001", True), ("RV-2026-000002", True)])

    # ---- links
    def test_the_case_and_the_history_after_a_delete(self):
        first = self.invoice("S-1", "sales", 100); self.db.delete_invoice(first, 1); second = self.invoice("S-1", "sales", 200)
        actions = [h["action"] for h in self.db.invoice_history(second)]; self.assertNotIn("delete_permanently", actions)
        self.assertEqual(self.db.delete_invoice(second, 1)["invoice_number"], "S-1"); self.assertEqual((self.entries(), self.db.list_invoices(), self.db.trial_balance()), ([], [], []))

    def test_a_document_dated_in_another_year_can_be_deleted(self):
        wrong = self.invoice("S-1", "sales", 100); self.db.release(); self.db.selected_fiscal_year = None  # as an old file, before the year was enforced
        with self.db.connect() as c:
            c.execute("UPDATE invoices SET invoice_date='10-02-2029' WHERE id=?", (wrong,)); c.execute("UPDATE journal_entries SET entry_date='10-02-2029'")
            c.execute("INSERT INTO fiscal_years(year,status,opened_at) VALUES(2029,'closed','x')")
        self.db.release(); self.db.selected_fiscal_year = 2026
        with self.assertRaisesRegex(Exception, "(?i)closed"): self.db.delete_permanently("invoice", wrong, ADMIN)
        with self.db.connect() as c: c.execute("DELETE FROM fiscal_years WHERE year=2029")
        self.db.delete_permanently("invoice", wrong, ADMIN); self.assertEqual((self.entries(), self.db.list_invoices()), ([], []))

    def test_a_clerk_deletes_a_draft_only(self):
        posted = self.invoice("S-1", "sales", 100); draft = self.invoice("S-2", "sales", 100, status="review")
        with self.assertRaises(PermissionError): self.db.delete_invoice(posted, 1, role="accountant")
        self.db.delete_invoice(draft, 1, role="accountant"); self.assertEqual([r["id"] for r in self.db.list_invoices()], [posted])


if __name__ == "__main__": unittest.main()
