"""2.9.163: an amount opened in a form is the amount that was saved, in USD and in LBP; the checks that said OK or "differs" wrongly.
Every expected figure is worked out by hand in the comments."""
import tests_setup  # noqa: F401
import re
import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path

import accounting_setup
import vat_return
from cfo_reports import _amount
from database import Database
from desktop_common import exact
from tafqeet import amount_in_words

UI = Path(__file__).resolve().parents[1] / "nanza" / "ui"


class ExactAmounts(unittest.TestCase):
    def test_every_digit_is_kept(self):
        for value, shown in ((12345.67, "12345.67"), (154321.98, "154321.98"), (98765432.19, "98765432.19"), (1234567.0, "1234567"), (1234567890120.0, "1234567890120"),
                             ("1234567890.55", "1234567890.55"), (1.5, "1.5"), (0.0001, "0.0001"), (100.0, "100"), (0, "0"), (None, "0"), ("", "0"),
                             (-12345.67, "-12345.67"), (1e16, "10000000000000000")):
            self.assertEqual(exact(value), shown)

    def test_no_form_opens_an_amount_with_six_digits(self):
        """f"{x:g}" is for rates and percentages only: the lines that still use it are named here."""
        allowed = re.compile(r"rate|percent|discount_percent|%|vat_ratio|growth|threshold|value:g\}\" for|qty:g|100 / rate", re.I)
        found = [f"{path.name}:{number}" for path in sorted(UI.glob("*.py")) for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
                 if re.search(r":g\}", line) and not line.strip().startswith("#") and not line.strip().startswith('"""') and not allowed.search(line)]
        self.assertEqual(found, [])

    def test_words_of_large_and_foreign_amounts(self):
        self.assertEqual(amount_in_words("1400500230608", "LBP")["en"], "One trillion four hundred billion five hundred million two hundred thirty thousand six hundred eight Lebanese Pounds only")
        self.assertIn("تريليون وأربعمئة مليار", amount_in_words("1400500230608", "LBP")["ar"])
        self.assertIn("ثلاثة تريليونات", amount_in_words(3 * 10 ** 12, "LBP")["ar"])
        self.assertEqual(amount_in_words("2.05", "GBP")["en"], "Two GBP and 05/100 only")  # it said US Dollars
        self.assertEqual(amount_in_words("1234.56", "USD")["en"], "One thousand two hundred thirty-four US Dollars and fifty-six Cents only")

    def test_the_summary_shows_the_cents(self):
        self.assertEqual((_amount(7654321.9, "USD"), _amount(-12.5, "EUR"), _amount(89500.4, "LBP")), ("7,654,321.90", "-12.50", "89,500.40"))  # 2.9.164 (owner): LBP with its two decimals too


    def test_a_payment_opens_as_saved_and_the_list_stays_whole(self):
        from unittest.mock import MagicMock
        from desktop_stage3 import Stage3Mixin
        class Var:
            def __init__(self, value=""): self.value = value
            def get(self): return self.value
            def set(self, value): self.value = value
        app = Stage3Mixin(); app.client = MagicMock(); app.client.payment_allocations.return_value = []; app.dimension_lists = lambda: {"departments": [], "projects": []}
        app.reset_payment_accounts = app.load_open_documents = app.update_payment_preview = lambda *_a, **_k: None; app.account_names = {}
        rows = {str(i): {"id": i, "payment_number": f"RV-{i}", "payment_date": "2026-03-15", "party_id": 1, "party_name": "A", "currency": c, "amount": a, "cash_account": "531",
                         "bank_commission": 12345.67, "exchange_difference": 0} for i, (c, a) in enumerate((("USD", 154321.98), ("LBP", 11022334455.0), ("USD", 12345.67)), 1)}
        keys = ("number", "date", "party", "currency", "amount", "method", "cash_account", "reference", "description", "bank_commission", "exchange_difference",
                "commission_account", "exchange_gain_account", "exchange_loss_account")
        tree = MagicMock(); form = {"rows": rows, "vars": {k: Var() for k in keys}, "tree": tree, "find": Var("RV-1"), "department": Var(), "project": Var(), "balance": MagicMock(), "party_map": {}}
        for key, shown in (("1", "154321.98"), ("2", "11022334455"), ("3", "12345.67")):
            tree.selection.return_value = (key,)
            try: app.edit_payment(form)
            except (KeyError, AttributeError): pass  # the parts of the screen after the amounts are not made here
            self.assertEqual((form["vars"]["amount"].get(), form["vars"]["bank_commission"].get()), (shown, "12345.67"))
        app.filter_payments(form)  # the Search box holds "RV-1": the table hides the others itself, it must be given all of them
        self.assertEqual(tree.insert.call_count, 3)


    def test_the_same_payment_twice_is_asked(self):
        from unittest import mock
        from desktop_stage3 import Stage3Mixin
        app = Stage3Mixin()
        row = {"id": 7, "payment_number": "PV-7", "party_id": 1, "party_name": "A", "payment_date": "2026-03-15", "currency": "USD", "amount": 552.0, "reference": "P9", "status": "Active"}
        form = {"rows": {"7": row}}; new = {"party_id": 1, "payment_date": "15-03-2026", "currency": "USD", "amount": 552.0}
        with mock.patch("desktop_stage3.messagebox.askyesno", return_value=False) as ask:
            self.assertFalse(app.confirm_not_paid_twice(form, new)); self.assertIn("PV-7 (P9)", ask.call_args.args[1])
            for change in ({"party_id": 2}, {"payment_date": "16-03-2026"}, {"currency": "LBP"}, {"amount": 552.01}): self.assertTrue(app.confirm_not_paid_twice(form, {**new, **change}))
            row["status"] = "Void"; self.assertTrue(app.confirm_not_paid_twice(form, new)); self.assertEqual(ask.call_count, 1)


class Books(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup)
        self.db = Database(Path(folder.name) / "b.db"); self.db.initialize("Exact-2026"); self.db.selected_fiscal_year = 2026
        self.db.save_exchange_rate({"date_from": "01-01-2026", "date_to": "31-12-2026", "from_currency": "USD", "to_currency": "LBP", "rate": "89500"}, 1)

    def voucher(self, day, *lines):
        return self.db.save_journal_voucher({"entry_date": day, "description": "x", "currency": "USD"},
                                            [{"account_code": a, "side": s, "amount": m} for a, s, m in lines], 1)["voucher"]["id"]

    def invoice(self, number, kind, price, **more):
        return self.db.create_manual_invoice({"invoice_number": number, "invoice_date": "10-02-2026", "party_name": "Test " + kind, "kind": kind, "currency": "USD", "status": "posted", **more},
                                             [{"description": "Service", "quantity": 1, "unit_price": price, "vat_rate": 11}], 1)

    def check(self, name): return next((r for r in self.found() if r["check"] == name), None)

    def found(self):
        result = accounting_setup.year_end_check(self.db, 2026)
        return result if isinstance(result, list) else next(v for v in result.values() if isinstance(v, list))

    def balance(self, code): return sum((D(str(r["closing_balance"])) for r in self.db.trial_balance() if r["code"] == code), D(0))

    def test_cash_below_zero_in_the_middle_of_the_year(self):
        # 10-01: -500; 20-03: -500 - 200 = -700; 31-12: +1,000 = 300
        self.voucher("10-01-2026", ("6011", "D", "500"), ("531", "C", "500")); self.voucher("20-03-2026", ("6011", "D", "200"), ("531", "C", "200"))
        self.voucher("31-12-2026", ("531", "D", "1000"), ("1013", "C", "1000"))
        self.assertEqual(self.check("Cash and bank not negative")["status"], "OK"); found = self.check("Cash below zero during the year")
        self.assertEqual((found["status"], found["detail"]), ("WARNING", "Lowest: 531 USD -700.00 on 20-03-2026"))

    def test_cash_never_below_zero_is_not_reported(self):
        self.voucher("10-01-2026", ("531", "D", "1000"), ("1013", "C", "1000")); self.voucher("10-01-2026", ("6011", "D", "900"), ("531", "C", "900"))
        self.assertIsNone(self.check("Cash below zero during the year"))

    def test_assets_without_a_register(self):
        self.assertEqual(self.check("Depreciation saved")["status"], "OK")
        self.voucher("10-01-2026", ("2262", "D", "5000"), ("1013", "C", "5000")); found = self.check("Depreciation saved")
        self.assertEqual(found["status"], "WARNING"); self.assertIn("5,000.00 USD", found["detail"])

    def test_vat_closed_by_hand_agrees_with_the_books(self):
        # sale 1,000 + 110, purchase 400 + 44: 110 - 44 = 66 to pay; in LBP 9,845,000 and 3,938,000
        self.invoice("S1", "sale", "1000"); self.invoice("P1", "purchase", "400")
        def look(): return vat_return.ledger_check(self.db, vat_return.build_vat_return(self.db, 2026, 1, None, False, None))
        self.assertTrue(look()["agreed"])
        with self.db.connect() as c:
            codes = {vat_return.vat_account_role(r[0]): r[0] for r in c.execute(
                "SELECT DISTINCT a.code FROM journal_lines j JOIN accounts a ON a.id=j.account_id") if vat_return.vat_account_role(r[0])}
        self.voucher("31-03-2026", (codes["output"], "D", "110"), (codes["input"], "C", "44"), ("4425", "C", "66")); found = look()
        self.assertEqual((found["agreed"], D(found["ledger_output"]), D(found["ledger_input"])), (True, D(9845000), D(3938000)))
        self.voucher("31-03-2026", (codes["output"], "D", "10"), ("6011", "C", "10"))  # VAT moved to a cost is no closing: 895,000 LBP of difference
        found = look(); self.assertEqual((found["agreed"], D(found["ledger_output"])), (False, D(8950000)))

    def test_a_copy_is_a_draft_until_it_is_saved(self):
        # 100 + 11 VAT + 50 without VAT = 161; the copy adds nothing before it is posted
        first = self.db.create_manual_invoice({"invoice_number": "C1", "invoice_date": "10-02-2026", "party_name": "Test copy", "kind": "purchase", "currency": "USD",
                                               "status": "posted", "payment_method": "Cash",
                                               "amount_paid": "161"}, [{"description": "a", "quantity": 1, "unit_price": "100", "vat_rate": 11},
                                                                  {"description": "b", "quantity": 1, "unit_price": "50", "vat_rate": 0}], 1)
        before = self.db.trial_balance(); source = self.db.get_invoice(first); account = source["supplier_account"]; copy = self.db.duplicate_invoice(first, 1)
        self.assertEqual((copy["status"], D(str(copy["total"])), D(str(copy["amount_paid"]))), ("review", D(161), 0)); self.assertNotEqual(copy["invoice_number"], "C1")
        for key in ("deductible_subtotal", "non_deductible_subtotal", "vat", "expense_account", "expense_no_vat_account", "party_name"): self.assertEqual(str(copy[key]), str(source[key]), key)
        self.assertEqual(self.db.trial_balance(), before)
        self.db.update_invoice(copy["id"], {**copy, "invoice_number": "C2", "status": "posted"}, 1)
        self.assertEqual(self.balance(account), D(-161))  # C1 was paid in cash, C2 is owed
        self.assertEqual(len(self.db.invoice_detail(copy["id"])["items"]), 2)  # same amounts: the lines stay
        other = self.db.duplicate_invoice(first, 1)  # 200 + 22 + 30 without VAT = 252: one line that adds up
        self.db.update_invoice(other["id"], {**other, "invoice_number": "C3", "status": "posted", "deductible_subtotal": "200", "non_deductible_subtotal": "30", "vat": "22", "total": "252"}, 1)
        lines = self.db.invoice_detail(other["id"])["items"]; self.assertEqual([(D(str(l["subtotal"])), D(str(l["vat"])), D(str(l["total"]))) for l in lines], [(D(230), D(22), D(252))])
        self.assertEqual(self.balance(account), D(-413))

    def states(self, number):
        with self.db.connect() as c:
            return {r[0]: r[1] for r in c.execute(
                "SELECT e.source_type,e.posting_status FROM journal_entries e JOIN invoices i ON i.id=e.source_id WHERE e.source_type LIKE 'invoice%' AND i.invoice_number=?", (number,))}

    def test_a_draft_and_its_payment_enter_the_books_together(self):
        """100 + 11 paid in cash: nothing in the books as a draft; cash -111 and nothing owed once posted, by the editor or by the approval."""
        for number, way in (("E1", "edit"), ("E2", "approve")):
            cash = self.balance("531"); draft = self.invoice(number, "purchase", "100", status="review", payment_method="Cash", amount_paid="111")
            self.assertEqual((self.states(number), self.balance("531")), ({"invoice": "draft", "invoice_payment": "draft"}, cash))
            if way == "edit": self.db.update_invoice(draft, {**self.db.get_invoice(draft), "status": "posted"}, 1)
            else: self.assertEqual(self.db.approve_invoices([draft], {"id": 1, "role": "admin"}, False)["approved"], [number])
            self.assertEqual((self.states(number), self.balance("531") - cash), ({"invoice": "posted", "invoice_payment": "posted"}, D(-111)))
        self.assertEqual(self.balance(self.db.get_invoice(draft)["supplier_account"]), 0)
        self.db.update_invoice(draft, {**self.db.get_invoice(draft), "status": "review"}, 1); self.assertEqual((set(self.states("E2").values()), self.balance("531")), ({"draft"}, D(-111)))

    def test_a_posted_invoice_with_a_draft_entry_is_said_and_repaired(self):
        import books_check
        number = self.invoice("F1", "purchase", "100")
        with self.db.connect() as c: c.execute("UPDATE journal_entries SET posting_status='draft' WHERE source_type='invoice'")  # as 2.9.162 left it
        def found(): return next(r for r in books_check.run(self.db, 2026)["results"] if r["check"] == "Every document in the books")
        self.assertEqual(found()["status"], "ERROR"); self.assertIn("F1", found()["detail"]); row = self.db.get_invoice(number)
        self.db.update_invoice(number, row, 1); self.assertEqual((found()["status"], self.balance(row["supplier_account"])), ("OK", D(-111)))

    def test_a_new_date_does_not_pay_an_invoice_twice(self):
        """Saved as paid in cash without a payment of its own (an old upload), and paid by a voucher: 111 owed, 111 paid."""
        invoice = self.invoice("P2", "purchase", "100", payment_method="Cash", amount_paid="111"); number = invoice if isinstance(invoice, int) else invoice["id"]
        with self.db.connect() as c:
            c.execute("DELETE FROM journal_entries WHERE source_type='invoice_payment'"); row = dict(c.execute("SELECT * FROM invoices WHERE id=?", (number,)).fetchone())
        party = next(p for p in self.db.list_parties() if p["id"] == row["party_id"])
        self.db.add_payment({"kind": "supplier_payment", "party_id": party["id"], "payment_date": "10-02-2026", "currency": "USD", "amount": "111", "cash_account": "531"}, 1)
        self.assertEqual(self.balance(row["supplier_account"]), 0)
        self.db.update_invoice(number, {**row, "party_name": party["name"], "invoice_date": "11-02-2026"}, 1)
        self.assertEqual((self.balance(row["supplier_account"]), self.balance("531")), (0, D(-111)))
        self.db.update_invoice(number, {**row, "party_name": party["name"], "invoice_date": "11-02-2026", "payment_method": "On Account (Not Cash)", "amount_paid": "0"}, 1)
        self.db.update_invoice(number, {**row, "party_name": party["name"], "invoice_date": "11-02-2026"}, 1)  # paid in cash chosen again: now it is an instruction
        self.assertEqual(self.balance("531"), D(-222))


if __name__ == "__main__": unittest.main()
