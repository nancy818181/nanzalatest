"""Journal vouchers (manual entries) and their suggested rates.

Part of the Database class (split out of database.py in 2.9.63, code unchanged): Database inherits from JournalStore."""
from __future__ import annotations
from database_common import atomic  # 2.9.121
import sqlite3  # 2.9.132
from decimal import Decimal as _Decimal, ROUND_HALF_UP as _HALF_UP  # 2.9.132 (H-03)
_CENT = _Decimal("0.01")

from database_common import (  # 2.9.102: the names this module uses (no more 'import *')
    datetime, Decimal, display_date, iso_date, json, utcnow
)
from database_common import _soft_iso  # noqa: F401


from db_voucher_attachments import VoucherAttachmentsStore


MIRRORED = ("line_currency", "amount", "amount_lbp", "amount_usd", "rate_lbp", "rate_usd", "due_date", "reference", "revalue_currency", "revalue_amount")


class JournalStore(VoucherAttachmentsStore):
    @atomic
    def unpost_manual(self, entry_id, user, *, reason="", correcting_to=None):
        if user["role"] != "admin":
            raise PermissionError("Administrator permission required")
        reason = str(reason or "").strip()
        if correcting_to is None and not 1 <= len(reason) <= 500:
            raise ValueError("Enter an unpost reason (1 to 500 characters)")
        from approvals import _line_columns
        from uuid import uuid4
        with self.connect() as db:
            entry = db.execute("SELECT * FROM journal_entries WHERE id=?", (entry_id,)).fetchone()
            if not entry or entry["source_type"] != "journal_voucher" or entry["source_id"] is not None or entry["voucher_type"] != "01":
                raise ValueError("Select a manual General Voucher")
            if entry["posting_status"] != "posted" or entry["approval_status"] == "review":
                raise ValueError("Select a saved voucher")
            if entry["reversal_of"] or db.execute("SELECT 1 FROM journal_entries WHERE reversal_of=?", (entry_id,)).fetchone():
                raise ValueError("This voucher belongs to a reversal")
            if (db.execute("SELECT 1 FROM fixed_asset_postings WHERE entry_id=?", (entry_id,)).fetchone()
                    or db.execute("SELECT 1 FROM salary_payments WHERE entry_id=? OR reversal_entry_id=?", (entry_id, entry_id)).fetchone()):
                raise ValueError("Use the originating module for this system voucher")
            if correcting_to and self._date_year(entry["entry_date"]) != getattr(self, "selected_fiscal_year", None):
                closed = db.execute("SELECT 1 FROM fiscal_years WHERE year=? AND status='closed'", (self._date_year(entry["entry_date"]),)).fetchone()
                if closed: raise ValueError("The original period is closed")
            else:
                self._assert_period_open(entry["entry_date"])
            self._assert_books_unlocked(entry["entry_date"])
            self._assert_vat_open(entry["entry_date"])
            lines = [dict(r) for r in db.execute("SELECT * FROM journal_lines WHERE entry_id=? ORDER BY id", (entry_id,))]
            if not lines:
                raise ValueError("This voucher has no lines")
            db.execute("INSERT INTO admin_unposted_vouchers VALUES(?,?)", (entry_id, uuid4().hex))
            db.execute("UPDATE journal_entries SET posting_status='draft',approval_status='admin_draft',posted_at=NULL,posted_by=NULL WHERE id=?", (entry_id,))
            columns = ",".join(_line_columns(db))
            db.execute(f"INSERT INTO held_journal_lines({columns},held_at) SELECT {columns},? FROM journal_lines WHERE entry_id=?", (utcnow(), entry_id))
            db.execute("DELETE FROM journal_lines WHERE entry_id=?", (entry_id,))
            db.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
                       (user["id"], "unpost", "journal_voucher", entry_id, json.dumps({"voucher":dict(entry),"lines":lines,"reason":reason or f"Correct entry date to {correcting_to}"}), utcnow()))
        return self.journal_voucher_detail(entry_id)

    def preview_unpost_period(self, date_from, date_to, user):
        if user["role"] != "admin":
            raise PermissionError("Administrator permission required")
        start, end = iso_date(date_from, "From"), iso_date(date_to, "To")
        if start > end or start[:4] != end[:4]:
            raise ValueError("Select a valid date range in one fiscal year")
        year = getattr(self, "selected_fiscal_year", None)
        if year is not None and int(start[:4]) != int(year):
            raise ValueError(f"Choose dates in the selected fiscal year {year}")
        result = []
        with self.connect() as db:
            rows = db.execute("""
                SELECT e.id, e.entry_number, e.entry_date, e.source_type,
                       e.source_id, e.voucher_type, e.approval_status, e.reversal_of,
                       EXISTS(SELECT 1 FROM journal_entries r WHERE r.reversal_of=e.id) has_reversal,
                       EXISTS(SELECT 1 FROM fixed_asset_postings a WHERE a.entry_id=e.id) has_asset,
                       EXISTS(SELECT 1 FROM salary_payments s WHERE s.entry_id=e.id OR s.reversal_entry_id=e.id) has_salary,
                       EXISTS(SELECT 1 FROM journal_lines l WHERE l.entry_id=e.id) has_lines
                  FROM journal_entries e
                 WHERE e.posting_status='posted'
                 ORDER BY e.id
            """).fetchall()
            for row in rows:
                day = _soft_iso(row["entry_date"])
                if not day or not start <= day <= end:
                    continue
                blocked = ""
                if (row["source_type"] != "journal_voucher" or row["source_id"] is not None
                        or row["voucher_type"] != "01" or row["has_asset"] or row["has_salary"]):
                    blocked = "Use the originating module for this entry."
                elif row["reversal_of"] or row["has_reversal"]:
                    blocked = "This voucher belongs to a reversal."
                elif row["approval_status"] == "review" or not row["has_lines"]:
                    blocked = "This voucher has no eligible saved lines."
                else:
                    try:
                        self._assert_period_open(row["entry_date"])
                        self._assert_books_unlocked(row["entry_date"])
                        self._assert_vat_open(row["entry_date"])
                    except ValueError as exc:
                        blocked = str(exc)
                result.append({key: row[key] for key in ("id", "entry_number", "entry_date", "source_type", "source_id")}
                              | {"blocked": blocked})
        return result

    @atomic
    def unpost_period(self, date_from, date_to, user, *, expected_ids, reason):
        eligible = [item for item in self.preview_unpost_period(date_from, date_to, user) if not item["blocked"]]
        ids = [item["id"] for item in eligible]
        if not ids or ids != expected_ids:
            raise ValueError("The eligible vouchers changed. Refresh the preview before unposting.")
        for item in eligible:
            self.unpost_manual(item["id"], user, reason=reason)
        return {"unposted": [item["entry_number"] for item in eligible]}

    @atomic
    def correct_manual_date(self, entry_id, user, old_date, new_date):
        if user["role"] != "admin":
            raise PermissionError("Administrator permission required")
        new_date = display_date(iso_date(new_date, "New entry date"))
        self._assert_period_open(new_date)
        with self.connect() as db:
            entry = db.execute("SELECT entry_date FROM journal_entries WHERE id=?", (entry_id,)).fetchone()
            if not entry or entry["entry_date"] != old_date:
                raise ValueError("The entry date changed. Open the voucher again.")
            if iso_date(old_date) == iso_date(new_date):
                raise ValueError("The voucher already has this date.")
            self._assert_books_unlocked(old_date)
            self._assert_books_unlocked(new_date)
            self._assert_vat_open(old_date,new_date)
            # Preserve all journal line fields and IDs for a date-only correction.
            self.unpost_manual(entry_id, user, correcting_to=new_date)
            from approvals import _line_columns
            cols = ",".join(_line_columns(db))
            db.execute(f"INSERT INTO journal_lines({cols}) SELECT {cols} FROM held_journal_lines WHERE entry_id=?", (entry_id,))
            db.execute("UPDATE journal_entries SET entry_date=?,posting_status='posted',approval_status=NULL,posted_at=?,posted_by=? WHERE id=?", (new_date,utcnow(),user["id"],entry_id))
            db.execute("DELETE FROM held_journal_lines WHERE entry_id=?", (entry_id,))
            db.execute("DELETE FROM admin_unposted_vouchers WHERE entry_id=?", (entry_id,))
            db.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
                       (user["id"], "correct_posting_date","journal_voucher",entry_id,json.dumps({"from":old_date,"to":new_date}),utcnow()))
        return self.journal_voucher_detail(entry_id)

    @atomic
    def repost_manual(self, entry_id, user, body):
        if user["role"] != "admin":
            raise PermissionError("Administrator permission required")
        with self.connect() as db:
            row = db.execute("SELECT revision FROM admin_unposted_vouchers WHERE entry_id=?", (entry_id,)).fetchone()
            if not row or row["revision"] != body.get("revision"):
                raise ValueError("Voucher status changed. Reopen it before saving.")
            db.execute("UPDATE journal_entries SET approval_status=NULL WHERE id=? AND approval_status='admin_draft'", (entry_id,))
            self.save_journal_voucher(body["voucher"], body["lines"], user["id"], entry_id)
            db.execute("UPDATE journal_entries SET posting_status='posted',posted_at=?,posted_by=? WHERE id=?", (utcnow(),user["id"],entry_id))
            db.execute("DELETE FROM held_journal_lines WHERE entry_id=?", (entry_id,))
            db.execute("DELETE FROM admin_unposted_vouchers WHERE entry_id=?", (entry_id,))
            db.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
                       (user["id"], "repost", "journal_voucher", entry_id, json.dumps({"revision":row["revision"]}),utcnow()))
        return self.journal_voucher_detail(entry_id)

    @atomic
    def edit_journal_voucher(self, entry_id, user, voucher, lines, may_approve):
        """Save on an opened voucher (owner decision 22-12-2026: no Post / Unpost step). A posted voucher is corrected in place
        and stays posted; the audit log keeps what it was. A draft is posted by the same Save. A closed year, a locked period
        and a closed VAT quarter - of the old date and of the new one - refuse it, and nothing changes."""
        import approvals
        entry_id = int(entry_id)
        with self.connect() as db:
            entry = db.execute("SELECT * FROM journal_entries WHERE id=? AND source_type='journal_voucher'", (entry_id,)).fetchone()
        if not entry: raise KeyError(entry_id)
        if entry["posting_status"] == "posted" or entry["approval_status"] == "admin_draft":
            if user["role"] != "admin": raise PermissionError("Only an administrator can edit a saved voucher")
            new_date = voucher.get("entry_date") or entry["entry_date"]
            self._assert_books_unlocked(new_date); self._assert_vat_open(new_date)
            if entry["posting_status"] == "posted":
                moved = iso_date(entry["entry_date"]) != iso_date(new_date)
                self.unpost_manual(entry_id, user, reason="Edited", correcting_to=new_date if moved else None)
            with self.connect() as db:
                revision = db.execute("SELECT revision FROM admin_unposted_vouchers WHERE entry_id=?", (entry_id,)).fetchone()
            return self.repost_manual(entry_id, user, {"revision": revision["revision"] if revision else None, "voucher": voucher, "lines": lines})
        self.save_journal_voucher(voucher, lines, user["id"], entry_id)
        approvals.post_draft_voucher(self, entry_id, user, may_approve)
        return self.journal_voucher_detail(entry_id)

    def delete_journal_voucher(self,entry_id,user_id):
        with self.connect() as db:
            if db.execute("SELECT 1 FROM salary_payments WHERE entry_id=? OR reversal_entry_id=? LIMIT 1", (int(entry_id), int(entry_id))).fetchone():
                raise ValueError("Use salary payment reversal; a linked salary voucher cannot be deleted here")
            entry=db.execute("SELECT * FROM journal_entries WHERE id=?",(int(entry_id),)).fetchone()
            if not entry: raise KeyError(entry_id)
            if db.execute("SELECT 1 FROM fixed_asset_postings WHERE entry_id=? LIMIT 1",(int(entry_id),)).fetchone():
                raise ValueError("This voucher is linked to fixed-asset depreciation and cannot be deleted here")
            self._assert_period_open(entry["entry_date"])
            invoice=None
            if entry["source_id"]:
                invoice=db.execute("SELECT id,source_file FROM invoices WHERE id=?",(entry["source_id"],)).fetchone()
            if entry["source_type"]!="journal_voucher" and (not invoice or invoice["source_file"]!="Journal Voucher"):
                raise ValueError("Only Journal Voucher entries can be deleted here")
            if entry["source_type"] == "journal_voucher" and entry["posting_status"] == "posted":
                raise ValueError("A saved journal voucher is immutable for you; an administrator can edit or delete it")
            held_lines=db.execute("SELECT COUNT(*) FROM held_journal_lines WHERE entry_id=?",(int(entry_id),)).fetchone()[0]
            live_lines=db.execute("SELECT COUNT(*) FROM journal_lines WHERE entry_id=?",(int(entry_id),)).fetchone()[0]
            details={"entry_number":entry["entry_number"],"description":entry["description"],
                     "posting_status":entry["posting_status"],"approval_status":entry["approval_status"],
                     "deleted_lines":int(held_lines or 0)+int(live_lines or 0)}
            db.execute("DELETE FROM held_journal_lines WHERE entry_id=?",(int(entry_id),))
            db.execute("DELETE FROM admin_unposted_vouchers WHERE entry_id=?",(int(entry_id),))
            if invoice: db.execute("DELETE FROM invoices WHERE id=?",(invoice["id"],))
            db.execute("DELETE FROM journal_entries WHERE id=?",(int(entry_id),))
            db.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
                (user_id,"delete","journal_voucher",int(entry_id),json.dumps(details),utcnow()))
        return {"deleted":int(entry_id)}

    # Owner decisions 22-12-2026 and 28-12-2026: nothing is void or cancelled by an opposite entry any more. A receipt / payment, an
    # invoice or a voucher is deleted from the data of the company with every entry it made, posted or not, and an opening, a closing,
    # a DOE, a VAT settlement or a stock variation is deleted and made again. The books lock, the closed year and the saved VAT return
    # still refuse it, and the audit log keeps a full copy of the document and of every entry that was removed.
    PERMANENT_DELETE_SOURCES = {
        "payment": ("payment", "payment_reversal", "payment_fx", "payment_fx_reversal", "payment_vat_apply", "payment_vat_apply_reversal"),
        "invoice": ("invoice", "invoice_payment", "invoice_void", "invoice_reversal", "journal_voucher"),
    }

    @staticmethod
    def _with_reversals(db, rows):
        """These entries, then those that reverse them (each one once)."""
        found = {row["id"]: dict(row) for row in rows}
        waiting = list(found)
        while waiting:
            for row in db.execute("SELECT * FROM journal_entries WHERE reversal_of=?", (waiting.pop(),)).fetchall():
                if row["id"] not in found: found[row["id"]] = dict(row); waiting.append(row["id"])
        return list(found.values())

    def _permanent_delete_entries(self, db, kind, record_id):
        """The entries of the document, then those that reverse them."""
        if kind == "journal_voucher":
            rows = db.execute("SELECT * FROM journal_entries WHERE id=?", (record_id,)).fetchall()
        else:
            sources = self.PERMANENT_DELETE_SOURCES[kind]
            rows = db.execute(f"SELECT * FROM journal_entries WHERE source_id=? AND source_type IN ({','.join('?' for _ in sources)}) ORDER BY id",
                              (record_id, *sources)).fetchall()
            if kind == "invoice":
                rows += db.execute("SELECT * FROM journal_entries WHERE source_type='vat_reclass' AND entry_number=?", (f"VATND-INV-{record_id}",)).fetchall()
        return self._with_reversals(db, rows)

    @staticmethod
    def _asset_links(db, entry_id, number):
        """What the asset register keeps for this voucher: (periods depreciated by it, assets it disposed of). Refused when a later step depends on it."""
        try:
            periods = [dict(r) for r in db.execute("SELECT p.*,a.asset_code,a.status FROM fixed_asset_postings p JOIN fixed_assets a ON a.id=p.asset_id WHERE p.entry_id=?", (entry_id,))]
            disposed = [r["id"] for r in db.execute("SELECT id FROM fixed_assets WHERE disposal_entry_id=? AND status='disposed'", (entry_id,))]
        except sqlite3.OperationalError: return [], []  # a file without the fixed-asset tables
        for period in periods:
            if period["status"] == "disposed": raise ValueError(f"{number}: asset {period['asset_code']} was sold or scrapped, delete the voucher of its disposal first")
            later = db.execute("SELECT period_end FROM fixed_asset_postings WHERE asset_id=? AND period_end>? AND entry_id IS NOT NULL AND entry_id<>? ORDER BY period_end LIMIT 1",
                               (period["asset_id"], period["period_end"], entry_id)).fetchone()
            if later: raise ValueError(f"{number}: asset {period['asset_code']}, delete the depreciation of {later['period_end']} first (later periods are saved)")
        return periods, disposed

    def _erase_entries(self, db, entries):
        """Remove these entries with their lines; returns their copy for the audit log. Bank matches and salary payments refuse it."""
        tables = {name[0] for name in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        copies, links = [], []
        for entry in entries:
            number, entry_id = entry["entry_number"], entry["id"]
            if db.execute("SELECT 1 FROM salary_payments WHERE entry_id=? OR reversal_entry_id=?", (entry_id, entry_id)).fetchone():
                raise ValueError(f"{number} belongs to a salary payment: use that screen")
            for table in ("bank_statement_matches", "bank_statement_lines"):
                if table in tables and db.execute(f"SELECT 1 FROM {table} WHERE journal_line_id IN (SELECT id FROM journal_lines WHERE entry_id=?)", (entry_id,)).fetchone():
                    raise ValueError(f"{number} is matched with the bank statement: remove the match first")
            links.append(self._asset_links(db, entry_id, number))
            copies.append({"entry": entry,
                           "lines": [dict(r) for r in db.execute("""SELECT j.*,a.code account_code FROM journal_lines j
                               JOIN accounts a ON a.id=j.account_id WHERE j.entry_id=? ORDER BY j.id""", (entry_id,))],
                           "held_lines": [dict(r) for r in db.execute("SELECT * FROM held_journal_lines WHERE entry_id=?", (entry_id,))]})
        for (periods, disposed), copy in zip(links, copies):
            if periods: copy["asset_periods"] = periods
            for period in periods: db.execute("DELETE FROM fixed_asset_postings WHERE id=?", (period["id"],))
            for asset_id in disposed:
                db.execute("UPDATE fixed_assets SET status='active',disposed_on=NULL,disposal_entry_id=NULL WHERE id=?", (asset_id,))
        for entry in reversed(entries):  # the reversals before the entries they reverse
            entry_id = entry["id"]
            if entry["source_type"] == "journal_voucher" and entry["source_id"] is None and entry["posting_status"] == "posted":
                # the same way as Unpost: the triggers that protect posted vouchers stay in force
                db.execute("INSERT INTO admin_unposted_vouchers VALUES(?,?)", (entry_id, "delete"))
                db.execute("UPDATE journal_entries SET posting_status='draft',approval_status='admin_draft' WHERE id=?", (entry_id,))
            for name in ("held_journal_lines", "admin_unposted_vouchers", "journal_lines"):
                db.execute(f"DELETE FROM {name} WHERE entry_id=?", (entry_id,))
            db.execute("DELETE FROM journal_entries WHERE id=?", (entry_id,))
            db.execute("DELETE FROM tax_flags WHERE source_type='journal_voucher' AND source_id=?", (entry_id,))
        return copies

    @staticmethod
    def _vat_days_moved(db, entries):
        """One date of every quarter where these entries together still change a VAT account (an original and its reversal in one quarter do not)."""
        left = {}
        for entry in entries:
            day = iso_date(entry["entry_date"]); quarter = (day[:4], (int(day[5:7]) - 1) // 3)
            for line in db.execute("SELECT a.code,j.debit,j.credit FROM journal_lines j JOIN accounts a ON a.id=j.account_id WHERE j.entry_id=? AND a.code LIKE '442%'", (entry["id"],)):
                key = (quarter, line["code"], entry["currency"]); left.setdefault(key, [day, Decimal("0")]); left[key][1] += Decimal(str(line["debit"] or 0)) - Decimal(str(line["credit"] or 0))
        return sorted({day for day, amount in left.values() if amount})

    @atomic
    def remove_vouchers(self, entry_ids, user_id, reason):
        """The program's own vouchers (opening, closing, DOE, VAT settlement, stock variation), with any old reversal of them: deleted, to be
        made again. Returns how many of `entry_ids` went."""
        with self.connect() as db:
            rows = [row for row in (db.execute("SELECT * FROM journal_entries WHERE id=?", (int(entry_id),)).fetchone() for entry_id in entry_ids) if row]
            if not rows: return 0
            entries = self._with_reversals(db, rows)
            for day in {entry["entry_date"] for entry in entries}: self._assert_period_open(day); self._assert_books_unlocked(day)
            copies = self._erase_entries(db, entries)
            db.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
                       (user_id, "delete", "journal_voucher", rows[0]["id"], json.dumps({"reason": reason, "number": rows[0]["entry_number"], "entries": copies}, default=str), utcnow()))
        return len(rows)

    def delete_permanently(self, kind, record_id, user):
        """Administrator: remove a payment, an invoice or a manual voucher and its entries, as if never entered."""
        if user["role"] != "admin": raise PermissionError("Administrator permission required")
        return self._delete_document(kind, record_id, user["id"])

    def _assert_delete_open(self, db, day):
        """A document typed with a date of another year (17-12-2028 in the file of 2025) could not be deleted. It is in no period of this file, so
        only a year that this file has closed refuses it."""
        if self._date_year(day) == getattr(self, "selected_fiscal_year", None): return self._assert_period_open(day)
        if db.execute("SELECT 1 FROM fiscal_years WHERE year=? AND status='closed'", (self._date_year(day),)).fetchone():
            raise ValueError(f"Fiscal year {self._date_year(day)} is closed")

    @atomic
    def _delete_document(self, kind, record_id, user_id, replaced_by=None):
        """replaced_by: the document is being edited, its new version is saved already (the links were checked and moved)."""
        import inventory
        record_id = int(record_id)
        table = {"payment": "payments", "invoice": "invoices", "journal_voucher": "journal_entries"}.get(kind)
        if not table: raise ValueError("Only invoices, receipts / payments and journal vouchers can be deleted here")
        with self.connect() as db:
            def rows_of(sql, *values): return [dict(item) for item in db.execute(sql, values)]
            row = db.execute(f"SELECT * FROM {table} WHERE id=?", (record_id,)).fetchone()
            if not row: raise KeyError(record_id)
            row = dict(row)
            if kind == "journal_voucher":
                if row["source_type"] != "journal_voucher" or row["source_id"] is not None:
                    raise ValueError("This system entry must be deleted from its original module")
                if row["reversal_of"]: raise ValueError("This voucher is the reversal of another one: delete the original voucher, both are removed")
            if kind == "invoice" and replaced_by is None:
                self._assert_no_active_linked_returns(db, record_id, "delete")
                self._assert_no_active_linked_assets(db, record_id, "delete")
                if db.execute("SELECT 1 FROM payment_allocations WHERE invoice_id=? LIMIT 1", (record_id,)).fetchone():
                    raise ValueError("Invoice has allocated payments. Delete the payment or remove the allocation first")
                if db.execute("SELECT 1 FROM invoices WHERE linked_invoice_id=? AND status NOT IN ('cancelled','deleted','void') LIMIT 1", (record_id,)).fetchone():
                    raise ValueError("Invoice has linked documents. Resolve them before deleting it")
            entries = self._permanent_delete_entries(db, kind, record_id)
            document_date = row[{"payment": "payment_date", "invoice": "invoice_date", "journal_voucher": "entry_date"}[kind]]
            advance = kind == "payment" and rows_of("SELECT * FROM payment_vat_advances WHERE payment_id=?", record_id)
            # an ordinary receipt / payment and a void document are in no VAT return: only what their entries move on a VAT account is checked
            by_entries = kind == "payment" or (row.get("status") in ("void", "cancelled", "deleted") if kind == "invoice" else len(entries) > 1)
            for day in {document_date, *(entry["entry_date"] for entry in entries)}:
                self._assert_delete_open(db, day); self._assert_books_unlocked(day)
                if not by_entries: self._assert_vat_open(day)
            for day in self._vat_days_moved(db, entries) if by_entries else (): self._assert_vat_open(day)
            snapshot = {"number": row.get("entry_number") or row.get("payment_number") or row.get("invoice_number"), "document": row}
            if replaced_by is not None: snapshot["replaced_by"] = int(replaced_by)
            if kind == "payment":
                snapshot["allocations"] = rows_of("SELECT * FROM payment_allocations WHERE payment_id=?", record_id)
                if advance:
                    snapshot["vat_advance"] = advance; snapshot["vat_applied"] = rows_of("SELECT * FROM payment_vat_advance_applications WHERE advance_payment_id=?", record_id)
                    db.execute("DELETE FROM payment_vat_advance_applications WHERE advance_payment_id=?", (record_id,))
                    db.execute("DELETE FROM payment_vat_advances WHERE payment_id=?", (record_id,))
            if kind == "invoice":
                snapshot["items"] = rows_of("SELECT * FROM invoice_items WHERE invoice_id=?", record_id)
                snapshot["files"] = [r["file_name"] for r in rows_of("SELECT file_name FROM invoice_attachments WHERE invoice_id=?", record_id)]
                void_number = f"VOID-INV-{record_id}-STK-"
                stock = rows_of("SELECT * FROM stock_documents WHERE invoice_id=? OR substr(number,1,?)=? ORDER BY id", record_id, len(void_number), void_number)
                snapshot["stock"] = [{"document": doc, "movements": rows_of("SELECT * FROM stock_movements WHERE document_id=?", doc["id"])} for doc in stock]
                for doc in stock:
                    db.execute("DELETE FROM stock_movements WHERE document_id=?", (doc["id"],)); db.execute("DELETE FROM stock_documents WHERE id=?", (doc["id"],))
            snapshot["entries"] = self._erase_entries(db, entries)
            if kind != "journal_voucher": db.execute("DELETE FROM tax_flags WHERE source_type=? AND source_id=?", (kind, record_id))
            if kind == "payment":
                db.execute("DELETE FROM payment_allocations WHERE payment_id=?", (record_id,))
                db.execute("UPDATE payments SET replaced_by=NULL WHERE replaced_by=?", (record_id,))
                db.execute("DELETE FROM payments WHERE id=?", (record_id,))
            elif kind == "invoice":
                self._remove_invoice_row(db, record_id)
                if snapshot["stock"]: inventory._assert_nonnegative_history(db)
            db.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
                       (user_id, "delete_permanently" if replaced_by is None else "replace", kind, record_id, json.dumps(snapshot, default=str), utcnow()))
        if kind == "invoice" and snapshot["stock"]: inventory.run_costing(self)
        return {"deleted": record_id, "number": snapshot["number"], "entries": [entry["entry_number"] for entry in entries]}

    @staticmethod
    def _remove_invoice_row(db, invoice_id):
        """The row of a deleted invoice and what only belongs to it. A quotation, an order or a customs case that made it is open again."""
        tables = {name[0] for name in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "commercial_events" in tables: db.execute("DELETE FROM commercial_events WHERE invoice_id=?", (invoice_id,))
        db.execute("UPDATE document_cases SET status='draft',invoice_id=NULL WHERE invoice_id=?", (invoice_id,))
        db.execute("UPDATE invoices SET linked_invoice_id=NULL WHERE linked_invoice_id=?", (invoice_id,))
        for name in ("landed_cost_parts", "landed_cost_sources"):
            if name in tables: db.execute(f"DELETE FROM {name} WHERE cost_invoice_id=?", (invoice_id,))
        if "income_exemptions" in tables: db.execute("DELETE FROM income_exemptions WHERE source_type='invoice' AND source_id=?", (invoice_id,))
        db.execute("DELETE FROM payment_vat_advance_applications WHERE invoice_id=?", (invoice_id,))  # applied and taken back: they come to zero
        db.execute("DELETE FROM invoices WHERE id=?", (invoice_id,))

    # ---------------------------------------------------------------- documents void or cancelled before 28-12-2026
    def void_documents(self):
        """What earlier versions left in the books as void, cancelled or reversed: [{"kind","id","number","date","amount","currency","state"}]."""
        found = []
        with self.connect() as db:
            for r in db.execute("SELECT id,invoice_number,invoice_date,total,currency,status FROM invoices WHERE status IN ('void','cancelled','deleted') ORDER BY id"):
                found.append({"kind": "invoice", "id": r["id"], "number": r["invoice_number"], "date": r["invoice_date"], "amount": r["total"], "currency": r["currency"], "state": r["status"]})
            for r in db.execute("SELECT id,payment_number,payment_date,amount,currency FROM payments WHERE voided_at IS NOT NULL ORDER BY id"):
                found.append({"kind": "payment", "id": r["id"], "number": r["payment_number"], "date": r["payment_date"], "amount": r["amount"], "currency": r["currency"], "state": "void"})
            # a voucher and its reversal of the same day come to zero; a reversal of another day (an accrual) is a choice of the accountant and stays
            for r in db.execute("""SELECT e.id,e.entry_number,e.entry_date,e.currency,e.source_type,r.entry_date other,
                    (SELECT DSUM_EXACT(l.debit) FROM journal_lines l WHERE l.entry_id=e.id) amount
                    FROM journal_entries e JOIN journal_entries r ON r.reversal_of=e.id WHERE e.reversal_of IS NULL AND e.source_id IS NULL
                    AND e.source_type IN ('journal_voucher','opening') AND r.source_type='journal_voucher'
                    AND NOT EXISTS(SELECT 1 FROM salary_payments s WHERE s.entry_id=e.id OR s.reversal_entry_id=r.id) ORDER BY e.id"""):
                if iso_date(r["entry_date"]) == iso_date(r["other"]):
                    found.append({"kind": "opening" if r["source_type"] == "opening" else "journal_voucher", "id": r["id"], "number": r["entry_number"], "date": r["entry_date"],
                                  "amount": str(r["amount"] or 0), "currency": r["currency"], "state": "reversed"})
        return found

    def delete_void_documents(self, user):
        """Administrator: delete them all from the data. A safety copy first; the ones a lock protects stay and are returned with the reason."""
        if user["role"] != "admin": raise PermissionError("Administrator permission required")
        waiting = self.void_documents()
        if not waiting: return {"deleted": [], "kept": [], "backup": None}
        backup = self.backup("safety"); deleted = []
        while waiting:  # one may wait for another (an invoice for its credit note): again until nothing more goes
            left = []
            for item in waiting:
                try:
                    if item["kind"] == "opening": self.remove_vouchers([item["id"]], user["id"], "Reversed opening")
                    else: self._delete_document(item["kind"], item["id"], user["id"])
                    deleted.append(item)
                except (ValueError, KeyError, sqlite3.Error) as exc: left.append({**item, "reason": str(exc)})
            if len(left) == len(waiting): waiting = left; break
            waiting = left
        return {"deleted": deleted, "kept": waiting, "backup": str(backup)}

    # ---------------------------------------------------------------- DOE: deleted and made again
    def doe_vouchers(self, posting_date, basis="LBP"):
        """The posted DOE vouchers of these books: {"same": those of the date, "later": those after it, calculated on top of them}."""
        day = iso_date(posting_date); result = {"same": [], "later": []}
        with self.connect() as db:
            for r in db.execute("""SELECT e.id,e.entry_number,e.entry_date,e.description FROM journal_entries e WHERE e.source_type='journal_voucher' AND e.voucher_type='07'
                    AND e.currency=? AND e.posting_status='posted' AND e.reversal_of IS NULL ORDER BY e.id""", (str(basis or "LBP").upper(),)):
                when = iso_date(r["entry_date"])
                if when >= day: result["same" if when == day else "later"].append({"id": r["id"], "number": r["entry_number"], "date": r["entry_date"]})
        return result

    def remove_doe(self, posting_date, basis, user):
        """Administrator: delete the DOE vouchers of this date and books, to calculate them again."""
        if user["role"] != "admin": raise PermissionError("Administrator permission required")
        same = self.doe_vouchers(posting_date, basis)["same"]
        self.remove_vouchers([item["id"] for item in same], user["id"], "DOE made again")
        return {"deleted": [item["number"] for item in same]}

    def delete_opening_voucher(self,entry_id,user_id):
        with self.connect() as db:
            entry=db.execute("SELECT * FROM journal_entries WHERE id=?",(int(entry_id),)).fetchone()
        if not entry: raise KeyError(entry_id)
        if entry["source_type"]!="opening": raise ValueError("Only opening vouchers can be deleted here")
        self.remove_vouchers([entry_id],user_id,"Opening voucher deleted")
        return {"deleted":int(entry_id)}

    @atomic  # 2.9.121
    def save_journal_voucher(self,item,lines,user_id,entry_id=None,reversal_of=None,defer_posting=False):
        date=str(item.get("entry_date") or "").strip(); self._assert_period_open(date)
        description=str(item.get("description") or "").strip() or f"Journal Voucher {str(item.get('entry_number') or '').strip() or 'Entry'}"
        currency=str(item.get("currency") or "USD").upper()
        if not date or not description or currency not in self.currency_codes(): raise ValueError("Enter voucher date, description, and currency")
        if not isinstance(lines,list) or len(lines)<2: raise ValueError("Journal Voucher requires at least two lines")
        normalized=[]; total_debit=Decimal("0"); total_credit=Decimal("0")
        voucher_type=str(item.get("voucher_type") or "01").strip()[:2] or "01"
        for index,line in enumerate(lines,1):
            code=str(line.get("account_code") or "").split(" - ",1)[0].strip()
            doe_basis=str(item.get("doe_basis") or "").upper() if voucher_type=="07" else ""
            # 2.9.162: a reversal has the equivalents of the line it cancels, not those of the rate of the day
            mirror=line.get("_mirror") if reversal_of else None
            extra=mirror if mirror else self._doe_line_amounts(line,code,doe_basis,currency,index) if doe_basis else self._voucher_line_amounts(line,currency,date,index)
            if extra and not mirror: debit,credit=extra["debit"],extra["credit"]
            else:
                try: debit=Decimal(str(line.get("debit") or 0)); credit=Decimal(str(line.get("credit") or 0))
                except (ArithmeticError, ValueError, TypeError, KeyError) as exc: raise ValueError(f"Line {index}: Debit and Credit must be numbers") from exc
            # 2.9.132 (H-03, owner rule): every amount has 2 decimals, the third is rounded; debits must equal credits exactly after rounding
            debit=debit.quantize(_CENT,rounding=_HALF_UP); credit=credit.quantize(_CENT,rounding=_HALF_UP)
            if not code or min(debit,credit)<0 or (debit>0 and credit>0) or (debit==0 and credit==0 and not mirror):
                raise ValueError(f"Line {index}: choose an account and enter either Debit or Credit")
            normalized.append((code,str(line.get("description") or "").strip(),debit,credit,extra,line)); total_debit+=debit; total_credit+=credit
        if total_debit!=total_credit: raise ValueError(f"Journal Voucher is unbalanced. Debit {total_debit}; Credit {total_credit}; Remaining {abs(total_debit-total_credit)}")
        self._balance_equivalents(normalized)
        import vat_return  # 2.9.157: a voucher with VAT enters the quarterly return as an invoice does: a saved quarter refuses it
        if voucher_type!="07" and not reversal_of and not description.startswith(vat_return.SETTLEMENT_PREFIX) and any(vat_return.vat_account_role(row[0]) for row in normalized):
            self._assert_vat_open(date)
        if voucher_type=="07" and not reversal_of:  # 2.9.162: the reversal of a DOE has its gain on the debit side; it was refused
            from chart_extra import EXCHANGE_GAIN_ACCOUNT, EXCHANGE_LOSS_ACCOUNT
            # A DOE voucher revalues one or more class 4/5 accounts (Automatic DOE posts one voucher per
            # currency with all its accounts) against exchange gain 7751 (credit) / loss 6751 (debit).
            affected=[(code,debit,credit) for code,_desc,debit,credit,_extra,_raw in normalized if code.startswith(("4","5"))]
            chosen=self.default_accounts()  # 2.9.81: the gain / loss accounts of Accounting Settings are accepted too
            gains={EXCHANGE_GAIN_ACCOUNT,chosen["exchange_gain"]}; losses={EXCHANGE_LOSS_ACCOUNT,chosen["exchange_loss"]}
            offsets=[(code,debit,credit) for code,_desc,debit,credit,_extra,_raw in normalized if code in gains|losses]
            if not affected or not offsets or len(affected)+len(offsets)!=len(normalized):
                raise ValueError(f"DOE needs class 4 or 5 accounts and the exchange gain ({chosen['exchange_gain']}) or loss ({chosen['exchange_loss']}) account only")
            for code,debit,credit in offsets:
                if (code in gains and not credit) or (code in losses and not debit):
                    raise ValueError("DOE gains credit 7751 and losses debit 6751")
        with self.connect() as db:
            branch_id=self._branch_id(db,item)
            if entry_id:
                if db.execute("SELECT 1 FROM salary_payments WHERE entry_id=? OR reversal_entry_id=? LIMIT 1", (int(entry_id), int(entry_id))).fetchone():
                    raise ValueError("Use salary payment reversal; a linked salary voucher cannot be edited here")
                if db.execute("SELECT 1 FROM fixed_asset_postings WHERE entry_id=? LIMIT 1",(int(entry_id),)).fetchone():
                    raise ValueError("This voucher is linked to fixed-asset depreciation and cannot be edited here")
                existing=db.execute("SELECT * FROM journal_entries WHERE id=? AND source_type='journal_voucher'",(int(entry_id),)).fetchone()
                if not existing: raise KeyError(entry_id)
                if existing["posting_status"] == "posted":
                    raise ValueError("A saved journal voucher is immutable for you; an administrator can edit or delete it")
                if existing["approval_status"] in ("review", "admin_draft"):
                    raise ValueError("A journal voucher awaiting approval cannot be edited")
                self._assert_period_open(existing["entry_date"]); voucher_number=str(item.get("entry_number") or existing["entry_number"]).strip()
                duplicate=db.execute("SELECT 1 FROM journal_entries WHERE entry_number=? AND id<>?",(voucher_number,int(entry_id))).fetchone()
                if duplicate: raise ValueError("Voucher number already exists")
                db.execute("UPDATE journal_entries SET entry_number=?,entry_date=?,description=?,currency=?,branch_id=?,voucher_type=? WHERE id=?",
                        (voucher_number,date,description,currency,branch_id,voucher_type,int(entry_id)))
                db.execute("DELETE FROM journal_lines WHERE entry_id=?",(int(entry_id),)); saved_id=int(entry_id); action="update"
            else:
                voucher_number=str(item.get("entry_number") or "").strip()
                if not voucher_number:
                    import numbering  # 2.9.116: Settings > Numbering (JV by default, the branch when chosen)
                    year=self._date_year(date); prefix=f"{numbering.series(db,'journal_voucher',branch_id)}-{year}-"
                    row=db.execute("SELECT entry_number FROM journal_entries WHERE entry_number LIKE ? ORDER BY entry_number DESC LIMIT 1",
                            (prefix+"%",)).fetchone()
                    sequence=int(row["entry_number"].rsplit("-",1)[-1])+1 if row else 1; voucher_number=f"{prefix}{sequence:06d}"
                if db.execute("SELECT 1 FROM journal_entries WHERE entry_number=?",(voucher_number,)).fetchone(): raise ValueError("Voucher number already exists")
                saved_id=db.execute("""INSERT INTO journal_entries(entry_number,entry_date,description,source_type,currency,branch_id,
                    created_by,created_at,voucher_type,posting_status,reversal_of) VALUES(?,?,?,?,?,?,?,?,?,'draft',?)""",
                        (voucher_number,date,description,"journal_voucher",currency,branch_id,user_id,utcnow(),voucher_type,reversal_of)).lastrowid; action="create"
            for code,line_description,debit,credit,extra,raw_line in normalized:
                department_id,project_id=self._dimension_ids(db,{"department":raw_line.get("department") or item.get("department"),"project":raw_line.get("project") or item.get("project"),
                    "department_id":raw_line.get("department_id") or item.get("department_id"),"project_id":raw_line.get("project_id") or item.get("project_id")})
                account=db.execute("SELECT id FROM accounts WHERE code=?",(code,)).fetchone()
                if not account: raise ValueError(f"Account {code} was not found")
                party=db.execute("SELECT id FROM parties WHERE account_number=?",(code,)).fetchone()
                db.execute("""INSERT INTO journal_lines(entry_id,account_id,party_id,description,debit,credit,line_currency,
                    amount,amount_lbp,amount_usd,rate_lbp,rate_usd,due_date,reference,revalue_currency,revalue_amount)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",(saved_id,account["id"],party["id"] if party else None,line_description,str(debit),str(credit),
                    *( tuple(extra[k] for k in MIRRORED) if raw_line.get("_mirror") and reversal_of else (extra["line_currency"],str(extra["amount"]),
                        str(extra["amount_lbp"]),str(extra["amount_usd"]),str(extra["rate_lbp"]),
                            str(extra["rate_usd"]),extra["due_date"],extra["reference"],
                        extra.get("revalue_currency"),extra.get("revalue_amount")) if extra else (None,)*10 )))
                if department_id or project_id:
                    db.execute("UPDATE journal_lines SET department_id=?,project_id=? WHERE id=last_insert_rowid()",(department_id,project_id))
            if not entry_id and not defer_posting:
                db.execute("""UPDATE journal_entries SET posting_status='posted',posted_at=?,posted_by=?
                    WHERE id=?""", (utcnow(),user_id,saved_id))
            db.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",(user_id,action,"journal_voucher",
                    saved_id,json.dumps({"entry_number":voucher_number,"debit":str(total_debit),"credit":str(total_credit)}),utcnow()))
        return self.journal_voucher_detail(saved_id)

    def suggested_rates(self,currency,date=None):
        """BRAINS convention: LBP rate = LBP for 1 unit; USD rate = USD for 1 unit (for LBP lines: LBP per 1 USD)."""
        currency=str(currency or "USD").upper(); day=date or datetime.now().strftime("%d-%m-%Y")
        usd_lbp=self._converted_amount(Decimal("1"),"USD","LBP",day)
        if currency=="LBP": return {"currency":"LBP","rate_lbp":Decimal("1"),"rate_usd":usd_lbp}
        if currency=="USD": return {"currency":"USD","rate_lbp":usd_lbp,"rate_usd":Decimal("1")}
        return {"currency":currency,"rate_lbp":self._converted_amount(Decimal("1"),currency,"LBP",day),"rate_usd":self._converted_amount(Decimal("1"),currency,"USD",day)}

    def doe_candidates_usd(self, posting_date):
        """Class 4/5 balances kept in LBP or another non-USD currency, with their USD equivalent (carrying USD)
        as of a date, for a DOE in the USD books. USD accounts need no USD DOE and are not listed."""
        day=iso_date(posting_date)
        normal="CASE WHEN e.entry_date GLOB '??-??-????' THEN substr(e.entry_date,7,4)||'-'||substr(e.entry_date,4,2)||'-'||substr(e.entry_date,1,2) ELSE e.entry_date END"
        with self.connect() as db:
            lines=[dict(row) for row in db.execute(f"""SELECT a.code,a.name_en,e.currency voucher_currency,e.voucher_type,e.source_type,
                e.entry_date,COALESCE(j.line_currency,e.currency) line_currency,j.amount,j.amount_usd,j.debit,j.credit
                FROM journal_lines j JOIN journal_entries e ON e.id=j.entry_id JOIN accounts a ON a.id=j.account_id
                LEFT JOIN invoices i ON e.source_type='invoice' AND i.id=e.source_id
                WHERE (a.code LIKE '4%' OR a.code LIKE '5%') AND {normal}<=?
                AND (e.source_type!='invoice' OR i.status IN ('posted','cancelled','void')) ORDER BY a.code,e.id,j.id""",(day,))]
        accounts={}
        for line in lines:
            code=line["code"]; item=accounts.setdefault(code,{"name":line["name_en"],"currencies":set(),"balance":Decimal("0"),"carrying_usd":Decimal("0")})
            signed=Decimal("1") if Decimal(str(line["debit"] or 0))>0 else Decimal("-1")
            doe=line["source_type"]=="journal_voucher" and line["voucher_type"]=="07"
            native=Decimal(str(line["amount"] or 0)) if line["amount"] not in (None,"") else abs(Decimal(str(line["debit"] or 0))-Decimal(str(line["credit"] or 0)))
            if line["amount_usd"] not in (None,""): usd=Decimal(str(line["amount_usd"]))
            elif line["voucher_currency"]=="USD": usd=abs(Decimal(str(line["debit"] or 0))-Decimal(str(line["credit"] or 0)))
            else: usd=self._converted_amount(native,line["line_currency"],"USD",line["entry_date"]) if native else Decimal("0")
            # 2.9.170: the dollars of an account that holds dollars and pounds (a cash box) need no USD DOE; the pounds do. It was left out whole.
            if line["line_currency"]=="USD" and not doe: continue
            item["carrying_usd"]+=signed*usd
            if doe: continue  # DOE lines only move equivalents, never the account's own balance
            if native<=0: continue
            item["currencies"].add(line["line_currency"]); item["balance"]+=signed*native
        results=[]; skipped=[]; rates={}
        for code,item in sorted(accounts.items()):
            if len(item["currencies"])!=1:
                if len(item["currencies"])>1: skipped.append(code)
                continue
            currency=next(iter(item["currencies"]))
            if currency=="USD" or not item["balance"]: continue
            if currency not in rates: rates[currency]=Decimal(str(self.suggested_rates(currency,posting_date)["rate_usd"]))
            results.append({"account":code,"name":item["name"],"currency":currency,"balance":str(item["balance"]),"carrying_usd":str(item["carrying_usd"]),
                            "suggested_rate":str(rates[currency])})
        return {"items":results,"skipped_accounts":skipped,"basis":"USD"}

    def doe_candidates_other(self, posting_date, basis):
        """2.9.78: DOE in EUR (or another currency than LBP / USD): class 4/5 balances kept in other currencies, their
        carrying value in `basis` (each movement at its own date's rate, as the reports show it, plus earlier DOEs in
        `basis`) and the rate of the DOE date."""
        day=iso_date(posting_date); basis=str(basis).upper()
        normal="CASE WHEN e.entry_date GLOB '??-??-????' THEN substr(e.entry_date,7,4)||'-'||substr(e.entry_date,4,2)||'-'||substr(e.entry_date,1,2) ELSE e.entry_date END"
        with self.connect() as db:
            lines=[dict(row) for row in db.execute(f"""SELECT a.code,a.name_en,e.currency voucher_currency,e.voucher_type,e.source_type,
                {normal} day,COALESCE(j.line_currency,e.currency) line_currency,j.line_currency raw_line_currency,j.amount,j.debit,j.credit,j.revalue_currency,j.revalue_amount
                FROM journal_lines j JOIN journal_entries e ON e.id=j.entry_id JOIN accounts a ON a.id=j.account_id
                LEFT JOIN invoices i ON e.source_type='invoice' AND i.id=e.source_id
                WHERE (a.code LIKE '4%' OR a.code LIKE '5%') AND {normal}<=?
                AND (e.source_type!='invoice' OR i.status IN ('posted','cancelled','void')) ORDER BY a.code,e.id,j.id""",(day,))]
        accounts={}; rates={}
        def rate(code,date):
            key=(code,date)
            if key not in rates: rates[key]=self._converted_amount(Decimal("1"),code,basis,date)
            return rates[key]
        for line in lines:
            item=accounts.setdefault(line["code"],{"name":line["name_en"],"currencies":set(),"balance":Decimal("0"),"carrying":Decimal("0")})
            signed=Decimal(str(line["debit"] or 0))-Decimal(str(line["credit"] or 0)); sign=Decimal("1") if signed>=0 else Decimal("-1")
            if line["revalue_currency"]==basis and line["revalue_amount"] not in (None,""):
                item["carrying"]+=sign*Decimal(str(line["revalue_amount"])); continue
            if line["source_type"]=="journal_voucher" and line["voucher_type"]=="07": continue  # DOE of other books: no balance change
            native=(sign*Decimal(str(line["amount"]))) if line["raw_line_currency"] and line["amount"] not in (None,"") else signed
            if not native: continue
            currency=line["line_currency"]; item["currencies"].add(currency); item["balance"]+=native
            item["carrying"]+=native*(Decimal("1") if currency==basis else rate(currency,line["day"]))
        results=[]; skipped=[]
        for code,item in sorted(accounts.items()):
            if len(item["currencies"])!=1:
                if len(item["currencies"])>1: skipped.append(code)
                continue
            currency=next(iter(item["currencies"]))
            if currency==basis or not item["balance"]: continue
            results.append({"account":code,"name":item["name"],"currency":currency,"balance":str(item["balance"]),
                            f"carrying_{basis.lower()}":str(item["carrying"].quantize(Decimal("0.01"))),"carrying":str(item["carrying"].quantize(Decimal("0.01"))),
                            "suggested_rate":str(rate(currency,day))})
        return {"items":results,"skipped_accounts":skipped,"basis":basis}

    def doe_candidates(self, posting_date, basis="LBP"):
        if str(basis or "LBP").upper()=="USD": return self.doe_candidates_usd(posting_date)
        if str(basis or "LBP").upper()!="LBP": return self.doe_candidates_other(posting_date, basis)
        """Foreign class 4/5 balances and their original LBP carrying amounts as of a date.

        Local-currency activity is ignored except prior DOE corrections. Accounts with
        multiple foreign currencies are excluded because their DOE corrections cannot
        be assigned to one currency without an explicit allocation.
        """
        day=iso_date(posting_date)
        normal="CASE WHEN e.entry_date GLOB '??-??-????' THEN substr(e.entry_date,7,4)||'-'||substr(e.entry_date,4,2)||'-'||substr(e.entry_date,1,2) ELSE e.entry_date END"
        with self.connect() as db:
            lines=[dict(row) for row in db.execute(f"""SELECT a.code,a.name_en,e.currency voucher_currency,e.voucher_type,e.source_type,
                e.entry_date,COALESCE(j.line_currency,e.currency) line_currency,j.amount,j.amount_lbp,j.debit,j.credit
                FROM journal_lines j JOIN journal_entries e ON e.id=j.entry_id JOIN accounts a ON a.id=j.account_id
                LEFT JOIN invoices i ON e.source_type='invoice' AND i.id=e.source_id
                WHERE (a.code LIKE '4%' OR a.code LIKE '5%') AND {normal}<=?
                AND (e.source_type!='invoice' OR i.status IN ('posted','cancelled','void')) ORDER BY a.code,e.id,j.id""",(day,))]
        groups={}; doe_corrections={}; currencies_by_account={}
        for line in lines:
            code=line["code"]; currency=line["line_currency"]
            signed=Decimal("1") if Decimal(str(line["debit"] or 0))>0 else Decimal("-1")
            if currency=="LBP":
                if line["source_type"]=="journal_voucher" and line["voucher_type"]=="07" and line["voucher_currency"]=="LBP":
                    doe_corrections[code]=doe_corrections.get(code,Decimal("0"))+Decimal(str(line["debit"] or 0))-Decimal(str(line["credit"] or 0))
                continue
            native=Decimal(str(line["amount"] or 0)) if line["amount"] not in (None,"") else abs(Decimal(str(line["debit"] or 0))-Decimal(str(line["credit"] or 0)))
            if native<=0: continue
            key=(code,currency); currencies_by_account.setdefault(code,set()).add(currency)
            item=groups.setdefault(key,{"account":code,"name":line["name_en"],"currency":currency,"balance":Decimal("0"),"carrying_lbp":Decimal("0")})
            item["balance"]+=signed*native
            if line["amount_lbp"] not in (None,""):
                item["carrying_lbp"]+=signed*Decimal(str(line["amount_lbp"]))
            else:
                item["carrying_lbp"]+=signed*self._converted_amount(native,currency,"LBP",line["entry_date"])
        results=[]; skipped=[]; rates={}
        for (account,currency),item in sorted(groups.items()):
            if len(currencies_by_account[account])>1:
                if account not in skipped: skipped.append(account)
                continue
            if not item["balance"]: continue
            item["carrying_lbp"]+=doe_corrections.get(account,Decimal("0"))
            if currency not in rates: rates[currency]=Decimal(str(self.suggested_rates(currency,posting_date)["rate_lbp"]))
            results.append({**item,"balance":str(item["balance"]),"carrying_lbp":str(item["carrying_lbp"]),"suggested_rate":str(rates[currency])})
        return {"items":results,"skipped_accounts":skipped}

    def _doe_line_amounts(self,line,code,basis,voucher_currency,index):
        """DOE line that changes ONLY the equivalent of the revaluation currency (LBP or USD books).

        - LBP DOE: the class 4/5 line is an LBP correction (as before) and the USD equivalent is left alone.
        - USD DOE: the class 4/5 line keeps its own currency with amount 0 (the foreign / LBP balance does
          not change) and only its USD equivalent moves.
        - The gain 7751 / loss 6751 line is in the revaluation currency only."""
        from chart_extra import EXCHANGE_GAIN_ACCOUNT, EXCHANGE_LOSS_ACCOUNT
        if basis not in self.currency_codes(): raise ValueError(f"DOE cannot be revalued in {basis}: add the currency first")
        if voucher_currency!=basis: raise ValueError(f"A {basis} DOE voucher must be in {basis}")
        try: debit=Decimal(str(line.get("debit") or 0)); credit=Decimal(str(line.get("credit") or 0))
        except (ArithmeticError, ValueError, TypeError, KeyError) as exc: raise ValueError(f"Line {index}: Debit and Credit must be numbers") from exc
        value=(debit or credit).quantize(Decimal("0.01"))
        chosen=self.default_accounts()
        zero=Decimal("0"); offset=code in (EXCHANGE_GAIN_ACCOUNT,EXCHANGE_LOSS_ACCOUNT,chosen["exchange_gain"],chosen["exchange_loss"])
        native=str(line.get("native_currency") or basis).upper()
        other=basis not in ("LBP","USD")  # 2.9.78: EUR (or any) books - only that currency's value moves
        if offset or basis=="LBP": line_currency=basis if offset else "LBP"; amount=value
        else: line_currency=native; amount=zero
        return {"debit":value if debit else zero,"credit":value if credit else zero,"line_currency":line_currency,"amount":amount,
                "amount_lbp":value if basis=="LBP" else zero,"amount_usd":value if basis=="USD" else zero,"rate_lbp":zero,"rate_usd":zero,
                "due_date":None,"reference":str(line.get("reference") or "").strip() or None,
                "revalue_currency":basis if other and not offset else None,"revalue_amount":str(value) if other and not offset else None}

    def _voucher_line_amounts(self,line,voucher_currency,date,index):
        """Lines entered like BRAINS: currency, D/C, amount in the account currency and LBP / USD rates."""
        if line.get("amount") in (None,"") or not line.get("side"): return None
        side=str(line.get("side")).strip().upper()[:1]
        if side not in ("D","C"): raise ValueError(f"Line {index}: D/C must be D or C")
        currency=str(line.get("line_currency") or voucher_currency).upper()
        if currency not in self.currency_codes(): raise ValueError(f"Line {index}: invalid currency")
        try:
            amount=Decimal(str(line.get("amount")).replace(",","")); suggested=self.suggested_rates(currency,date)
            rate_lbp=Decimal(str(line.get("rate_lbp") or suggested["rate_lbp"]).replace(",","")); rate_usd=Decimal(str(line.get("rate_usd") or suggested["rate_usd"]).replace(",",""))
        except (ArithmeticError, ValueError, TypeError, KeyError) as exc: raise ValueError(f"Line {index}: amount and rates must be numbers") from exc
        if amount<=0 or rate_lbp<=0 or rate_usd<=0: raise ValueError(f"Line {index}: amount and rates must be above zero")
        amount=amount.quantize(_CENT,rounding=_HALF_UP)
        if not amount: raise ValueError(f"Line {index}: amount and rates must be above zero")
        # 2.9.164 (owner): two decimals in LBP and in USD - the equivalent in USD kept a third one that no report shows
        exact_lbp=amount*rate_lbp; exact_usd=(amount/rate_usd) if currency=="LBP" else amount*rate_usd
        amount_lbp=exact_lbp.quantize(_CENT,rounding=_HALF_UP); amount_usd=exact_usd.quantize(_CENT,rounding=_HALF_UP)
        if currency==voucher_currency: value=amount
        elif voucher_currency=="USD": value=amount_usd
        elif voucher_currency=="LBP": value=amount_lbp
        else: raise ValueError(f"Line {index}: a {voucher_currency} voucher can only contain {voucher_currency} lines. Use a USD or LBP voucher to mix currencies")
        value=value.quantize(_CENT,rounding=_HALF_UP)
        due=str(line.get("due_date") or "").strip()
        return {"debit":value if side=="D" else Decimal("0"),"credit":value if side=="C" else Decimal("0"),"line_currency":currency,"amount":amount,
                "amount_lbp":amount_lbp,"amount_usd":amount_usd,"rate_lbp":rate_lbp,"rate_usd":rate_usd,"due_date":display_date(due) if due else None,
                "reference":str(line.get("reference") or "").strip() or None,"_exact":{"amount_lbp":exact_lbp,"amount_usd":exact_usd}}

    @staticmethod
    def _balance_equivalents(rows):
        """2.9.164: 300,000 = 3 x 100,000 LBP is 3.35 = 3 x 1.12 USD: the cent left by the rounding goes on the largest line, so that the
        voucher balances in LBP and in USD too. A voucher whose lines have different rates keeps its own difference."""
        lines=[(extra,1 if debit else -1) for _code,_desc,debit,_credit,extra,_raw in rows if extra and "_exact" in extra]
        if len(lines)!=len(rows): return
        for key in ("amount_lbp","amount_usd"):
            if abs(sum(extra["_exact"][key]*side for extra,side in lines))>=Decimal("0.005"): continue
            left=sum(extra[key]*side for extra,side in lines)
            if left:
                largest,side=max(lines,key=lambda line:line[0][key]); largest[key]-=left*side

    def journal_voucher_detail(self,entry_id,include_opening=False):
        with self.connect() as db:
            source_types=("journal_voucher","opening") if include_opening else ("journal_voucher",)
            entry=db.execute("SELECT * FROM journal_entries WHERE id=? AND source_type IN (" +
                ",".join("?" for _ in source_types) + ")",(int(entry_id),*source_types)).fetchone()
            if not entry: raise KeyError(entry_id)
            draft = db.execute("SELECT revision FROM admin_unposted_vouchers WHERE entry_id=?", (entry_id,)).fetchone()
            line_table = "held_journal_lines" if draft else "journal_lines"
            lines=[dict(row) for row in db.execute(f"""SELECT a.code account_code,a.name_en account_name,COALESCE(j.description,'') description,
                CAST(j.debit AS REAL) debit,CAST(j.credit AS REAL) credit,j.line_currency,CAST(j.amount AS REAL) amount,CAST(j.amount_lbp AS REAL) amount_lbp,
                CAST(j.amount_usd AS REAL) amount_usd,CAST(j.rate_lbp AS REAL) rate_lbp,CAST(j.rate_usd AS REAL) rate_usd,j.due_date,j.reference,
                d.code department,pr.code project
                FROM {line_table} j JOIN accounts a ON a.id=j.account_id LEFT JOIN departments d ON d.id=j.department_id LEFT JOIN projects pr ON pr.id=j.project_id
                WHERE j.entry_id=? ORDER BY j.id""",(int(entry_id),))]
        return {"voucher":dict(entry),"lines":lines,"revision":draft["revision"] if draft else None}

    @atomic
    def _mirrored_lines(self, db, entry):
        """2.9.162: what each line of the reversal of `entry` says in LBP and USD: the same as the line it cancels. Before, the reversal was converted
        at the rate of its day: the voucher currency was cancelled, but a difference stayed in the other one (an opening keeps its old rates)."""
        found = []
        for line in db.execute(f"SELECT debit,credit,{','.join(MIRRORED)} FROM journal_lines WHERE entry_id=? ORDER BY id", (int(entry["id"]),)).fetchall():
            values = dict(line); value = Decimal(str(line["debit"] or 0)) + Decimal(str(line["credit"] or 0))
            if values["amount"] in (None, "") and value:  # an old line without them: at the rate of its own date
                try:
                    lbp, usd = (self._converted_amount(value, entry["currency"], target, entry["entry_date"]) for target in ("LBP", "USD"))
                    values.update(line_currency=entry["currency"], amount=str(value), amount_lbp=str(lbp), amount_usd=str(usd))
                except ValueError: found.append(None); continue  # no rate that day: as before
            found.append(self._reverse_equivalent_values(values))
        return found

    def reverse_journal_voucher(self, entry_id, reversal_date, user_id, defer_posting=False):
        """Post a balanced opposite entry; never modify the original posted voucher or opening."""
        original = self.journal_voucher_detail(int(entry_id),include_opening=True)
        entry = original["voucher"]
        if entry["source_type"] not in ("journal_voucher","opening"):
            raise ValueError("Only a saved journal voucher or opening entry can be reversed")
        if entry["posting_status"] != "posted":
            raise ValueError("Only a saved journal voucher or opening entry can be reversed")
        with self.connect() as db:
            if db.execute("SELECT 1 FROM journal_entries WHERE reversal_of=? LIMIT 1", (int(entry_id),)).fetchone():
                raise ValueError("This journal voucher has already been reversed")
            # 2.9.132: a depreciation voucher - the register periods it booked are freed by the reversal (below), so the
            # register follows the ledger. A later period of the same asset must be reversed first (no gap in the schedule).
            asset_periods = []
            try:
                asset_periods = [dict(r) for r in db.execute("SELECT p.*,a.asset_code FROM fixed_asset_postings p JOIN fixed_assets a ON a.id=p.asset_id WHERE p.entry_id=?", (int(entry_id),))]
            except sqlite3.OperationalError: asset_periods = []  # a file without the fixed-asset tables
            for period in asset_periods:
                later = db.execute("SELECT period_end FROM fixed_asset_postings WHERE asset_id=? AND period_end>? AND entry_id IS NOT NULL ORDER BY period_end LIMIT 1",
                                   (period["asset_id"], period["period_end"])).fetchone()
                if later:
                    raise ValueError(f"Asset {period['asset_code']}: reverse the depreciation of {later['period_end']} first (later periods are saved)")
        date = display_date(iso_date(reversal_date, "Reversal date"))
        self._assert_period_open(date)
        with self.connect() as db: mirrored = self._mirrored_lines(db, entry)
        lines = [{"account_code": row["account_code"], "description": row["description"], "_mirror": mirror,
                  "debit": row["credit"], "credit": row["debit"],
                  "department": row.get("department"), "project": row.get("project"),
                  "reference": row.get("reference")} for row, mirror in zip(original["lines"], mirrored)]
        reversed_voucher = self.save_journal_voucher(
            {"entry_date": date, "description": f"Reversal of {entry['entry_number']}",
             "currency": entry["currency"], "voucher_type": entry.get("voucher_type") or "01"},
            lines, user_id, reversal_of=int(entry_id), defer_posting=defer_posting)
        with self.connect() as db:
            db.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
                       (user_id, "reverse", "journal_voucher", int(entry_id),
                        json.dumps({"original": entry["entry_number"],
                                    "reversal": reversed_voucher["voucher"]["entry_number"]}), utcnow()))
            try:  # 2.9.132: reversing a disposal voucher puts the asset back in the register
                disposed = db.execute("SELECT id FROM fixed_assets WHERE disposal_entry_id=? AND status='disposed'", (int(entry_id),)).fetchall()
            except sqlite3.OperationalError: disposed = []
            for asset in disposed:
                db.execute("UPDATE fixed_assets SET status='active',disposed_on=NULL,disposal_entry_id=NULL WHERE id=?", (asset["id"],))
                db.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
                           (user_id, "disposal_reversed", "fixed_asset", asset["id"], json.dumps({"original": entry["entry_number"],
                            "reversal": reversed_voucher["voucher"]["entry_number"]}), utcnow()))
            for period in asset_periods:  # 2.9.132: the register period is open again; its old link is kept in the audit log
                db.execute("DELETE FROM fixed_asset_postings WHERE id=?", (period["id"],))
                db.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
                           (user_id, "depreciation_reversed", "fixed_asset", period["asset_id"],
                            json.dumps({"period_end": period["period_end"], "amount": str(period["amount"]), "entry_id": int(entry_id),
                                        "original": entry["entry_number"], "reversal": reversed_voucher["voucher"]["entry_number"]}), utcnow()))
        return reversed_voucher
