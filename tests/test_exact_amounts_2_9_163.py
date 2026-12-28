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
                             ("1234567890.55", "1234567890.55"), (1.5, "1.5"), (0.0001, "0.0001"), (100.0, "100"), (0, "0"), (None, "0"), ("", "0"), (-12345.67, "-12345.67"), (1e16, "10000000000000000")):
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
        self.assertEqual((_amount(7654321.9, "USD"), _amount(-12.5, "EUR"), _amount(89500.4, "LBP")), ("7,654,321.90", "-12.50", "89,500"))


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
        self.assertEqual(self.check("Depreciation posted")["status"], "OK")
        self.voucher("10-01-2026", ("2262", "D", "5000"), ("1013", "C", "5000")); found = self.check("Depreciation posted")
        self.assertEqual(found["status"], "WARNING"); self.assertIn("5,000.00 USD", found["detail"])

    def test_vat_closed_by_hand_agrees_with_the_books(self):
        # sale 1,000 + 110, purchase 400 + 44: 110 - 44 = 66 to pay; in LBP 9,845,000 and 3,938,000
        self.invoice("S1", "sale", "1000"); self.invoice("P1", "purchase", "400")
        def look(): return vat_return.ledger_check(self.db, vat_return.build_vat_return(self.db, 2026, 1, None, False, None))
        self.assertTrue(look()["agreed"])
        with self.db.connect() as c:
            codes = {vat_return.vat_account_role(r[0]): r[0] for r in c.execute("SELECT DISTINCT a.code FROM journal_lines j JOIN accounts a ON a.id=j.account_id") if vat_return.vat_account_role(r[0])}
        self.voucher("31-03-2026", (codes["output"], "D", "110"), (codes["input"], "C", "44"), ("4425", "C", "66")); found = look()
        self.assertEqual((found["agreed"], D(found["ledger_output"]), D(found["ledger_input"])), (True, D(9845000), D(3938000)))
        self.voucher("31-03-2026", (codes["output"], "D", "10"), ("6011", "C", "10"))  # VAT moved to a cost is no closing: 895,000 LBP of difference
        found = look(); self.assertEqual((found["agreed"], D(found["ledger_output"])), (False, D(8950000)))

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
