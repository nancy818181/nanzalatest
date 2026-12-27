"""2.9.155: documents attached to a Journal Voucher, and the documents behind any line of the General Journal.

An entry made by an invoice or an expense shows the documents of that invoice / expense; nothing is copied."""
from __future__ import annotations

from database_common import json, utcnow

TABLES = {"voucher": "voucher_attachments", "invoice": "invoice_attachments", "expense": "expense_attachments"}


class VoucherAttachmentsStore:
    def add_voucher_attachment(self, entry_id, file_name, mime_type, content, user_id):
        if not file_name or not content: raise ValueError("Attachment file is required")
        if len(content) > 15 * 1024 * 1024: raise ValueError("Attachment cannot exceed 15 MB")
        with self.connect() as db:
            entry = db.execute("SELECT source_type FROM journal_entries WHERE id=?", (int(entry_id),)).fetchone()
            if not entry: raise KeyError("Journal Voucher not found")
            if entry["source_type"] != "journal_voucher": raise ValueError("Attach the document to the invoice or expense of this entry, not to its journal lines")
            added = db.execute("INSERT INTO voucher_attachments(entry_id,file_name,mime_type,content,uploaded_by,uploaded_at) VALUES(?,?,?,?,?,?)",
                               (int(entry_id), file_name, mime_type or "application/octet-stream", content, user_id, utcnow())).lastrowid
            db.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
                       (user_id, "attach", "journal_voucher", int(entry_id), json.dumps({"file_name": file_name}), utcnow()))
            return added

    def entry_documents(self, entry_id):
        """[{id, kind, file_name, mime_type, size, uploaded_at}] of one journal entry, newest first."""
        with self.connect() as db:
            entry = db.execute("SELECT source_type,source_id FROM journal_entries WHERE id=?", (int(entry_id),)).fetchone()
            if not entry: raise KeyError("Journal entry not found")
            places = [("voucher", "entry_id", int(entry_id))]
            if entry["source_type"] in ("invoice", "expense") and entry["source_id"]: places.append((entry["source_type"], entry["source_type"] + "_id", entry["source_id"]))
            return [{**dict(row), "kind": kind} for kind, column, value in places for row in db.execute(
                f"SELECT id,file_name,mime_type,length(content) size,uploaded_at FROM {TABLES[kind]} WHERE {column}=? ORDER BY id DESC", (value,))]

    def entries_with_documents(self):
        """{entry id: number of documents}, for the paper clip in the lists."""
        with self.connect() as db:
            return {str(row[0]): row[1] for row in db.execute("""SELECT entry_id,SUM(files) FROM (
                SELECT entry_id,COUNT(*) files FROM voucher_attachments GROUP BY entry_id
                UNION ALL SELECT e.id,COUNT(*) FROM journal_entries e JOIN invoice_attachments a ON a.invoice_id=e.source_id WHERE e.source_type='invoice' GROUP BY e.id
                UNION ALL SELECT e.id,COUNT(*) FROM journal_entries e JOIN expense_attachments a ON a.expense_id=e.source_id WHERE e.source_type='expense' GROUP BY e.id
                ) GROUP BY entry_id""")}

    def get_voucher_attachment(self, attachment_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM voucher_attachments WHERE id=?", (int(attachment_id),)).fetchone()
        if not row: raise KeyError("Attachment not found")
        return dict(row)
