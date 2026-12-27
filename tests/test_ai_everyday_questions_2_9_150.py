"""2.9.150: the AI Accountant answers the everyday questions, and its figures are those of the reports."""
import tempfile
import unittest
from datetime import date
from pathlib import Path

import nanza_paths  # noqa: F401
from database import Database
from nanza.ai_accountant.nlu import contains_word, parse_question
from nanza.ai_accountant.query_builder import query_accountant
from nanza.ai_accountant.responder import respond

TODAY = date(2026, 6, 20)


class QuestionWords(unittest.TestCase):
    def test_whole_words_only(self):
        self.assertFalse(contains_word("current accounts", "rent")); self.assertTrue(contains_word("office rent 2026", "rent"))
        self.assertTrue(contains_word("مصاريف الإيجار", "إيجار"))
        self.assertNotIn("account", parse_question("current expenses")["entities"])

    def test_intents_in_four_languages(self):
        for question, intent in (("rebe7 hal sene", "net_profit"), ("كم الربح هذه السنة", "net_profit"), ("quel est le bénéfice", "net_profit"),
                                 ("addeh l mabi3at?", "sales_total"), ("achats ce trimestre", "purchases_total"), ("min ma dafa3?", "overdue"),
                                 ("addeh fi masari bl sandou2", "cash_balance"), ("TVA", "vat_summary"), ("stock value", "stock_value"),
                                 ("min akbar zboun?", "top_customers"), ("raseed Client A", "account_balance"), ("ejar hal sene", "expense_report"),
                                 ("why did profit change", "profit_why"), ("profit this month vs last month", "profit_why"), ("salary cost", "expense_report")):
            with self.subTest(question=question): self.assertEqual(parse_question(question)["intent"], intent)

    def test_periods(self):
        for question, start, end in (("sales last month", "2026-05-01", "2026-05-31"), ("sales q1", "2026-01-01", "2026-03-31"),
                                     ("sales in february", "2026-02-01", "2026-02-28"), ("sales last quarter", "2026-01-01", "2026-03-31"),
                                     ("sales 2025", "2025-01-01", "2025-12-31"), ("المبيعات في شباط", "2026-02-01", "2026-02-28"),
                                     ("sales last year", "2025-01-01", "2025-12-31"), ("sales in may", "2026-05-01", "2026-05-31")):
            with self.subTest(question=question):
                found = parse_question(question, today=TODAY)["entities"]; self.assertEqual((found["date_from"], found["date_to"]), (start, end))
        self.assertNotIn("date_from", parse_question("may I see the sales", today=TODAY)["entities"])


class Answers(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup)
        self.db = Database(Path(folder.name) / "c.db"); self.db.initialize("ai-questions-pass"); self.db.selected_fiscal_year = 2026
        self.admin = self.db.user_for_token(self.db.login("admin", "ai-questions-pass")["token"])
        self.db.save_party({"name": "Client A", "kind": "customer", "currency": "USD"}, 1); self.db.save_party({"name": "Supplier B", "kind": "supplier", "currency": "USD"}, 1)
        self.document("S1", "sales", "Client A", "15-01-2026", 6000); self.document("S2", "sales", "Client A", "10-02-2026", 1000); self.document("P1", "purchase", "Supplier B", "20-01-2026", 800)
        for code, name in (("626310000", "Office Rent"), ("626110000", "Electricity expense"), ("631100000", "Staff Salaries")):
            try: self.db.save_account({"code": code, "name_en": name, "type": "expense"}, 1)
            except ValueError: pass
        self.voucher("626310000", 700); self.voucher("631100000", 1200); self.voucher("626110000", 90)

    def document(self, number, kind, party, day, amount):
        self.db.create_manual_invoice({"invoice_number": number, "invoice_date": day, "party_name": party, "kind": kind, "currency": "USD", "status": "posted"},
                                      [{"description": "x", "quantity": 1, "unit_price": amount, "vat_rate": 11}], 1)

    def voucher(self, account, amount):
        self.db.save_journal_voucher({"entry_date": "05-03-2026", "description": "cost", "currency": "USD"},
                                     [{"account_code": account, "debit": str(amount), "credit": "0"}, {"account_code": "531", "debit": "0", "credit": str(amount)}], 1)

    def ask(self, question, user=None):
        return respond(query_accountant(self.db, question, user or self.admin, today=TODAY))

    def test_figures_agree_with_the_reports(self):
        rows = self.db.profit_and_loss("2026-01-01", "2026-06-20")
        net = sum(float(r["amount"]) * (1 if r["type"] == "income" else -1) for r in rows)
        self.assertAlmostEqual(self.ask("net profit this year")["totals"]["USD"], net, 2); self.assertAlmostEqual(net, 7000 - 800 - 700 - 1200 - 90, 2)
        self.assertEqual(self.ask("sales this year")["totals"], {"USD": 7000.0}); self.assertEqual(self.ask("sales in february")["totals"], {"USD": 1000.0})
        self.assertEqual(self.ask("purchases")["totals"], {"USD": 800.0}); self.assertEqual(self.ask("cash balance")["totals"], {"USD": -1990.0})
        self.assertAlmostEqual(self.ask("balance of client a")["totals"]["USD"], 7770.0, 2); self.assertAlmostEqual(self.ask("raseed supplier b")["totals"]["USD"], -888.0, 2)
        self.assertAlmostEqual(self.ask("overdue invoices")["totals"]["USD"], 7770.0, 2)
        # 2.9.157: the answer is the quarterly return, no more the VAT of the invoices alone (sales booked by voucher were missing).
        # (770 - 88) USD x 89,500 = 61,039,000, rounded up to 10,000; then a sale by voucher: + 110 USD of VAT, 70,884,000
        self.db.save_exchange_rate({"rate_date": "01-01-2026", "from_currency": "USD", "to_currency": "LBP", "rate": "89500"}, 1)
        self.assertEqual(self.ask("vat q1")["totals"], {"LBP": 61040000.0})
        self.db.save_journal_voucher({"entry_date": "31-03-2026", "description": "sale by hand", "currency": "USD"}, [{"account_code": "531", "debit": "1110", "credit": "0"},
            {"account_code": "7011", "debit": "0", "credit": "1000"}, {"account_code": "4427", "debit": "0", "credit": "110"}], 1)
        answer = self.ask("adeh l tva q1"); self.assertEqual(answer["totals"], {"LBP": 70890000.0}); self.assertIn("70,890,000", str(answer))

    def test_an_expense_account_named_in_the_question(self):
        self.assertEqual(self.ask("electricity this year")["totals"], {"USD": 90.0}); self.assertEqual(self.ask("rent")["totals"], {"USD": 700.0})

    def test_every_answer_has_a_table_and_unknown_questions_give_examples(self):
        for question in ("net profit", "sales", "top customers", "overdue", "AR aging", "cash forecast", "why did profit change", "expenses"):
            with self.subTest(question=question): self.assertTrue(self.ask(question)["tables"])
        self.assertIn("for example", self.ask("hello how are you")["message"])

    def test_payroll_stays_hidden_without_the_permission(self):
        viewer = {"id": 9, "role": "viewer", "permissions": "{}"}
        shown = str(self.ask("net profit", viewer)) + str(self.ask("why did profit change", viewer)) + str(self.ask("expenses this year", viewer))
        self.assertNotIn("Staff Salaries", shown); self.assertIn("permission", self.ask("salary this year", viewer)["message"])


if __name__ == "__main__":
    unittest.main()
