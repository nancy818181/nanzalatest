"""2.9.154: the sales, purchases and expenses entered as journal vouchers on the quarterly VAT return.

The return read invoices and expenses only: a company that books its sales by voucher had a return of zero beside the VAT in its
books. Each posted voucher with a VAT account (442, without the settlement accounts 4425 / 4428 / 4429) or a sales account
(70, 71) and the sale, purchase or expense behind it becomes a document in the VAT currency, exactly as the ledger values it, so the return agrees with the books.
A sale without VAT is counted as the company says (Quarterly VAT page): exempt by default, export (zero-rated) or out of scope."""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

ZERO = Decimal("0")
TREATMENTS = ("exempt", "zero_rated", "out_of_scope")
# 2.9.157: electricity, telephone / internet, water, gasoline: no VAT deduction from 10-02-2026 (Law 40, Art. 30), by voucher too
UTILITY_ACCOUNTS = ("62633", "62634", "62615", "626120001")


def _digits(code): return "".join(ch for ch in str(code or "") if ch.isdigit())


def treatment(db):
    value = str(db.settings().get("vat_voucher_treatment") or "exempt").strip().lower()
    return value if value in TREATMENTS else "exempt"


def documents(db, vat_currency, std_rate, settlement_prefix, role_of):
    """Every voucher of the file as documents of the return; the caller keeps those of its dates."""
    from ledger_reports import _load_lines
    rows = _load_lines(db, {"first_column": vat_currency, "second_column": "none", "posting_status": "posted", "without_opening": True,
                            "without_closing": True, "only_vouchers": True})
    with db.connect() as connection:
        # vouchers made by hand only: not the entry of a document, nor the reversal of one
        manual = {row["id"] for row in connection.execute("""SELECT e.id FROM journal_entries e LEFT JOIN journal_entries o ON o.id=e.reversal_of
            WHERE e.source_type='journal_voucher' AND e.source_id IS NULL AND (o.id IS NULL OR (o.source_type='journal_voucher' AND o.source_id IS NULL))""")}
        parties = {row["account_number"]: dict(row) for row in connection.execute("SELECT * FROM parties") if row["account_number"]}
    unit = Decimal("1") if vat_currency == "LBP" else Decimal("0.01")
    exact = lambda value: value.quantize(unit, rounding=ROUND_HALF_UP)
    entries = {}
    for row in rows:
        if row["entry_id"] in manual and not str(row.get("entry_description") or "").startswith(settlement_prefix):
            entries.setdefault(row["entry_id"], []).append(row)
    default = treatment(db); result = []
    for entry_id, lines in entries.items():
        output = given = sales = other_income = cost = assets = purchases = utilities = ZERO; customers = []; suppliers = []
        for row in lines:
            digits = _digits(row["code"]); role = role_of(row["code"]); value = Decimal(str(row["signed"].get(vat_currency) or 0))
            if role == "output": output -= value
            elif role == "input": given += value
            elif digits.startswith(("70", "71")): sales -= value
            elif digits.startswith("7") and not digits.startswith("77"): other_income -= value
            elif digits.startswith(("60", "3")) and not digits.startswith("605"): purchases += value
            elif digits.startswith("2"): assets += value
            elif digits.startswith("6") and not digits.startswith(("605", "68", "69")):
                cost += value
                if digits.startswith(UTILITY_ACCOUNTS): utilities += value
            party = parties.get(row["code"])
            if party: (customers if party["kind"] != "supplier" else suppliers).append(party)
        output, given = exact(output), exact(given); first = lines[0]
        common = {"source": "voucher", "id": entry_id, "date": first["iso_date"], "number": first["entry_number"], "currency": vat_currency, "status": "posted",
                  "recoverable": True, "std_rate": std_rate}
        def add(category, base, exempt, vat, kind, people, use="mixed"):
            person = people[0] if len({p["id"] for p in people}) == 1 else {}
            result.append({**common, "category": category, "base": exact(base), "exempt": exact(exempt), "vat": vat, "treatment": kind, "use": use,
                           "party": person.get("name") or ", ".join(sorted({p["name"] for p in people})) or str(first.get("entry_description") or ""),
                           "party_id": person.get("id"), "party_mof": person.get("mof_number") or person.get("tax_number") or ""})
        def taxed(base, vat):
            """The part of the amount that carries this VAT; what is left (more than 1%) has no VAT."""
            part = vat / std_rate if std_rate else base
            return base if not base or abs(base - part) <= abs(base) / 100 or base * vat < 0 or abs(part) > abs(base) else part
        # A correction on a VAT account alone (no sale, purchase or expense in the voucher) is not a document: "Check with the Books" shows it
        if output and exact(sales + other_income):
            turnover = sales + other_income; part = taxed(turnover, output)
            add("sales", part, ZERO, output, "standard", customers)
            if exact(turnover - part): add("sales", ZERO, turnover - part, ZERO, default, customers)
        elif exact(sales): add("sales", ZERO, sales, ZERO, default, customers)
        amounts = {"assets": assets, "purchases": purchases, "expenses": cost}
        if given and any(exact(value) for value in amounts.values()):
            category = max(amounts, key=lambda key: abs(amounts[key]))
            total = sum(amounts.values(), ZERO); part = taxed(total, given)
            add(category, part, total - part, given, "standard", suppliers, "utilities" if category == "expenses" and utilities and exact(utilities - cost) == 0 else "mixed")
    return result
