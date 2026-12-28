"""2.9.157: the engine of Custom reports (version 2 layouts). Read only - nothing is written to the books.

A layout chooses what is reported (kind), the columns, the groups, the accounts, the filters, the period, the currency, the sorting,
subtotals and the comparison with the previous period or the same period of last year. Every figure is added from the posted journal
lines (or, for sales and purchases, from the posted invoices); totals are calculated here from all the lines, never from a page.
"""
from __future__ import annotations

import calendar
import re
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from database_common import iso_date

ZERO = Decimal(0)
LEDGER_KINDS = {"pnl": "Profit and loss", "movement": "Account movement", "balance": "Account balances"}
INVOICE_KINDS = {"sales": "Sales", "purchases": "Purchases"}
LEDGER_DIMENSIONS = ("account", "group", "party", "department", "project", "branch", "month", "quarter")
INVOICE_DIMENSIONS = ("date", "invoice", "party", "product", "description", "branch", "month", "quarter")
LEDGER_MEASURES = {"pnl": ("amount", "debit", "credit", "balance"), "movement": ("opening", "debit", "credit", "amount", "balance"),
                   "balance": ("debit", "credit", "balance")}
INVOICE_MEASURES = ("quantity", "subtotal", "vat", "total")
FILTERS = ("branch", "department", "project", "party", "product", "warehouse", "currency")
COMPARE = ("none", "previous_period", "previous_year")
DEFAULT_GROUPS = {"sales": ["date", "invoice", "party", "product", "description"], "purchases": ["date", "invoice", "party", "product", "description"]}
DEFAULT_COLUMNS = {"pnl": ["amount"], "movement": ["opening", "debit", "credit", "balance"], "balance": ["debit", "credit", "balance"]}
LABELS = {"account": "Account", "group": "Account group", "party": "Customer / Supplier", "department": "Department", "project": "Project",
          "branch": "Branch", "month": "Month", "quarter": "Quarter", "date": "Date", "invoice": "Invoice", "product": "Product",
          "description": "Description", "opening": "Opening balance", "debit": "Debit", "credit": "Credit", "balance": "Balance", "amount": "Amount",
          "quantity": "Quantity", "subtotal": "Subtotal", "vat": "VAT", "total": "Total"}
NONE = "(none)"
MAX_LINES = 200000


def dimensions_of(kind): return INVOICE_DIMENSIONS if kind in INVOICE_KINDS else LEDGER_DIMENSIONS
def measures_of(kind): return INVOICE_MEASURES if kind in INVOICE_KINDS else LEDGER_MEASURES[kind]
def default_groups(kind): return list(DEFAULT_GROUPS.get(kind, ["account"]))
def default_columns(kind): return list(DEFAULT_COLUMNS.get(kind, INVOICE_MEASURES))


# ---------------------------------------------------------------- the layout
def _chosen(definition, field, choices, default):
    values = definition.get(field) or list(default)
    if not isinstance(values, list) or any(v not in choices for v in values) or len(set(values)) != len(values):
        raise ValueError(f"Invalid {field} in the report layout")
    return list(values)


def validate(definition):
    allowed = {"version", "kind", "date_from", "date_to", "group_by", "columns", "currencies", "accounts", "filters", "sort_by", "descending",
               "compare", "subtotals"}
    if not isinstance(definition, dict) or set(definition) - allowed or definition.get("version") != 2:
        raise ValueError("Unsupported report layout")
    kind = definition.get("kind")
    if kind not in {**LEDGER_KINDS, **INVOICE_KINDS}: raise ValueError("Choose the type of report")
    if not definition.get("date_from") or not definition.get("date_to"): raise ValueError("Choose a date range")
    start, end = iso_date(definition["date_from"]), iso_date(definition["date_to"])
    if start > end: raise ValueError("Date From cannot be after Date To")
    if start[:4] != end[:4]: raise ValueError("Choose a range within the selected fiscal year")
    result = {"version": 2, "kind": kind, "date_from": start, "date_to": end}
    result["group_by"] = _chosen(definition, "group_by", dimensions_of(kind), default_groups(kind))
    result["columns"] = _chosen(definition, "columns", measures_of(kind), default_columns(kind))
    currencies = definition.get("currencies") or ["native"]
    if (not isinstance(currencies, list) or len(currencies) > 5 or any(not isinstance(c, str) or not re.fullmatch(r"[A-Z]{3}|native", c) for c in currencies)
            or len(set(currencies)) != len(currencies) or ("native" in currencies and len(currencies) != 1)):
        raise ValueError("Choose native currencies or up to five reporting currencies")
    result["currencies"] = list(currencies)
    accounts = definition.get("accounts") or []
    if not isinstance(accounts, list) or len(accounts) > 500 or any(not isinstance(a, str) or not re.fullmatch(r"\d[\d.]{0,11}(?:-\d[\d.]{0,11})?", a) for a in accounts):
        raise ValueError("Accounts: write numbers such as 6, 4111, 601-609 or 626340001, separated by commas")
    if accounts and kind in INVOICE_KINDS: raise ValueError("Sales and purchases are filtered by product and party, not by account")
    result["accounts"] = list(dict.fromkeys(accounts))
    filters = definition.get("filters") or {}
    if not isinstance(filters, dict) or set(filters) - set(FILTERS): raise ValueError("Unsupported report filters")
    result["filters"] = {}
    for key, value in filters.items():
        value = str(value or "").strip()
        if not value: continue
        if key not in ("product", "currency") and not value.isdigit(): raise ValueError(f"Invalid {key}")
        if len(value) > 120: raise ValueError("Filter value is too long")
        if key in ("product", "warehouse") and kind not in INVOICE_KINDS: raise ValueError(f"The {key} filter is for sales and purchases")
        if key in ("department", "project") and kind in INVOICE_KINDS: raise ValueError(f"The {key} filter is for the account reports")
        result["filters"][key] = value
    result["compare"] = definition.get("compare") or "none"
    if result["compare"] not in COMPARE: raise ValueError("Choose what to compare with")
    result["sort_by"] = definition.get("sort_by") or ""
    sortable = {*result["group_by"], *result["columns"], ""} | ({"change"} if result["compare"] != "none" else set())
    if result["sort_by"] not in sortable: raise ValueError("Sort by one of the groups or columns of this report")
    result["descending"] = bool(definition.get("descending")); result["subtotals"] = bool(definition.get("subtotals"))
    return result


# ---------------------------------------------------------------- the periods
def _shift_months(day, months):
    index = day.year * 12 + day.month - 1 + months; year, month = divmod(index, 12)
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def _whole_months(start, end):
    if start.day != 1 or end.day != calendar.monthrange(end.year, end.month)[1]: return 0
    return (end.year - start.year) * 12 + end.month - start.month + 1


def previous_range(start, end, compare):
    """(from, to, forward): the range compared with, and the function that places one of its days in the current range."""
    first, last = date.fromisoformat(start), date.fromisoformat(end); months = _whole_months(first, last)
    if compare == "previous_year": months = 12
    if months:
        before = _shift_months(first, -months); after = _shift_months(last, -months)
        if last.day == calendar.monthrange(last.year, last.month)[1]: after = after.replace(day=calendar.monthrange(after.year, after.month)[1])
        return before.isoformat(), after.isoformat(), lambda day: _shift_months(date.fromisoformat(day), months).isoformat()
    days = (last - first).days + 1
    return ((first - timedelta(days=days)).isoformat(), (first - timedelta(days=1)).isoformat(),
            lambda day: (date.fromisoformat(day) + timedelta(days=days)).isoformat())


# ---------------------------------------------------------------- the lines
def _digits(code): return re.sub(r"\D", "", str(code))


def account_wanted(code, accounts):
    """'6' = every account starting with 6; '601-609' = from 601 up to and including every account starting with 609."""
    if not accounts: return True
    code = _digits(code)
    for wanted in accounts:
        low, _dash, high = wanted.partition("-"); low, high = _digits(low), _digits(high)
        if not high and code.startswith(low): return True
        if high and low <= code and (code < high or code.startswith(high)): return True
    return False


def _parties(connection):
    return {r[0]: (r[1], r[2] or "") for r in connection.execute("""SELECT j.id,COALESCE(j.party_id,i.party_id),p.name FROM journal_lines j
        JOIN journal_entries e ON e.id=j.entry_id LEFT JOIN invoices i ON i.id=e.source_id AND e.source_type IN ('invoice','invoice_void')
        LEFT JOIN parties p ON p.id=COALESCE(j.party_id,i.party_id)""")}


def _ledger_lines(db, layout, start, end):
    """The posted lines of one range: [{dimensions, currency, line type, values by measure}]."""
    from ledger_reports import _load_lines
    kind, filters = layout["kind"], layout["filters"]; found = []
    with db.connect() as connection: parties = _parties(connection)
    for target in layout["currencies"]:
        options = {"date_to": end, "posting_status": "posted", "first_column": "account" if target == "native" else target, "second_column": "none"}
        for key in ("branch", "department", "project"):
            if filters.get(key): options[f"{key}_id"] = filters[key]
        if kind == "pnl": options.update(date_from=start, without_opening=True, without_closing=True, exclude_closing=True)
        if kind == "movement": options.update(without_closing=True, exclude_closing=True)
        lines = _load_lines(db, options)
        if len(lines) > MAX_LINES: raise ValueError("The report exceeds its line limit; choose a shorter period")
        inside = None
        if kind == "movement":
            inside = {r["id"] for r in _load_lines(db, {**options, "date_from": start, "without_opening": True})}
        for row in lines:
            code, side = str(row["code"]), row["account_type"]; first = _digits(code)[:1]
            if kind == "pnl" and (side not in ("income", "expense") or first not in ("6", "7")): continue
            if kind == "balance" and first not in ("1", "2", "3", "4", "5"): continue
            if not account_wanted(code, layout["accounts"]): continue
            party_id, party = parties.get(row["id"], (None, ""))
            if filters.get("party") and str(party_id or "") != filters["party"]: continue
            currency = row["account_currency"] if target == "native" else target
            if filters.get("currency") and row["account_currency"] != filters["currency"]: continue
            value = row["signed"].get("account" if target == "native" else target)
            if value is None or not Decimal(str(value)).is_finite():
                raise ValueError(f"No {currency} rate for entry {row['entry_number']}: enter the exchange rate, the report would be wrong without it")
            value = Decimal(str(value)); opening = inside is not None and row["id"] not in inside
            moved = ZERO if opening else value
            found.append({"day": row["iso_date"], "currency": currency, "side": side if kind == "pnl" else "", "id": row["id"],
                          "values": {"opening": value if opening else ZERO, "debit": max(moved, ZERO), "credit": max(-moved, ZERO), "balance": value,
                                     "amount": moved},
                          "dims": {"account": code, "group": _digits(code)[:2], "party": party or NONE,
                                   "department": " ".join(x for x in (row.get("department_code"), row.get("department_name")) if x) or NONE,
                                   "project": " ".join(x for x in (row.get("project_code"), row.get("project_name")) if x) or NONE,
                                   "branch": row.get("branch_name") or NONE}})
    return found


def _invoice_lines(db, layout, start, end):
    """The lines of the posted invoices. What the lines do not hold (an invoice entered without lines, an invoice discount, a rounding) is one
    more row, so the total is the total of the invoices; it is left out when a product or a warehouse is chosen."""
    kind, filters = layout["kind"], layout["filters"]
    conditions = ["i.status='posted'", "i.kind=?", "COALESCE(i.source_file,'')<>'Opening balances'"]; values = ["sale" if kind == "sales" else "purchase"]
    for key, column in (("party", "i.party_id"), ("branch", "i.branch_id"), ("currency", "i.currency")):
        if filters.get(key): conditions.append(f"{column}=?"); values.append(int(filters[key]) if key != "currency" else filters[key])
    where = " AND ".join(conditions)
    with db.connect() as connection:
        heads = [dict(r) for r in connection.execute(f"""SELECT i.id,i.invoice_number,i.invoice_date,i.currency,i.subtotal,i.vat,i.total,i.doc_subtype,
            COALESCE(p.name,'') party,COALESCE(b.name,'Head Office') branch FROM invoices i LEFT JOIN parties p ON p.id=i.party_id
            LEFT JOIN branches b ON b.id=i.branch_id WHERE {where}""", values)]
        items = {}
        for r in connection.execute(f"""SELECT l.* FROM invoice_items l JOIN invoices i ON i.id=l.invoice_id WHERE {where} ORDER BY l.id""", values):
            items.setdefault(r["invoice_id"], []).append(dict(r))
        stocked = None
        if filters.get("warehouse"):
            stocked = {r[0] for r in connection.execute("SELECT DISTINCT invoice_item_id FROM stock_movements WHERE warehouse_id=?", (int(filters["warehouse"]),))}
    found = []; number = lambda v: Decimal(str(v or 0))
    for head in heads:
        day = iso_date(head["invoice_date"])
        if not start <= day <= end: continue
        sign = -1 if head["doc_subtype"] == "credit_note" else 1; rows = []; left = {k: number(head[k]) for k in ("subtotal", "vat", "total")}
        for item in items.get(head["id"], []):
            for key in left: left[key] -= number(item[key])
            if filters.get("product") and (item.get("item_code") or "") != filters["product"]: continue
            if stocked is not None and item["id"] not in stocked: continue
            rows.append((item["id"], item.get("item_code") or "", item["description"], [number(item[k]) for k in INVOICE_MEASURES]))
        if not filters.get("product") and stocked is None and any(abs(v) >= Decimal("0.005") for v in left.values()):
            rows.append((0, "", "(discount / rounding of the invoice)" if items.get(head["id"]) else "(invoice without lines)", [ZERO, *left.values()]))
        for item_id, code, description, amounts in rows:
            for target in layout["currencies"]:
                currency = head["currency"] if target == "native" else target
                money = [amounts[0], *(db._converted_amount(v, head["currency"], currency, day) for v in amounts[1:])]
                found.append({"day": day, "currency": currency, "side": "", "id": (head["id"], item_id), "values": dict(zip(INVOICE_MEASURES, (v * sign for v in money))),
                              "dims": {"date": day, "invoice": head["invoice_number"], "party": head["party"] or NONE, "product": code or NONE,
                                       "description": description, "branch": head["branch"]}})
    return found


def _lines(database, layout, start, end, previous_books):
    """The lines of a range, from the books of every year it touches. Raises LookupError when a year has no books."""
    read = _invoice_lines if layout["kind"] in INVOICE_KINDS else _ledger_lines
    current = int(layout["date_from"][:4]); years = range(int(start[:4]), int(end[:4]) + 1); found = []
    if layout["kind"] not in ("pnl", *INVOICE_KINDS) and len(years) > 1:
        raise LookupError("the previous period is in two fiscal years")
    for year in years:
        books = database if year == current else previous_books(year) if previous_books else None
        if books is None: raise LookupError(f"the books of {year} are not in the program")
        found += read(books, layout, max(start, f"{year}-01-01"), min(end, f"{year}-12-31"))
    return found


# ---------------------------------------------------------------- the report
def round_cell(value): return value if value == "" else Decimal(value).quantize(Decimal("0.01"), ROUND_HALF_UP) + 0


def _bucket(): return {"sums": {}, "income": ZERO, "expense": ZERO, "ids": []}


def _add(bucket, line):
    for key, value in line["values"].items(): bucket["sums"][key] = bucket["sums"].get(key, ZERO) + value
    if line["side"]: bucket[line["side"]] += line["values"]["amount"] * (-1 if line["side"] == "income" else 1)


def _value(bucket, column, net, kind):
    if bucket is None: return ZERO
    if kind == "pnl" and column == "amount": return bucket["income"] - bucket["expense"] if net else bucket["income"] + bucket["expense"]
    return bucket["sums"].get(column, ZERO)


def _dims(line, day):
    return {**line["dims"], "month": day[:7], "quarter": f"{day[:4]} Q{(int(day[5:7]) + 2) // 3}", **({"date": day} if "date" in line["dims"] else {})}


def build(database, definition, *, limit=500, offset=0, previous_books=None, everything=False):
    """The report: headers, rows (one page, or everything), what each row is, the totals and the notes."""
    layout = validate(definition); kind = layout["kind"]; groups = layout["group_by"]; limit, offset = int(limit), int(offset)
    if not 1 <= limit <= 5000 or offset < 0: raise ValueError("Invalid page size")
    known = set(database.currency_codes())
    for currency in layout["currencies"]:
        if currency != "native" and currency not in known: raise ValueError(f"Unknown reporting currency: {currency}")
    now, before, notes = {}, {}, []
    current = _lines(database, layout, layout["date_from"], layout["date_to"], previous_books)
    for line in current:
        dims = _dims(line, line["day"]); key = (line["currency"], tuple(dims[g] for g in groups)); bucket = now.setdefault(key, _bucket())
        _add(bucket, line); bucket["ids"].append(line["id"])
    compared = layout["compare"] != "none"; previous_dates = None
    if compared:
        start, end, forward = previous_range(layout["date_from"], layout["date_to"], layout["compare"]); previous_dates = (start, end)
        shown = " - ".join(f"{d[8:]}-{d[5:7]}-{d[:4]}" for d in (start, end))
        try: earlier = _lines(database, layout, start, end, previous_books)
        except LookupError as exc: earlier, before = [], None; notes.append(f"Previous period {shown}: not available, {exc} (left empty, it is not zero)")
        else: notes.append(f"Compared with {shown}")
        for line in earlier:
            dims = _dims(line, forward(line["day"])); _add(before.setdefault((line["currency"], tuple(dims[g] for g in groups)), _bucket()), line)
    names = {}
    with database.connect() as connection:
        for r in connection.execute("SELECT code,name_en FROM accounts"): names[str(r[0])] = r[1] or ""
    group_names = {code: name for code, name in names.items() if len(_digits(code)) == 2}
    keys = sorted({*now, *(before or {})}); everything_in = [*now.values(), *(before or {}).values()]
    two_sides = any(b["income"] for b in everything_in) and any(b["expense"] for b in everything_in)
    line_net = two_sides and not {"account", "group"} & set(groups)
    columns = layout["columns"]; last = columns[-1]

    def figures(bucket, old, net):
        row = []
        for column in columns:
            row.append(_value(bucket, column, net, kind))
            if compared and column != "opening": row.append("" if before is None else _value(old, column, net, kind))
        if compared:
            if before is None: return [*(round_cell(v) for v in row), "", ""]
            present, past = _value(bucket, last, net, kind), _value(old, last, net, kind)
            row += [round_cell(present) - round_cell(past), "" if not past else ((present - past) / abs(past) * 100).quantize(Decimal("0.1"))]
        return [round_cell(value) for value in row]

    def merged(selection, source):
        result = _bucket()
        for key in selection:
            part = (source or {}).get(key)
            if not part: continue
            for name, value in part["sums"].items(): result["sums"][name] = result["sums"].get(name, ZERO) + value
            result["income"] += part["income"]; result["expense"] += part["expense"]
        return result

    def order(key):
        if layout["sort_by"] in groups: return key[1][groups.index(layout["sort_by"])]
        if layout["sort_by"] == "change": return _value(now.get(key), last, line_net, kind) - _value((before or {}).get(key), last, line_net, kind)
        return _value(now.get(key), layout["sort_by"], line_net, kind)
    if layout["sort_by"]: keys.sort(key=order, reverse=layout["descending"])
    keys.sort(key=lambda key: key[0])  # each currency apart; the order chosen is kept inside it
    subtotals = layout["subtotals"] and len(groups) > 1
    if subtotals:  # the groups stay together, in the order in which the sorting met them
        met = {}; [met.setdefault((key[0], key[1][0]), len(met)) for key in keys]; keys.sort(key=lambda key: met[(key[0], key[1][0])])

    def cells(values):
        shown = []
        for dimension, value in zip(groups, values):
            shown.append(value)
            if dimension == "account": shown.append(names.get(value, ""))
            if dimension == "group": shown.append(group_names.get(value, ""))
        return shown
    width = len(cells(["" for _ in groups]))
    rows, kinds, records = [], [], []
    def summary(selection, label, currency, mark):
        net = two_sides and (mark == "total" or groups[0] not in ("account", "group"))  # one account is income or expense, never both
        rows.append([label, *[""] * (width - 1), currency, *figures(merged(selection, now), merged(selection, before), net)]); kinds.append(mark)
        records.append(None)
    totals = {}
    for index, key in enumerate(keys):
        currency, values = key; bucket = now.get(key)
        rows.append([*cells(values), currency, *figures(bucket, (before or {}).get(key), line_net)]); kinds.append("line")
        records.append({"dimensions": list(values), "currency": currency, "ledger_line_ids": bucket["ids"] if bucket else []})
        following = keys[index + 1] if index + 1 < len(keys) else None
        if subtotals and (following is None or (following[0], following[1][0]) != (currency, values[0])):
            summary([k for k in keys if k[0] == currency and k[1][0] == values[0]], f"Total - {cells(values)[0]}", currency, "subtotal")
        if following is None or following[0] != currency:
            selection = [k for k in keys if k[0] == currency]
            summary(selection, "NET RESULT (income - expenses)" if two_sides else "TOTAL", currency, "total")
            totals[currency] = _value(merged(selection, now), "total" if kind in INVOICE_KINDS else last, two_sides, kind)
    headers = []
    for dimension in groups: headers += [LABELS[dimension], *(["Account name"] if dimension in ("account", "group") else [])]
    if kind == "purchases" or kind == "sales": headers = [("Customer" if kind == "sales" else "Supplier") if h == LABELS["party"] else h for h in headers]
    headers.append("Currency")
    for column in columns:
        label = "Net (income - expenses)" if column == "amount" and line_net else LABELS[column]
        headers += [label, *([f"{label} - previous"] if compared and column != "opening" else [])]
    if compared: headers += [f"Change in {LABELS[last].lower()}", "Change %"]
    end_of_page = len(rows) if everything else min(len(rows), offset + limit); offset = 0 if everything else offset
    source = "posted invoices, net of credit notes" if kind in INVOICE_KINDS else "posted journal lines"
    notes.insert(0, f"{len(current)} {source}, {layout['date_from'][8:]}-{layout['date_from'][5:7]}-{layout['date_from'][:4]} to "
                    f"{layout['date_to'][8:]}-{layout['date_to'][5:7]}-{layout['date_to'][:4]}")
    if kind == "balance": notes.insert(1, "balances at the last day, opening entries included")
    if kind in INVOICE_KINDS: notes.append("sales or purchases entered by a voucher are in the account reports, not here")
    return {"title": {**LEDGER_KINDS, **INVOICE_KINDS}[kind], "headers": headers, "rows": rows[offset:end_of_page], "row_kinds": kinds[offset:end_of_page],
            "records": records[offset:end_of_page], "number_columns": len(headers) - width - 1, "totals": totals, "totals_scope": "complete",
            "definition": layout, "previous_dates": previous_dates, "has_more": end_of_page < len(rows), "offset": offset, "next_offset": end_of_page,
            "source_line_count": len(current), "note": "; ".join(notes)}
