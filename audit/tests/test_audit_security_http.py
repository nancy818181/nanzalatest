"""AUDIT-SEC: authorization, company / fiscal-year isolation and authentication through the real HTTP data service
(the same path the desktop program uses: client.py -> server.py). Synthetic master database in a temporary folder."""
import socket
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path

import audit_base  # noqa: F401  (paths, audit key outside any real data folder)
import server  # noqa: E402
from client import ApiClient  # noqa: E402

ADMIN_PW = "Synthetic-Admin-Audit-2026!"
ACC_PW = "Synthetic-Accountant-Audit-2026!"
VIEW_PW = "Synthetic-Viewer-Audit-2026!"


class AuditHttpSecurity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(cls.folder.cleanup)
        cls.master = Path(cls.folder.name) / "master.db"
        probe = socket.socket(); probe.bind(("127.0.0.1", 0)); port = probe.getsockname()[1]; probe.close()
        threading.Thread(target=server.run_server, kwargs={"host": "127.0.0.1", "port": port, "database": str(cls.master),
                                                            "admin_password": ADMIN_PW}, daemon=True).start()
        cls.url = f"http://127.0.0.1:{port}"
        cls.admin = ApiClient(cls.url)
        for _ in range(300):
            try:
                cls.admin.login("admin", ADMIN_PW); break
            except Exception:
                time.sleep(0.05)
        else:
            raise RuntimeError("synthetic server did not start")
        cls.company_a = cls.admin.create_company({"name": "Audit Synthetic A", "year": 2026})["id"]
        cls.company_b = cls.admin.create_company({"name": "Audit Synthetic B", "year": 2026})["id"]
        cls.admin.select_company_year(cls.company_a, 2026)
        cls.admin.save_user({"username": "audit-acc", "password": ACC_PW, "role": "accountant", "language": "en",
                             "companies": [cls.company_a]})
        cls.admin.save_user({"username": "audit-view", "password": VIEW_PW, "role": "viewer", "language": "en",
                             "companies": [cls.company_a]})
        cls.posted_voucher = cls.admin.save_journal_voucher(
            {"entry_number": "JV-SEC-1", "entry_date": "10-01-2026", "description": "Audit", "currency": "USD"},
            [{"account_code": "531", "debit": "10"}, {"account_code": "1013", "credit": "10"}])

    def _client(self, user, password):
        c = ApiClient(self.url); c.login(user, password); c.select_company_year(self.company_a, 2026)
        self.addCleanup(c.close)
        return c

    def _status(self, client, method, path, body=None):
        """Exact HTTP status of a request sent with the client's own headers (token, company, year, local key)."""
        import json as _json
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {client.token}",
                   "X-Company-ID": str(client.company_id), "X-Fiscal-Year": str(client.fiscal_year)}
        key = client._local_key()
        if key: headers["X-Saber-Key"] = key
        status, _payload = client._send(method, path, _json.dumps(body).encode() if body is not None else None, headers)
        return status

    def test_01_unauthenticated_request_is_refused(self):
        anonymous = ApiClient(self.url); self.addCleanup(anonymous.close)
        anonymous.select_company_year(self.company_a, 2026)
        with self.assertRaises(Exception):
            anonymous.trial_balance()

    def test_02_accountant_cannot_use_administrator_controls(self):
        acc = self._client("audit-acc", ACC_PW)
        voucher_id = self.posted_voucher["voucher"]["id"] if "voucher" in self.posted_voucher else self.posted_voucher["id"]
        for method, path, body in (("POST", "/api/journal/unpost-manual", {"entry_id": voucher_id, "reason": "x"}),
                                   ("POST", "/api/journal/unpost-period", {"date_from": "01-01-2026", "date_to": "31-01-2026"}),
                                   ("POST", "/api/books-lock", {"locked_until": "31-01-2026"}),
                                   ("POST", "/api/vat-return/reopen", {"year": 2026, "quarter": 1}),
                                   ("POST", "/api/fiscal-years/close", {"year": 2026}),
                                   ("POST", "/api/backups/restore", {"name": "x"}),
                                   ("POST", "/api/users", {"username": "evil", "password": "Evil-Password-2026!", "role": "admin"}),
                                   ("DELETE", f"/api/opening-vouchers/{voucher_id}", None)):
            self.assertEqual(self._status(acc, method, path, body), 403, f"accountant reached {method} {path}")

    def test_03_viewer_cannot_post(self):
        viewer = self._client("audit-view", VIEW_PW)
        with self.assertRaises(Exception):
            viewer.save_journal_voucher({"entry_number": "JV-VIEW", "entry_date": "11-01-2026", "description": "x", "currency": "USD"},
                                        [{"account_code": "531", "debit": "1"}, {"account_code": "1013", "credit": "1"}])
        with self.assertRaises(Exception):
            viewer.create_manual_invoice({"invoice_number": "S-VIEW", "invoice_date": "11-01-2026", "party_name": "x", "kind": "sales",
                                          "currency": "USD", "status": "posted"},
                                         [{"description": "x", "quantity": "1", "unit_price": "1", "vat_rate": "0"}])
        numbers = [r.get("entry_number") for r in self.admin.request("GET", "/api/journal?limit=500").get("items", [])] \
            if isinstance(self.admin.request("GET", "/api/journal?limit=500"), dict) else []
        self.assertNotIn("JV-VIEW", numbers)

    def test_04_user_limited_to_company_a_cannot_read_company_b(self):
        acc = self._client("audit-acc", ACC_PW)
        acc.select_company_year(self.company_b, 2026)
        with self.assertRaises(Exception):
            acc.trial_balance()

    def test_05_passwords_are_stored_as_scrypt_hashes(self):
        with sqlite3.connect(self.master) as c:
            hashes = [r[0] for r in c.execute("SELECT password_hash FROM users")]
        self.assertTrue(hashes)
        for value in hashes:
            self.assertTrue(value.startswith("scrypt$17$"), f"unexpected password hash format {value[:12]}...")
            self.assertNotIn(ADMIN_PW, value)

    def test_06_repeated_wrong_passwords_lock_the_login(self):
        self.admin.save_user({"username": "audit-lock", "password": "Synthetic-Lock-2026!", "role": "viewer", "language": "en",
                              "companies": [self.company_a]})
        c = ApiClient(self.url); self.addCleanup(c.close)
        for _ in range(12):
            try: c.login("audit-lock", "wrong-password")
            except Exception: pass
        with self.assertRaises(Exception, msg="the right password must be refused while the account is locked"):
            c.login("audit-lock", "Synthetic-Lock-2026!")

    def test_07_fiscal_year_data_is_isolated(self):
        self.admin.request("POST", "/api/companies/year", {"company_id": self.company_a, "year": 2027})
        other = ApiClient(self.url); self.addCleanup(other.close)
        other.login("admin", ADMIN_PW); other.select_company_year(self.company_a, 2027)
        codes = {r["code"] for r in other.trial_balance()}
        self.assertNotIn("531", codes, "a 2026 posting appears in the 2027 file")

    def test_08_network_mode_requires_tls(self):
        with self.assertRaises(ValueError):
            server.run_server(host="0.0.0.0", port=0, database=str(Path(self.folder.name) / "lan.db"), admin_password=ADMIN_PW)


if __name__ == "__main__":
    unittest.main()
