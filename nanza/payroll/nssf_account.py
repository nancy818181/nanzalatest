"""2.9.158: the NSSF contributions due are on 4311 (Social Security - Payable Dues), not on 4431, which the Lebanese chart names "Income Tax on Net
Operating Profits". The owner decided it on 28-12-2026.

upgrade()  - the posting accounts of a company that still has the old default; an account the user chose himself is kept. Entries are not touched.
old_balance() / move() - what the payroll and its NSSF payments left on 4431, and one voucher that carries it to 4311 when the user asks for it."""
from __future__ import annotations

import json
from decimal import Decimal

from database_common import iso_date

OLD, NEW = "4431", "4311"
MOVED = "NSSF balance moved from 4431"
ZERO = Decimal("0")


def upgrade(db):
    """Once for each company-year."""
    if db.execute("SELECT 1 FROM app_settings WHERE key='nssf_account_2158'").fetchone(): return
    for row in db.execute("SELECT id,nssf_payable_account,employee_account_map,manager_account_map FROM payroll_settings").fetchall():
        if row["nssf_payable_account"] == OLD: db.execute("UPDATE payroll_settings SET nssf_payable_account=? WHERE id=?", (NEW, row["id"]))
        for column in ("employee_account_map", "manager_account_map"):
            try: accounts = json.loads(row[column] or "{}")
            except ValueError: continue
            if accounts.get("nssf") == OLD:
                db.execute(f"UPDATE payroll_settings SET {column}=? WHERE id=?", (json.dumps({**accounts, "nssf": NEW}), row["id"]))
    db.execute("INSERT OR IGNORE INTO app_settings(key,value) VALUES('nssf_account_2158','done')")


def old_balance(database, day):
    """{"nssf": {currency: credit - debit}, "other": {...}, "lbp"/"usd": the equivalents of the NSSF part}: the lines on 4431 up to that day."""
    last = iso_date(day); result = {"nssf": {}, "other": {}, "lbp": {}, "usd": {}}
    with database.connect() as db:
        rows = db.execute("""SELECT e.entry_date,e.source_type,e.description,COALESCE(j.line_currency,e.currency) currency,j.debit,j.credit,j.amount,j.amount_lbp,j.amount_usd
            FROM journal_lines j JOIN journal_entries e ON e.id=j.entry_id JOIN accounts a ON a.id=j.account_id
            WHERE a.code=? AND COALESCE(e.posting_status,'posted')='posted'""", (OLD,)).fetchall()
    for row in rows:
        if iso_date(row["entry_date"]) > last: continue
        side = Decimal(str(row["credit"] or 0)) - Decimal(str(row["debit"] or 0)); sign = 1 if side > 0 else -1
        amount = sign * Decimal(str(row["amount"])) if row["amount"] not in (None, "") else side
        ours = row["source_type"] == "payroll" or (row["source_type"] == "journal_voucher" and str(row["description"] or "").startswith(("NSSF payment", MOVED)))
        part = result["nssf" if ours else "other"]; part[row["currency"]] = part.get(row["currency"], ZERO) + amount
        if not ours or not amount: continue
        for key, target in (("lbp", "LBP"), ("usd", "USD")):
            kept = row[f"amount_{key}"]
            value = sign * Decimal(str(kept)) if kept not in (None, "") else database._converted_amount(amount, row["currency"], target, row["entry_date"])
            result[key][row["currency"]] = result[key].get(row["currency"], ZERO) + value
    for key in ("nssf", "other"): result[key] = {code: value for code, value in result[key].items() if value}
    return result


def move(database, day, user_id):
    """One voucher per currency, at the LBP / USD values the entries already have: no exchange difference is made."""
    target = database.payroll_settings_for(iso_date(day))["employee_account_map"].get("nssf") or NEW
    if target == OLD: raise ValueError("The NSSF posting account is still 4431: change it in Standard Posting Accounts first")
    found = old_balance(database, day); vouchers = []
    if not found["nssf"]: raise ValueError("The payroll left no NSSF balance on 4431 at this date")
    for currency, balance in sorted(found["nssf"].items()):
        amount = abs(balance); line = {"line_currency": currency, "amount": str(amount)}
        lbp, usd = found["lbp"][currency] / balance, found["usd"][currency] / balance
        if lbp > 0 and currency != "LBP": line["rate_lbp"] = str(lbp)
        if usd > 0 and currency != "USD": line["rate_usd"] = str(1 / usd if currency == "LBP" else usd)
        out, into = ("D", "C") if balance > 0 else ("C", "D")
        saved = database.save_journal_voucher({"entry_date": day, "currency": currency, "description": f"{MOVED} to {target}"},
                                              [{**line, "account_code": OLD, "side": out}, {**line, "account_code": target, "side": into}], user_id)
        vouchers.append({"voucher": saved["voucher"]["entry_number"], "currency": currency, "amount": float(balance)})
    return {"to": target, "vouchers": vouchers, "other": {code: float(value) for code, value in found["other"].items()}}
