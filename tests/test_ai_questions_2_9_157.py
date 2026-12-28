"""2.9.157: the AI Accountant in four languages. The figures were worked out by hand from the entries below (invented company)."""
import hashlib
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path

import nanza_paths  # noqa: F401
from database import Database
from nanza.ai_accountant.nlu import parse_question, unknown_words
from nanza.ai_accountant.query_builder import query_accountant
from nanza.ai_accountant.responder import respond

TODAY = date(2026, 12, 28)


class Questions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); cls.path = Path(cls.folder.name) / "c.db"; db = cls.db = Database(cls.path)
        db.initialize("ai-questions-pass"); db.selected_fiscal_year = 2026
        cls.admin = db.user_for_token(db.login("admin", "ai-questions-pass")["token"])
        db.save_exchange_rate({"rate_date": "01-01-2026", "from_currency": "USD", "to_currency": "LBP", "rate": "89500"}, 1)
        for name, kind in (("Client A", "customer"), ("Alpha Trading", "customer"), ("Supplier B", "supplier"),
            ("Cedar Insurance", "supplier")): db.save_party({"name": name, "kind": kind, "currency": "USD"}, 1)
        for number, kind, party, day, amount, more in (("S1", "sales", "Client A", "15-03-2026", 6000, {}), ("S2", "sales", "Alpha Trading", "10-08-2026", 1000, {}),
                                                       ("P1", "purchase", "Supplier B", "20-03-2026", 800, {}),
                                                           ("A1", "purchase", "Supplier B", "21-03-2026", 500, {"entry_type": "assets", "expense_account": "226220001"})):
            db.create_manual_invoice({"invoice_number": number, "invoice_date": day, "party_name": party, "kind": kind, "currency": "USD", "status": "posted", **more},
                                     [{"description": "x", "quantity": 1, "unit_price": amount, "vat_rate": 11}], 1)
        for day, account, amount, currency in (("05-03-2026", "6263.4", 90, "USD"), ("06-08-2026", "6263.4", 8950000, "LBP"), ("07-08-2026", "6263.1", 700, "USD"),
            ("08-08-2026", "6261.5", 40, "USD")):
            db.save_journal_voucher({"entry_date": day, "description": "cost", "currency": currency}, [{"account_code": account, "debit": str(amount), "credit": "0"},
                                                                                                         {"account_code": "531", "debit": "0", "credit": str(amount)}], 1)
        with db.connect() as c: c.execute("INSERT INTO employees(full_name,employee_number,created_at) VALUES('Rami Test','E1','x')")

    @classmethod
    def tearDownClass(cls): cls.db.release(); cls.folder.cleanup()

    def ask(self, question): return respond(query_accountant(self.db, question, self.admin, today=TODAY))
    def said(self, question): answer = self.ask(question); return answer.get("headline") or answer["message"]

    def test_the_same_question_in_four_languages(self):
        for wanted, questions in (
                ({"USD": 7000.0 - 800 - 90 - 700 - 40, "LBP": -8950000.0}, ("net profit this year", "addeh rbe7na hal sene?", "كم الربح هذه السنة؟", "quel est le bénéfice de l'année")),
                ({"USD": 7000.0}, ("total sales", "addeh be3na hal sene", "مجموع المبيعات هذه السنة", "ventes de l'année")),
                ({"USD": 1000.0}, ("sales in august", "mabi3at ab", "مبيعات آب", "ventes août", "sales third quarter", "mabi3at l fasl l telet", "مبيعات الفصل الثالث",
                    "ventes du troisième trimestre")),
                ({"USD": 1300.0}, ("purchases this year", "meshtarayet hal sene", "المشتريات هذه السنة", "achats cette année")),
                ({"USD": 90.0, "LBP": 8950000.0}, ("electricity this year", "addeh dafa3na kahraba hal sene", "كهرباء هذه السنة", "électricité cette année")),
                ({"USD": 40.0}, ("telephone expenses", "telefon hal sene", "هاتف هذه السنة", "téléphone cette année")),
                ({"USD": 700.0}, ("rent this year", "ejar hal sene", "الإيجار هذه السنة", "loyer")),
                ({"USD": -830.0, "LBP": -8950000.0}, ("cash balance", "addeh fi masari bl sandou2", "الرصيد النقدي", "solde de caisse"))):
            for question in questions:
                with self.subTest(question=question):
                    answer = self.ask(question); self.assertEqual({k: round(v, 2) for k, v in answer["totals"].items()}, wanted); self.assertTrue(answer["where"])
                    self.assertNotIn("do not know", self.said(question))

    def test_one_total_in_dollars_and_the_assets_are_said(self):
        self.assertIn("All together: net profit USD 5,270.00", self.said("net profit"))  # 5,370 - 8,950,000 / 89,500
        self.assertIn("All together: USD 190.00", self.said("electricity")); self.assertIn("Of which fixed assets: USD 500.00", str(self.ask("purchases")["notes"]))

    def test_a_customer_in_the_question_is_used_and_an_unknown_name_is_said(self):
        self.assertEqual(self.ask("sales of Client A")["totals"], {"USD": 6000.0}); self.assertEqual(self.ask("mabi3at alpha")["totals"], {"USD": 1000.0})
        for question in ("sales of zorro", "مبيعات زورو", "profit in zahle", "rent of tripoli"):
            with self.subTest(question=question): self.assertTrue(self.said(question).startswith("I do not know"))
        self.assertEqual(self.ask("balance of Cedar Insurance")["totals"], {})  # the supplier, not the insurance expense

    def test_periods_written_and_compared(self):
        for question, start, end in (("sales from 1/3/2026 to 15/3/2026", "2026-03-01", "2026-03-15"), ("sales yesterday", "2026-12-27", "2026-12-27"),
            ("sales first half", "2026-01-01", "2026-06-30"),
                                     ("sales last 3 months", "2026-10-01", "2026-12-28"), ("mabi3at lyom", "2026-12-28", "2026-12-28"), ("rebe7 l fasl l rebe3", "2026-10-01", "2026-12-31")):
            with self.subTest(question=question): found = parse_question(question, today=TODAY)["entities"]; self.assertEqual((found["date_from"], found["date_to"]), (start, end))
        self.assertEqual(self.ask("sales march vs august")["totals"], {"USD": -5000.0}); self.assertEqual(self.ask("mabi3at q1 w q3")["totals"], {"USD": -5000.0})

    def test_it_says_that_it_does_not_know(self):
        for question in ("sales 2024", "rebe7 l sene l madye", "profit next month", "addeh ra7 nerba7 l shaher l jeye", "what is the weather", "مين رئيس لبنان", "how many employees"):
            with self.subTest(question=question): self.assertTrue(self.said(question).startswith("I do not know")); self.assertFalse(self.ask(question).get("totals"))
        self.assertIn("Open Payroll", self.said("salary of Rami")); self.assertIn("income tax", self.said("ضريبة الدخل")); self.assertIn("No sales", self.said("sales today"))

    def test_it_never_changes_the_books(self):
        def books():
            with sqlite3.connect(self.path) as c:
                names = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite%'")]
                return hashlib.sha256(str([c.execute(f'SELECT * FROM "{n}"').fetchall() for n in names]).encode()).hexdigest()
        before = books()
        for question in ("delete invoice S1", "me7e l fatoura S1", "please post a journal entry", "احذف الفاتورة", "supprime la facture S1", "badde 3adel l fatoura"):
            with self.subTest(question=question): self.assertIn("only read the books", self.said(question))
        for question in ("'; DROP TABLE invoices; --", "net profit", "sales", "vat q1", "overdue", "ar aging", "stock"): self.ask(question)
        self.assertEqual(books(), before)

    def test_ordinary_words_are_not_taken_for_names(self):
        for question in ("how much did we spend on electricity in 2026", "addeh dafa3na kahraba bi hal sene", "كم دفعنا كهرباء هذه السنة", "quel est le montant des ventes de ce trimestre"):
            self.assertEqual(unknown_words(question), [], question)

    def test_the_change_of_profit_is_income_less_expenses(self):
        result = query_accountant(self.db, "why did profit change", self.admin, today=date(2026, 8, 31)); self.assertEqual(result["totals"]["USD"]["current_month"], 1000.0 - 700 - 40)


if __name__ == "__main__": unittest.main()
