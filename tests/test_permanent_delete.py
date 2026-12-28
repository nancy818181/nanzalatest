"""Owner decision 22-12-2026: the administrator can delete a posted payment, invoice or voucher for good.

The document and all its entries go, the ledger returns to what it was, the audit log keeps a full copy; the books lock,
other roles, matched bank lines and linked documents still refuse it."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import nanza_paths  # noqa: F401
import inventory
from database import Database

DAY = "05-08-2024"


class PermanentDeleteTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.db = Database(Path(self.temp.name) / "company.db"); self.db.initialize("Synthetic-Only-2026!")
        self.addCleanup(self.db.release)
        self.admin = {"id": 1, "role": "admin"}
        with self.db.connect() as db:
            for code, kind in (("530000001", "asset"), ("601100001", "expense")):
                db.execute("INSERT OR IGNORE INTO accounts(code,name_en,type) VALUES(?,?,?)", (code, "Synthetic", kind))
        self.party = self.db.save_party({"name": "Synthetic Supplier", "kind": "supplier"}, 1)

    def invoice(self, number="S-1", total="100"):
        return self.db.import_invoice({"invoice_number": number, "kind": "purchase", "invoice_date": DAY, "party_name": "Synthetic Supplier",
                                       "currency": "USD", "subtotal": total, "vat": "0", "total": total, "status": "posted"}, 1)

    def pay(self, amount="100"):
        return self.db.add_payment({"kind": "supplier_payment", "party_id": self.party["id"], "payment_date": DAY, "currency": "USD", "amount": amount}, 1)

    def voucher(self):
        saved = self.db.save_journal_voucher({"voucher_type": "01", "entry_date": DAY, "currency": "USD", "description": "Synthetic"},
            [{"account_code": "530000001", "debit": "10", "credit": "0"}, {"account_code": "601100001", "debit": "0", "credit": "10"}], 1)
        return (saved.get("voucher") or saved)["id"]

    def ledger(self):
        with self.db.connect() as db:
            return {r[0]: (round(r[1], 2), r[2]) for r in db.execute("""SELECT a.code,SUM(CAST(j.debit AS REAL)-CAST(j.credit AS REAL)),COUNT(*)
                FROM journal_lines j JOIN accounts a ON a.id=j.account_id GROUP BY a.code""")}

    def one(self, sql, *values):
        with self.db.connect() as db: return db.execute(sql, values).fetchone()

    def copy_in_log(self, kind, record_id):
        return json.loads(self.one("SELECT details FROM audit_log WHERE action='delete_permanently' AND entity=? AND entity_id=?", kind, record_id)[0])

    def test_payment_goes_with_its_entry_and_the_invoice_is_open_again(self):
        invoice_id = self.invoice(); before = self.ledger(); payment_id = self.pay()
        self.db.save_allocations(payment_id, [{"invoice_id": invoice_id, "amount": "100"}], 1)
        with self.assertRaisesRegex(ValueError, "allocated payments"): self.db.delete_permanently("invoice", invoice_id, self.admin)
        self.db.delete_permanently("payment", payment_id, self.admin)
        self.assertEqual(self.ledger(), before)
        self.assertIsNone(self.one("SELECT 1 FROM payments WHERE id=?", payment_id))
        self.assertIsNone(self.one("SELECT 1 FROM payment_allocations"))
        copy = self.copy_in_log("payment", payment_id)
        self.assertEqual(len(copy["entries"][0]["lines"]), 2); self.assertEqual(copy["allocations"][0]["amount"], "100")

    def test_edited_then_voided_payment_leaves_nothing_behind(self):
        """The Ecolog case: 4,213.10 edited to 3,661.10, then to 552.00, then voided."""
        self.invoice(total="4213.10"); before = self.ledger(); ids = [self.pay("4213.10")]
        for amount in ("3661.10", "552.00"):
            ids.append(self.db.update_payment(ids[-1], {"party_id": self.party["id"], "payment_date": DAY, "currency": "USD", "amount": amount}, 1))
            self.assertEqual(self.one("SELECT COUNT(*) FROM payments")[0], 1)
        self.db.delete_payment(ids[-1], 1)
        self.assertEqual(self.ledger(), before)
        self.assertEqual(self.one("SELECT COUNT(*) FROM payments")[0], 0)

    def test_invoice_posted_or_voided_goes_and_its_number_is_free(self):
        before = self.ledger(); posted, voided = self.invoice("S-1"), self.invoice("S-2")
        self.db.mark_invoice_deleted(voided, 1); self.db.delete_permanently("invoice", posted, self.admin)
        self.assertEqual(self.ledger(), before)
        self.assertEqual(self.one("SELECT COUNT(*) FROM journal_entries")[0], 0)
        with self.assertRaises(KeyError): self.db.delete_permanently("invoice", posted, self.admin)
        self.assertTrue(self.invoice("S-1"))

    def test_posted_voucher_and_its_reversal_go_and_the_protection_stays(self):
        first = self.voucher(); self.db.delete_permanently("journal_voucher", first, self.admin)
        self.assertEqual(self.ledger(), {})
        second = self.voucher(); self.db.reverse_journal_voucher(second, DAY, 1)
        reversal = self.one("SELECT id FROM journal_entries WHERE reversal_of=?", second)[0]
        with self.assertRaisesRegex(ValueError, "original voucher"): self.db.delete_permanently("journal_voucher", reversal, self.admin)
        self.db.delete_permanently("journal_voucher", second, self.admin)
        self.assertEqual(self.ledger(), {}); self.assertIsNone(self.one("SELECT 1 FROM admin_unposted_vouchers"))
        third = self.voucher()
        with self.assertRaisesRegex(Exception, "IMMUTABLE"):
            with self.db.connect() as db: db.execute("DELETE FROM journal_entries WHERE id=?", (third,))

    def test_stock_goes_with_the_purchase(self):
        inventory.save_item(self.db, {"sku": "SYN-1", "name": "Synthetic item"}, 1)
        with self.db.connect() as db: stock = db.execute("SELECT COUNT(*) FROM stock_movements").fetchone()[0]
        made = self.db.create_manual_invoice({"invoice_number": "S-STK", "invoice_date": DAY, "party_name": "Synthetic Supplier", "kind": "purchases",
            "currency": "USD", "status": "posted"}, [{"item_code": "SYN-1", "description": "Synthetic item", "quantity": "2", "unit_price": "5", "vat_rate": "0"}], 1)
        invoice_id = made.get("invoice_id") or made.get("id") if isinstance(made, dict) else made
        self.assertGreater(self.one("SELECT COUNT(*) FROM stock_movements")[0], stock)
        self.db.delete_permanently("invoice", invoice_id, self.admin)
        self.assertEqual(self.one("SELECT COUNT(*) FROM stock_movements")[0], stock); self.assertEqual(self.ledger(), {})

    def test_refused_without_any_change(self):
        payment_id, voucher_id = self.pay(), self.voucher(); before = self.ledger()
        with self.assertRaises(PermissionError): self.db.delete_permanently("payment", payment_id, {"id": 2, "role": "accountant"})
        with self.assertRaises(ValueError): self.db.delete_permanently("accounts", 1, self.admin)
        with self.db.connect() as db: db.execute("INSERT OR REPLACE INTO app_settings(key,value) VALUES('books_locked_until','2024-08-31')")
        for kind, record_id in (("payment", payment_id), ("journal_voucher", voucher_id)):
            with self.assertRaisesRegex(ValueError, "PERIOD LOCKED"): self.db.delete_permanently(kind, record_id, self.admin)
        self.assertEqual(self.ledger(), before)

    def test_bank_matched_entry_is_refused(self):
        import bank_rec
        payment_id = self.pay()
        with self.db.connect() as db:
            bank_rec.ensure_schema(db) if hasattr(bank_rec, "ensure_schema") else None
            line = db.execute("SELECT id FROM journal_lines LIMIT 1").fetchone()[0]
            db.execute("INSERT INTO bank_statement_lines(account_code,currency,line_date,amount,created_at,journal_line_id) VALUES('530000001','USD','2024-08-05','-100','x',?)", (line,))
        with self.assertRaisesRegex(ValueError, "bank statement"): self.db.delete_permanently("payment", payment_id, self.admin)

    def test_only_the_administrator_is_asked_and_the_request_is_listed(self):
        import desktop_common
        import server
        self.assertTrue(server.admin_only("POST", "/api/documents/delete-permanently"))
        with patch.object(desktop_common.messagebox, "askyesno", return_value=True) as question:
            self.assertTrue(desktop_common.ask_delete(SimpleNamespace(), "T", "x")); question.assert_called_once()
        for role, wanted in (("admin", "delete_permanently"), ("accountant", "delete_payment")):
            client = Mock(); desktop_common.delete_document(SimpleNamespace(current_user={"role": role}, client=client), "payment", 7)
            self.assertEqual([call[0] for call in client.method_calls], [wanted])
        for path in ("/api/documents/delete-void", "/api/doe/delete"): self.assertTrue(server.admin_only("POST", path))

    # ---- one Save, no Post / Unpost
    LINES = [{"account_code": "601100001", "debit": "25"}, {"account_code": "530000001", "credit": "25"}]

    def edit(self, voucher_id, day=DAY, user=None, lines=None):
        return self.db.edit_journal_voucher(voucher_id, user or self.admin, {"voucher_type": "01", "entry_date": day, "description": "Edited", "currency": "USD"},
                                            lines or self.LINES, True)

    def test_saving_a_posted_voucher_corrects_it_and_it_stays_posted(self):
        voucher_id = self.voucher(); number = self.one("SELECT entry_number FROM journal_entries WHERE id=?", voucher_id)[0]
        saved = self.edit(voucher_id, "06-08-2024")
        self.assertEqual((saved["voucher"]["id"], saved["voucher"]["entry_number"], saved["voucher"]["posting_status"], saved["voucher"]["entry_date"]),
                         (voucher_id, number, "posted", "06-08-2024"))
        self.assertEqual(self.one("SELECT SUM(CAST(debit AS REAL)),SUM(CAST(credit AS REAL)),COUNT(*) FROM journal_lines")[:], (25.0, 25.0, 2))
        before = json.loads(self.one("SELECT details FROM audit_log WHERE action='unpost' AND entity_id=?", voucher_id)[0])
        self.assertEqual(before["lines"][0]["debit"], "10.00")  # the audit log keeps what it was
        self.edit(voucher_id); self.assertEqual(self.one("SELECT COUNT(*) FROM held_journal_lines")[0], 0)

    def test_only_a_closed_period_refuses_the_edit_and_nothing_changes(self):
        voucher_id = self.voucher(); before = self.ledger()
        with self.assertRaises(ValueError): self.edit(voucher_id, lines=[{"account_code": "601100001", "debit": "25"}, {"account_code": "530000001", "credit": "24"}])
        self.assertEqual(self.ledger(), before); self.assertEqual(self.one("SELECT posting_status FROM journal_entries WHERE id=?", voucher_id)[0], "posted")
        with self.assertRaises(PermissionError): self.edit(voucher_id, user={"id": 2, "role": "accountant"})
        with self.db.connect() as db: db.execute("INSERT OR REPLACE INTO app_settings(key,value) VALUES('books_locked_until','2024-08-31')")
        for day in (DAY, "05-09-2024"):  # out of the closed period too
            with self.assertRaisesRegex(ValueError, "LOCKED"): self.edit(voucher_id, day)
        self.assertEqual(self.ledger(), before)

    def test_saving_a_draft_posts_it(self):
        draft = self.db.save_journal_voucher({"voucher_type": "01", "entry_date": DAY, "description": "Draft", "currency": "USD"}, self.LINES, 1, defer_posting=True)["voucher"]["id"]
        self.assertEqual(self.edit(draft)["voucher"]["posting_status"], "posted")


if __name__ == "__main__": unittest.main()
