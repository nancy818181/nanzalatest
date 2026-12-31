"""2.9.168 (owner): no account with movements has fewer than 9 digits. With the option on, a new line on a shorter account (531, 6263.1)
goes to its own 9-digit account (531000001, 626310001), opened under it when needed. Lines already saved stay where they are."""
from __future__ import annotations

import os
import sqlite3

SETTING = "nine_digit_accounts"


def is_on(db):
    if os.environ.get("NANZA_TRY_NINE"): return True
    try: row = db.execute("SELECT value FROM app_settings WHERE key=?", (SETTING,)).fetchone()
    except sqlite3.Error: return False  # a file older than the settings table
    return bool(row) and str(row[0]) == "1"


def digits(code): return "".join(ch for ch in str(code or "") if ch.isdigit())


def child_of(db, account_id):
    """The 9-digit account of a shorter one: the one opened before, or a new one with the same name and type."""
    row = db.execute("SELECT id,code,name_en,name_ar,name_fr,type FROM accounts WHERE id=?", (account_id,)).fetchone()
    if row is None: return account_id
    code = str(row[1]); plain = digits(code)
    if len(plain) >= 9 or not plain or plain != code.replace(".", ""): return account_id  # already long, or not a number
    same = db.execute("SELECT id,code FROM accounts WHERE parent_id=? AND name_en=? ORDER BY code", (account_id, row[2])).fetchall()
    for found in same:
        if len(str(found[1])) == 9 and str(found[1]).isdigit(): return found[0]
    number = int(plain.ljust(8, "0") + "1")
    while db.execute("SELECT 1 FROM accounts WHERE code=?", (str(number),)).fetchone(): number += 1
    return db.execute("INSERT INTO accounts(code,name_en,name_ar,name_fr,type,parent_id) VALUES(?,?,?,?,?,?)",
                      (str(number), row[2], row[3], row[4], row[5], account_id)).lastrowid


def apply(db):
    """Just before a save is written: the lines added by it, on accounts of 9 digits only. Opening balances are left as they were closed."""
    if not db.execute("SELECT 1 FROM sqlite_temp_master WHERE type='table' AND name='nanza_new_lines'").fetchone(): return 0
    if not db.execute("SELECT 1 FROM temp.nanza_new_lines LIMIT 1").fetchone(): return 0
    moved = 0
    if is_on(db):
        rows = db.execute("""SELECT l.id,l.account_id FROM temp.nanza_new_lines n CROSS JOIN main.journal_lines l CROSS JOIN main.journal_entries e CROSS JOIN main.accounts a
            WHERE l.id=n.line_id AND e.id=l.entry_id AND a.id=l.account_id AND e.source_type<>'opening' AND LENGTH(REPLACE(a.code,'.',''))<9""").fetchall()
        for line_id, account_id in rows:
            target = child_of(db, account_id)
            if target != account_id: db.execute("UPDATE journal_lines SET account_id=? WHERE id=?", (target, line_id)); moved += 1
    db.execute("DELETE FROM temp.nanza_new_lines"); return moved
