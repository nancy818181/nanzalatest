"""2.9.152: sales and purchases entered as journal vouchers reach the dashboard, the top clients / suppliers and the AI."""
import tests_setup  # noqa: F401
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

import business_reports
import cfo_reports
from database import Database
from voucher_sales import voucher_documents

Y = 2025
PERIOD = {"date_from": f"01-01-{Y}", "date_to": f"31-12-{Y}"}


class VoucherSalesTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup)
        self.db = Database(Path(folder.name) / "v.db"); self.db.initialize("secret12345"); self.addCleanup(self.db.release)
        self.client = self.party("Hotel A", "customer"); self.other = self.party("Hotel B", "customer"); self.supplier = self.party("Marble Co", "supplier")

    def party(self, name, kind): return self.db.save_party({"name": name, "kind": kind, "currency": "USD"}, 1)["account_number"]

    def jv(self, date, lines, currency="USD", kind="01"):
        return self.db.save_journal_voucher({"entry_date": date, "description": "v", "currency": currency, "voucher_type": kind},
                                            [{"account_code": code, "line_currency": currency, "side": side, "amount": str(amount)} for code, side, amount in lines], 1)

    def sale(self, client, amount, day=f"10-03-{Y}"): return self.jv(day, [(client, "D", amount * 1.11), ("713", "C", amount), ("4427", "C", round(amount * .11, 2))])

    def card(self, currency="USD"): return next(row for row in self.db.professional_dashboard()["metrics"] if row["currency"] == currency)

    def ledger(self, prefix):
        return sum(r["amount"] for r in self.db.profit_and_loss(f"{Y}-01-01", f"{Y}-12-31", "USD") if str(r["code"]).startswith(prefix))

    def test_dashboard_sales_are_the_sales_of_the_profit_and_loss(self):
        self.sale(self.client, 1000); self.sale(self.other, 500)
        self.jv(f"12-03-{Y}", [("6011", "D", 300), ("442660000", "D", 33), (self.supplier, "C", 333)]); self.jv(f"15-03-{Y}", [("6311", "D", 200), ("531", "C", 200)])
        card = self.card(); self.assertEqual((card["sales"], card["purchases"]), (1500.0, 300.0)); self.assertEqual(card["sales"], self.ledger("71"))
        self.assertEqual((card["receivables"], card["payables"], card["profit"]), (1665.0, 333.0, 1000.0))

    def test_an_invoice_is_not_counted_twice(self):
        self.db.create_manual_invoice({"kind": "sales", "party_name": "Hotel A", "invoice_number": "S1", "invoice_date": f"01-02-{Y}", "currency": "USD", "status": "posted"},
                                      [{"description": "g", "quantity": "1", "unit_price": "100", "vat_rate": "11"}], 1)
        self.sale(self.client, 1000); self.assertEqual(self.card()["sales"], 1100.0); self.assertEqual(self.card()["sales"], round(self.ledger("7"), 2))

    def test_top_clients_in_both_reports_agree(self):
        self.sale(self.client, 1000); self.sale(self.other, 500); self.jv(f"12-04-{Y}", [("531", "D", 50), ("713", "C", 50)])
        rows = cfo_reports.build(self.db, "top_parties", {**PERIOD, "show": "clients"})["sections"][0]["rows"]
        self.assertEqual([(r[1], r[3], r[4], r[5]) for r in rows], [("Hotel A", Decimal("1000.00"), Decimal("110.00"), Decimal("1110.00")),
            ("Hotel B", Decimal("500.00"), Decimal("55.00"), Decimal("555.00")), ("Journal vouchers without a client", Decimal("50.00"), Decimal("0.00"), Decimal("50.00")),
            ("TOTAL", Decimal("1550.00"), Decimal("165.00"), Decimal("1715.00"))])
        old = business_reports.build(self.db, "top_clients", {**PERIOD, "basis": "USD"})["sections"][0]["rows"][-1]; self.assertEqual(float(old[5]), 1715.0)

    def test_a_voucher_for_two_clients_is_shared_by_what_they_owe(self):
        self.jv(f"10-03-{Y}", [(self.client, "D", 333), (self.other, "D", 111), ("713", "C", 400), ("4427", "C", 44)])
        found = {d["party_name"]: (float(d["subtotal"]), float(d["vat"])) for d in voucher_documents(self.db, "sale")}
        self.assertEqual({k: (round(a, 2), round(b, 2)) for k, (a, b) in found.items()}, {"Hotel A": (300.0, 33.0), "Hotel B": (100.0, 11.0)})

    def test_what_is_not_a_sale_or_a_purchase_is_left_out(self):
        self.jv(f"31-12-{Y}", [("37", "D", 90), ("6051", "C", 90)]); self.jv(f"15-03-{Y}", [("6311", "D", 200), ("531", "C", 200)])
        self.jv(f"01-01-{Y}", [(self.client, "D", 70), ("101", "C", 70)], kind="04"); self.jv(f"16-03-{Y}", [("531", "D", 60), (self.client, "C", 60)])
        self.assertEqual(voucher_documents(self.db, "sale") + voucher_documents(self.db, "purchase"), [])

    def test_a_supplier_expense_is_a_purchase_of_that_supplier(self):
        self.jv(f"12-03-{Y}", [("6263.1", "D", 100), ("442660000", "D", 11), (self.supplier, "C", 111)])
        only, = voucher_documents(self.db, "purchase"); self.assertEqual((only["party_name"], only["subtotal"], only["vat"]), ("Marble Co", Decimal(100), Decimal(11)))

    def test_the_difference_between_the_card_and_the_chart_is_explained(self):
        self.sale(self.client, 1000); self.jv(f"12-03-{Y}", [("6311", "D", 8950000), ("531", "C", 8950000)], currency="LBP"); self.jv(f"12-03-{Y + 1}", [("531", "D", 70), ("713", "C", 70)])
        data = business_reports.dashboard_charts(self.db, {"year": Y, "basis": "USD"}); profit = sum(m[1] - m[2] for m in data["months"])
        self.assertAlmostEqual(profit - self.card()["profit"], sum(item["amount"] for item in data["gap"].values()), 2)
        self.assertEqual((data["gap"]["other_dates"], data["gap"]["other_currencies"]["entries"]), ({"amount": -70.0, "entries": 1}, 1))

    def test_what_clients_owe_by_voucher_is_in_the_receivables_chart(self):
        self.sale(self.client, 1000); data = business_reports.dashboard_charts(self.db, {"year": Y, "basis": "USD", "as_of": f"31-12-{Y}"})
        self.assertAlmostEqual(sum(amount for _name, amount in data["receivables"]), self.card()["receivables"], 2); self.assertEqual(data["receivables"][-1][0], "No invoice")

    def test_after_the_year_is_closed_the_sales_stay(self):
        self.sale(self.client, 1000); self.db.close_fiscal_year(Y, 1); self.assertEqual(self.card()["sales"], 1000.0)

    def test_the_ai_accountant_knows_the_client(self):
        from nanza.ai_accountant import books_answers
        self.sale(self.client, 1000); rows = books_answers._documents(self.db, "sale", f"{Y}-01-01", f"{Y}-12-31")
        self.assertEqual([(r["party"], float(r["total"])) for r in rows], [("Hotel A", 1110.0)])


if __name__ == "__main__":
    unittest.main()
