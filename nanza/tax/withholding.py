"""2.9.165 (owner): the tax withheld from non-residents and from dividends.

Rates, on the amount before the tax:
- services of a non-resident 8.5%, materials and equipment of a non-resident 3.4%, from 01-04-2024 (Budget Law 2024); 7.5% and 2.25% before.
  Source: PwC Tax Summaries, Lebanon, reviewed 01-07-2026.
- dividends 10%. Source: the same, and the Ministry of Finance (deadlines of the income tax).
To be paid: non-residents within 15 days after the quarter; dividends within one month after the payment. A tax treaty can lower a rate:
the rate can be written on each line. The ordinary import of goods bought abroad is not in this tax: the user chooses what is.

Each line is one journal voucher (Dr the account chosen / Cr the tax account), so the books and the list never differ."""
from __future__ import annotations

import calendar
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from database_common import atomic, iso_date, utcnow

KINDS = {"service": "Services of a non-resident", "goods": "Materials and equipment of a non-resident", "dividend": "Dividends"}
RATES = {"service": (("2024-04-01", "8.5"), ("", "7.5")), "goods": (("2024-04-01", "3.4"), ("", "2.25")), "dividend": (("", "10"),)}  # percent
TAX_ACCOUNTS = {"service": "4411", "goods": "4411", "dividend": "443"}  # taxes due on operations / non-operational tax
CENT = Decimal("0.01")


def migrate(db):
    db.execute("""CREATE TABLE IF NOT EXISTS withholding_taxes (id INTEGER PRIMARY KEY, entry_id INTEGER NOT NULL UNIQUE REFERENCES journal_entries(id) ON DELETE CASCADE,
        kind TEXT NOT NULL, party TEXT NOT NULL, country TEXT, currency TEXT NOT NULL, amount TEXT NOT NULL, rate TEXT NOT NULL, tax TEXT NOT NULL,
        paid_by_company INTEGER NOT NULL DEFAULT 0, debit_account TEXT NOT NULL, tax_account TEXT NOT NULL, note TEXT, created_by INTEGER, created_at TEXT NOT NULL)""")


def rate_of(kind, day):
    if kind not in KINDS: raise ValueError("Choose the kind of payment")
    return Decimal(next(rate for start, rate in RATES[kind] if iso_date(day) >= start))


def _number(value, name):
    try: number = Decimal(str(value if value not in (None, "") else "0").replace(",", "").strip())
    except InvalidOperation: raise ValueError(f"{name} must be a number") from None
    if not number.is_finite(): raise ValueError(f"{name} must be a number")
    return number


def calculate(kind, day, amount, rate=None, paid_by_company=False):
    """{amount: before the tax, rate: percent, tax, net}. When the company pays the tax itself, `amount` is what the other side receives:
    100 received at 8.5% is 109.29 before the tax (100 / 0.915), tax 9.29."""
    rate = rate_of(kind, day) if rate in (None, "") else _number(rate, "Rate %"); amount = _number(amount, "Amount")
    if amount <= 0: raise ValueError("Enter the amount")
    if not 0 < rate < 100: raise ValueError("Enter the rate in %, for example 8.5")
    amount = amount.quantize(CENT, ROUND_HALF_UP)
    if paid_by_company: net = amount; tax = (amount * rate / (100 - rate)).quantize(CENT, ROUND_HALF_UP); amount = net + tax
    else: tax = (amount * rate / 100).quantize(CENT, ROUND_HALF_UP); net = amount - tax
    if tax <= 0: raise ValueError("The tax is zero: check the amount and the rate")
    return {"amount": amount, "rate": rate, "tax": tax, "net": net}


def due_date(kind, day):
    day = date.fromisoformat(iso_date(day))
    month, year = (day.month % 12 + 1, day.year + day.month // 12) if kind == "dividend" else ((day.month - 1) // 3 * 3 + 4, day.year)
    if month > 12: month, year = month - 12, year + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]) if kind == "dividend" else 15).isoformat()


def _save(database, item, user_id):
    kind = str(item.get("kind") or ""); day = iso_date(item.get("date"), "Date"); party = str(item.get("party") or "").strip(); currency = str(item.get("currency") or "USD").upper()
    if kind not in KINDS: raise ValueError("Choose the kind of payment")
    if not party: raise ValueError("Enter the name")
    paid = bool(item.get("paid_by_company")); found = calculate(kind, day, item.get("amount"), item.get("rate"), paid)
    codes = [str(item.get(key) or "").split(" - ", 1)[0].strip() for key in ("debit_account", "tax_account")]; codes[1] = codes[1] or TAX_ACCOUNTS[kind]
    if not codes[0]: raise ValueError("Choose the account the tax is taken from")
    if codes[0] == codes[1]: raise ValueError("The two accounts must be different")
    text = f"Withholding tax {found['rate'].normalize():f}% - {KINDS[kind]} - {party}"; line = {"line_currency": currency, "amount": str(found["tax"]), "description": text}
    saved = database.save_journal_voucher({"entry_date": day, "currency": currency, "description": text, "voucher_type": "01", "entry_number": item.get("entry_number")},
                                          [{**line, "account_code": codes[0], "side": "D"}, {**line, "account_code": codes[1], "side": "C"}], user_id)["voucher"]
    with database.connect() as db:
        record = db.execute("""INSERT INTO withholding_taxes(entry_id,kind,party,country,currency,amount,rate,tax,paid_by_company,debit_account,tax_account,note,created_by,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (saved["id"], kind, party, str(item.get("country") or "").strip(), currency, str(found["amount"]), str(found["rate"]), str(found["tax"]),
                                                 int(paid), *codes, str(item.get("note") or "").strip(), user_id, utcnow())).lastrowid
    return {"id": record, "voucher": saved["entry_number"], **{key: str(value) for key, value in found.items()}}


def save(database, item, user):
    """A new line, or the correction of one (administrator, as every saved document): the voucher keeps its number."""
    return _replace(database, item, user) if item.get("id") else atomic(_save)(database, item, user["id"])


@atomic
def _replace(database, item, user):
    if user["role"] != "admin": raise PermissionError("Administrator permission required")
    old = _record(database, item["id"]); database.delete_permanently("journal_voucher", old["entry_id"], user)
    return _save(database, {**item, "entry_number": old["entry_number"]}, user["id"])


def _record(database, record_id):
    with database.connect() as db:
        row = db.execute("SELECT w.*,e.entry_number FROM withholding_taxes w JOIN journal_entries e ON e.id=w.entry_id WHERE w.id=?", (int(record_id),)).fetchone()
    if not row: raise ValueError("This line is not there any more")
    return dict(row)


def delete(database, record_id, user):
    if user["role"] != "admin": raise PermissionError("Administrator permission required")
    record = _record(database, record_id); database.delete_permanently("journal_voucher", record["entry_id"], user); return {"deleted": record["entry_number"]}


def records(database, year):
    """The lines of the year. The tax and its LBP value are those of the voucher, also when somebody corrected the voucher itself."""
    with database.connect() as db:
        rows = [dict(row) for row in db.execute("""SELECT w.*,e.entry_number,e.entry_date FROM withholding_taxes w JOIN journal_entries e ON e.id=w.entry_id
            WHERE COALESCE(e.posting_status,'posted')='posted'""")]
        for row in rows:
            lines = db.execute("""SELECT j.debit,j.credit,j.amount_lbp FROM journal_lines j JOIN accounts a ON a.id=j.account_id WHERE j.entry_id=? AND a.code=?""",
                               (row["entry_id"], row["tax_account"])).fetchall()
            row["date"] = iso_date(row.pop("entry_date")); row["booked"] = str(sum((_number(x["credit"], "") - _number(x["debit"], "") for x in lines), Decimal(0)))
            row["tax_lbp"] = str(sum((abs(_number(x["amount_lbp"], "")) * (1 if _number(x["credit"], "") else -1) for x in lines), Decimal(0)))
            row["due"] = due_date(row["kind"], row["date"]); row["quarter"] = (int(row["date"][5:7]) + 2) // 3
    return sorted((row for row in rows if row["date"][:4] == str(year)), key=lambda row: (row["date"], row["id"]))


def sections(rows):
    """One table for each quarter: non-residents, then dividends, with the totals of each currency and in LBP."""
    from database_common import display_date
    result = []
    for quarter in range(1, 5):
        for title, kinds in (("Non-residents", ("service", "goods")), ("Dividends", ("dividend",))):
            chosen = [row for row in rows if row["quarter"] == quarter and row["kind"] in kinds]
            if not chosen: continue
            table = [[display_date(r["date"]), r["entry_number"], KINDS[r["kind"]], r["party"], r["country"] or "", r["currency"], _number(r["amount"], ""), f"{Decimal(r['rate']).normalize():f}%",
                      Decimal(r["booked"]), Decimal(r["tax_lbp"]), display_date(r["due"])] for r in chosen]
            totals = []
            for currency in sorted({r["currency"] for r in chosen}):
                same = [r for r in chosen if r["currency"] == currency]; totals.append(len(table))
                table.append([f"Total {currency}", "", "", "", "", currency, sum(_number(r["amount"], "") for r in same), "", sum(Decimal(r["booked"]) for r in same),
                              sum(Decimal(r["tax_lbp"]) for r in same), ""])
            result.append({"heading": f"Q{quarter} - {title}",
                           "headers": ["Date", "Voucher", "Kind", "Name", "Country", "Currency", "Amount before tax", "Rate", "Tax", "Tax in LBP", "To pay before"],
                           "rows": table, "total_rows": totals})
    return result
