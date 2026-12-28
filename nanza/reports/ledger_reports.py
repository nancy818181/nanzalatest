"""Balance des comptes: one engine for the Trial Balance and the Statement of Account.

Options follow the BRAINS "Balance Des Comptes" screen: account range, currencies, branch,
dates, detailed account (statement), summary, all / non-zero accounts, order by description,
chapters / sub-chapters, ledger digit levels, balance-sheet or P&L only, carry forward
(report a nouveau), monthly, debit/credit/balance or balance format, and a 1st / 2nd column
currency (account currency, LBP or USD)."""
from __future__ import annotations

from datetime import datetime
import functools
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from database import display_date, iso_date

ZERO = Decimal("0")
CENT = Decimal("0.01")
CURRENCY_CHOICES = ("account", "LBP", "USD", "EUR", "AED")
CLASS_NAMES = {"1": "Capital accounts", "2": "Fixed assets", "3": "Inventory", "4": "Third-party accounts", "5": "Financial accounts",
               "6": "Expenses", "7": "Revenues", "8": "Special results", "9": "Analytical accounts"}


def _digits(value):
    return _digits_of(str(value or ""))


@functools.lru_cache(maxsize=65536)
def _digits_of(text):  # 2.9.91: called for every journal line of every report; account codes repeat
    return "".join(ch for ch in text if ch.isdigit())


def _key(code, fill="0"):
    return _digits(code).ljust(9, fill)[:12]


def _money(value, places="0.01"):
    quantum = CENT if places == "0.01" else Decimal(places)
    return Decimal(str(value or 0)).quantize(quantum, rounding=ROUND_HALF_UP)


def _truthy(value):
    return str(value).strip().lower() in ("1", "true", "yes", "on") if not isinstance(value, bool) else value


def _load_lines(db, options):
    conditions = []; parameters = []
    normalized_date = """CASE WHEN e.entry_date GLOB '??-??-????'
        THEN substr(e.entry_date,7,4)||'-'||substr(e.entry_date,4,2)||'-'||substr(e.entry_date,1,2)
        ELSE e.entry_date END"""
    if options.get("date_from"):
        conditions.append(f"{normalized_date}>=?"); parameters.append(iso_date(options["date_from"]))
    if options.get("date_to"):
        conditions.append(f"{normalized_date}<=?"); parameters.append(iso_date(options["date_to"]))
    status = options.get("posting_status", "posted")
    # Cancelled invoices keep their original entry; the reversal entry cancels it out.
    if status == "posted": conditions.append("(e.posting_status='posted' AND (e.source_type!='invoice' OR i.status IN ('posted','cancelled','void') OR i.status IS NULL))")
    elif status == "review": conditions.append("(e.source_type='invoice' AND i.status='review')")
    def ids(single, many):  # 2.9.62: several branches / departments / projects can be ticked
        values = [int(v) for v in (options.get(many) or []) if str(v).strip().lstrip("-").isdigit()]
        if not values and options.get(single): values = [int(options[single])]
        return values
    def among(column, values):
        conditions.append(f"{column} IN ({','.join('?' * len(values))})"); parameters.extend(values)
    branch_ids, department_ids, project_ids = ids("branch_id", "branch_ids"), ids("department_id", "department_ids"), ids("project_id", "project_ids")
    if branch_ids: among("e.branch_id", branch_ids)
    if options.get("exclude_closing", _truthy(options.get("profit_loss_only", False)) or _truthy(options.get("budget", False))):
        conditions.append("NOT (e.source_type='year_close' OR (e.voucher_type='05' AND e.description LIKE 'CLOSING 6&7 - %'))")
    # 2.9.66: Trial balance / statement without the opening entries and / or without the closing entries
    if _truthy(options.get("without_opening", False)):
        conditions.append("NOT (e.source_type='opening' OR COALESCE(e.voucher_type,'')='04')")
    if _truthy(options.get("only_vouchers", False)): conditions.append("e.source_type='journal_voucher'")  # 2.9.152
    if _truthy(options.get("without_closing", False)):
        conditions.append("NOT (e.source_type='year_close' OR COALESCE(e.voucher_type,'')='05')")
    # 2.9.112: Profit & Loss on the TAX basis - without the expense lines (class 6) of expenses marked "not deductible for income tax".
    # Only for the P&L (the trial balance and balance sheet always keep every entry); the report title says so.
    if _truthy(options.get("tax_basis", False)) and _truthy(options.get("profit_loss_only", False)):
        conditions.append("NOT (substr(a.code,1,1)='6' AND ((e.source_type='expense' AND e.source_id IN (SELECT id FROM expenses WHERE tax_deductible=0))"
                          " OR EXISTS (SELECT 1 FROM tax_flags t WHERE t.source_type=e.source_type"
                          " AND t.source_id=CASE WHEN e.source_type='journal_voucher' THEN e.id ELSE e.source_id END)))")  # 2.9.113
        conditions.append("NOT (substr(a.code,1,1)='7' AND e.source_type IN ('invoice','invoice_void') AND EXISTS (SELECT 1 FROM income_exemptions x"
                          " WHERE x.source_type='invoice' AND x.source_id=e.source_id))")  # 2.9.113: income not subject to income tax (with its reason)
    if department_ids: among("j.department_id", department_ids)
    if project_ids: among("j.project_id", project_ids)
    prefixes = [str(p) for p in options.get("code_prefixes") or () if str(p).isdigit()]
    if prefixes:  # 2.9.120: only these accounts (the dashboard's cash and bank: 51 / 53), read by the database
        conditions.append("(" + " OR ".join("a.code LIKE ?" for _p in prefixes) + ")"); parameters.extend(f"{p}%" for p in prefixes)
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    with db.connect() as connection:
        rows = [dict(row) for row in connection.execute(f"""SELECT j.id,a.code,a.name_en,a.type account_type,e.id entry_id,e.entry_number,e.entry_date,
            e.description entry_description,COALESCE(j.description,'') line_description,e.currency,e.source_type,COALESCE(b.name,'Head Office') branch_name,
            j.debit,j.credit,j.line_currency,j.amount,j.amount_lbp,j.amount_usd,j.due_date,j.reference,j.revalue_currency,j.revalue_amount,
            COALESCE(p.name,'') party_name,i.invoice_number,i.due_date invoice_due_date,
            COALESCE(d.code,'') department_code,COALESCE(d.name,'') department_name,COALESCE(pr.code,'') project_code,COALESCE(pr.name,'') project_name
            FROM journal_lines j JOIN journal_entries e ON e.id=j.entry_id JOIN accounts a ON a.id=j.account_id
            LEFT JOIN invoices i ON i.id=e.source_id AND e.source_type IN ('invoice','journal_voucher')
            LEFT JOIN branches b ON b.id=e.branch_id LEFT JOIN parties p ON p.id=j.party_id
            LEFT JOIN departments d ON d.id=j.department_id LEFT JOIN projects pr ON pr.id=j.project_id{where}""", parameters)]
    low = _key(options.get("account_from") or "", "0") if _digits(options.get("account_from")) else None
    high = _key(options.get("account_to") or "", "9") if _digits(options.get("account_to")) else None
    currencies = [c.upper() for c in (options.get("currencies") or []) if c]
    bilan = _truthy(options.get("balance_sheet_only", False)); result = _truthy(options.get("profit_loss_only", False))
    kept = []
    requested = {options.get("first_column", "account"), options.get("second_column", "LBP")}
    for row in rows:
        try: row["iso_date"] = iso_date(row["entry_date"])
        except ValueError as exc:
            raise ValueError(f"Invalid date for entry {row['entry_number']}: {row['entry_date']}; correct it before reporting") from exc
        code_key = _key(row["code"])
        if low and code_key < low: continue
        if high and code_key > high: continue
        first = _digits(row["code"])[:1]
        if bilan and not result and first not in "12345": continue
        if result and not bilan and first not in "67": continue
        row["account_currency"] = (row.get("line_currency") or row["currency"] or "USD").upper()
        if currencies and row["account_currency"] not in currencies:
            # Audit F-03: the settlement memo line of a chosen currency needs the party lines kept in another currency
            if not (options.get("_settlement_memo") and _settlement_fx_line(row) and row["currency"].upper() in currencies): continue
            row["_memo_only"] = True
        for field in ("debit", "credit", "amount", "amount_lbp", "amount_usd", "revalue_amount"):
            value = row.get(field)
            if value in (None, ""): continue
            try:
                if not Decimal(str(value)).is_finite(): raise ValueError("non-finite amount")
            except (InvalidOperation, ValueError, TypeError) as exc:
                raise ValueError(f"Invalid {field} amount for entry {row['entry_number']}: {value}; correct it before reporting") from exc
        signed = Decimal(str(row["debit"] or 0)) - Decimal(str(row["credit"] or 0))
        row["signed"] = {"entry": signed}
        # Amount in the account (line) currency, LBP and USD for every line.
        if row.get("line_currency") and row.get("amount") not in (None, ""):
            sign = 1 if signed >= 0 else -1
            row["signed"]["account"] = Decimal(str(row["amount"])) * sign
            for target in ("LBP", "USD"):
                equivalent = row.get(f"amount_{target.lower()}")
                row["signed"][target] = (
                    Decimal(str(equivalent)) * sign if equivalent not in (None, "")
                    else row["signed"]["account"] if row["account_currency"] == target
                    else None
                )
        else:
            row["signed"]["account"] = signed
            for target in ("LBP", "USD"):
                if row["currency"] == target: row["signed"][target] = signed; continue
                if signed == ZERO: row["signed"][target] = ZERO; continue
                try: row["signed"][target] = db._converted_amount(signed, row["currency"], target, row["iso_date"])
                except ValueError: row["signed"][target] = None
        for target in (options.get("first_column"),options.get("second_column")):
            if target in (None,"account","LBP","USD","none") or target in row["signed"]: continue
            if row["account_currency"] == target:
                row["signed"][target] = row["signed"]["account"]
            elif signed == ZERO:
                row["signed"][target] = ZERO
            else:
                row["signed"][target]=db._converted_amount(row["signed"]["account"],row["account_currency"],target,row["iso_date"])
            if row.get("revalue_currency")==target and row.get("revalue_amount") not in (None,""):  # 2.9.78: DOE in these books
                row["signed"][target]=row["signed"][target]+Decimal(str(row["revalue_amount"]))*(1 if signed>=0 else -1)
        for target in requested & {"LBP", "USD"}:
            if row["signed"][target] is None:
                raise ValueError(
                    f"Missing {target} equivalent or exchange rate for entry {row['entry_number']} "
                    f"dated {display_date(row['iso_date'])}; cannot produce an accurate report"
                )
        row["due"] = row.get("due_date") or row.get("invoice_due_date") or ""
        row["ref"] = row.get("reference") or (row.get("invoice_number") if row.get("invoice_number") and row["invoice_number"] != row["entry_number"] else "") or ""
        kept.append(row)
    return kept


def _settlement_fx_line(row):
    """Audit F-03: a customer / supplier line of an automatic settlement exchange difference, kept in the party's own
    currency (native amount 0) while the entry is in another currency."""
    return row.get("source_type") in ("payment_fx", "payment_fx_reversal") and row["account_currency"] != (row["currency"] or "USD").upper()


SETTLEMENT_FX_CODE = "FX-SETTLE"


def _column_value(row, column):
    return row["signed"]["account"] if column == "account" else row["signed"][column]


def build_account_report(db, options):
    options = dict(options or {})
    date_from = iso_date(options["date_from"]) if options.get("date_from") else "0000-01-01"
    date_to = iso_date(options["date_to"]) if options.get("date_to") else "9999-12-31"
    if date_from > date_to: raise ValueError("Date From cannot be after Date To")
    first = options.get("first_column", "account"); second = options.get("second_column", "LBP")
    available={"account",*db.currency_codes()}
    if first not in available: raise ValueError("Choose a valid 1st column currency")
    if second not in available|{"none"}: raise ValueError("Choose a valid 2nd column currency")
    if second == first: second = "none"
    columns = [first] + ([second] if second != "none" else [])
    detailed = _truthy(options.get("detailed", False)); summary = _truthy(options.get("summary", False))
    carry = _truthy(options.get("carry_forward", True)); monthly = _truthy(options.get("monthly", False))
    non_zero = _truthy(options.get("non_zero_only", False)); by_description = _truthy(options.get("order_by_description", False))
    balance_format = _truthy(options.get("balance_format", False)); by_due = _truthy(options.get("by_due_date", False))
    show_ref = _truthy(options.get("reference", False)); show_branch = _truthy(options.get("with_branch", False))
    show_dimensions = _truthy(options.get("with_department", False)); split = _truthy(options.get("split_by_department", False))
    split_projects = _truthy(options.get("split_by_project", False)); with_budget = _truthy(options.get("budget", False)) and not detailed
    if with_budget and (date_from == "0000-01-01" or date_to == "9999-12-31"): raise ValueError("Enter Date From and Date To for the budget comparison")
    chapters = _truthy(options.get("chapters", False)); sub_chapters = _truthy(options.get("sub_chapters", False))
    try: summary_digits = max(1, min(9, int(options.get("summary_digits") or 4)))
    except (TypeError, ValueError): summary_digits = 4
    # The statement's opening balance needs every eligible entry before date_from.
    # _load_lines otherwise applies date_from in SQL and leaves the opening at zero.
    line_options = {**options, "date_from": None} if carry else options
    # Audit F-03 (owner's choice 1): settlement memo line per currency - not in a report of chosen accounts (From / To)
    memo = first == "account" and not detailed and not _digits(options.get("account_from")) and not _digits(options.get("account_to"))
    if memo: line_options = {**line_options, "_settlement_memo": True}
    lines = _load_lines(db, line_options)
    # When the 1st column is the account currency each currency is reported separately.
    def group_currency(row):
        currency = row["account_currency"] if first == "account" else first
        if split: currency += " | Department " + (f"{row['department_code']} {row['department_name']}" if row["department_code"] else "(none)")
        if split_projects: currency += " | Project " + (f"{row['project_code']} {row['project_name']}" if row["project_code"] else "(none)")
        return currency
    accounts = {}
    shown = {c.upper() for c in (options.get("currencies") or []) if c}
    def settlement_memo(row):
        """Audit F-03: the entry-currency side of a payment_fx party line (amount and equivalents) on a memo line of the
        entry currency, and the opposite equivalents on a memo line of the party currency (native 0), so each currency
        balances on its own. No account row changes; nothing is written to the books."""
        entry_currency = (row["currency"] or "USD").upper(); party_currency = row["account_currency"]
        for currency, sign, name in ((entry_currency, 1, f"Settlement exchange differences (party lines kept in {party_currency})"),
                                     (party_currency, -1, f"Settlement exchange differences (booked in {entry_currency})")):
            if shown and currency not in shown: continue
            group = currency
            if split: group += " | Department " + (f"{row['department_code']} {row['department_name']}" if row["department_code"] else "(none)")
            if split_projects: group += " | Project " + (f"{row['project_code']} {row['project_name']}" if row["project_code"] else "(none)")
            item = accounts.setdefault((group, SETTLEMENT_FX_CODE + name), {"currency": group, "code": SETTLEMENT_FX_CODE, "name": name, "memo": True,
                "opening": {c: ZERO for c in columns}, "debit": {c: ZERO for c in columns}, "credit": {c: ZERO for c in columns}, "lines": [], "months": {}})
            values = {c: (row["signed"]["entry"] if sign > 0 else ZERO) if c == "account" else sign * _column_value(row, c) for c in columns}
            if row["iso_date"] < date_from:
                for c in columns: item["opening"][c] += values[c]
                continue
            for c in columns:
                if values[c] >= 0: item["debit"][c] += values[c]
                else: item["credit"][c] += -values[c]
            item["lines"].append(row)
            if monthly:
                month = item["months"].setdefault(row["iso_date"][:7], {"debit": {c: ZERO for c in columns}, "credit": {c: ZERO for c in columns}})
                for c in columns:
                    if values[c] >= 0: month["debit"][c] += values[c]
                    else: month["credit"][c] += -values[c]
    for row in lines:
        if row["iso_date"] > date_to: continue
        if memo and _settlement_fx_line(row): settlement_memo(row)
        if row.get("_memo_only"): continue
        code = row["code"] if not summary else _digits(row["code"])[:summary_digits] or row["code"]
        key = (group_currency(row), code)
        account = accounts.setdefault(key, {"currency": key[0], "code": code, "name": row["name_en"], "opening": {c: ZERO for c in columns},
                                            "debit": {c: ZERO for c in columns}, "credit": {c: ZERO for c in columns}, "lines": [], "months": {}})
        if summary and not account.get("_named"): account["name"] = _parent_name(db, code) or account["name"]; account["_named"] = True
        if row["iso_date"] < date_from:
            for c in columns: account["opening"][c] += _column_value(row, c)
            continue
        for c in columns:
            value = _column_value(row, c)
            if value >= 0: account["debit"][c] += value
            else: account["credit"][c] += -value
        account["lines"].append(row)
        if monthly:
            month = account["months"].setdefault(row["iso_date"][:7], {"debit": {c: ZERO for c in columns}, "credit": {c: ZERO for c in columns}})
            for c in columns:
                value = _column_value(row, c)
                if value >= 0: month["debit"][c] += value
                else: month["credit"][c] += -value
    if not carry:
        for account in accounts.values(): account["opening"] = {c: ZERO for c in columns}
    for account in accounts.values():
        account["closing"] = {c: account["opening"][c] + account["debit"][c] - account["credit"][c] for c in columns}
    items = [a for a in accounts.values() if not (non_zero and all(abs(a["closing"][c]) < Decimal("0.005") for c in columns))
             and (a["lines"] or any(a["opening"][c] for c in columns))
             and not (a.get("memo") and not any(a[k][c] for k in ("opening", "debit", "credit") for c in columns))]
    items.sort(key=lambda a: (a["currency"], bool(a.get("memo")), a["name"].casefold()) if by_description else (a["currency"], bool(a.get("memo")), _key(a["code"])))
    label = {"account": "", **{code:f" ({code})" for code in db.currency_codes()}}
    def money_headers(prefix=""):
        result = []
        for c in columns:
            tail = label[c] if len(columns) > 1 or c != "account" else ""
            if balance_format: result += [f"{prefix}Debit Balance{tail}", f"{prefix}Credit Balance{tail}", f"{prefix}Balance{tail}"]
            else: result += [f"Debit{tail}", f"Credit{tail}", f"Balance{tail}"]
        return result
    def money_cells(debit, credit):
        cells = []
        for c in columns:
            balance = debit[c] - credit[c]
            if balance_format: cells += [_money(balance) if balance > 0 else ZERO, _money(-balance) if balance < 0 else ZERO, _money(balance)]
            else: cells += [_money(debit[c]), _money(credit[c]), _money(balance)]
        return cells
    classic = not (detailed or carry or balance_format or with_budget or monthly or split or split_projects) and columns == ["USD", "LBP"]
    sections = []
    currencies = sorted({a["currency"] for a in items})
    if with_budget and not currencies and not split and not split_projects:
        currencies = [first] if first != "account" else sorted({c.upper() for c in (options.get("currencies") or ["USD"])})
    for currency in currencies:
        group = [a for a in items if a["currency"] == currency]
        parts = currency.split(" | ", 1)
        heading_currency = currency if first == "account" else f"{parts[0]} equivalent" + (f" | {parts[1]}" if len(parts) > 1 else "")
        if detailed:
            for account in group:
                headers = ["Date", "Voucher",
                        "Description"] + (["Reference"] if show_ref else []) + (["Due Date"] if by_due else []) + (["Branch"] if show_branch else []) + (["Department",
                        "Project"] if show_dimensions else []) + money_headers()
                pad = len(headers) - len(money_headers())
                rows = []; totals = []
                opening_debit = {c: max(account["opening"][c], ZERO) for c in columns}; opening_credit = {c: max(-account["opening"][c], ZERO) for c in columns}
                if carry: rows.append(["", "", "Opening balance (carried forward)"] + [""] * (pad - 3) + money_cells(opening_debit, opening_credit)); totals.append(0)
                running = dict(account["opening"])
                ordered = sorted(account["lines"], key=lambda r: ((iso_date(r["due"]) if r["due"] else r["iso_date"]) if by_due else r["iso_date"], r["entry_number"], r["id"]))
                for row in ordered:
                    debit = {}; credit = {}
                    for c in columns:
                        value = _column_value(row, c); debit[c] = max(value, ZERO); credit[c] = max(-value, ZERO); running[c] += value
                    description = row["line_description"] or row["entry_description"] or ""
                    if row["party_name"] and row["party_name"] not in description: description = f"{description} - {row['party_name']}" if description else row["party_name"]
                    cells = []
                    for c in columns:
                        if balance_format: cells += [_money(running[c]) if running[c] > 0 else ZERO, _money(-running[c]) if running[c] < 0 else ZERO, _money(running[c])]
                        else: cells += [_money(debit[c]), _money(credit[c]), _money(running[c])]
                    rows.append([display_date(row["iso_date"]), row["entry_number"], description] + ([row["ref"]] if show_ref else []) +
                                ([display_date(row["due"]) if row["due"] else ""] if by_due else []) + ([row["branch_name"]] if show_branch else []) +
                                ([row["department_code"], row["project_code"]] if show_dimensions else []) + cells)
                total_debit = {c: account["debit"][c] + (opening_debit[c] if carry else ZERO) for c in columns}
                total_credit = {c: account["credit"][c] + (opening_credit[c] if carry else ZERO) for c in columns}
                rows.append(["", "", "TOTAL / CLOSING BALANCE"] + [""] * (pad - 3) + money_cells(total_debit, total_credit)); totals.append(len(rows) - 1)
                sections.append({"heading": f"{account['code']} - {account['name']}   |   {heading_currency}", "headers": headers, "rows": rows, "total_rows": totals,
                                 "print_layout": "account_detail", "print_text_columns": pad, "print_account_code": account["code"],
                                 "print_currency_groups": [{"label": currency.split(" | ")[0] if c == "account" else c,
                                     "start": pad + index * 3, "count": 3}
                                     for index, c in enumerate(columns)]})
            continue
        budget_currency = currency.split(" | ")[0] if first == "account" else first
        budgets = {}
        if with_budget:
            budgets = {_digits(code): value for code, value in db.budget_for_period(budget_currency, date_from, date_to, options.get("department_id"), options.get("project_id")).items() if value}
            known = {_digits(a["code"]) for a in group}
            for code in budgets:
                if code in known: continue
                # A budget on a parent account (e.g. 713) covers every sub-account under it.
                group.append({"currency": currency, "code": code, "name": (_parent_name(db, code) or code) + "  (budget group)", "opening": {c: ZERO for c in columns},
                              "debit": {c: ZERO for c in columns}, "credit": {c: ZERO for c in columns}, "closing": {c: ZERO for c in columns}, "lines": [], "months": {}, "budget_group": True})
            group.sort(key=lambda a: a["name"].casefold() if by_description else (_key(a["code"]), 0 if a.get("budget_group") else 1))
        def natural(account):
            movement = account["debit"][columns[0]] - account["credit"][columns[0]]
            return -movement if _digits(account["code"])[:1] == "7" else movement
        def budget_values(account):
            code = _digits(account["code"])
            if account.get("budget_group"):
                return budgets.get(code, ZERO), sum((natural(m) for m in group if not m.get("budget_group") and _digits(m["code"]).startswith(code)), ZERO)
            if summary: return sum((v for k, v in budgets.items() if k.startswith(code)), ZERO), natural(account)
            return budgets.get(code, ZERO), natural(account)
        def budget_cells(members, blank_when_none=True, prefix=None):
            if not with_budget: return []
            if prefix is not None:
                budget = sum((v for k, v in budgets.items() if k.startswith(prefix)), ZERO)
                actual = sum((natural(m) for m in group if not m.get("budget_group") and _digits(m["code"]).startswith(prefix)), ZERO)
            else:
                pairs = [budget_values(m) for m in members]
                if blank_when_none and not any(b for b, _a in pairs) and not any(m.get("budget_group") for m in members): return ["", "", "", ""]
                budget = sum((b for b, _a in pairs), ZERO); actual = sum((a for _b, a in pairs), ZERO)
            variance = actual - budget
            return [_money(budget), _money(actual), _money(variance), f"{(actual / budget * 100):.1f}%" if budget else ""]
        # 2.9.103: each currency keeps its columns together - Opening, Debit, Credit (the period), Balance (closing) - so the
        # opening sits next to the currency it is in, and Debit / Credit no longer repeat the opening already shown.
        def tail(c): return label[c] if len(columns) > 1 or c != "account" else ""
        currency_headers = []
        for c in columns:
            if carry: currency_headers.append(f"Opening{tail(c)}")
            currency_headers += [f"Debit Balance{tail(c)}", f"Credit Balance{tail(c)}", f"Balance{tail(c)}"] if balance_format else \
                [f"Debit{tail(c)}" + (" (period)" if carry else ""), f"Credit{tail(c)}" + (" (period)" if carry else ""), f"Balance{tail(c)}"]
        headers = ["Account", "Account Name"] + currency_headers + \
                  ([f"Budget ({budget_currency})", "Actual (period)", "Variance", "Used %"] if with_budget else [])
        def currency_cells(opening, debit, credit, closings=None):
            """opening / debit / credit: {currency: amount}; closings: the closing balances of the members (debit / credit balance format)."""
            cells = []
            for c in columns:
                if carry: cells.append(_money(opening[c]) if opening is not None else "")
                closing = (opening[c] if opening is not None and carry else ZERO) + debit[c] - credit[c]
                if balance_format:
                    if closings is not None:
                        values = [m[c] for m in closings]
                        cells += [_money(sum((v for v in values if v > 0), ZERO)), _money(-sum((v for v in values if v < 0), ZERO)), _money(sum(values, ZERO))]
                    else: cells += [_money(closing) if closing > 0 else ZERO, _money(-closing) if closing < 0 else ZERO, _money(closing)]
                else: cells += [_money(debit[c]), _money(credit[c]), _money(closing)]
            return cells
        rows = []; totals = []; row_currencies = {}; usd_totals = {}
        chapter_levels = ([1] if chapters else []) + ([2] if sub_chapters else [])
        def balance_split(members):
            cells = []
            for c in columns:
                closings = [m["closing"][c] for m in members]
                cells += [_money(sum((v for v in closings if v > 0), ZERO)), _money(-sum((v for v in closings if v < 0), ZERO)), _money(sum(closings, ZERO))]
            return cells
        def sums(members):
            opening = {c: sum((m["opening"][c] for m in members), ZERO) for c in columns}
            debit = {c: sum((m["debit"][c] for m in members), ZERO) for c in columns}
            credit = {c: sum((m["credit"][c] for m in members), ZERO) for c in columns}
            return opening, debit, credit
        def record_usd_totals(members):
            if classic:
                closing = [member["closing"]["USD"] for member in members]
                usd_totals[len(rows)] = [_money(sum((max(value, ZERO) for value in closing), ZERO)),
                                         _money(sum((max(-value, ZERO) for value in closing), ZERO))]

        def subtotal_row(prefix, members):
            record_usd_totals(members)
            opening, debit, credit = sums(members)
            name = CLASS_NAMES.get(prefix, "") if len(prefix) == 1 else ""
            return [f"Total {prefix}", name] + currency_cells(opening, debit, credit, [m["closing"] for m in members]) + budget_cells(members, prefix=prefix)
        previous = None
        for index, account in enumerate(group):
            if monthly:
                for month, values in sorted(account["months"].items()):
                    rows.append([account["code"], f"{account['name']}  |  {month[5:]}-{month[:4]}"] + currency_cells(None, values["debit"], values["credit"]))
            if classic:
                native = {line["account_currency"] for line in account["lines"]}
                row_currencies[len(rows)] = next(iter(native)) if len(native) == 1 else "Mixed"
            rows.append([account["code"], account["name"]] + currency_cells(account["opening"], account["debit"], account["credit"]) + budget_cells([account]))
            if monthly: totals.append(len(rows) - 1)
            next_code = _digits(group[index + 1]["code"]) if index + 1 < len(group) and not by_description else None
            if account.get("memo"): continue  # Audit F-03: no chapter subtotal for the settlement memo line
            if next_code is not None and group[index + 1].get("memo"): next_code = None
            for level in sorted(chapter_levels, reverse=True):
                prefix = _digits(account["code"])[:level]
                if next_code is None or next_code[:level] != prefix:
                    members = [m for m in group if _digits(m["code"])[:level] == prefix]
                    rows.append(subtotal_row(prefix, members)); totals.append(len(rows) - 1)
        record_usd_totals(group)
        grand_opening, grand_debit, grand_credit = sums(group)
        rows.append(["GRAND TOTAL", f"{sum(1 for a in group if not a.get('budget_group') and not a.get('memo'))} account(s)"]
                    + currency_cells(grand_opening, grand_debit, grand_credit, [a["closing"] for a in group]) + (["", "", "", ""] if with_budget else []))
        totals.append(len(rows) - 1)
        if with_budget:
            filler = [""] * (len(headers) - 6)
            for prefix, title in (("6", "Budget total - expenses (class 6)"), ("7", "Budget total - revenues (class 7)")):
                if any(_digits(a["code"])[:1] == prefix for a in group): rows.append(["", title] + filler + budget_cells([], prefix=prefix)); totals.append(len(rows) - 1)
        per_currency = (1 if carry else 0) + 3
        sections.append({"heading": f"Trial balance - {heading_currency}", "headers": headers, "rows": rows, "total_rows": totals,
                         "print_layout": "account_summary", "print_text_columns": 2,
                         "print_currency_groups": [{"label": currency.split(" | ")[0] if c == "account" else c,
                             "start": 2 + index * per_currency, "count": per_currency}
                             for index, c in enumerate(columns)]})
    if not sections: sections = [{"heading": "No movements", "headers": ["Note"], "rows": [["No accounts match these options" + (
        ". The opening vouchers are not included: tick Include opening vouchers to see the balances of the year before." if _truthy(options.get("without_opening",
            False)) else "")]], "total_rows": []}]
    company = db.settings()
    if classic:
        for section in sections:
            if section.get("print_layout") == "account_summary":
                section["classic_trial"] = {
                    "currencies": [row_currencies.get(i, "") for i in range(len(section["rows"]))],
                    "usd_totals": [usd_totals.get(i) for i in range(len(section["rows"]))],
                    "company": company.get("company_name") or "-",
                    "address": company.get("company_address") or "",
                    "mof": company.get("company_mof") or "",
                    "from": display_date(date_from) if options.get("date_from") else "Beginning",
                    "to": display_date(date_to) if options.get("date_to") else "Today",
                    "date": display_date(options["print_date"]) if options.get("print_date") else datetime.now().strftime("%d-%m-%Y"),
                }
    title = ("Statement of Account" if options.get("statement") else "Detailed Accounts") if detailed else "Trial Balance (Balance des Comptes)"
    column_text = " / ".join("Account currency" if c == "account" else c for c in columns)
    meta = [f"Company: {company.get('company_name') or '-'}",
            f"Accounts: {options.get('account_from') or 'first'} to {options.get('account_to') or 'last'}   Currencies: {', '.join(options.get('currencies') or []) or 'All'}   Columns: {column_text}",
            f"Period: {display_date(date_from) if date_from != '0000-01-01' else 'beginning'} to {display_date(date_to) if date_to != '9999-12-31' else 'today'}"
            + ("   (with carried-forward opening balances)" if carry else ""),
            ("Without opening entries   " if _truthy(options.get("without_opening", False)) else "") + ("Without closing entries   " if _truthy(options.get("without_closing", False)) else "") +
            (f"Filters: {options['filter_text']}   " if options.get("filter_text") else "Department / project filter applied   " if options.get("department_id") or \
                options.get("project_id") or options.get("department_ids") or options.get("project_ids") else "") + \
                    f"Printed: {display_date(options.get('print_date')) if options.get('print_date') else datetime.now().strftime('%d-%m-%Y')}"]
    return {"title": title, "meta": meta, "sections": sections, "account_count": sum(1 for a in items if not a.get("memo"))}


def _parent_name(db, code):
    with db.connect() as connection:
        row = connection.execute("SELECT name_en FROM accounts WHERE code=?", (code,)).fetchone()
    return row["name_en"] if row else ""


def json_ready(value):
    if isinstance(value, Decimal):
        # 2.9.126: the screens need numbers. A float keeps every cent exactly up to about 8.8 trillion and every whole
        # amount (LBP) up to 9,000 trillion; an amount with cents beyond that is logged, never lost silently.
        number = float(value)
        if value.is_finite() and abs(value) >= Decimal("1000000000000"):
            try: lost = Decimal(repr(number)) != value
            except (ArithmeticError, ValueError): lost = True
            if lost:
                import logging
                logging.getLogger("saber.reports").warning("Amount %s exceeds exact report precision; shown as %r", value, number)
        return number
    if isinstance(value, list): return [json_ready(v) for v in value]
    if isinstance(value, dict): return {k: json_ready(v) for k, v in value.items()}
    return value
