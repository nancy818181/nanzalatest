"""2.9.100: selective approval, chosen per company (Accounting Setup > Approval).

For each kind of document - sales / purchase invoices, journal vouchers, receipts and payments, expenses - the company decides
whether it needs approval. A document of a selected kind saved by a user without the "Can approve" permission waits as a DRAFT:
its journal lines are set aside (held_journal_lines), so it is in no report, trial balance, statement or VAT return until a user
with "Can approve" approves it - never the user who prepared it (the administrator may, for a one-person office).
Invoices keep their own draft status (review), as since 2.9.93."""
from __future__ import annotations

import json

from database_common import display_date, utcnow

TYPES = {"invoices": "Sales / purchase invoices", "journal_vouchers": "Journal vouchers", "payments": "Receipts and payments", "expenses": "Expenses"}
SOURCE_OF = {"journal_vouchers": "journal_voucher", "payments": "payment", "expenses": "expense"}
SETTING = "approval_types"


def migrate(connection):
    columns = {row[1] for row in connection.execute("PRAGMA table_info(journal_entries)")}
    if "approval_status" not in columns: connection.execute("ALTER TABLE journal_entries ADD COLUMN approval_status TEXT")
    line_columns = [row[1] for row in connection.execute("PRAGMA table_info(journal_lines)")]
    held = {row[1] for row in connection.execute("PRAGMA table_info(held_journal_lines)")}
    if not held:
        connection.execute("CREATE TABLE held_journal_lines AS SELECT * FROM journal_lines WHERE 0")
        connection.execute("ALTER TABLE held_journal_lines ADD COLUMN held_at TEXT")
    else:
        for column in line_columns:  # a column added to journal_lines later is added here too
            if column not in held: connection.execute(f"ALTER TABLE held_journal_lines ADD COLUMN {column}")


def types_on(db):
    """The kinds of documents that need approval in this company (the 2.9.93 setting meant invoices)."""
    settings = db.settings()
    try: chosen = json.loads(settings.get(SETTING) or "null")
    except (TypeError, ValueError): chosen = None
    if chosen is None: chosen = ["invoices"] if str(settings.get("approval_required") or "0") == "1" else []
    return [kind for kind in chosen if kind in TYPES]


def save_types(db, kinds):
    kinds = [kind for kind in (kinds or []) if kind in TYPES]
    with db.connect() as connection:
        for key, value in ((SETTING, json.dumps(kinds)), ("approval_required", "1" if kinds else "0")):
            connection.execute("INSERT INTO app_settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
    return kinds


def _line_columns(connection):
    return [row[1] for row in connection.execute("PRAGMA table_info(journal_lines)")]


def hold(db, entry_id, user_id=None):
    """Set the journal lines of an entry aside: it waits for approval and is in no report."""
    with db.connect() as connection:
        columns = ",".join(_line_columns(connection))
        entry = connection.execute(
            "SELECT posting_status,approval_status FROM journal_entries WHERE id=?",
            (int(entry_id),),
        ).fetchone()
        if not entry or not connection.execute(
                "SELECT 1 FROM journal_lines WHERE entry_id=?", (int(entry_id),)).fetchone():
            return False
        if entry["posting_status"] == "posted":
            raise ValueError("Saved journal entries are immutable here; an administrator can delete the document")
        if entry["approval_status"] == "review":
            raise ValueError("This journal entry is already waiting for approval")
        connection.execute("UPDATE journal_entries SET approval_status='review' WHERE id=?", (int(entry_id),))
        connection.execute("DELETE FROM held_journal_lines WHERE entry_id=?", (int(entry_id),))
        connection.execute(f"INSERT INTO held_journal_lines({columns},held_at) SELECT {columns},? FROM journal_lines WHERE entry_id=?", (utcnow(), int(entry_id)))
        connection.execute("DELETE FROM journal_lines WHERE entry_id=?", (int(entry_id),))
        connection.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
                           (user_id, "hold", "journal_entry", int(entry_id), json.dumps({"waiting": "approval"}), utcnow()))
    return True


def entry_of(db, kind, result):
    """The journal entry made by a saved document (the response of the save)."""
    with db.connect() as connection:
        if kind == "journal_vouchers":
            voucher = (result or {}).get("voucher") or {}
            if voucher.get("id"): return int(voucher["id"])
            row = connection.execute("SELECT id FROM journal_entries WHERE entry_number=?", (voucher.get("entry_number"),)).fetchone()
        else:
            row = connection.execute("SELECT id FROM journal_entries WHERE source_type=? AND source_id=? ORDER BY id DESC LIMIT 1",
                                     (SOURCE_OF[kind], int(result))).fetchone()
    return int(row["id"]) if row else None


def pending(db, include_payroll=True):
    """Everything waiting for approval: invoices in review and held entries (vouchers, payments, expenses)."""
    with db.connect() as connection:
        users = {row["id"]: row["username"] for row in connection.execute("SELECT id,username FROM users")}
        invoices = [dict(r) for r in connection.execute("""SELECT i.id,i.invoice_number,i.invoice_date,i.kind,i.currency,i.total,i.created_by,p.name party
            FROM invoices i LEFT JOIN parties p ON p.id=i.party_id WHERE i.status='review' ORDER BY i.id""")]
        payroll_filter = "" if include_payroll else (
            "AND NOT EXISTS (SELECT 1 FROM salary_payments s WHERE s.entry_id=e.id)")
        entries = [dict(r) for r in connection.execute(f"""SELECT e.id,e.entry_number,e.entry_date,e.description,e.source_type,e.currency,e.created_by,
            (SELECT DSUM(debit) FROM held_journal_lines h WHERE h.entry_id=e.id) amount
            FROM journal_entries e WHERE e.approval_status='review' {payroll_filter} ORDER BY e.id""")]
    kind_of = {value: key for key, value in SOURCE_OF.items()}
    rows = [{"kind": "invoices", "id": i["id"], "number": i["invoice_number"], "date": display_date(i["invoice_date"]),
             "description": f"{'Sale' if i['kind'] == 'sale' else 'Purchase'} - {i.get('party') or ''}", "currency": i["currency"],
             "amount": float(i["total"] or 0), "prepared_by": users.get(i["created_by"], "")} for i in invoices]
    rows += [{"kind": kind_of.get(e["source_type"], "journal_vouchers"), "id": e["id"], "number": e["entry_number"], "date": display_date(e["entry_date"]),
              "description": e["description"] or "", "currency": e["currency"], "amount": float(e["amount"] or 0),
              "prepared_by": users.get(e["created_by"], "")} for e in entries]
    return rows


UNPOSTED_STATUS = {"review": "Waiting for approval", "rejected": "Rejected", "admin_draft": "Taken out by the administrator"}


def unposted(db, include_payroll=True):
    """Everything saved but not posted - so in no trial balance, statement or VAT return - whatever screen it came from."""
    with db.connect() as connection:
        users = {row["id"]: row["username"] for row in connection.execute("SELECT id,username FROM users")}
        payroll_filter = "" if include_payroll else (
            "AND e.source_type<>'payroll' AND NOT EXISTS (SELECT 1 FROM salary_payments s WHERE s.entry_id=e.id)")
        entries = [dict(r) for r in connection.execute(f"""SELECT e.id entry_id,e.entry_number number,e.entry_date date,e.description,
            e.source_type,e.source_id,e.currency,e.created_by,e.approval_status,e.rejection_reason,i.status invoice_status,i.total invoice_total,
            COALESCE((SELECT DSUM(CAST(h.debit AS REAL)) FROM held_journal_lines h WHERE h.entry_id=e.id),0) held,
            COALESCE((SELECT DSUM(CAST(l.debit AS REAL)) FROM journal_lines l WHERE l.entry_id=e.id),0) live
            FROM journal_entries e LEFT JOIN invoices i ON e.source_type='invoice' AND i.id=e.source_id
            WHERE e.posting_status<>'posted' AND COALESCE(i.status,'') NOT IN ('deleted','void','cancelled') {payroll_filter} ORDER BY e.id""")]
        invoices = [dict(r) for r in connection.execute("""SELECT i.id,i.invoice_number,i.invoice_date,i.kind,i.currency,i.total,i.status,i.created_by,
            p.name party FROM invoices i LEFT JOIN parties p ON p.id=i.party_id WHERE i.status IN ('draft','review')
            AND NOT EXISTS (SELECT 1 FROM journal_entries e WHERE e.source_type='invoice' AND e.source_id=i.id) ORDER BY i.id""")]
        payroll = [dict(r) for r in connection.execute("""SELECT r.id,r.payroll_number,r.period_date,r.currency,r.net_salary,r.created_by
            FROM payroll_records r WHERE r.status='draft' AND r.journal_entry_id IS NULL ORDER BY r.id""")] if include_payroll else []
    rows = []; invoices_wait = "invoices" in types_on(db)  # 2.9.164: a copy or an import waits for nobody where no approval is asked
    for e in entries:
        if e["invoice_status"] == "review" and not e["approval_status"] and not e["rejection_reason"] and not invoices_wait: e["invoice_status"] = ""
        state = e["approval_status"] or ("review" if e["invoice_status"] == "review" else "")
        rows.append({"entry_id": e["entry_id"], "source_type": e["source_type"], "source_id": e["source_id"], "number": e["number"],
                     "date": display_date(e["date"]), "description": e["description"] or "", "currency": e["currency"],
                     "amount": float(e["held"] or e["live"] or e["invoice_total"] or 0),
                     "status": UNPOSTED_STATUS.get(state, "Rejected" if e["rejection_reason"] else "Not saved"),
                     "reason": e["rejection_reason"] or "", "prepared_by": users.get(e["created_by"], "")})
    rows += [{"entry_id": None, "source_type": "invoice", "source_id": i["id"], "number": i["invoice_number"], "date": display_date(i["invoice_date"]),
              "description": f"{'Sale' if i['kind'] == 'sale' else 'Purchase'} - {i['party'] or ''}", "currency": i["currency"], "amount": float(i["total"] or 0),
              "status": UNPOSTED_STATUS["review"] if i["status"] == "review" and invoices_wait else "Not saved", "reason": "", "prepared_by": users.get(i["created_by"], "")} for i in invoices]
    rows += [{"entry_id": None, "source_type": "payroll", "source_id": p["id"], "number": p["payroll_number"], "date": display_date(p["period_date"]),
              "description": "Payroll", "currency": p["currency"], "amount": float(p["net_salary"] or 0), "status": "Not saved", "reason": "",
              "prepared_by": users.get(p["created_by"], "")} for p in payroll]
    return rows


def post_draft_voucher(db, entry_id, user, may_approve):
    """Post a Journal Voucher kept as a draft, when it is saved. When the company wants vouchers approved and this user
    may not approve, it goes to the approval list instead, exactly as a new voucher does."""
    with db.connect() as connection:
        row = connection.execute("SELECT * FROM journal_entries WHERE id=?", (int(entry_id),)).fetchone()
        if not row or row["source_type"] != "journal_voucher" or row["posting_status"] == "posted":
            raise ValueError("Select a Journal Voucher that is not saved")
        if row["approval_status"] in ("review", "admin_draft"):
            raise ValueError("This voucher waits for approval: use Accounting Setup > Approvals" if row["approval_status"] == "review"
                             else "Open this voucher and save it")
        db._assert_period_open(row["entry_date"]); db._assert_books_unlocked(row["entry_date"])
        lines = connection.execute("SELECT debit,credit FROM journal_lines WHERE entry_id=?", (int(entry_id),)).fetchall()
        from decimal import Decimal
        if len(lines) < 2 or sum(Decimal(str(l["debit"] or 0)) - Decimal(str(l["credit"] or 0)) for l in lines) != 0:
            raise ValueError("The voucher is not balanced: open it and correct its lines")
        if not may_approve and "journal_vouchers" in types_on(db):
            hold(db, entry_id, user["id"]); return {"number": row["entry_number"], "posted": False}
        connection.execute("UPDATE journal_entries SET posting_status='posted',approval_status=NULL,rejection_reason=NULL,posted_at=?,posted_by=? WHERE id=?",
                           (utcnow(), user["id"], int(entry_id)))
        connection.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
                           (user["id"], "post", "journal_voucher", int(entry_id), json.dumps({"entry_number": row["entry_number"]}), utcnow()))
    return {"number": row["entry_number"], "posted": True}


def approve_entries(db, entry_ids, user, require_other=True):
    """Put the held lines back in the journal: the documents are posted. Never by the user who prepared them."""
    approved, skipped = [], []
    with db.connect() as connection:
        columns = ",".join(_line_columns(connection))
        for entry_id in entry_ids or []:
            row = connection.execute("SELECT id,entry_number,entry_date,source_type,source_id,created_by,approval_status FROM journal_entries WHERE id=?", (int(entry_id),)).fetchone()
            if not row or row["approval_status"] != "review": skipped.append(f"{entry_id}: not waiting for approval"); continue
            if require_other and row["created_by"] == user["id"]: skipped.append(f"{row['entry_number']}: prepared by you - another user approves it"); continue
            if row['source_type']=='payment' and connection.execute("SELECT 1 FROM sqlite_master WHERE name='payment_vat_advances'").fetchone():
                if connection.execute('SELECT 1 FROM payment_vat_advances WHERE payment_id=?',(row['source_id'],)).fetchone():
                    db._assert_period_open(row['entry_date']);db._assert_books_unlocked(row['entry_date']);db._assert_vat_open(row['entry_date'])
            back = ",".join(c for c in columns.split(",") if c != "id")  # new line numbers (the old ones may be used again meanwhile)
            connection.execute(f"INSERT INTO journal_lines({back}) SELECT {back} FROM held_journal_lines WHERE entry_id=? ORDER BY id", (int(entry_id),))
            connection.execute("DELETE FROM held_journal_lines WHERE entry_id=?", (int(entry_id),))
            connection.execute("""UPDATE journal_entries SET approval_status=NULL,posting_status='posted',
                posted_at=?,posted_by=?,rejection_reason=NULL WHERE id=?""",
                (utcnow(),user["id"],int(entry_id)))
            if row["source_type"] == "payment":
                invoices = [r[0] for r in connection.execute(
                    "SELECT DISTINCT invoice_id FROM payment_allocations WHERE payment_id=?",
                    (row["source_id"],))]
                if invoices:
                    db._settle_related_payment_fx(connection, row["source_id"], invoices, user["id"])
            connection.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
                               (user["id"], "approve", "journal_entry", int(entry_id), json.dumps({"entry": row["entry_number"], "prepared_by": row["created_by"]}), utcnow()))
            approved.append(row["entry_number"])
    return {"approved": approved, "skipped": skipped}


def reject_documents(db, entry_ids, invoice_ids, user, reason):
    reason = str(reason or "").strip()
    if not reason or len(reason) > 1000:
        raise ValueError("Enter a rejection reason of no more than 1000 characters")
    rejected, skipped = [], []
    with db.connect() as connection:
        columns = _line_columns(connection)
        line_columns = ",".join(column for column in columns if column != "id")
        for entry_id in entry_ids or []:
            row = connection.execute(
                "SELECT id,entry_number,created_by,approval_status FROM journal_entries WHERE id=?",
                (int(entry_id),)).fetchone()
            if not row or row["approval_status"] != "review":
                skipped.append(f"{entry_id}: not waiting for approval")
                continue
            if row["created_by"] == user["id"] and user["role"] != "admin":
                skipped.append(f"{row['entry_number']}: prepared by you - another user must review it")
                continue
            connection.execute(
                f"INSERT INTO journal_lines({line_columns}) SELECT {line_columns} "
                "FROM held_journal_lines WHERE entry_id=? ORDER BY id", (int(entry_id),))
            connection.execute("DELETE FROM held_journal_lines WHERE entry_id=?", (int(entry_id),))
            connection.execute("""UPDATE journal_entries SET approval_status='rejected',
                posting_status='draft',rejection_reason=? WHERE id=?""", (reason,int(entry_id)))
            connection.execute("""INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at)
                VALUES(?,?,?,?,?,?)""", (user["id"],"reject","journal_entry",int(entry_id),
                json.dumps({"entry":row["entry_number"],"reason":reason}),utcnow()))
            rejected.append(row["entry_number"])
        for invoice_id in invoice_ids or []:
            row=connection.execute(
                "SELECT id,invoice_number,created_by,status FROM invoices WHERE id=?",
                (int(invoice_id),)).fetchone()
            if not row or row["status"] != "review":
                skipped.append(f"{invoice_id}: invoice is not waiting for approval")
                continue
            if row["created_by"] == user["id"] and user["role"] != "admin":
                skipped.append(f"{row['invoice_number']}: prepared by you - another user must review it")
                continue
            connection.execute(
                "UPDATE invoices SET status='draft',rejection_reason=? WHERE id=?",
                (reason,int(invoice_id)))
            connection.execute("""UPDATE journal_entries SET posting_status='draft',
                posted_at=NULL,posted_by=NULL,rejection_reason=? WHERE source_type='invoice' AND source_id=?""",
                (reason,int(invoice_id)))
            connection.execute("""INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at)
                VALUES(?,?,?,?,?,?)""", (user["id"],"reject","invoice",int(invoice_id),
                json.dumps({"invoice_number":row["invoice_number"],"reason":reason}),utcnow()))
            rejected.append(row["invoice_number"])
    return {"rejected": rejected, "skipped": skipped}
