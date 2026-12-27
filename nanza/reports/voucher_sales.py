"""2.9.152: sales and purchases entered as journal vouchers instead of invoices.

A company that books its sales by voucher had Sales 0.00 on the dashboard and no top clients, beside an income of millions.
Here each such voucher becomes a document like the others: client or supplier, HT, VAT, in its own currency and as valued in
the ledger. A voucher counts when it has a sales account (70, 71), a purchase account (60 without the stock variation 605),
or an expense / asset owed to a supplier. Openings, closings and the reversals of invoices never count."""
from __future__ import annotations

from decimal import Decimal

ZERO = Decimal("0")
NO_PARTY = {"sale": "Journal vouchers without a client", "purchase": "Journal vouchers without a supplier"}


def _digits(code): return "".join(ch for ch in str(code) if ch.isdigit())


def _traded(kind, digits, with_party):
    if kind == "sale": return digits.startswith(("70", "71"))
    if digits.startswith("605"): return False
    return digits.startswith(("2", "6")) if with_party else digits.startswith("60")


def _is_vat(kind, digits): return digits.startswith("4427") if kind == "sale" else digits.startswith("442") and not digits.startswith("4427")


def voucher_documents(db, kind, start="0000-01-01", end="9999-12-31", only=""):
    """[{party_id, party_name, party_vat_number, currency, iso_date, subtotal, vat, total, sign, number, values}] - values =
    {currency: (HT, VAT)} for USD and LBP exactly as the ledger values the voucher."""
    import ledger_reports
    options = {"first_column": "USD", "second_column": "LBP", "posting_status": "posted", "without_opening": True, "without_closing": True,
               "exclude_closing": True, "only_vouchers": True}
    if start > "0000-01-01": options["date_from"] = start
    if end < "9999-12-31": options["date_to"] = end
    with db.connect() as connection:
        undone = {row["id"] for row in connection.execute("""SELECT r.id FROM journal_entries r JOIN journal_entries e ON e.id=r.reversal_of
            WHERE e.source_type<>'journal_voucher'""")}
        wanted = "customer" if kind == "sale" else "supplier"
        parties = {row["account_number"]: dict(row) for row in connection.execute("SELECT * FROM parties WHERE kind=?", (wanted,)) if row["account_number"]}
    entries = {}
    for row in ledger_reports._load_lines(db, options):
        if row["entry_id"] not in undone: entries.setdefault(row["entry_id"], []).append(row)
    way = -1 if kind == "sale" else 1; side = "411" if kind == "sale" else "401"; result = []
    for lines in entries.values():
        first = lines[0]
        if only and first["currency"] != only: continue
        owed = {}
        for row in lines:
            digits = _digits(row["code"])
            if row["code"] not in parties and not digits.startswith(side): continue
            value = (Decimal(str(row["debit"] or 0)) - Decimal(str(row["credit"] or 0))) * -way
            party = parties.get(row["code"]) or {"id": f"account {row['code']}", "name": row["name_en"] or row["code"]}
            owed.setdefault(row["code"], [party, ZERO])[1] += value
        owed = {code: item for code, item in owed.items() if item[1]}
        sums = {key: [ZERO, ZERO] for key in ("own", "USD", "LBP")}; found = False
        for row in lines:
            digits = _digits(row["code"]); traded = _traded(kind, digits, bool(owed))
            if not traded and not _is_vat(kind, digits): continue
            found = found or traded
            own = Decimal(str(row["debit"] or 0)) - Decimal(str(row["credit"] or 0))
            for key, value in (("own", own), ("USD", row["signed"].get("USD") or 0), ("LBP", row["signed"].get("LBP") or 0)):
                sums[key][0 if traded else 1] += Decimal(str(value)) * way
        if not found or not any(sums["own"]): continue
        whole = sum((item[1] for item in owed.values()), ZERO)
        # one client: all of it. Several: by what each one owes, when they owe it all; otherwise nobody is guessed.
        if len(owed) == 1: shares = [(next(iter(owed.values()))[0], Decimal(1))]
        elif owed and whole and abs(whole - sum(sums["own"])) < Decimal("0.05"): shares = [(party, value / whole) for party, value in owed.values()]
        else: shares = [({"id": None, "name": NO_PARTY[kind]}, Decimal(1))]
        for party, share in shares:
            ht, vat = (value * share for value in sums["own"])
            result.append({"party_id": party["id"], "party_name": party["name"], "party_vat_number": party.get("tax_number") or "", "party_mof_number": party.get("mof_number") or "",
                           "currency": first["currency"], "iso_date": first["iso_date"], "subtotal": ht, "vat": vat, "total": ht + vat, "sign": 1,
                           "number": first["entry_number"], "values": {key: tuple(value * share for value in sums[key]) for key in ("USD", "LBP")}})
    return result
