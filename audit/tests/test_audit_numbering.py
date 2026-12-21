"""AUDIT-NUM: automatic numbering (finding F-17). The faster numbering must give the numbers the former code gave, must not
slow down as the file grows, and differs from the former rule only where the owner accepted it (21-12-2026): a hand-typed
number with anything other than plain digits 0-9 after PREFIX-YEAR- (an extra '-', Arabic-Indic digits) no longer moves
the sequence. Such numbers are still saved and still checked for duplicates."""
import random
import time
import unittest

from audit_base import SyntheticCompanyTest


def former_next_number(values, pattern):
    """The former _next_number rule (2.9.149), kept here as the reference."""
    numbers = [int(v.rsplit("-", 1)[-1]) for v in values if v.startswith(pattern) and str(v).rsplit("-", 1)[-1].isdigit()]
    return f"{pattern}{max(numbers, default=0) + 1:06d}"


def former_next_invoice_number(values, pattern):
    sequence = 1
    for value in values:
        if not value.lower().startswith(pattern.lower()): continue
        try: sequence = max(sequence, int(value.rsplit("-", 1)[-1]) + 1)
        except (TypeError, ValueError): pass
    return f"{pattern}{sequence:06d}"


def approved_next_number(values, pattern):
    """The rule approved on 21-12-2026: PREFIX-YEAR- (any case) followed only by the digits 0-9."""
    numbers = [int(v[len(pattern):]) for v in values if v.upper().startswith(pattern.upper()) and v[len(pattern):]
               and all(ch in "0123456789" for ch in v[len(pattern):])]
    return f"{pattern}{max(numbers, default=0) + 1:06d}"


UNUSUAL = ["RV-2026-", "RV-2026-ABC", "RV-2026-12-000040", "RV-2026-7 ", "RV-2026-+9", "RV-2026-٣٣", "rv-2026-000050",
           "RV-2025-000999", "RV-2026-0000000123", "RV-20261-000777", "RV-2026-1_000"]


class AuditNumbering(SyntheticCompanyTest):
    def _payment_numbers(self, numbers):
        party = self.db.save_party({"name": "Audit Numbering", "kind": "customer", "currency": "USD"}, self.uid)["id"]
        with self.db.connect() as c:
            for number in numbers:
                c.execute("INSERT INTO payments(payment_number,kind,party_id,payment_date,currency,amount,cash_account,party_account,"
                          "created_by,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                          (number, "customer_receipt", party, "2026-01-10", "USD", "1", "531", "4111", 1, "2026-01-10"))

    def test_01_payment_numbering_matches_the_former_rule(self):
        rng = random.Random(21)
        numbers = [f"RV-2026-{rng.randint(1, 5000):06d}" for _ in range(300)] + UNUSUAL
        numbers = list(dict.fromkeys(numbers))
        self._payment_numbers(numbers)
        with self.db.connect() as c:
            stored = [r[0] for r in c.execute("SELECT payment_number FROM payments")]
            new = self.db._next_number(c, "payments", "payment_number", "RV", "15-06-2026")
        # SQLite LIKE ignores case, as before: the reference sees the same rows
        reference = former_next_number([v for v in stored if v.upper().startswith("RV-2026-")], "RV-2026-")
        self.assertEqual(new, reference)
        self.assertEqual(new, approved_next_number(stored, "RV-2026-"))

    def test_02_only_unusual_numbers(self):
        self._payment_numbers(UNUSUAL)
        with self.db.connect() as c:
            stored = [r[0] for r in c.execute("SELECT payment_number FROM payments")]
            new = self.db._next_number(c, "payments", "payment_number", "RV", "15-06-2026")
        self.assertEqual(new, former_next_number([v for v in stored if v.upper().startswith("RV-2026-")], "RV-2026-"))
        self.assertEqual(new, approved_next_number(stored, "RV-2026-"))

    def test_03_invoice_numbering_matches_the_former_rule(self):
        for n, number in enumerate(["SAL-2026-000007", "SAL-2026-000003", "SAL-2026-12-000041", "SAL-2026- 9", "SAL-2026-X",
                                    "sal-2026-000010", "SAL-2025-000500"]):
            self.sale(number, "15-01-2026", "Audit Numbering", [{"description": "x", "quantity": "1", "unit_price": "1", "vat_rate": "0"}])
        with self.db.connect() as c:
            stored = [r[0] for r in c.execute("SELECT invoice_number FROM invoices")]
        # Accepted difference: the former rule counted SAL-2026-12-000041 as 41 -> 000042; plain digits only now -> 000011
        self.assertEqual(former_next_invoice_number(stored, "SAL-2026-"), "SAL-2026-000042")
        self.assertEqual(self.db.next_invoice_number("sale", "2026"), approved_next_number(stored, "SAL-2026-"))
        self.assertEqual(self.db.next_invoice_number("sale", "2026"), "SAL-2026-000011")
        self.assertEqual(self.db.next_invoice_number("sale", "2027"), "SAL-2027-000001")

    def test_04_numbering_time_does_not_grow_with_the_file(self):
        # 2.9.149 took about 40 ms per number here (every number read in Python); the index keeps it well under 5 ms
        self._payment_numbers([f"RV-2026-{n:06d}" for n in range(1, 60001)])
        with self.db.connect() as c:
            c.execute("ANALYZE")
            t0 = time.perf_counter()
            for _ in range(50): number = self.db._next_number(c, "payments", "payment_number", "RV", "15-06-2026")
            per_call = (time.perf_counter() - t0) / 50
            t0 = time.perf_counter()
            for _ in range(50): c.execute("SELECT 1 FROM payments WHERE payment_number=?", ("RV-2026-059999",)).fetchone()
            duplicate_check = (time.perf_counter() - t0) / 50
        self.assertEqual(number, "RV-2026-060001")
        self.assertLess(per_call, 0.005, f"{per_call * 1000:.2f} ms per number with 60,000 payments")
        self.assertLess(duplicate_check, 0.001, f"{duplicate_check * 1000:.3f} ms per 'already used' check")

    def test_05_accepted_differences_from_the_former_rule(self):
        # Former rule: the part after the LAST '-' -> RV-2026-12-000040 counted as 40; Arabic-Indic digits counted (isdigit)
        self._payment_numbers(["RV-2026-000005", "RV-2026-12-000040", "RV-2026-\u0663\u0663"])
        with self.db.connect() as c:
            stored = [r[0] for r in c.execute("SELECT payment_number FROM payments")]
            new = self.db._next_number(c, "payments", "payment_number", "RV", "15-06-2026")
        self.assertEqual(former_next_number(stored, "RV-2026-"), "RV-2026-000041")
        self.assertEqual(new, "RV-2026-000006")
        self.assertEqual(new, approved_next_number(stored, "RV-2026-"))
        self.assertNotIn(new, stored)  # no clash: the unusual numbers are other strings

    def test_06_the_indexes_are_used(self):
        with self.db.connect() as c:
            names = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='index'")}
            for name in ("idx_payments_number", "idx_payments_number_sequence", "idx_expenses_number_sequence",
                         "idx_journal_entries_number_sequence", "idx_invoices_number_sequence"):
                self.assertIn(name, names)
            plan = " ".join(str(tuple(r)) for r in c.execute(
                "EXPLAIN QUERY PLAN SELECT substr(payment_number,9) FROM payments WHERE length(payment_number)=14 AND "
                "upper(payment_number)>='RV-2026-' AND upper(payment_number)<'RV-2026.' AND substr(payment_number,9) NOT GLOB "
                "'*[^0-9]*' ORDER BY upper(payment_number) DESC LIMIT 1"))
            self.assertIn("idx_payments_number_sequence", plan)
            plan = " ".join(str(tuple(r)) for r in c.execute("EXPLAIN QUERY PLAN SELECT 1 FROM payments WHERE payment_number=?", ("x",)))
            self.assertIn("idx_payments_number", plan)

    def test_07_expense_journal_and_branch_series(self):
        with self.db.connect() as c:
            for n in (3, 17, 9):
                c.execute("INSERT INTO journal_entries(entry_number,entry_date,description,currency,source_type,created_by,created_at) "
                          "VALUES(?,?,?,?,?,?,?)", (f"JV-2026-{n:06d}", "2026-02-01", "audit", "USD", "manual", 1, "2026-02-01"))
            self.assertEqual(self.db._next_number(c, "journal_entries", "entry_number", "JV", "01-03-2026"), "JV-2026-000018")
            self.assertEqual(self.db._next_number(c, "journal_entries", "entry_number", "JV-BEY", "01-03-2026"), "JV-BEY-2026-000001")
            self.assertEqual(self.db._next_number(c, "expenses", "expense_number", "EXP", "01-03-2026"), "EXP-2026-000001")

if __name__ == "__main__":
    unittest.main()
