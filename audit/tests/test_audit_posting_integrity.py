"""AUDIT-POST: posting, unposting, reposting, deletion and history preservation (synthetic data only).

Each test states the accounting requirement it checks. Expected balances are literal sums of the vouchers created here.
"""
import json
import sqlite3
import unittest
from decimal import Decimal

from audit_base import D, SyntheticCompanyTest, ZERO

ACCOUNTANT_PASSWORD = "Synthetic-Accountant-2026!"


class AuditUnpostAndRepost(SyntheticCompanyTest):
    """Manual General Vouchers JV-JAN (in range), JV-FEB-1/2 (in range), JV-MAR (out of range) + a sales invoice in range."""

    def setUp(self):
        super().setUp()
        self.jan = self.voucher("JV-JAN", "10-01-2026", [("531", "100.00", "0"), ("1013", "0", "100.00")])
        self.feb1 = self.voucher("JV-FEB-1", "05-02-2026", [("531", "20.00", "0"), ("1013", "0", "20.00")])
        self.feb2 = self.voucher("JV-FEB-2", "20-02-2026", [("601100000", "7.50", "0"), ("531", "0", "7.50")])
        self.mar = self.voucher("JV-MAR", "15-03-2026", [("531", "3.00", "0"), ("1013", "0", "3.00")])
        self.inv = self.sale("S-FEB", "10-02-2026", "Audit Unpost Customer",
                             [{"description": "Service", "quantity": "1", "unit_price": "50.00", "vat_rate": "11"}])

    def cash(self):
        return self.raw_balance("531")

    def test_01_preview_lists_only_range_and_blocks_module_entries(self):
        preview = self.db.preview_unpost_period("01-02-2026", "28-02-2026", self.admin)
        eligible = sorted(p["entry_number"] for p in preview if not p["blocked"])
        blocked = {p["entry_number"]: p["blocked"] for p in preview if p["blocked"]}
        self.assertEqual(eligible, ["JV-FEB-1", "JV-FEB-2"])
        self.assertTrue(blocked, "the invoice entry in the range must be listed as blocked")
        self.assertNotIn("JV-JAN", [p["entry_number"] for p in preview])
        self.assertNotIn("JV-MAR", [p["entry_number"] for p in preview])

    def test_02_unpost_range_changes_only_selected_vouchers(self):
        before_cash = self.cash()
        before_ar = self.raw_balance("411", prefix=True)
        ids = [p["id"] for p in self.db.preview_unpost_period("01-02-2026", "28-02-2026", self.admin) if not p["blocked"]]
        self.db.unpost_period("01-02-2026", "28-02-2026", self.admin, expected_ids=ids, reason="Audit test")
        # cash loses +20.00 and -7.50 of February only: 100 + 20 - 7.50 + 3 -> 103.00
        self.assertEqual(before_cash, Decimal("115.50"))
        self.assertEqual(self.cash(), Decimal("103.00"))
        self.assertEqual(self.raw_balance("411", prefix=True), before_ar, "invoice outside unpost scope must not change")
        with self.db.connect() as c:
            status = {r["entry_number"]: r["posting_status"] for r in c.execute("SELECT entry_number,posting_status FROM journal_entries")}
        self.assertEqual(status["JV-JAN"], "posted")
        self.assertEqual(status["JV-MAR"], "posted")
        self.assertEqual(status["JV-FEB-1"], "draft")
        self.assertEqual(status["JV-FEB-2"], "draft")
        self.assert_every_entry_balances()

    def test_03_stale_preview_is_refused(self):
        ids = [p["id"] for p in self.db.preview_unpost_period("01-02-2026", "28-02-2026", self.admin) if not p["blocked"]]
        self.voucher("JV-FEB-3", "25-02-2026", [("531", "1.00", "0"), ("1013", "0", "1.00")])
        with self.assertRaises(ValueError):
            self.db.unpost_period("01-02-2026", "28-02-2026", self.admin, expected_ids=ids, reason="stale")
        with self.db.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM journal_entries WHERE posting_status='draft'").fetchone()[0], 0,
                             "a refused unpost must leave nothing half-done")

    def test_04_unposted_then_deleted_voucher_is_never_restored(self):
        ids = [p["id"] for p in self.db.preview_unpost_period("01-02-2026", "28-02-2026", self.admin) if not p["blocked"]]
        self.db.unpost_period("01-02-2026", "28-02-2026", self.admin, expected_ids=ids, reason="Audit")
        self.db.delete_journal_voucher(self.feb2["id"], self.uid)
        # a second unpost run and a repost of the other voucher must not bring JV-FEB-2 back
        preview = self.db.preview_unpost_period("01-02-2026", "28-02-2026", self.admin)
        self.assertNotIn("JV-FEB-2", [p["entry_number"] for p in preview])
        detail = self.db.journal_voucher_detail(self.feb1["id"])
        self.db.repost_manual(self.feb1["id"], self.admin, {
            "revision": detail["revision"], "voucher": {"entry_number": "JV-FEB-1", "entry_date": "05-02-2026",
                                                        "description": "Audit JV-FEB-1", "currency": "USD"},
            "lines": [{"account_code": "531", "debit": "20.00"}, {"account_code": "1013", "credit": "20.00"}]})
        with self.db.connect() as c:
            self.assertIsNone(c.execute("SELECT 1 FROM journal_entries WHERE entry_number='JV-FEB-2'").fetchone())
            self.assertEqual(c.execute("SELECT COUNT(*) FROM held_journal_lines WHERE entry_id=?", (self.feb2["id"],)).fetchone()[0], 0)
            deleted = c.execute("SELECT details FROM audit_log WHERE action='delete' AND entity='journal_voucher' AND entity_id=?",
                                (self.feb2["id"],)).fetchone()
        self.assertIsNotNone(deleted, "deletion must be in the audit trail")
        self.assertEqual(self.cash(), Decimal("123.00"), "100 + 20 (reposted) + 3; the deleted -7.50 stays out")

    def test_05_deleted_draft_before_unpost_is_not_restored(self):
        draft = self.db.save_journal_voucher({"entry_number": "JV-DRAFT", "entry_date": "12-02-2026", "description": "draft",
                                              "currency": "USD"},
                                             [{"account_code": "531", "debit": "9.00"}, {"account_code": "1013", "credit": "9.00"}],
                                             self.uid, defer_posting=True)["voucher"]
        self.db.delete_journal_voucher(draft["id"], self.uid)
        ids = [p["id"] for p in self.db.preview_unpost_period("01-02-2026", "28-02-2026", self.admin) if not p["blocked"]]
        self.db.unpost_period("01-02-2026", "28-02-2026", self.admin, expected_ids=ids, reason="Audit")
        with self.db.connect() as c:
            self.assertIsNone(c.execute("SELECT 1 FROM journal_entries WHERE entry_number='JV-DRAFT'").fetchone())

    def test_06_repost_restores_exact_balances_and_audit_trail(self):
        ids = [p["id"] for p in self.db.preview_unpost_period("01-02-2026", "28-02-2026", self.admin) if not p["blocked"]]
        self.db.unpost_period("01-02-2026", "28-02-2026", self.admin, expected_ids=ids, reason="Audit")
        for entry, lines in ((self.feb1, [{"account_code": "531", "debit": "20.00"}, {"account_code": "1013", "credit": "20.00"}]),
                             (self.feb2, [{"account_code": "601100000", "debit": "7.50"}, {"account_code": "531", "credit": "7.50"}])):
            detail = self.db.journal_voucher_detail(entry["id"])
            self.db.repost_manual(entry["id"], self.admin, {"revision": detail["revision"],
                                  "voucher": {"entry_number": entry["entry_number"], "entry_date": entry["entry_date"],
                                              "description": entry["description"], "currency": "USD"}, "lines": lines})
        self.assertEqual(self.cash(), Decimal("115.50"))
        with self.db.connect() as c:
            actions = [r["action"] for r in c.execute("SELECT action FROM audit_log WHERE entity='journal_voucher' AND entity_id=? ORDER BY id",
                                                      (self.feb1["id"],))]
        self.assertIn("unpost", actions)
        self.assertEqual(actions[-1], "repost")
        self.assertLess(actions.index("unpost"), len(actions) - 1, "unpost must be logged before the repost")

    def test_07_double_repost_with_old_revision_is_refused(self):
        self.db.unpost_manual(self.feb1["id"], self.admin, reason="Audit")
        detail = self.db.journal_voucher_detail(self.feb1["id"])
        body = {"revision": detail["revision"], "voucher": {"entry_number": "JV-FEB-1", "entry_date": "05-02-2026",
                "description": "x", "currency": "USD"},
                "lines": [{"account_code": "531", "debit": "20.00"}, {"account_code": "1013", "credit": "20.00"}]}
        self.db.repost_manual(self.feb1["id"], self.admin, body)
        with self.assertRaises(ValueError):
            self.db.repost_manual(self.feb1["id"], self.admin, body)
        self.assertEqual(self.cash(), Decimal("115.50"), "a replayed repost must not post twice")

    def test_08_accountant_cannot_unpost(self):
        accountant = dict(self.admin, role="accountant")
        with self.assertRaises(PermissionError):
            self.db.unpost_manual(self.feb1["id"], accountant, reason="x")
        with self.assertRaises(PermissionError):
            self.db.preview_unpost_period("01-02-2026", "28-02-2026", accountant)

    def test_09_unpost_refused_in_locked_books_and_saved_vat_quarter(self):
        self.db.set_books_lock("28-02-2026", self.uid)
        with self.assertRaises((ValueError, sqlite3.IntegrityError)):
            self.db.unpost_manual(self.feb1["id"], self.admin, reason="x")
        self.db.set_books_lock("", self.uid)
        with self.db.connect() as c:
            cols = [r["name"] for r in c.execute("PRAGMA table_info(vat_returns)")]
            values = {"year": 2026, "quarter": 1}
            for col in cols:
                if col not in values and col != "id":
                    values[col] = "{}" if col in ("data", "result", "details") else "audit"
            c.execute(f"INSERT INTO vat_returns({','.join(values)}) VALUES({','.join('?' for _ in values)})", list(values.values()))
        with self.assertRaises(ValueError):
            self.db.unpost_manual(self.feb1["id"], self.admin, reason="x")


class AuditPostedHistoryPreservation(SyntheticCompanyTest):
    def test_10_posted_manual_voucher_is_immutable_and_reversal_preserves_it(self):
        v = self.voucher("JV-1", "10-01-2026", [("531", "10.00", "0"), ("1013", "0", "10.00")])
        with self.assertRaises(ValueError):
            self.db.save_journal_voucher({"entry_number": "JV-1", "entry_date": "10-01-2026", "description": "edit", "currency": "USD"},
                                         [{"account_code": "531", "debit": "11"}, {"account_code": "1013", "credit": "11"}],
                                         self.uid, entry_id=v["id"])
        with self.assertRaises(ValueError):
            self.db.delete_journal_voucher(v["id"], self.uid)
        self.db.reverse_journal_voucher(v["id"], "11-01-2026", self.uid)
        with self.assertRaises(ValueError):
            self.db.reverse_journal_voucher(v["id"], "12-01-2026", self.uid)
        self.assertEqual(self.raw_balance("531"), ZERO)
        with self.db.connect() as c:
            self.assertEqual(c.execute("SELECT posting_status FROM journal_entries WHERE id=?", (v["id"],)).fetchone()[0], "posted")

    def test_11_posted_invoice_journal_entry_is_protected_at_storage_layer(self):
        """REQUIREMENT: posted transactions must not be silently modified. Manual vouchers are protected by triggers;
        this checks the same protection for the journal entry generated by a posted invoice."""
        invoice_id = self.sale("S-IMM", "10-01-2026", "Audit Customer", [{"description": "x", "quantity": "1", "unit_price": "100", "vat_rate": "11"}])
        with self.db.connect() as c:
            entry_id = c.execute("SELECT id FROM journal_entries WHERE source_type='invoice' AND source_id=?", (invoice_id,)).fetchone()[0]
        # A balanced tamper (revenue 100 -> 80 and receivable 111 -> 91) so that the separate balance guard is not what
        # stops it: only an immutability control would.
        # Done the way the finding describes: a SQLite tool / script on the company file, outside the program.
        self.db.release()
        tampered = True
        try:
            with sqlite3.connect(self.db_path) as c:
                c.execute("UPDATE journal_lines SET credit='80.00' WHERE entry_id=? AND account_id=(SELECT id FROM accounts WHERE code='713')", (entry_id,))
                c.execute("UPDATE journal_lines SET debit='91.00' WHERE entry_id=? AND CAST(debit AS REAL)>0", (entry_id,))
        except (sqlite3.IntegrityError, sqlite3.OperationalError):
            tampered = False
        if tampered:
            self.assertEqual(-self.raw_balance("713"), Decimal("80.00"), "tamper persisted")
        self.assertFalse(tampered, "a posted invoice journal line could be rewritten directly in SQLite (no trigger)")

    def test_12_posted_payment_journal_entry_is_protected_at_storage_layer(self):
        inv = self.sale("S-PAY", "10-01-2026", "Audit Customer", [{"description": "x", "quantity": "1", "unit_price": "100", "vat_rate": "0"}])
        pid = self.db.add_payment({"kind": "customer_receipt", "party_id": self.invoice_party(inv), "payment_date": "11-01-2026",
                                   "currency": "USD", "amount": "100"}, self.uid)
        self.db.release()
        deleted = True
        try:
            with sqlite3.connect(self.db_path) as c:  # outside the program
                c.execute("DELETE FROM journal_entries WHERE source_type='payment' AND source_id=?", (pid,))
        except (sqlite3.IntegrityError, sqlite3.OperationalError):
            deleted = False
        self.assertFalse(deleted, "a posted receipt journal entry could be deleted directly in SQLite (no trigger)")

    def test_13_editing_a_posted_invoice_keeps_ledger_history(self):
        """REQUIREMENT: corrections must preserve accounting history. Editing a posted, partly paid invoice must leave the original
        posting in the ledger with a linked reversal, keep the original document (void, pointing to its replacement) and keep
        the receipt allocated (to the replacement)."""
        invoice_id = self.sale("S-EDIT", "10-01-2026", "Audit Customer", [{"description": "x", "quantity": "1", "unit_price": "100", "vat_rate": "11"}])
        self.db.add_payment({"kind": "customer_receipt", "party_id": self.invoice_party(invoice_id), "payment_date": "11-01-2026",
                             "currency": "USD", "amount": "50.00", "allocations": [{"invoice_id": invoice_id, "amount": "50.00"}]}, self.uid)
        with self.db.connect() as c:
            original_entry = c.execute("SELECT id,entry_number FROM journal_entries WHERE source_type='invoice' AND source_id=?",
                                       (invoice_id,)).fetchone()
        new_id = self.db.replace_manual_invoice(invoice_id, {"invoice_number": "S-EDIT", "invoice_date": "10-01-2026",
                                                "party_name": "Audit Customer", "kind": "sales", "currency": "USD", "status": "posted"},
                                                [{"description": "x", "quantity": "1", "unit_price": "80", "vat_rate": "11"}], self.uid)
        self.assertNotEqual(new_id, invoice_id)
        self.assertEqual(-self.raw_balance("713"), Decimal("80.00"))
        self.assertEqual(-self.raw_balance("4427"), Decimal("8.80"))
        self.assertEqual(self.raw_balance("411", prefix=True), Decimal("88.80") - Decimal("50.00"))
        with self.db.connect() as c:
            still_there = c.execute("SELECT 1 FROM journal_entries WHERE id=?", (original_entry["id"],)).fetchone()
            reversal = c.execute("SELECT 1 FROM journal_entries WHERE reversal_of=?", (original_entry["id"],)).fetchone()
            old = c.execute("SELECT status,void_reason FROM invoices WHERE id=?", (invoice_id,)).fetchone()
            allocation = c.execute("SELECT invoice_id FROM payment_allocations").fetchone()
            logged = c.execute("SELECT details FROM audit_log WHERE entity='invoice' AND entity_id=? AND action='replace_void'",
                               (invoice_id,)).fetchone()
        self.assertTrue(still_there and reversal, "the original posted invoice entry must stay, with a linked reversal")
        self.assertEqual(old["status"], "void")
        self.assertEqual(allocation["invoice_id"], new_id, "the receipt must stay allocated, to the replacement")
        self.assertIsNotNone(logged)
        self.assertEqual(D(self.db.get_invoice(new_id)["outstanding"]), Decimal("38.80"))
        self.assert_every_entry_balances()

    def test_14_void_posted_invoice_creates_reversal_and_keeps_original(self):
        invoice_id = self.sale("S-VOID", "10-01-2026", "Audit Customer", [{"description": "x", "quantity": "2", "unit_price": "45.55", "vat_rate": "11"}])
        self.db.mark_invoice_deleted(invoice_id, self.uid, reason="Audit void", role="admin", void_date="2026-01-20")
        with self.db.connect() as c:
            status = c.execute("SELECT status FROM invoices WHERE id=?", (invoice_id,)).fetchone()[0]
            kinds = sorted(r[0] for r in c.execute("SELECT source_type FROM journal_entries WHERE source_id=?", (invoice_id,)))
        self.assertEqual(status, "void")
        self.assertEqual(kinds, ["invoice", "invoice_void"])
        self.assertEqual(self.raw_balance("713"), ZERO)
        self.assertEqual(self.raw_balance("4427"), ZERO)
        self.assert_every_entry_balances()

    def test_15_accountant_cannot_void_posted_invoice(self):
        invoice_id = self.sale("S-ROLE", "10-01-2026", "Audit Customer", [{"description": "x", "quantity": "1", "unit_price": "1", "vat_rate": "0"}])
        with self.assertRaises(PermissionError):
            self.db.mark_invoice_deleted(invoice_id, self.uid, reason="x", role="accountant")

    def test_16_duplicate_invoice_and_payment_numbers_refused(self):
        self.sale("S-DUP", "10-01-2026", "Audit Customer", [{"description": "x", "quantity": "1", "unit_price": "1", "vat_rate": "0"}])
        with self.assertRaises(ValueError):
            self.sale("S-DUP", "11-01-2026", "Audit Customer", [{"description": "x", "quantity": "1", "unit_price": "1", "vat_rate": "0"}])
        party = self.party_id("Audit Customer")
        self.db.add_payment({"kind": "customer_receipt", "party_id": party, "payment_date": "12-01-2026", "currency": "USD",
                             "amount": "1", "payment_number": "RV-DUP"}, self.uid)
        with self.assertRaises(ValueError):
            self.db.add_payment({"kind": "customer_receipt", "party_id": party, "payment_date": "12-01-2026", "currency": "USD",
                                 "amount": "1", "payment_number": "RV-DUP"}, self.uid)

    def test_17_closed_fiscal_year_refuses_new_entries_at_storage_layer(self):
        self.voucher("JV-Y", "10-01-2026", [("531", "5.00", "0"), ("1013", "0", "5.00")])
        with self.db.connect() as c:
            c.execute("INSERT INTO fiscal_years(year,status,opened_at) VALUES(2026,'closed','2026-12-31')")
        with self.assertRaises((ValueError, sqlite3.IntegrityError)):
            self.voucher("JV-Y2", "11-01-2026", [("531", "5.00", "0"), ("1013", "0", "5.00")])
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db.connect() as c:
                c.execute("UPDATE journal_lines SET debit='6.00' WHERE entry_id=(SELECT id FROM journal_entries WHERE entry_number='JV-Y')")

    def test_18_audit_trail_cannot_be_edited_and_tampering_is_detected(self):
        self.voucher("JV-A", "10-01-2026", [("531", "5.00", "0"), ("1013", "0", "5.00")])
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db.connect() as c:
                c.execute("UPDATE audit_log SET details='{}' WHERE id=(SELECT MAX(id) FROM audit_log)")
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db.connect() as c:
                c.execute("DELETE FROM audit_log WHERE id=(SELECT MAX(id) FROM audit_log)")
        import audit_chain
        clean = audit_chain.verify(self.db)
        self.assertIs(clean["ok"], True, clean)
        self.assertGreater(clean["checked"], 0)
        # someone with the file (not the key) removes the triggers and edits a line: verification must show it
        with sqlite3.connect(self.db_path) as raw:
            for name in ("audit_log_no_edit", "audit_log_no_delete", "audit_log_no_reseal", "audit_log_chain"):
                raw.execute(f"DROP TRIGGER IF EXISTS {name}")
            raw.execute("UPDATE audit_log SET details='{\"tampered\":true}' WHERE id=(SELECT MIN(id) FROM audit_log)")
        self.db.release()
        tampered = audit_chain.verify(self.db)
        self.assertIs(tampered["ok"], False, "an edited audit line was not detected")

    def test_19b_storage_balance_guard_refuses_a_one_cent_difference(self):
        """Every path other than the voucher screen relies on the commit-time balance guard. Debits must equal credits
        exactly; the guard's tolerance is 0.01, so an entry out by exactly one cent is saved."""
        refused = False
        try:
            with self.db.connect() as c:
                e = c.execute("INSERT INTO journal_entries(entry_number,entry_date,description,source_type,currency,created_by,created_at,"
                              "posting_status) VALUES('IMP-1','10-01-2026','import','import','USD',1,'2026-01-10','posted')").lastrowid
                c.execute("INSERT INTO journal_lines(entry_id,account_id,debit,credit) VALUES(?,(SELECT id FROM accounts WHERE code='531'),'10.00','0')", (e,))
                c.execute("INSERT INTO journal_lines(entry_id,account_id,debit,credit) VALUES(?,(SELECT id FROM accounts WHERE code='1013'),'0','9.99')", (e,))
        except (ValueError, sqlite3.IntegrityError):
            refused = True
        self.assertTrue(refused, "an entry with debit 10.00 and credit 9.99 was saved")

    def test_19_unposted_draft_excluded_from_trial_balance(self):
        self.db.save_journal_voucher({"entry_number": "JV-D", "entry_date": "10-01-2026", "description": "d", "currency": "USD"},
                                     [{"account_code": "531", "debit": "5"}, {"account_code": "1013", "credit": "5"}], self.uid,
                                     defer_posting=True)
        codes = [r["code"] for r in self.db.trial_balance(to_date="31-12-2026")]
        self.assertNotIn("531", codes)

    def test_20_opening_voucher_in_closed_year_cannot_be_deleted(self):
        """Opening balances are posted figures; once the year is closed the storage layer must refuse their deletion.
        (Administrator-only access to DELETE /api/opening-vouchers/* is checked in the HTTP security tests.)"""
        with self.db.connect() as c:
            entry = c.execute("INSERT INTO journal_entries(entry_number,entry_date,description,source_type,currency,created_by,created_at,"
                              "posting_status) VALUES('OPEN-1','01-01-2026','Opening','opening','USD',1,'2026-01-01','posted')").lastrowid
            for code, debit, credit in (("531", "500.00", "0"), ("1013", "0", "500.00")):
                c.execute("INSERT INTO journal_lines(entry_id,account_id,debit,credit) VALUES(?,(SELECT id FROM accounts WHERE code=?),?,?)",
                          (entry, code, debit, credit))
            c.execute("INSERT INTO fiscal_years(year,status,opened_at) VALUES(2026,'closed','2026-12-31')")
        with self.assertRaises((ValueError, PermissionError, sqlite3.IntegrityError)):
            self.db.delete_opening_voucher(entry, self.uid)
        self.assertEqual(self.raw_balance("531"), Decimal("500.00"))


if __name__ == "__main__":
    unittest.main()
