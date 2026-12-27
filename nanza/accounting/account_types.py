"""The type of every account follows the Lebanese chart of accounts (2.9.153, owner request of 27-12-2026).

Fixed assets bought through a purchase (class 2) were created with the type "expense": the whole cost of the asset then stood in
the Profit & Loss and the dashboard. Only class 6 is an expense and only class 7 an income; the balance sheet classes are an asset, a
liability or equity as below. The longest prefix decides. The closing of 6 & 7 always chose its accounts by number."""
import json
from datetime import datetime, timezone

PLAN = {}  # number (the longest prefix decides): type
for _type, _numbers in (
        ("equity", "1"),
        ("liability", "15 16"),  # provisions for risks and charges, loans
        ("asset", "2 3 5"),  # with their depreciation and provisions (28, 29, 39, 59), deducted from the assets
        ("liability", "519 "),  # bank facilities and overdrafts
        ("liability", "40 42 43 441 443 445 44251 4427"),  # suppliers, personnel, social security, taxes, output VAT
        ("asset", "409 428 438 449 4421 4426 4428 4429"),  # advances and receivables among them, input VAT
        ("asset", "41 49"), ("liability", "419 "),  # customers; advances received from them
        ("asset", "4511 45151 45181 459"), ("liability", "4512 45152 45182 453 455"),  # related companies, partners
        ("liability", "461 463 465"), ("asset", "468 469"),  # sundry creditors / debtors
        ("asset", "471 472 473 476"), ("liability", "474 475"),  # deferred, prepaid, accrued, exchange differences
        ("expense", "6"), ("income", "7")):
    PLAN.update(dict.fromkeys(_numbers.split(), _type))


def plan_type(code):
    """The type of an account number in the Lebanese chart; "" where the chart allows both sides (a heading, 4425, 48 ...)."""
    digits = "".join(ch for ch in str(code or "") if ch.isdigit())
    return next((PLAN[digits[:size]] for size in range(min(5, len(digits)), 0, -1) if digits[:size] in PLAN), "")


def right_type(connection, code, wanted):
    """The type to save. Where the chart allows both sides the choice stays, but never income / expense in classes 1 to 5. The
    other charts (IFRS, Saudi Arabia, UAE) number their accounts differently and are not touched."""
    import chart_templates
    if chart_templates.current(connection) != "lebanon": return wanted
    kind = plan_type(code)
    if kind: return kind
    return "asset" if str(code or "")[:1] in ("4", "5") and wanted in ("income", "expense") else wanted


def correct_file(connection):
    """Existing files, when a new version first opens them. No entry changes; the closed years too, because their closing entry chose
    the accounts 6 & 7 by number: their Profit & Loss now shows the result that was closed. The audit trail lists the changes."""
    changed = []
    for row in connection.execute("SELECT id,code,name_en,type FROM accounts").fetchall():
        kind = right_type(connection, row["code"], row["type"])
        if kind == row["type"]: continue
        connection.execute("UPDATE accounts SET type=? WHERE id=?", (kind, row["id"]))
        changed.append({"code": row["code"], "name": row["name_en"], "before": row["type"], "after": kind})
    if changed:
        connection.execute("INSERT INTO audit_log(user_id,action,entity,details,created_at) VALUES(?,?,?,?,?)",
                           (None, "migrate", "account_types", json.dumps(changed, ensure_ascii=False), datetime.now(timezone.utc).isoformat(timespec="seconds")))
    return changed
