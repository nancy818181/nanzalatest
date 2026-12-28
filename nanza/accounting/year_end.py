"""Year-end: close classes 6 & 7 with a Journal Voucher (type 05) and open the next year (type 04).

Closing: every expense (6) and revenue (7) account is brought to zero, per currency, and the
net goes to 121 (profit, credit) or 125 (loss, debit). Each line keeps its LBP and USD values.
Opening: balance-sheet accounts (1-5) are carried forward, per currency, with the same LBP and
USD values and the customer / supplier on each line. If the source year is still open, its
provisional P&L is carried into 121 / 125 instead of the 6 / 7 accounts."""
from __future__ import annotations

import json
from decimal import Decimal

from database import utcnow

PROFIT_ACCOUNT = "138"  # Current Year Results - Profits
LOSS_ACCOUNT = "139"    # Current Year Results - Losses
ZERO = Decimal("0")
CENT = Decimal("0.01")


def result_accounts(database):
    """2.9.151: (profit, loss) accounts of the year's result: the company's choice in Settings > Accounting Settings, else 138 / 139."""
    chosen = database.default_accounts()
    return chosen.get("result_profit") or PROFIT_ACCOUNT, chosen.get("result_loss") or LOSS_ACCOUNT


def _revaluations(db, date_to):
    """2.9.83: DOE lines of the USD (or EUR ...) books on balance-sheet accounts: they change only the equivalent in the
    books' currency (the balance in the account's own currency stays). {(voucher currency, code, account currency):
    {"entry", "lbp", "usd", "revalue_currency", "revalue"}} - carried into the next year as the same kind of line."""
    from ledger_reports import _load_lines, _digits
    result = {}
    for row in _load_lines(db, {"posting_status": "posted"}):
        if row["iso_date"] > date_to or _digits(row["code"])[:1] not in "12345": continue
        if not _is_revaluation(row): continue
        key = (str(row["currency"] or "USD").upper(), row["code"], row["account_currency"])
        item = result.setdefault(key, {"entry": ZERO, "lbp": ZERO, "usd": ZERO, "revalue_currency": row.get("revalue_currency"), "revalue": ZERO})
        item["entry"] += row["signed"]["entry"]; item["lbp"] += row["signed"]["LBP"] or ZERO; item["usd"] += row["signed"]["USD"] or ZERO
        if row.get("revalue_amount") not in (None, ""): item["revalue"] += Decimal(str(row["revalue_amount"])) * (1 if row["signed"]["entry"] >= 0 else -1)
    return {k: v for k, v in result.items() if abs(v["entry"]) >= CENT}


def _is_revaluation(row):
    """A line that moves the books' value of an account without moving its own-currency balance (a DOE line)."""
    return bool(row.get("line_currency")) and row.get("amount") not in (None, "") and Decimal(str(row["amount"])) == 0 and row["signed"]["entry"] != 0


def _something(amount, lbp, usd):
    """A balance to carry: also when only LBP or USD is left. 2.9.162: a difference in USD alone (an LBP invoice paid at another rate) was lost."""
    return abs(amount) >= CENT or abs(lbp) >= 1 or abs(usd) >= CENT


def _balances(db, date_to, classes):
    """{(currency, code): {"amount", "lbp", "usd", "name"}} of posted movements up to date_to."""
    from ledger_reports import _load_lines, _digits
    result = {}
    for row in _load_lines(db, {"posting_status": "posted"}):
        if row["iso_date"] > date_to or _digits(row["code"])[:1] not in classes: continue
        if _digits(row["code"])[:1] in "12345" and _is_revaluation(row): continue  # 2.9.83: carried as a revaluation line
        key = (row["account_currency"], row["code"])
        item = result.setdefault(key, {"amount": ZERO, "lbp": ZERO, "usd": ZERO, "name": row["name_en"]})
        item["amount"] += row["signed"]["account"]; item["lbp"] += row["signed"]["LBP"]; item["usd"] += row["signed"]["USD"]
    return {k: v for k, v in result.items() if _something(v["amount"], v["lbp"], v["usd"])}


def _rate(amount, other):
    return (abs(other) / abs(amount)) if amount else ZERO


def _insert_revaluations(db, entry_id, items, description):
    """2.9.83: the DOE of the previous year on each balance-sheet account, as the same kind of line (no own-currency amount)."""
    for code, line_currency, item in items:
        account = db.execute("SELECT id FROM accounts WHERE code=?", (code,)).fetchone()
        if not account: raise ValueError(f"Account {code} was not found in the chart of accounts")
        party = db.execute("SELECT id FROM parties WHERE account_number=?", (code,)).fetchone()
        value = abs(item["entry"]).quantize(CENT)
        db.execute("""INSERT INTO journal_lines(entry_id,account_id,party_id,description,debit,credit,line_currency,amount,amount_lbp,amount_usd,rate_lbp,rate_usd,revalue_currency,revalue_amount)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (entry_id, account["id"], party["id"] if party else None, description,
            str(value if item["entry"] > 0 else ZERO), str(value if item["entry"] < 0 else ZERO), line_currency, "0",
            str(abs(item["lbp"]).quantize(CENT)), str(abs(item["usd"]).quantize(Decimal("0.001"))), "0", "0",
            item.get("revalue_currency") if item.get("revalue") else None, str(abs(item["revalue"]).quantize(CENT)) if item.get("revalue") else None))


def _insert_lines(db, database, entry_id, currency, lines):
    for code, amount, lbp, usd, description in lines:
        if not amount and not lbp and not usd: continue
        account = db.execute("SELECT id FROM accounts WHERE code=?", (code,)).fetchone()
        if not account: raise ValueError(f"Account {code} was not found in the chart of accounts")
        party = db.execute("SELECT id FROM parties WHERE account_number=?", (code,)).fetchone()
        value = abs(amount).quantize(CENT); side = -1 if amount < 0 and value else 1  # 2.9.162: the sign of LBP / USD is kept, also on a line without its own amount
        rate_lbp = _rate(amount, lbp) if currency != "LBP" else Decimal("1")
        rate_usd = (_rate(usd, amount) if currency == "LBP" else _rate(amount, usd)) or Decimal("1")
        db.execute("""INSERT INTO journal_lines(entry_id,account_id,party_id,description,debit,credit,line_currency,amount,amount_lbp,amount_usd,rate_lbp,rate_usd)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""", (entry_id, account["id"], party["id"] if party else None, description,
            str(value if amount > 0 else ZERO), str(value if amount < 0 else ZERO), currency, str(value), str((lbp * side).quantize(CENT)),
            str((usd * side).quantize(Decimal("0.001"))), str(rate_lbp.quantize(Decimal("0.0001")) if rate_lbp else 1), str(rate_usd.quantize(Decimal("0.0001")))))


def closing_preview(database, year):
    """Lines of the closing vouchers without saving them."""
    year = int(year); balances = _balances(database, f"{year}-12-31", "67"); vouchers = {}; profit_account, loss_account = result_accounts(database)
    for (currency, code), item in sorted(balances.items()):
        vouchers.setdefault(currency, []).append((code, -item["amount"], -item["lbp"], -item["usd"], item["name"]))
    result = {}
    for currency, lines in vouchers.items():
        net = sum((l[1] for l in lines), ZERO); net_lbp = sum((l[2] for l in lines), ZERO); net_usd = sum((l[3] for l in lines), ZERO)
        # Revenues (credit) closed with debits and expenses with credits: a positive net debit means profit.
        result_line = (profit_account, -net, -net_lbp, -net_usd, "Result of the year - profit") if net > 0 else (loss_account, -net, -net_lbp, -net_usd, "Result of the year - loss")
        result[currency] = {"lines": lines + ([result_line] if net or net_lbp or net_usd else []), "net_result": net}
    return result


def remove_closing(database, year, connection=None):
    """Reverse prior closings; keep posted Journal Vouchers and their audit history."""
    year = int(year)
    def run(db):
        ids = [r["id"] for r in db.execute("SELECT id FROM journal_entries WHERE source_type='year_close' AND (entry_number LIKE ? OR source_id=?)", (f"CLOSE-{year}-%", year))]
        vouchers = [dict(r) for r in db.execute("""SELECT e.id,e.entry_date FROM journal_entries e
            WHERE e.source_type='journal_voucher' AND e.voucher_type='05' AND e.description LIKE ?
            AND NOT EXISTS(SELECT 1 FROM journal_entries r WHERE r.reversal_of=e.id)""", (f"CLOSING 6&7 - {year}%",))]
        for voucher in vouchers:
            database.reverse_journal_voucher(voucher["id"], voucher["entry_date"], None)
        for entry_id in ids: db.execute("DELETE FROM journal_entries WHERE id=?", (entry_id,))
        return len(ids) + len(vouchers)
    if connection is not None: return run(connection)
    with database.connect() as db: return run(db)


def cancelled_at_another_rate(database):
    """2.9.162: the vouchers cancelled by a reversal that kept a difference in LBP or USD (the reversal was converted at the rate of its day):
    [{"number", "opening", "left": {(currency, account): (lbp, usd)}}]."""
    from ledger_reports import _load_lines
    with database.connect() as db:
        pairs = {r["reversal_of"]: r["id"] for r in db.execute("SELECT id,reversal_of FROM journal_entries WHERE reversal_of IS NOT NULL AND source_type='journal_voucher'")}
    if not pairs: return []
    owner = {**{old: old for old in pairs}, **{new: old for old, new in pairs.items()}}; found = {}
    for row in _load_lines(database, {"posting_status": "posted"}):
        original = owner.get(row["entry_id"])
        if original is None: continue
        pair = found.setdefault(original, {"number": "", "opening": False, "left": {}})
        if row["entry_id"] == original: pair["number"], pair["opening"] = row["entry_number"], row["source_type"] == "opening"
        key = (row["account_currency"], row["code"]); lbp, usd = pair["left"].get(key, (ZERO, ZERO))
        pair["left"][key] = (lbp + row["signed"]["LBP"], usd + row["signed"]["USD"])
    for pair in found.values(): pair["left"] = {k: v for k, v in pair["left"].items() if abs(v[0]) >= 1 or abs(v[1]) >= Decimal("0.001")}
    return [pair for pair in found.values() if pair["left"] and pair["number"]]


def reverse_or_remove_openings(database, year, user_id):
    with database.connect() as connection:
        entries=[dict(row) for row in connection.execute(
            """SELECT e.id,e.entry_date,e.posting_status,
                EXISTS(SELECT 1 FROM journal_entries r WHERE r.reversal_of=e.id) reversed
                FROM journal_entries e WHERE e.source_type='opening' AND e.entry_number LIKE ?""",
            (f"OPEN-{int(year)}-%",))]
    affected=0
    for entry in entries:
        if entry["reversed"]:
            continue
        if entry["posting_status"]=="posted":
            database.reverse_journal_voucher(entry["id"],entry["entry_date"],user_id)
        else:
            database.delete_opening_voucher(entry["id"],user_id)
        affected+=1
    return affected


def close_year(database, year, user_id):
    year = int(year); results = {}; vouchers = []
    import inventory
    with database.connect() as db:
        existing = db.execute("SELECT status FROM fiscal_years WHERE year=?", (year,)).fetchone()
    if not (existing and existing["status"] == "closed"):
        with database.connect() as db: has_stock = db.execute("SELECT 1 FROM stock_documents LIMIT 1").fetchone()
        if has_stock: inventory.post_stock_variation(database, year, user_id)  # book the closing stock before closing 6 & 7
    preview = closing_preview(database, year)
    with database.connect() as db:
        existing = db.execute("SELECT status FROM fiscal_years WHERE year=?", (year,)).fetchone()
        if existing and existing["status"] == "closed": raise ValueError(f"Fiscal year {year} is already closed. Reopen it first to close it again.")
        removed = remove_closing(database, year, db)
        for currency, data in preview.items():
            import numbering  # 2.9.116
            number = database._next_number(db, "journal_entries", "entry_number", numbering.series(db, "journal_voucher"), f"31-12-{year}")
            entry = db.execute("""INSERT INTO journal_entries(entry_number,entry_date,description,source_type,source_id,currency,
                created_by,created_at,voucher_type,branch_id,posting_status)
                VALUES(?,?,?,?,?,?,?,?,?,(SELECT id FROM branches ORDER BY id LIMIT 1),'draft')""",
                (number, f"31-12-{year}", f"CLOSING 6&7 - {year} ({currency})", "journal_voucher", None,
                 currency, user_id, utcnow(), "05")).lastrowid
            _insert_lines(db, database, entry, currency, [(c, a, l, u, f"Closing {year}") for c, a, l, u, _n in data["lines"]])
            db.execute("UPDATE journal_entries SET posting_status='posted' WHERE id=?", (entry,))
            vouchers.append(number); results[currency] = float(data["net_result"])
        db.execute("""INSERT INTO fiscal_years(year,status,opened_at,closed_at,closed_by,details) VALUES(?,'closed',?,?,?,?)
            ON CONFLICT(year) DO UPDATE SET status='closed',closed_at=excluded.closed_at,closed_by=excluded.closed_by,details=excluded.details""",
            (year, f"{year}-01-01T00:00:00", utcnow(), user_id, json.dumps({"net_results": results, "closing_vouchers": vouchers})))
        db.execute("INSERT OR IGNORE INTO fiscal_years(year,status,opened_at) VALUES(?,'open',?)", (year + 1, utcnow()))
        db.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
            (user_id, "close", "fiscal_year", year, json.dumps({"closing_vouchers": vouchers, "net_results": results, "removed_old_closing": removed}), utcnow()))
    return {"closed_year": year, "opened_year": year + 1, "net_results": results, "closing_vouchers": vouchers, "removed_old_closing": removed}


def reopen_year(database, year, user_id):
    year = int(year)
    with database.connect() as db:
        db.execute("""INSERT INTO fiscal_years(year,status,opened_at) VALUES(?,'open',?)
            ON CONFLICT(year) DO UPDATE SET status='open',closed_at=NULL,closed_by=NULL,details=NULL""", (year, f"{year}-01-01T00:00:00"))
        removed = remove_closing(database, year, db)
        db.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
            (user_id, "reopen", "fiscal_year", year, json.dumps({"removed_closing_entries": removed}), utcnow()))
    return {"year": year, "status": "open", "removed_closing_entries": removed,
            "reversed_closing_entries": removed}


def opening_lines(source, source_year):
    """Balance-sheet balances at the end of source_year, per currency, ready for the opening voucher."""
    end = f"{int(source_year)}-12-31"; balances = _balances(source, end, "12345"); pnl = _balances(source, end, "67")
    per_currency = {}; profit_account, loss_account = result_accounts(source)
    for (currency, code), item in sorted(balances.items()):
        per_currency.setdefault(currency, {}); per_currency[currency][code] = [item["amount"], item["lbp"], item["usd"]]
    for (currency, _code), item in pnl.items():  # provisional result when the source year is not closed yet
        target = profit_account if item["amount"] < 0 else loss_account
        bucket = per_currency.setdefault(currency, {}).setdefault(target, [ZERO, ZERO, ZERO])
        bucket[0] += item["amount"]; bucket[1] += item["lbp"]; bucket[2] += item["usd"]
    for currency, accounts in per_currency.items():
        profit = accounts.get(profit_account); loss = accounts.get(loss_account)
        if profit and loss and pnl:  # keep one result line per currency
            merged = [profit[i] + loss[i] for i in range(3)]; accounts.pop(profit_account); accounts.pop(loss_account)
            accounts[profit_account if merged[0] < 0 else loss_account] = merged
    # 2.9.83: a DOE of the books' currency (USD ...) moved the result (gain / loss closed to 138 / 139 in that currency)
    # but not the account's own currency: its line goes into the opening of that currency, so each voucher balances.
    revaluations = _revaluations(source, end)
    result = {c: [(code, *v) for code, v in sorted(a.items()) if _something(*v)] for c, a in per_currency.items()}
    result["_revaluations"] = [(voucher_currency, code, line_currency, item) for (voucher_currency, code, line_currency), item in sorted(revaluations.items())]
    return result


def opening_differences(source, target, year):
    """2.9.151: the opening vouchers made by the program for `year` against the balances of the year before, as they are now:
    [{"currency", "account", "opening", "balance"}]. Empty = the opening is current, or the program did not make one."""
    year = int(year); booked = {}
    with target.connect() as db:
        rows = db.execute("""SELECT l.debit,l.credit,l.amount,l.line_currency,e.currency,a.code FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id
            JOIN accounts a ON a.id=l.account_id WHERE e.source_type='opening' AND e.entry_number LIKE ? AND e.posting_status='posted' AND e.reversal_of IS NULL
            AND NOT EXISTS(SELECT 1 FROM journal_entries r WHERE r.reversal_of=e.id)""", (f"OPEN-{year}-%",)).fetchall()
    if not rows: return []
    for row in rows:
        if row["amount"] not in (None, "") and Decimal(str(row["amount"])) == 0: continue  # an exchange revaluation line
        key = (row["currency"], row["code"]); booked[key] = booked.get(key, ZERO) + Decimal(str(row["debit"] or 0)) - Decimal(str(row["credit"] or 0))
    wanted = opening_lines(source, year - 1); wanted.pop("_revaluations", None); current = {}
    from year_carry import account_map, opened_on_another
    with target.connect() as db: moved = account_map(db)  # 2.9.160: a customer can have another number in the new year
    moved.update({code: f"{code} - {name}" for code, name in opened_on_another(source, target).items()})  # shown as a difference: refresh the opening
    for currency, lines in wanted.items():
        for code, amount, _lbp, _usd in lines:
            key = (currency, moved.get(code, code)); current[key] = current.get(key, ZERO) + amount
    current = {key: amount.quantize(CENT) for key, amount in current.items()}
    return [{"currency": key[0], "account": key[1], "opening": float(booked.get(key, ZERO)), "balance": float(current.get(key, ZERO))}
            for key in sorted(set(booked) | set(current)) if abs(booked.get(key, ZERO) - current.get(key, ZERO)) >= CENT]


def _bring_accounts(source, db, codes):
    """2.9.77: accounts (and their customer / supplier) opened in the previous year AFTER this year was created - a customer's
    own account made with a sale, a new supplier - are copied into this year before the opening uses them."""
    missing = [code for code in codes if not db.execute("SELECT 1 FROM accounts WHERE code=?", (code,)).fetchone()]
    if not missing: return
    target_columns = {row["name"] for row in db.execute("PRAGMA table_info(accounts)")}
    party_columns = {row["name"] for row in db.execute("PRAGMA table_info(parties)")}
    with source.connect() as src:
        for code in missing:
            row = src.execute("SELECT a.*,p.code parent_code FROM accounts a LEFT JOIN accounts p ON p.id=a.parent_id WHERE a.code=?", (code,)).fetchone()
            if not row: continue
            values = {k: row[k] for k in row.keys() if k in target_columns and k not in ("id", "parent_id")}
            if row["parent_code"]:
                parent = db.execute("SELECT id FROM accounts WHERE code=?", (row["parent_code"],)).fetchone()
                if parent and "parent_id" in target_columns: values["parent_id"] = parent["id"]
            db.execute(f"INSERT OR IGNORE INTO accounts({','.join(values)}) VALUES({','.join('?' * len(values))})", tuple(values.values()))
            party = src.execute("SELECT * FROM parties WHERE account_number=?", (code,)).fetchone()
            if party and not db.execute("SELECT 1 FROM parties WHERE account_number=? OR (kind=? AND name=?)", (code, party["kind"], party["name"])).fetchone():
                pvalues = {k: party[k] for k in party.keys() if k in party_columns and k != "id"}
                db.execute(f"INSERT OR IGNORE INTO parties({','.join(pvalues)}) VALUES({','.join('?' * len(pvalues))})", tuple(pvalues.values()))


def post_opening(source, target, year, user_id, codes=None):
    """Replace the opening vouchers of `year` in the target database with the balances of year-1. codes: the accounts that have another
    number in the new year (year_carry.parties)."""
    year = int(year); lines = opening_lines(source, year - 1); vouchers = []
    revaluations = lines.pop("_revaluations", []); codes = codes or {}
    lines = {currency: [(codes.get(code, code), *rest) for code, *rest in items] for currency, items in lines.items()}
    revaluations = [(c, codes.get(code, code), line_currency, item) for c, code, line_currency, item in revaluations]
    reverse_or_remove_openings(target,year,user_id)
    left = {}
    for pair in cancelled_at_another_rate(target):
        if pair["opening"]:
            for key, (lbp, usd) in pair["left"].items(): left[key] = (left.get(key, (ZERO, ZERO))[0] + lbp, left.get(key, (ZERO, ZERO))[1] + usd)
    for line_currency, _code in left:
        if line_currency not in lines: lines[line_currency] = []
    with target.connect() as db:
        _bring_accounts(source, db, sorted({code for items in lines.values() for code, *_rest in items} | {code for _c, code, _l, _i in revaluations}))
        for currency in sorted({c for c, *_rest in revaluations} - set(lines)): lines[currency] = []
        for currency, items in lines.items():
            doe = [(code, line_currency, item) for c, code, line_currency, item in revaluations if c == currency]
            if not items and not doe and not any(key[0] == currency for key in left): continue
            base_number = f"OPEN-{year}-{currency}"
            number = base_number
            suffix = 0
            while db.execute("SELECT 1 FROM journal_entries WHERE entry_number=?", (number,)).fetchone():
                suffix += 1
                number = f"{base_number}-R{suffix}"
            entry = db.execute("""INSERT INTO journal_entries(entry_number,entry_date,description,source_type,currency,created_by,created_at,branch_id,voucher_type)
                VALUES(?,?,?,?,?,?,?,(SELECT id FROM branches ORDER BY id LIMIT 1),'04')""", (number, f"01-01-{year}", f"Opening balances {year} ({currency})",
                        "opening", currency, user_id, utcnow())).lastrowid
            _insert_lines(db, target, entry, currency, [(code, amount, lbp, usd, f"Opening {year}") for code, amount, lbp, usd in items])
            _insert_lines(db, target, entry, currency, [(code, ZERO, -lbp, -usd, f"Opening {year} - equivalents left by an opening cancelled at another rate")
                                                        for (line_currency, code), (lbp, usd) in sorted(left.items()) if line_currency == currency])
            if doe: _insert_revaluations(db, entry, doe, f"Opening {year} - exchange revaluation of {year - 1}")
            vouchers.append(number)
    return vouchers
