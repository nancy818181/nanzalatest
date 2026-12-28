"""2.9.160: which customer, supplier, item or employee of a year is which one in the next year.

Each fiscal year is a file with its own numbers. When the next year is opened before the old one is closed, both go on: the first new customer
of each year received the same number (411100007), the first new item the same code and the same internal number. Closing matched them by that
number only: the balance of one customer was opened on another one, and the stock of an item was added to another item. Here a record is the
same one when it was copied from the year before, or has the same name (or MOF number); otherwise it gets a free number of its own in the new
year, and that is said."""
from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from difflib import SequenceMatcher
from pathlib import Path

from party_similarity import normalize_party_name as plain

MAP_KEY = "opening_account_map"  # {number in the year before: number in this year}, of the customers and suppliers


def highest_elsewhere(paths, table, column, prefix):
    """The highest number after `prefix` used in the other years of the company, 0 when none (a file that cannot be read counts for nothing)."""
    best = 0
    for path in paths:
        for value in _read(path, f"SELECT {column} FROM {table} WHERE {column} LIKE ?", (prefix + "%",)):
            tail = str(value[0])[len(prefix):]
            if tail.isdigit(): best = max(best, int(tail))
    return best


def number_elsewhere(paths, kind, name):
    """The account number this customer / supplier already has in another year of the company."""
    for path in paths:
        for value in _read(path, "SELECT account_number FROM parties WHERE kind=? AND name=? AND COALESCE(account_number,'')<>''", (kind, name)): return str(value[0])
    return None


def _read(path, sql, values):
    if not Path(path).is_file(): return []
    try:
        with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as db: return db.execute(sql, values).fetchall()
    except sqlite3.Error: return []


def same_party(one, other):
    """The same customer / supplier written a little differently: 'ABC' and 'ABC SARL', or one word with another spelling."""
    mof = [re.sub(r"\D", "", str(row["mof_number"] or "")) for row in (one, other)]
    if all(mof): return mof[0] == mof[1]
    first, second = plain(one["name"]).split(), plain(other["name"]).split()
    if not first or not second: return False
    if set(first) <= set(second) or set(second) <= set(first): return True
    if len(first) != len(second): return False
    return all(a == b or (min(len(a), len(b)) >= 4 and a.isalpha() and b.isalpha() and SequenceMatcher(None, a, b).ratio() >= 0.8) for a, b in zip(first, second))


def _setting(db, key):
    row = db.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
    try: found = json.loads(row["value"]) if row else {}
    except ValueError: found = {}
    return found if isinstance(found, dict) else {}


def _save_setting(db, key, value):
    db.execute("INSERT INTO app_settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))


def account_map(db): return _setting(db, MAP_KEY)


def remember_copied(target):
    """A new year was just made as a copy: every customer / supplier in it is the one of the year before, whatever its name becomes."""
    with target.connect() as db:
        _save_setting(db, MAP_KEY, {str(r["account_number"]): str(r["account_number"]) for r in db.execute("SELECT account_number FROM parties WHERE COALESCE(account_number,'')<>''")})


def parties(source, target):
    """Bring the customers / suppliers the new year does not have. ({id before: id now}, {account before: account now}, notes)"""
    import vat_ledgers
    ids, codes, notes = {}, {}, []
    with source.connect() as src:
        rows = [dict(r) for r in src.execute("SELECT * FROM parties ORDER BY id")]; ledgers = vat_ledgers.ledgers_of(src)
        vat_of = {str(r["account_number"]): vat_ledgers.vat_code_for(ledgers, r["account_number"])[0] for r in rows if r["account_number"]}
        used = {r["code"] for r in src.execute("SELECT code FROM accounts")}
    with target.connect() as db:
        known = account_map(db); columns = {r["name"] for r in db.execute("PRAGMA table_info(parties)")}
        for row in rows:
            code = str(row["account_number"] or "")
            now = None
            if code in known: now = db.execute("SELECT * FROM parties WHERE account_number=?", (known[code],)).fetchone()
            if now is None: now = db.execute("SELECT * FROM parties WHERE kind=? AND name=?", (row["kind"], row["name"])).fetchone()
            taken = db.execute("SELECT * FROM parties WHERE account_number=?", (code,)).fetchone() if code else None
            if now is None and taken is not None and same_party(row, taken): now = taken
            if now is None:
                values = {k: row[k] for k in row if k in columns and k not in ("id", "account_number")}
                if code and taken is None: values["account_number"] = code
                new_id = db.execute(f"INSERT INTO parties({','.join(values)}) VALUES({','.join('?' * len(values))})", tuple(values.values())).lastrowid
                now = db.execute("SELECT * FROM parties WHERE id=?", (new_id,)).fetchone()
                if taken is not None:
                    number = target._ensure_party_account(db, now); now = db.execute("SELECT * FROM parties WHERE id=?", (new_id,)).fetchone()
                    notes.append(f"{row['name']}: account {code} belongs to {taken['name']} in the new year; its account there is {number}")
            ids[row["id"]] = now["id"]
            if not code: continue
            present = str(now["account_number"] or "") or str(target._ensure_party_account(db, now))
            codes[code] = present
            if present != code and vat_of.get(code) in used:  # its own VAT account goes with it
                own = vat_ledgers.ensure_party_vat_account(db, present)
                if own: codes[vat_of[code]] = own
        _save_setting(db, MAP_KEY, {**known, **{k: v for k, v in codes.items() if k in {str(r["account_number"]) for r in rows}}})
    return ids, codes, notes


def opened_on_another(source, target):
    """{account: name} of the customers / suppliers of the year before whose number is somebody else's in the new year (files numbered before
    2.9.160): their balance was opened on the other one until the opening is refreshed."""
    with source.connect() as db: before = [dict(r) for r in db.execute("SELECT kind,name,mof_number,account_number FROM parties WHERE COALESCE(account_number,'')<>''")]
    with target.connect() as db:
        known = account_map(db); now = {str(r["account_number"]): dict(r) for r in db.execute("SELECT kind,name,mof_number,account_number FROM parties")}
    return {str(r["account_number"]): r["name"] for r in before if str(r["account_number"]) not in known and str(r["account_number"]) in now
            and (r["name"], r["kind"]) != (now[str(r["account_number"])]["name"], now[str(r["account_number"])]["kind"]) and not same_party(r, now[str(r["account_number"])])}


def matcher(rows, key, name):
    """find(row of the year before) -> the same record among `rows` of the new year, else None."""
    def find(row):
        made = str(row.get("created_at") or "")
        for other in rows:
            alike = plain(other[name]) == plain(row[name]); same_key = str(other[key]) == str(row[key])
            if made and made == str(other.get("created_at") or ""):
                if other["id"] == row["id"] or alike or same_key: return other
            elif same_key and (alike or (not made and other["id"] == row["id"])): return other
        return None
    return find
