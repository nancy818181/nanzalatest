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

    def test_02_new_company_has_approval_switched_off_by_default(self):
        """Documents the default: a new company posts invoices, vouchers and payments without a second person."""
        self.assertEqual(approvals.types_on(self.db), [])


if __name__ == "__main__":
    unittest.main()
