"""AUDIT-IC: internal-control behaviour that is not about one calculation (synthetic data only)."""
import unittest
from unittest import mock

from audit_base import SyntheticCompanyTest
import approvals  # noqa: E402
import server  # noqa: E402


class AuditInternalControls(SyntheticCompanyTest):
    def test_01_approval_control_does_not_fail_open(self):
        """When approvals are switched on and reading the setting fails, the server must not treat documents as
        'no approval needed'."""
        approvals.save_types(self.db, ["invoices"])
        handler = mock.Mock(); handler.db = self.db
        self.assertTrue(server.ApiHandler._approval_required(handler, "invoices"), "approval should be required once switched on")
        with mock.patch.object(approvals, "types_on", side_effect=RuntimeError("settings unreadable")):
            required = server.ApiHandler._approval_required(handler, "invoices")
        self.assertTrue(required, "an error while reading the approval setting silently switches the approval control off")

    def test_02_new_company_has_approval_switched_on_by_default(self):
        """I-01 (owner approved 21-12-2026): a company created in the program starts with approval on for every kind of
        document; a file that is opened (not created) keeps its own setting; approval_types=[] creates one without."""
        import os, tempfile
        from pathlib import Path
        from company_manager import CompanyManager
        from database import Database
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        with mock.patch.dict(os.environ, {k: v for k, v in os.environ.items() if k != "SABER_FIRST_COMPANY"}, clear=True):
            master = Database(root / "saber_accounting.db"); master.initialize("Audit-Master-2026!"); self.addCleanup(master.release)
            manager = CompanyManager(root / "saber_accounting.db")
            created = manager.create_company({"name": "Audit Approval SARL", "year": 2026}, master)
            plain = manager.create_company({"name": "Audit One Person SARL", "year": 2026, "approval_types": []}, master)
            try:
                books = Database(Path(created["years"][0]["database"]))
                self.assertEqual(sorted(approvals.types_on(books)), sorted(approvals.TYPES))
                books.release()
                books = Database(Path(plain["years"][0]["database"]))
                self.assertEqual(approvals.types_on(books), [])
                books.release()
            finally:
                for path in list(manager._cache): manager._cache.pop(path).release()
        self.assertEqual(approvals.types_on(self.db), [], "an existing company file keeps its setting")

if __name__ == "__main__":
    unittest.main()
