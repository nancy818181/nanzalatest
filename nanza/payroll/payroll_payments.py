"""Salary payment allocations retain the earning month independently of payment date."""
from decimal import Decimal, InvalidOperation
from database_common import atomic, iso_date, json, utcnow

METHODS = ("Cash", "Bank Transfer", "Cheque", "Card")


def migrate(connection):
    connection.execute("""CREATE TABLE IF NOT EXISTS salary_payments (
        id INTEGER PRIMARY KEY, payroll_id INTEGER NOT NULL, entry_id INTEGER NOT NULL,
        payment_date TEXT NOT NULL, amount TEXT NOT NULL, currency TEXT NOT NULL,
        cash_account TEXT NOT NULL, payable_account TEXT NOT NULL, method TEXT NOT NULL,
        reference TEXT, status TEXT NOT NULL DEFAULT 'active', reversal_entry_id INTEGER,
        created_by INTEGER, created_at TEXT NOT NULL)""")
    columns = {row["name"] for row in connection.execute("PRAGMA table_info(salary_payments)")}
    for column in ("paid_amount", "paid_currency"):  # 2.9.166: what left the cash box, when it is not in the currency of the payslip
        if column not in columns: connection.execute(f"ALTER TABLE salary_payments ADD COLUMN {column} TEXT")


def voucher_lines(payable, cash, currency, amount, paid, paid_currency, reference="", reverse=False):
    """Dr salary payable / Cr cash. With two currencies (USD and LBP) both lines have the same value in LBP and in USD: no exchange difference."""
    due = {"account_code": payable, "side": "D", "line_currency": currency, "amount": str(amount), "reference": reference}
    out = {"account_code": cash, "side": "C", "line_currency": paid_currency, "amount": str(paid), "reference": reference}
    if currency != paid_currency:
        lbp, usd = (paid, amount) if paid_currency == "LBP" else (amount, paid); rate = str(lbp / usd)
        for line in (due, out): line.update(rate_lbp="1", rate_usd=rate) if line["line_currency"] == "LBP" else line.update(rate_lbp=rate, rate_usd="1")
    if reverse: due["side"], out["side"] = "C", "D"; return [out, due]
    return [due, out]


def history(db, payroll_id):
    with db.connect() as connection:
        return [dict(row) for row in connection.execute("""SELECT s.*,e.entry_number,
            COALESCE(NULLIF(e.approval_status,''),e.posting_status,'posted') posting_status
            FROM salary_payments s LEFT JOIN journal_entries e ON e.id=s.entry_id
            WHERE payroll_id=? ORDER BY s.id""", (int(payroll_id),))]


def outstanding(db, record):
    reserved = sum((Decimal(row["amount"]) for row in history(db, record["id"])
                    if row["status"] == "active" and row["entry_number"]), Decimal("0"))
    return Decimal(str(record["net_salary"])) - reserved


@atomic
def record(db, item, user_id, defer_posting=False):
    with db.connect() as connection:
        row = connection.execute("""SELECT p.*,e.full_name FROM payroll_records p
            JOIN employees e ON e.id=p.employee_id WHERE p.id=?""", (int(item.get("payroll_id") or 0),)).fetchone()
        if not row or row["status"] != "posted": raise ValueError("Select a saved payroll record")
        row = dict(row)
        day = iso_date(item.get("payment_date"), "Payment date")
        method = str(item.get("method") or "")
        if method not in METHODS: raise ValueError("Choose the salary payment method")
        try: amount = Decimal(str(item.get("amount") or "0").replace(",", ""))
        except InvalidOperation as exc: raise ValueError("Enter a valid salary payment amount") from exc
        if not amount.is_finite() or amount <= 0: raise ValueError("Salary payment must be finite and above zero")
        remaining = outstanding(db, row); paid, paid_currency = amount, str(item.get("pay_currency") or row["currency"]).upper()
        if paid_currency != row["currency"]:  # 2.9.166: the part of the salary in the other currency, at the rate of the payroll
            if paid_currency != (row.get("second_currency") or ""): raise ValueError(f"This salary is not paid in {paid_currency}")
            if amount != amount.quantize(Decimal(".01")): raise ValueError("Use at most two decimal places for the payment")
            left = Decimal(str(row["second_amount"] or 0)) - sum((Decimal(p["paid_amount"]) for p in history(db, row["id"])
                                                                  if p["status"] == "active" and p["entry_number"] and p["paid_currency"] == paid_currency), Decimal("0"))
            if amount > left: raise ValueError(f"Payment exceeds the unpaid part in {paid_currency}: {left} {paid_currency}")
            amount = (amount * (Decimal(str(row["net_salary"])) - Decimal(str(row["net_main"]))) / Decimal(str(row["second_amount"]))).quantize(Decimal(".01"))
            if 0 < amount - remaining <= Decimal(".01"): amount = remaining
        if amount > remaining: raise ValueError(f"Payment exceeds the unpaid salary: {remaining} {row['currency']}")
        if amount != amount.quantize(Decimal(".01")): raise ValueError("Use at most two decimal places for the payment")
        payable = row.get("posted_payable_account")
        if not payable:
            # Older payroll: use the actual posted class-421 liability, never today's settings.
            accounts = list(connection.execute("""SELECT DISTINCT a.code FROM journal_lines l JOIN accounts a ON a.id=l.account_id
                WHERE l.entry_id=? AND a.code LIKE '421%' AND CAST(l.credit AS REAL)>0""", (row["journal_entry_id"],)))
            if len(accounts) != 1: raise ValueError("The original salary payable account is ambiguous; review the payroll journal")
            payable = accounts[0][0]
        cash = str(item.get("cash_account") or "").split(" - ", 1)[0].strip()
        account = connection.execute("SELECT type,active FROM accounts WHERE code=?", (cash,)).fetchone()
        if not cash.startswith("5") or not account or not account["active"] or account["type"] != "asset":
            raise ValueError("Choose an active cash or bank account")
        month = row["period_date"][5:7] + "/" + row["period_date"][:4]
        reference = str(item.get("reference") or "").strip()
        voucher = db.save_journal_voucher({"entry_date": day, "currency": row["currency"], "voucher_type": "03",
            "description": f"Salary payment {month} - {row['full_name']} - {row['payroll_number']}"},
            [{"account_code": payable, "debit": str(amount), "credit": "0", "reference": reference},
             {"account_code": cash, "debit": "0", "credit": str(amount), "reference": reference}] if paid_currency == row["currency"]
            else voucher_lines(payable, cash, row["currency"], amount, paid, paid_currency, reference), user_id,
            defer_posting=defer_posting)["voucher"]
        payment_id = connection.execute("""INSERT INTO salary_payments
            (payroll_id,entry_id,payment_date,amount,currency,cash_account,payable_account,method,reference,created_by,created_at,paid_amount,paid_currency)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""", (row["id"], voucher["id"], day, str(amount), row["currency"], cash,
                payable, method, reference, user_id, utcnow(), str(paid), paid_currency)).lastrowid
        connection.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
            (user_id, "pay", "payroll", row["id"], json.dumps({"salary_month": month, "payment_id": payment_id,
              "voucher": voucher["entry_number"], "amount": str(amount)}), utcnow()))
    return {"payment_id": payment_id, "entry_id": voucher["id"], "voucher": voucher["entry_number"],
            "salary_month": month, "remaining": str(remaining - amount), "currency": row["currency"]}


@atomic
def reverse(db, payment_id, day, user_id):
    day = iso_date(day, "Reversal date")
    with db.connect() as connection:
        payment = connection.execute("SELECT * FROM salary_payments WHERE id=?", (int(payment_id),)).fetchone()
        if not payment or payment["status"] != "active": raise ValueError("Select an active salary payment")
        db._assert_period_open(day)
        if day < payment["payment_date"]: raise ValueError("Reversal date cannot precede the payment date")
        entry = connection.execute("SELECT * FROM journal_entries WHERE id=?", (payment["entry_id"],)).fetchone()
        if not entry: raise ValueError("The salary payment journal is missing; review the books")
        if entry["approval_status"] not in (None, "", "approved"): raise ValueError("Resolve the pending approval before reversing this payment")
        rates = db.suggested_rates(payment["currency"], entry["entry_date"])  # 2.9.162: at the rate of the payment, not of the day it is cancelled
        paid = {"amount": payment["amount"], "line_currency": payment["currency"], "rate_lbp": rates["rate_lbp"], "rate_usd": rates["rate_usd"]}
        voucher = db.save_journal_voucher({"entry_date": day, "currency": payment["currency"], "voucher_type": "03",
            "description": f"Reverse salary payment {entry['entry_number']}"},
            voucher_lines(payment["payable_account"], payment["cash_account"], payment["currency"], Decimal(payment["amount"]), Decimal(payment["paid_amount"]),
                          payment["paid_currency"], reverse=True) if (payment["paid_currency"] or payment["currency"]) != payment["currency"] else
            [{"account_code": payment["cash_account"], "side": "D", **paid}, {"account_code": payment["payable_account"], "side": "C", **paid}], user_id)["voucher"]
        connection.execute("UPDATE salary_payments SET status='reversed',reversal_entry_id=? WHERE id=?", (voucher["id"], payment["id"]))
        connection.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
            (user_id, "reverse_salary_payment", "payroll", payment["payroll_id"], json.dumps({"payment_id": payment["id"],
             "voucher": voucher["entry_number"]}), utcnow()))
        return {"voucher": voucher["entry_number"]}
