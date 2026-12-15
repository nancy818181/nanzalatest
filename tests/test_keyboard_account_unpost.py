import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import nanza_paths
import approvals
from database import Database, utcnow
from desktop_common import account_suggestions


class AccountSuggestionTests(unittest.TestCase):
    def test_prefix_and_names_only_return_complete_accounts(self):
        accounts = [
            {"code": "401", "name_en": "Suppliers"},
            {"code": "441401001", "name_en": "Tax"},
            {"code": "401100001", "name_en": "Local vendors", "name_ar": "\u0645\u0648\u0631\u0651\u062f\u0648\u0646"},
            {"code": "401100002", "name_en": "Other vendors"},
        ]
        self.assertEqual([v[0] for v in account_suggestions(accounts, "401")],
                         ["401100001", "401100002"])
        self.assertEqual(account_suggestions(accounts, "LOCAL")[0][0], "401100001")
        self.assertEqual(account_suggestions(accounts, "\u0645\u0648\u0631")[0][0], "401100001")
        self.assertEqual(account_suggestions(accounts, ""), [])


class ManualUnpostTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Database(str(Path(folder.name) / "synthetic_2026.db"))
        self.addCleanup(self.db.release)
        self.db.initialize("SyntheticPass1234")
        self.db.selected_fiscal_year = 2026
        with self.db.connect() as db:
            self.admin = dict(db.execute("SELECT id,role FROM users WHERE role='admin'").fetchone())
            codes = [db.execute("SELECT id FROM accounts WHERE code=?", (code,)).fetchone()[0]
                     for code in ("121", "713")]
            self.entry = db.execute(
                """INSERT INTO journal_entries
                   (entry_number,entry_date,description,source_type,voucher_type,currency,posting_status,created_at)
                   VALUES ('UNPOST-TEST','01-03-2026','Synthetic','journal_voucher','01','USD','draft',?)""",
                (utcnow(),),
            ).lastrowid
            db.executemany("INSERT INTO journal_lines(entry_id,account_id,debit,credit) VALUES(?,?,?,?)",
                           [(self.entry, codes[0], "100", "0"), (self.entry, codes[1], "0", "100")])
            db.execute("UPDATE journal_entries SET posting_status=? WHERE id=?", ("posted", self.entry))

    def posted(self):
        return self.db.journal(entry_number="UNPOST-TEST", posted_only=True)

    def test_delete_waiting_approval_voucher_purges_held_lines(self):
        with self.db.connect() as db:
            draft = db.execute("""INSERT INTO journal_entries
                (entry_number,entry_date,description,source_type,voucher_type,currency,posting_status,created_at)
                VALUES ('REVIEW-TEST','01-03-2026','Synthetic review','journal_voucher','01','USD','draft',?)""",
                (utcnow(),)).lastrowid
            db.execute("INSERT INTO journal_lines(entry_id,account_id,debit,credit) SELECT ?,account_id,debit,credit FROM journal_lines WHERE entry_id=?",
                       (draft, self.entry))
        self.assertTrue(approvals.hold(self.db, draft, self.admin["id"]))
        result = self.db.delete_journal_voucher(draft, self.admin["id"])
        self.assertEqual(result["deleted"], draft)
        with self.db.connect() as db:
            self.assertIsNone(db.execute("SELECT id FROM journal_entries WHERE id=?", (draft,)).fetchone())
            self.assertEqual(db.execute("SELECT COUNT(*) FROM held_journal_lines WHERE entry_id=?", (draft,)).fetchone()[0], 0)
            audit = db.execute("SELECT details FROM audit_log WHERE action='delete' AND entity='journal_voucher' AND entity_id=?",
                               (draft,)).fetchone()
        self.assertEqual(json.loads(audit["details"])["approval_status"], "review")
        self.assertEqual(json.loads(audit["details"])["deleted_lines"], 2)

    def test_delete_unposted_admin_draft_cannot_be_reposted(self):
        self.db.unpost_manual(self.entry, self.admin, reason="Correct synthetic voucher")
        self.db.delete_journal_voucher(self.entry, self.admin["id"])
        with self.assertRaisesRegex(ValueError, "status changed"):
            self.db.repost_manual(self.entry, self.admin, {"revision": "removed"})
        with self.db.connect() as db:
            self.assertIsNone(db.execute("SELECT id FROM journal_entries WHERE id=?", (self.entry,)).fetchone())
            self.assertEqual(db.execute("SELECT COUNT(*) FROM held_journal_lines WHERE entry_id=?", (self.entry,)).fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM admin_unposted_vouchers WHERE entry_id=?", (self.entry,)).fetchone()[0], 0)

    def test_unpost_requires_reason_and_is_audited_once(self):
        self.assertEqual(len(self.posted()), 2)
        self.assertEqual(len(self.db.general_ledger()["items"]), 2)
        self.assertEqual(len(self.db.trial_balance()), 2)
        with self.assertRaises(PermissionError):
            self.db.unpost_manual(self.entry, {**self.admin, "role": "viewer"}, reason="test")
        with self.assertRaisesRegex(ValueError, "reason"):
            self.db.unpost_manual(self.entry, self.admin, reason=" ")
        self.db.unpost_manual(self.entry, self.admin, reason="Correct synthetic coding")
        self.assertEqual(self.posted(), [])
        self.assertEqual(self.db.general_ledger()["items"], [])
        self.assertEqual(self.db.trial_balance(), [])
        with self.assertRaisesRegex(ValueError, "posted"):
            self.db.unpost_manual(self.entry, self.admin, reason="Duplicate click")
        with self.db.connect() as db:
            details = db.execute("SELECT details FROM audit_log WHERE action='unpost'").fetchall()
            self.assertEqual(len(details), 1)
            self.assertEqual(json.loads(details[0][0])["reason"], "Correct synthetic coding")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM held_journal_lines").fetchone()[0], 2)

    def test_failed_audit_write_rolls_back_lines_and_state(self):
        with self.db.connect() as db:
            db.execute("""CREATE TRIGGER fail_unpost_audit BEFORE INSERT ON audit_log
                          WHEN NEW.action='unpost' BEGIN SELECT RAISE(ABORT,'Synthetic failure'); END""")
        with self.assertRaisesRegex(sqlite3.Error, "Synthetic failure"):
            self.db.unpost_manual(self.entry, self.admin, reason="Test rollback")
        self.assertEqual(len(self.posted()), 2)
        with self.db.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM held_journal_lines").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM admin_unposted_vouchers").fetchone()[0], 0)

    def test_period_preview_includes_sources_and_requires_same_year(self):
        with self.db.connect() as db:
            db.execute("""INSERT INTO journal_entries
                          (entry_number,entry_date,description,source_type,currency,posting_status,created_at)
                          VALUES ('PINV-TEST','01-03-2026','Synthetic','invoice_payment','USD','posted',?)""",
                       (utcnow(),))
        preview = self.db.preview_unpost_period("01-03-2026", "01-03-2026", self.admin)
        self.assertEqual([p["entry_number"] for p in preview], ["UNPOST-TEST", "PINV-TEST"])
        self.assertFalse(preview[0]["blocked"])
        self.assertIn("originating module", preview[1]["blocked"])
        with self.assertRaisesRegex(ValueError, "one fiscal year"):
            self.db.preview_unpost_period("01-03-2026", "01-03-2027", self.admin)
        self.assertEqual(self.db.preview_unpost_period("02-03-2026", "31-03-2026", self.admin), [])
        with self.assertRaisesRegex(ValueError, "Refresh the preview"):
            self.db.unpost_period("01-03-2026", "01-03-2026", self.admin, expected_ids=[], reason="Test")
        result = self.db.unpost_period("01-03-2026", "01-03-2026", self.admin,
                                       expected_ids=[self.entry], reason="Synthetic correction")
        self.assertEqual(result, {"unposted": ["UNPOST-TEST"]})
        self.assertEqual(self.posted(), [])
        with self.assertRaisesRegex(ValueError, "Refresh the preview"):
            self.db.unpost_period("01-03-2026", "01-03-2026", self.admin,
                                  expected_ids=[self.entry], reason="Duplicate submit")

    def test_period_rolls_back_every_voucher_on_second_failure(self):
        with self.db.connect() as db:
            second = db.execute("""INSERT INTO journal_entries
                                  (entry_number,entry_date,description,source_type,voucher_type,currency,
                                   posting_status,created_at)
                                  VALUES ('UNPOST-SECOND','02-03-2026','Synthetic','journal_voucher','01',
                                          'USD','draft',?)""", (utcnow(),)).lastrowid
            db.execute("""INSERT INTO journal_lines(entry_id,account_id,debit,credit)
                          SELECT ?,account_id,debit,credit FROM journal_lines WHERE entry_id=?""",
                       (second, self.entry))
            db.execute("UPDATE journal_entries SET posting_status=? WHERE id=?", ("posted", second))
            db.execute(f"""CREATE TRIGGER fail_second_unpost BEFORE INSERT ON audit_log
                           WHEN NEW.action='unpost' AND NEW.entity_id={second}
                           BEGIN SELECT RAISE(ABORT,'Synthetic batch failure'); END""")
        with self.assertRaisesRegex(sqlite3.Error, "Synthetic batch failure"):
            self.db.unpost_period("01-03-2026", "02-03-2026", self.admin,
                                  expected_ids=[self.entry, second], reason="Test entire batch")
        self.assertEqual(len(self.db.journal(posted_only=True)), 4)
        with self.db.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM held_journal_lines").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM audit_log WHERE action='unpost'").fetchone()[0], 0)
