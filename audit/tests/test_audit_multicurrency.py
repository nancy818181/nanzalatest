"""AUDIT-FX: USD / LBP / EUR, decimal precision, equivalents and exchange differences (synthetic data only).

Rates used: the default 89,500 LBP per USD of a new synthetic company, 90,000 entered for February 2026, EUR->USD 1.10.
"""
import random
import unittest
from decimal import Decimal, ROUND_HALF_UP

from audit_base import D, SyntheticCompanyTest, ZERO

CENT = Decimal("0.01")


class AuditMultiCurrency(SyntheticCompanyTest):
    def test_01_lbp_keeps_two_decimals_through_invoice_ledger_and_trial_balance(self):
        inv = self.sale("L-1", "15-01-2026", "Audit LBP Customer",
                        [{"description": "x", "quantity": "1", "unit_price": "1000000.55", "vat_rate": "11"}], currency="LBP")
        with self.db.connect() as c:
            row = c.execute("SELECT subtotal,vat,total FROM invoices WHERE id=?", (inv,)).fetchone()
        # 1,000,000.55 x 11% = 110,000.0605 -> 110,000.06
        self.assertEqual((D(row["subtotal"]), D(row["vat"]), D(row["total"])),
                         (Decimal("1000000.55"), Decimal("110000.06"), Decimal("1110000.61")))
        tb = {r["code"]: r for r in self.db.trial_balance() if r["currency"] == "LBP"}
        self.assertEqual(D(tb["4427"]["credit"]), Decimal("110000.06"))
        self.assertEqual(sum((D(r["debit"]) for r in tb.values()), ZERO), Decimal("1110000.61"))

    def test_02_each_currency_balances_on_its_own(self):
        self.db.save_exchange_rate({"date_from": "2026-01-01", "date_to": "2026-12-31", "from_currency": "EUR", "to_currency": "USD",
                                    "rate": "1.10"}, self.uid)
        self.sale("U-1", "15-01-2026", "Audit Multi", [{"description": "x", "quantity": "1", "unit_price": "100", "vat_rate": "11"}], currency="USD")
        self.sale("L-2", "15-01-2026", "Audit Multi LBP", [{"description": "x", "quantity": "1", "unit_price": "895000", "vat_rate": "11"}], currency="LBP")
        self.sale("E-1", "15-01-2026", "Audit Multi EUR", [{"description": "x", "quantity": "1", "unit_price": "100", "vat_rate": "11"}], currency="EUR")
        rows = self.db.trial_balance()
        for currency, expected in (("USD", Decimal("111.00")), ("LBP", Decimal("993450.00")), ("EUR", Decimal("111.00"))):
            mine = [r for r in rows if r["currency"] == currency]
            self.assertEqual(sum((D(r["debit"]) for r in mine), ZERO), expected, currency)
            self.assertEqual(sum((D(r["credit"]) for r in mine), ZERO), expected, currency)

    def test_03_eur_requires_a_rate_and_converts_with_it(self):
        with self.assertRaises(ValueError):
            self.sale("E-NR", "15-01-2026", "Audit EUR", [{"description": "x", "quantity": "1", "unit_price": "100", "vat_rate": "11"}], currency="EUR")
        self.db.save_exchange_rate({"date_from": "2026-01-01", "date_to": "2026-12-31", "from_currency": "EUR", "to_currency": "USD",
                                    "rate": "1.10"}, self.uid)
        self.sale("E-2", "15-01-2026", "Audit EUR", [{"description": "x", "quantity": "1", "unit_price": "100", "vat_rate": "11"}], currency="EUR")
        ar = [r for r in self.db.trial_balance() if r["currency"] == "EUR" and r["code"].startswith("411")][0]
        self.assertEqual(D(ar["usd_debit"]), Decimal("122.10"))                # 111.00 EUR x 1.10
        self.assertEqual(D(ar["lbp_debit"]), Decimal("122.10") * 89500)        # via USD at 89,500

    def test_04_equivalent_rounding_is_booked_not_left_unexplained(self):
        """Per-line USD equivalents of an LBP invoice can round to 0.67 + 0.07 against a total of 0.75; the 0.01 must be
        booked to an identified account so that the USD-equivalent trial balance still balances."""
        self.sale("L-R", "15-01-2026", "Audit LBP Customer",
                  [{"description": "x", "quantity": "1", "unit_price": "60367.75", "vat_rate": "11"}], currency="LBP")
        tb = self.db.trial_balance()
        self.assertEqual(sum((D(r["usd_debit"]) for r in tb), ZERO), sum((D(r["usd_credit"]) for r in tb), ZERO))
        with self.db.connect() as c:
            plug = c.execute("SELECT a.code,j.amount_usd FROM journal_lines j JOIN accounts a ON a.id=j.account_id "
                             "WHERE CAST(j.debit AS TEXT) IN ('0','0.00') AND CAST(j.credit AS TEXT) IN ('0','0.00')").fetchall()
        self.assertEqual([(r["code"], D(r["amount_usd"])) for r in plug], [("775100000", Decimal("-0.01"))])

    def test_05_usd_equivalent_trial_balance_balances_for_500_random_lbp_invoices(self):
        rng = random.Random(20261218)
        for n in range(500):
            net = (Decimal(rng.randint(1, 50_000_000_00)) / 100).quantize(CENT)
            self.sale(f"L-{n:04d}", "15-01-2026", f"Audit LBP {n % 7}",
                      [{"description": "x", "quantity": "1", "unit_price": str(net), "vat_rate": "11"}], currency="LBP")
        tb = self.db.trial_balance()
        self.assertEqual(sum((D(r["debit"]) for r in tb if r["currency"] == "LBP"), ZERO),
                         sum((D(r["credit"]) for r in tb if r["currency"] == "LBP"), ZERO))
        self.assertEqual(sum((D(r["usd_debit"]) for r in tb), ZERO), sum((D(r["usd_credit"]) for r in tb), ZERO),
                         "USD-equivalent trial balance of LBP invoices must balance")

    def test_06_large_lbp_totals_stay_exact(self):
        amounts = ["1234567890123.45", "12345678901234.57", "98765432109876.53", "123456789012345.67"]
        for n, amount in enumerate(amounts):
            self.voucher(f"JV-BIG{n}", "20-01-2026", [("531", amount, "0"), ("1013", "0", amount)], currency="LBP")
        cash = [r for r in self.db.trial_balance() if r["currency"] == "LBP" and r["code"] == "531"][0]
        self.assertEqual(D(cash["debit"]), sum((Decimal(a) for a in amounts), ZERO))

    def test_07_realized_exchange_difference_on_settlement(self):
        """LBP invoice 8,950,000 at 89,500 (= USD 100.00) received in full at 90,000 (= USD 99.44): the native LBP
        receivable is zero and the USD loss 0.56 is booked to the exchange-loss account."""
        self.db.save_exchange_rate({"date_from": "2026-02-01", "date_to": "2026-02-28", "from_currency": "USD", "to_currency": "LBP",
                                    "rate": "90000"}, self.uid)
        inv = self.sale("L-FX", "15-01-2026", "Audit FX Customer",
                        [{"description": "x", "quantity": "1", "unit_price": "8950000", "vat_rate": "0"}], currency="LBP")
        self.db.add_payment({"kind": "customer_receipt", "party_id": self.invoice_party(inv), "payment_date": "15-02-2026",
                             "currency": "LBP", "amount": "8950000", "allocations": [{"invoice_id": inv, "amount": "8950000"}]}, self.uid)
        tb = self.db.trial_balance()
        ar = [r for r in tb if r["code"].startswith("411")]
        # native balances are compared per currency (never added across currencies)
        self.assertEqual(sum((D(r["balance"]) for r in ar if r["currency"] == "LBP"), ZERO), ZERO)
        self.assertEqual(sum((D(r["usd_balance"]) for r in ar), ZERO), ZERO)
        loss = sum((D(r["usd_balance"]) for r in tb if r["code"] == "675100000"), ZERO)
        expected = Decimal("100.00") - (Decimal("8950000") / Decimal("90000")).quantize(CENT, rounding=ROUND_HALF_UP)
        self.assertEqual(loss, expected)

    def test_08_unrealized_difference_is_identified_for_doe(self):
        self.db.save_exchange_rate({"date_from": "2026-02-01", "date_to": "2026-02-28", "from_currency": "USD", "to_currency": "LBP",
                                    "rate": "90000"}, self.uid)
        self.voucher("JV-LBP-CASH", "15-01-2026", [("531", "8950000", "0"), ("1013", "0", "8950000")], currency="LBP")
        doe = self.db.doe_candidates("28-02-2026", "USD")
        item = [i for i in doe["items"] if i["account"] == "531"][0]
        self.assertEqual(D(item["carrying_usd"]), Decimal("100.00"))
        self.assertEqual(D(item["suggested_rate"]), Decimal("90000"))

    def test_09_converted_balance_sheet_returns_exact_amounts(self):
        """Decimal everywhere: a fully settled receivable must show exactly 0, not float residue."""
        self.db.save_exchange_rate({"date_from": "2026-02-01", "date_to": "2026-02-28", "from_currency": "USD", "to_currency": "LBP",
                                    "rate": "90000"}, self.uid)
        inv = self.sale("L-FX2", "15-01-2026", "Audit FX Customer",
                        [{"description": "x", "quantity": "1", "unit_price": "8950000", "vat_rate": "0"}], currency="LBP")
        self.db.add_payment({"kind": "customer_receipt", "party_id": self.invoice_party(inv), "payment_date": "15-02-2026",
                             "currency": "LBP", "amount": "8950000", "allocations": [{"invoice_id": inv, "amount": "8950000"}]}, self.uid)
        rows = self.db.balance_sheet_converted(to_date="28-02-2026", currency="USD")
        residue = [(r["code"], r["balance"]) for r in rows if r["code"].startswith("411")]
        for code, balance in residue:
            self.assertEqual(D(balance), ZERO, f"{code} shows {balance!r} instead of 0")

    def test_11_native_usd_trial_balance_balances_after_partial_lbp_receipt(self):
        """Found by the volume benchmark. LBP invoice 14,665,991.55 half-paid the same day (7,332,995.78 LBP): the receipt's
        rounded USD equivalent differs by 0.01 from the share of the invoice, and an automatic 'payment_fx' entry books it.
        That entry is in USD but its receivable line is tagged line_currency LBP with LBP amount 0, so the USD trial balance
        loses that line and no longer balances, although every stored entry balances."""
        inv = self.sale("PS-000012", "25-07-2026", "Audit FX Rounding",
                        [{"description": "x", "quantity": "1", "unit_price": "13212605.00", "vat_rate": "11"}], currency="LBP")
        self.db.add_payment({"kind": "customer_receipt", "party_id": self.invoice_party(inv), "payment_date": "25-07-2026",
                             "currency": "LBP", "amount": "7332995.78", "allocations": [{"invoice_id": inv, "amount": "7332995.78"}]}, self.uid)
        self.assert_every_entry_balances()
        usd = [r for r in self.db.trial_balance(to_date="31-12-2026") if r["currency"] == "USD"]
        self.assertEqual(sum((D(r["debit"]) for r in usd), ZERO), sum((D(r["credit"]) for r in usd), ZERO),
                         "native USD trial balance does not balance")

    def test_12_year_end_close_works_and_usd_trial_balance_still_balances(self):
        self.voucher("JV-OPEN", "01-01-2026", [("531", "1000.00", "0"), ("1013", "0", "1000.00")])
        inv = self.sale("PS-000012", "25-07-2026", "Audit FX Rounding",
                        [{"description": "x", "quantity": "1", "unit_price": "13212605.00", "vat_rate": "11"}], currency="LBP")
        self.db.add_payment({"kind": "customer_receipt", "party_id": self.invoice_party(inv), "payment_date": "25-07-2026",
                             "currency": "LBP", "amount": "7332995.78", "allocations": [{"invoice_id": inv, "amount": "7332995.78"}]}, self.uid)
        self.sale("S-U", "10-08-2026", "Audit USD", [{"description": "x", "quantity": "1", "unit_price": "500", "vat_rate": "11"}])
        result = self.db.close_fiscal_year(2026, self.uid)
        self.assertEqual(D(result["net_results"]["USD"]), Decimal("499.99"))       # 500.00 revenue - 0.01 exchange loss
        self.assertEqual(D(result["net_results"]["LBP"]), Decimal("13212605.00"))
        rows = self.db.trial_balance(to_date="31-12-2026")
        self.assertEqual([r["code"] for r in rows if r["code"][0] in "67" and D(r["balance"])], [], "class 6/7 must be closed")
        usd = [r for r in rows if r["currency"] == "USD"]
        self.assertEqual(sum((D(r["debit"]) for r in usd), ZERO), sum((D(r["credit"]) for r in usd), ZERO),
                         "USD trial balance still unbalanced after the year-end close")

    def test_10_payment_amount_with_three_decimals_is_rounded_to_cents(self):
        """Owner rule (2.9.132): every journal amount has 2 decimals. Checked on the receipt path."""
        party = self.db.save_party({"name": "Audit Rounding Customer", "kind": "customer", "currency": "USD"}, self.uid)["id"]
        self.db.add_payment({"kind": "customer_receipt", "party_id": party, "payment_date": "10-01-2026", "currency": "USD",
                             "amount": "10.005"}, self.uid)
        with self.db.connect() as c:
            amounts = [r[0] for r in c.execute("SELECT debit FROM journal_lines WHERE CAST(debit AS REAL)>0")]
        for value in amounts:
            self.assertEqual(D(value), D(value).quantize(CENT), f"stored journal amount {value} has more than 2 decimals")

    # ---- F-03, owner's choice 1 (21-12-2026): a "Settlement exchange differences" memo line per currency -------------
    def _fx_scenario(self, supplier=False):
        inv = self.sale("PS-000012", "25-07-2026", "Audit FX Rounding",
                        [{"description": "x", "quantity": "1", "unit_price": "13212605.00", "vat_rate": "11"}], currency="LBP")
        self.db.add_payment({"kind": "customer_receipt", "party_id": self.invoice_party(inv), "payment_date": "25-07-2026",
                             "currency": "LBP", "amount": "7332995.78", "allocations": [{"invoice_id": inv, "amount": "7332995.78"}]}, self.uid)
        if not supplier: return inv
        pur = self.purchase("PP-000044", "02-08-2026", "Audit FX Supplier",
                            [{"description": "x", "quantity": "1", "unit_price": "13212605.00", "vat_rate": "11"}], currency="LBP")
        self.db.add_payment({"kind": "supplier_payment", "party_id": self.invoice_party(pur), "payment_date": "02-08-2026",
                             "currency": "LBP", "amount": "7332995.78", "allocations": [{"invoice_id": pur, "amount": "7332995.78"}]}, self.uid)
        with self.db.connect() as c:
            fx = c.execute("SELECT COUNT(*) FROM journal_entries WHERE source_type='payment_fx'").fetchone()[0]
        self.assertEqual(fx, 2, "the scenario must create an automatic settlement exchange difference on each side")
        return inv

    def test_13_each_currency_balances_natively_and_in_equivalents_with_the_memo_line(self):
        self._fx_scenario(supplier=True); self.assert_every_entry_balances()
        rows = self.db.trial_balance(to_date="31-12-2026")
        for currency in ("USD", "LBP"):
            group = [r for r in rows if r["currency"] == currency]
            for left, right in (("debit", "credit"), ("usd_debit", "usd_credit"), ("lbp_debit", "lbp_credit")):
                self.assertEqual(sum((D(r[left]) for r in group), ZERO), sum((D(r[right]) for r in group), ZERO), f"{currency} {left}/{right}")
        memo = [r for r in rows if r.get("memo")]
        self.assertTrue(memo and all(r["code"] == "FX-SETTLE" for r in memo))
        # the memo lines move nothing between currencies: grand totals of the equivalents are unchanged
        for field in ("usd", "lbp"):
            net = sum((D(r[f"{field}_debit"]) - D(r[f"{field}_credit"]) for r in memo), ZERO)
            self.assertEqual(net, ZERO)
        # the customer keeps no FX cents in its own currency (developer design kept): native LBP balance = invoice - receipt
        customer = [r for r in rows if r["currency"] == "LBP" and r["name_en"].startswith("Client - Audit FX Rounding")]
        self.assertEqual(D(customer[0]["balance"]), Decimal("7332995.77"))

    def test_14_account_currency_report_balances_per_currency_in_every_view(self):
        self._fx_scenario()
        import ledger_reports
        for second in ("none", "USD", "LBP"):
            for extra in ({}, {"currencies": ["USD"]}, {"date_from": "01-08-2026", "carry_forward": True}, {"chapters": True}):
                options = {"first_column": "account", "second_column": second, "date_to": "31-12-2026", "carry_forward": False, **extra}
                report = ledger_reports.build_account_report(self.db, options)
                for section in report["sections"]:
                    grand = section["rows"][-1] if section["rows"][-1][0] == "GRAND TOTAL" else next(r for r in section["rows"] if r[0] == "GRAND TOTAL")
                    money = [D(v) for v in grand[2:]]
                    step = 4 if options.get("carry_forward") else 3
                    for start in range(0, len(money), step):
                        balance = money[start + step - 1]
                        self.assertEqual(balance, ZERO, f"{section['heading']} {options} not balanced: {grand}")
                if extra.get("currencies") == ["USD"]:
                    self.assertEqual([s["heading"] for s in report["sections"]], ["Trial balance - USD"])
        usd_view = ledger_reports.build_account_report(self.db, {"first_column": "USD", "second_column": "LBP", "date_to": "31-12-2026", "carry_forward": False})
        self.assertFalse(any(r[0] == "FX-SETTLE" for s in usd_view["sections"] for r in s["rows"]), "no memo line in the equivalent view")
        grand = usd_view["sections"][0]["rows"][-1]
        self.assertEqual((D(grand[4]), D(grand[7])), (ZERO, ZERO))

    def test_15_memo_line_writes_nothing_and_follows_the_period(self):
        self._fx_scenario()
        with self.db.connect() as c:
            before = c.execute("SELECT COUNT(*), (SELECT COUNT(*) FROM journal_lines), (SELECT COUNT(*) FROM accounts) FROM journal_entries").fetchone()
        rows = self.db.trial_balance(from_date="01-09-2026", to_date="31-12-2026")
        usd = [r for r in rows if r["currency"] == "USD"]
        self.assertEqual(sum((D(r["opening"]) for r in usd), ZERO), ZERO, "USD opening balances after the memo line")
        self.assertEqual(sum((D(r["closing_balance"]) for r in usd), ZERO), ZERO)
        with self.db.connect() as c:
            self.assertEqual(tuple(before), tuple(c.execute("SELECT COUNT(*), (SELECT COUNT(*) FROM journal_lines), (SELECT COUNT(*) FROM accounts) FROM journal_entries").fetchone()))
            self.assertIsNone(c.execute("SELECT 1 FROM accounts WHERE code='FX-SETTLE'").fetchone())

    # ---- F-12 (owner approved 21-12-2026): amounts that a float (REAL) cannot hold to the cent -------------------------
    BIG = Decimal("377593196874477.61"); SMALL = Decimal("1236.47"); NET = Decimal("377593196873241.14")  # REAL gave ...241.10

    def _big_lbp_cash(self):
        self.voucher("JV-BIG-1", "10-03-2026", [("531", str(self.BIG), "0"), ("1013", "0", str(self.BIG))], currency="LBP")
        self.voucher("JV-BIG-2", "11-03-2026", [("1013", str(self.SMALL), "0"), ("531", "0", str(self.SMALL))], currency="LBP")

    def test_16_balance_transfer_moves_the_exact_balance(self):
        self._big_lbp_cash()
        self.db.transfer_balance("531", "5121", "31-03-2026", self.uid, "Audit transfer")
        self.assertEqual(self.raw_balance("5121", "LBP"), self.NET)
        self.assertEqual(self.raw_balance("531", "LBP"), ZERO)

    def test_17_cash_flow_reports_are_exact(self):
        self._big_lbp_cash()
        rows = [r for r in self.db.cash_flow(currency="LBP")]
        self.assertEqual(sum((D(r["inflow"]) for r in rows), ZERO), self.BIG)
        self.assertEqual(sum((D(r["net"]) for r in rows), ZERO), self.NET)
        monthly = [r for r in self.db.cash_flow_monthly(currency="LBP")]
        self.assertEqual(sum((D(r["net"]) for r in monthly), ZERO), self.NET)

    def test_18_open_documents_amount_is_exact(self):
        inv = self.sale("S-BIG-OPEN", "10-03-2026", "Audit Big Open", [{"description": "x", "quantity": "1",
                        "unit_price": str(self.BIG), "vat_rate": "0"}], currency="LBP")
        party = self.invoice_party(inv)
        self.db.add_payment({"kind": "customer_receipt", "party_id": party, "payment_date": "11-03-2026", "currency": "LBP",
                             "amount": str(self.SMALL), "allocations": [{"invoice_id": inv, "amount": str(self.SMALL)}]}, self.uid)
        row = next(r for r in self.db.open_documents(party) if r["id"] == inv)
        self.assertEqual(D(row["open_amount"]), self.NET)


if __name__ == "__main__":
    unittest.main()
