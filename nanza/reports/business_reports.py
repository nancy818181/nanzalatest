"""Business reports: receivables / payables ageing, item sales by client, 3D sales analysis, top clients / suppliers."""
from __future__ import annotations

import calendar
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from database import display_date, iso_date
from settlements import posted_payment_sql, settlement_amount, invoice_kind

ZERO = Decimal("0")
BUCKETS = (30, 60, 90, 180)


def _d(value):
    try: return Decimal(str(value if value not in (None, "") else 0))
    except (InvalidOperation, TypeError, ValueError): return ZERO


def _money(value):
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _period(options):
    year = datetime.now().year
    start = iso_date(options["date_from"]) if options.get("date_from") else f"{year}-01-01"
    end = iso_date(options["date_to"]) if options.get("date_to") else f"{year}-12-31"
    if start > end: raise ValueError("Date From cannot be after Date To")
    return start, end


class _Converter:
    """Amounts in one basis currency (USD or LBP) at the rate of each document date, or kept in their own currency."""
    def __init__(self, db, basis):
        self.db = db; self.basis = (basis or "USD").upper()
    def __call__(self, amount, currency, day):
        if self.basis == currency: return _d(amount)
        return self.db._converted_amount(_d(amount), currency, self.basis, day)


def _documents(db, kind, start, end, options, lines=True):
    """The posted documents of a kind in the period; lines=False (totals only) does not read the invoice lines (2.9.120)."""
    statuses = ("posted", "review") if options.get("include_review") else ("posted",)
    only = str(options.get("only_currency") or "").upper()
    marks = ",".join("?" for _ in statuses)
    with db.connect() as connection:
        invoices = [dict(r) for r in connection.execute("""SELECT i.*,p.name party_name,p.account_number,p.tax_number party_vat_number,p.mof_number party_mof_number FROM invoices i LEFT JOIN parties p ON p.id=i.party_id
            WHERE i.kind=? AND i.status IN (""" + marks + ")", (kind, *statuses))]
        items = {}
        for row in (connection.execute("SELECT x.* FROM invoice_items x JOIN invoices i ON i.id=x.invoice_id WHERE i.kind=? ORDER BY x.id", (kind,))
                    if lines else ()):  # 2.9.91: only this kind
            items.setdefault(row["invoice_id"], []).append(dict(row))
        catalogue = ({r["sku"]: dict(r) for r in connection.execute("SELECT * FROM inventory_items")}
                     if lines and _has_table(connection, "inventory_items") else {})
    result = []
    for invoice in invoices:
        try: day = iso_date(invoice["invoice_date"])
        except ValueError: continue
        if not start <= day <= end or invoice["status"] not in statuses or (only and invoice["currency"] != only): continue
        invoice["iso_date"] = day; invoice["sign"] = -1 if invoice.get("doc_subtype") == "credit_note" else 1
        invoice["lines"] = items.get(invoice["id"], []); invoice["catalogue"] = catalogue
        result.append(invoice)
    return result


def _has_table(connection, name):
    return bool(connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


# ---------------------------------------------------------------- receivables / payables ageing
def ageing(db, options):
    """Open invoices of each customer (receivables) or supplier (payables) by days overdue at a date."""
    kind = "sale" if options.get("side", "receivables") == "receivables" else "purchase"
    as_of = iso_date(options["date_to"]) if options.get("date_to") else datetime.now().strftime("%Y-%m-%d")
    try: limits = tuple(sorted({int(v) for v in str(options.get("buckets") or "").replace(" ", "").split(",") if v})) or BUCKETS
    except ValueError: raise ValueError("Buckets must be days separated by commas, for example 30,60,90,180")
    labels = ["Not due"] + [f"{a + 1}-{b} days" for a, b in zip((0,) + limits[:-1], limits)] + [f"Over {limits[-1]} days"]
    convert = _Converter(db, options.get("basis") or "USD"); basis = convert.basis; as_of_date = datetime.strptime(as_of, "%Y-%m-%d")
    with db.connect() as connection:
        invoices = [dict(r) for r in connection.execute(f"""SELECT i.id,i.invoice_number,i.invoice_date,i.due_date,i.currency,i.doc_subtype,i.party_id,p.name party_name,p.account_number,p.due_days,
            CAST(i.total AS REAL) total,CAST(COALESCE(i.amount_paid,'0') AS REAL) paid,
            (SELECT COALESCE(DSUM(a.amount),0) FROM payment_allocations a JOIN payments x ON x.id=a.payment_id WHERE a.invoice_id=i.id AND
             (CASE WHEN x.payment_date GLOB '??-??-????' THEN substr(x.payment_date,7,4)||'-'||substr(x.payment_date,4,2)||'-'||substr(x.payment_date,1,2) ELSE x.payment_date END)<=?
             AND {posted_payment_sql(as_of=as_of)}) allocated
            FROM invoices i LEFT JOIN parties p ON p.id=i.party_id WHERE i.kind=? AND i.status='posted'""", (as_of, kind))]
        payment_kind = "customer_receipt" if kind == "sale" else "supplier_payment"
        payments = [dict(r) for r in connection.execute(f"""SELECT x.id,x.party_id,x.kind,x.currency,x.payment_date,x.payment_number,x.amount,x.exchange_difference,x.party_account,
            p.name party_name,p.kind party_kind,p.account_number,
            (SELECT COALESCE(DSUM(a.amount),0) FROM payment_allocations a JOIN invoices allocated_invoice ON allocated_invoice.id=a.invoice_id
             WHERE a.payment_id=x.id AND allocated_invoice.status='posted' AND
             (CASE WHEN allocated_invoice.invoice_date GLOB '??-??-????' THEN substr(allocated_invoice.invoice_date,7,4)||'-'||substr(allocated_invoice.invoice_date,4,2)||'-'||substr(allocated_invoice.invoice_date,1,2) ELSE allocated_invoice.invoice_date END)<=?) allocated
            FROM payments x LEFT JOIN parties p ON p.id=x.party_id WHERE x.kind IN ('customer_receipt','supplier_payment') AND {posted_payment_sql(as_of=as_of)}""",(as_of,))]
    parties = {}
    for inv in invoices:
        try: day = iso_date(inv["invoice_date"])
        except ValueError: continue
        if day > as_of: continue
        sign = -1 if inv.get("doc_subtype") == "credit_note" else 1
        open_amount = sign * (_d(inv["total"]) - _d(inv["paid"]) - _d(inv["allocated"]))
        if abs(open_amount) < Decimal("0.01"): continue
        try: due = iso_date(inv["due_date"]) if inv.get("due_date") else (datetime.strptime(day, "%Y-%m-%d") + timedelta(days=inv.get("due_days") or 0)).strftime("%Y-%m-%d")
        except ValueError: due = day
        days = (as_of_date - datetime.fromisoformat(due)).days
        index = 0 if days <= 0 else next((i + 1 for i, limit in enumerate(limits) if days <= limit), len(limits) + 1)
        value = convert(open_amount, inv["currency"], day)
        party = parties.setdefault(inv["party_id"], {"name": inv["party_name"] or "-", "account": inv.get("account_number") or "",
                "buckets": [ZERO] * len(labels), "unallocated": ZERO, "invoices": [], "due_by": ZERO})
        party["buckets"][index] += value
        if days >= 0: party["due_by"] += value
        line = [inv["invoice_number"], display_date(day), display_date(due), inv["currency"], _money(open_amount), max(days, 0), labels[index], _money(value)]
        party["invoices"].append(line)
        party.setdefault("open", []).append({"due": due, "number": str(inv["invoice_number"]), "index": index, "days": days, "value": value,
                                              "amount": open_amount, "line": line})
    unallocated_detail=[]
    advance_vat=db.unapplied_advance_vat(as_of)
    for pay in payments:
        try: day = iso_date(pay["payment_date"])
        except ValueError: continue
        free = settlement_amount(pay) - _d(pay["allocated"]) - advance_vat.get(pay['id'],ZERO)
        if day > as_of or abs(free) < Decimal("0.005"): continue
        if invoice_kind(pay) != kind: continue
        signed_free=free*(1 if pay['kind']==payment_kind else -1)
        unallocated_detail.append([pay['party_name'] or '-',pay['account_number'] or '',pay['payment_number'],display_date(day),pay['currency'],
            _money(settlement_amount(pay)),_money(_d(pay['allocated'])),_money(signed_free),_money(convert(signed_free,pay['currency'],day))])
        party = parties.setdefault(pay["party_id"], {"name": pay["party_name"] or "-", "account": pay.get("account_number") or "",
                                                     "buckets": [ZERO] * len(labels), "unallocated": ZERO, "invoices": [], "due_by": ZERO})
        party["unallocated"] += convert(free, pay["currency"], day) * (1 if pay["kind"] == payment_kind else -1)
    # 2.9.132 (owner decision): receipts / payments not allocated to an invoice settle the oldest open invoices first (FIFO,
    # by due date), so the ageing shows what is really overdue; what is left stays under "Unallocated". The net balance of
    # each party is unchanged. options["fifo"] = False keeps the earlier presentation (gross ageing less unallocated).
    fifo = options.get("fifo", True) not in (False, "0", "false", "no")
    if fifo:
        for party in parties.values():
            credit = party["unallocated"]
            for item in sorted(party.get("open", []), key=lambda x: (x["due"], x["number"])):
                if credit <= 0: break
                if item["value"] <= 0: continue
                used = min(credit, item["value"]); credit -= used
                share = (item["value"] - used) / item["value"]
                item["value"] -= used; party["buckets"][item["index"]] -= used
                if item["days"] >= 0: party["due_by"] -= used
                item["line"][4] = _money(item["amount"] * share); item["line"][7] = _money(item["value"])
            party["unallocated"] = credit
            party["invoices"] = [l for l in party["invoices"] if abs(_d(l[7])) >= Decimal("0.01")]
    rows = []; totals = [ZERO] * len(labels); total_unallocated = ZERO
    for party in sorted(parties.values(), key=lambda p: -sum(p["buckets"], ZERO)):
        gross = sum(party["buckets"], ZERO); net = gross - party["unallocated"]; overdue = sum(party["buckets"][1:], ZERO)
        rows.append([party["name"], party["account"]] + [_money(v) for v in party["buckets"]] + [_money(gross), _money(party["unallocated"]), _money(net),
                    f"{(overdue / gross * 100):.0f}%" if gross > 0 else ""])
        totals = [a + b for a, b in zip(totals, party["buckets"])]; total_unallocated += party["unallocated"]
    grand = sum(totals, ZERO)
    rows.append(["TOTAL", f"{len(parties)} " + ("customer(s)" if kind == "sale" else "supplier(s)")] + [_money(v) for v in totals] +
                [_money(grand), _money(total_unallocated), _money(grand - total_unallocated), f"{(sum(totals[1:], ZERO) / grand * 100):.0f}%" if grand > 0 else ""])
    summary = [[label, _money(value), f"{(value / grand * 100):.1f}%" if grand else "0.0%"] for label, value in zip(labels, totals)]
    summary += [["TOTAL OPEN", _money(grand), "100.0%" if grand else "0.0%"], ["Less: receipts / payments not allocated", _money(total_unallocated), ""],
            ["NET BALANCE", _money(grand - total_unallocated), ""]]
    due_by = sum((party["due_by"] for party in parties.values()), ZERO)
    summary.append([f"Due by {display_date(as_of)}", _money(max(ZERO, due_by - total_unallocated)), "After unallocated receipts / payments"])
    who = "Customer" if kind == "sale" else "Supplier"
    sections = [{"heading": "Ageing summary", "headers": ["Age", f"Amount ({basis})", "% of open"], "rows": summary, "total_rows": [len(labels), len(labels) + 2]},
                {"heading": f"{'Receivables' if kind == 'sale' else 'Payables'} ageing by {who.lower()} at {display_date(as_of)} (days after the due date)",
                 "headers": [who, "Account"] + labels + ["Total Open", "Unallocated", "Net Due", "% Overdue"], "rows": rows, "total_rows": [len(rows) - 1]}]
    if options.get("detail", True):
        detail = []
        for party in sorted(parties.values(), key=lambda p: p["name"]):
            detail += [[party["name"]] + line for line in sorted(party["invoices"], key=lambda l: l[2])]
        sections.append({"heading": "Open documents", "headers": [who, "Document", "Date", "Due Date", "Currency", "Open Amount", "Days Overdue", "Bucket", f"Open ({basis})"],
                         "rows": detail or [["No open documents"] + [""] * 8], "total_rows": []})
    outlook = []
    for party in sorted(parties.values(), key=lambda p: p["name"]):
        outstanding = max(ZERO, party["due_by"] - party["unallocated"])
        outlook.append([party["name"], party["account"], _money(party["due_by"]), _money(party["unallocated"]), _money(outstanding)])
    outlook.append(["TOTAL", "", _money(due_by), _money(total_unallocated), _money(max(ZERO, due_by - total_unallocated))])
    sections.append({"heading": f"Expected {'collection' if kind == 'sale' else 'payment'} due by {display_date(as_of)} (based on recorded open invoices)",
                     "headers": [who, "Account", f"Invoice balance due by date ({basis})", "Unallocated", f"Expected due ({basis})"],
                     "rows": outlook, "total_rows": [len(outlook) - 1]})
    if options.get('detail',True):
        # Keep the existing expected-due summary last for report consumers.
        sections.insert(len(sections)-1,{'heading':'Unallocated receipts / payments (recorded allocations, before FIFO presentation)',
            'headers':[who,'Account','Receipt / Payment','Date','Currency','Settlement','Allocated by date','Unallocated',f'Unallocated ({basis})'],
            'rows':unallocated_detail or [['No unallocated receipts / payments']+['']*8],'total_rows':[]})
    company = db.settings()
    meta = [f"Company: {company.get('company_name') or '-'}   Amounts in {basis} (converted at each document date)", f"Situation at {display_date(as_of)}"]
    if fifo: meta.append("Receipts / payments not allocated to an invoice are applied to the oldest open invoices first (FIFO, by due date).")
    return {"title": "Receivables Ageing" if kind == "sale" else "Payables Ageing", "meta": meta, "sections": sections}


# ---------------------------------------------------------------- item sales by client / by item
def _line_values(invoice, line, convert):
    qty = _d(line.get("quantity")) * invoice["sign"]; ht = _d(line.get("subtotal")) * invoice["sign"]; vat = _d(line.get("vat")) * invoice["sign"]
    return qty, convert(ht, invoice["currency"], invoice["iso_date"]), convert(vat, invoice["currency"], invoice["iso_date"])


def _item_key(invoice, line):
    code = line.get("item_code") or ""
    item = invoice["catalogue"].get(code) if code else None
    return code or "-", (item["name"] if item else line.get("description") or "-"), (item.get("category") if item else "") or "(no category)", line.get("unit") or (item["unit"] if item else "")


def item_sales(db, options):
    """Quantities and amounts sold, by client then item (or by item then client)."""
    start, end = _period(options); convert = _Converter(db, options.get("basis")); basis = convert.basis
    by = options.get("group_by", "client"); data = {}
    for invoice in _documents(db, "sale", start, end, options):
        for line in invoice["lines"]:
            code, name, category, unit = _item_key(invoice, line); qty, ht, vat = _line_values(invoice, line, convert)
            outer, inner = ((invoice["party_name"] or "-", (code, name, unit)) if by == "client" else ((code, name, unit), invoice["party_name"] or "-"))
            cell = data.setdefault(outer, {}).setdefault(inner, [ZERO, ZERO, ZERO, 0]); cell[0] += qty; cell[1] += ht; cell[2] += vat; cell[3] += 1
    sections = []; grand = [ZERO, ZERO, ZERO]
    for outer in sorted(data, key=lambda k: -sum((v[1] for v in data[k].values()), ZERO)):
        rows = []; sub = [ZERO, ZERO, ZERO]
        for inner, (qty, ht, vat, count) in sorted(data[outer].items(), key=lambda pair: -pair[1][1]):
            label = [inner[0], inner[1], inner[2]] if by == "client" else [inner]
            rows.append(label + [qty.quantize(Decimal("0.001")), _money(ht / qty) if qty else "", _money(ht), _money(vat), _money(ht + vat), count])
            sub = [sub[0] + qty, sub[1] + ht, sub[2] + vat]
        width = 3 if by == "client" else 1
        rows.append(["TOTAL"] + [""] * (width - 1) + [sub[0].quantize(Decimal("0.001")), "", _money(sub[1]), _money(sub[2]), _money(sub[1] + sub[2]), ""])
        grand = [a + b for a, b in zip(grand, sub)]
        heading = f"Client: {outer}" if by == "client" else f"Item: {outer[0]} - {outer[1]}" + (f" ({outer[2]})" if outer[2] else "")
        headers = (["Item Code", "Item", "Unit"] if by == "client" else ["Client"]) + ["Quantity", "Avg Price HT", f"Sales HT ({basis})", "VAT", "TTC", "Lines"]
        sections.append({"heading": heading, "headers": headers, "rows": rows, "total_rows": [len(rows) - 1]})
    sections.insert(0, {"heading": "Totals", "headers": ["", f"Sales HT ({basis})", "VAT", "TTC"],
                        "rows": [[f"{len(data)} {'client(s)' if by == 'client' else 'item(s)'}", _money(grand[1]), _money(grand[2]), _money(grand[1] + grand[2])]], "total_rows": [0]})
    company = db.settings()
    meta = [f"Company: {company.get('company_name') or '-'}   Amounts in {basis}   Credit notes deducted", f"Period: {display_date(start)} to {display_date(end)}"]
    return {"title": "Item Sales by Client" if by == "client" else "Client Quantities by Item", "meta": meta, "sections": sections}


# ---------------------------------------------------------------- 3D sales analysis (rows x columns x measure)
def sales_analysis(db, options):
    """Pivot of sales: rows = client / item / category, columns = month / quarter / client, measure = quantity / HT / VAT / TTC."""
    start, end = _period(options); convert = _Converter(db, options.get("basis")); basis = convert.basis
    rows_by = options.get("rows", "client"); cols_by = options.get("columns", "month"); measure = options.get("measure", "ht")
    if rows_by == cols_by: raise ValueError("Rows and columns must be different")
    cube = {}; columns = set()
    def dim(kind, invoice, line):
        code, name, category, _unit = _item_key(invoice, line); day = invoice["iso_date"]
        return {"client": invoice["party_name"] or "-", "item": f"{code} - {name}" if code != "-" else name, "category": category,
                "month": day[:7], "quarter": f"{day[:4]}-Q{(int(day[5:7]) - 1) // 3 + 1}"}[kind]
    for invoice in _documents(db, "sale", start, end, options):
        for line in invoice["lines"]:
            qty, ht, vat = _line_values(invoice, line, convert)
            value = {"quantity": qty, "ht": ht, "vat": vat, "ttc": ht + vat}[measure]
            r, c = dim(rows_by, invoice, line), dim(cols_by, invoice, line); columns.add(c)
            cube[(r, c)] = cube.get((r, c), ZERO) + value
    columns = sorted(columns); row_keys = sorted({r for r, _c in cube}, key=lambda r: -sum((cube.get((r, c), ZERO) for c in columns), ZERO))
    label = lambda c: f"{calendar.month_abbr[int(c[5:7])]} {c[:4]}" if cols_by == "month" else c
    fmt = (lambda v: v.quantize(Decimal("0.001"))) if measure == "quantity" else _money
    table = [[r] + [fmt(cube.get((r, c), ZERO)) for c in columns] + [fmt(sum((cube.get((r, c), ZERO) for c in columns), ZERO))] for r in row_keys]
    total = sum((cube.values()), ZERO)
    table.append(["TOTAL"] + [fmt(sum((cube.get((r, c), ZERO) for r in row_keys), ZERO)) for c in columns] + [fmt(total)])
    for row in table[:-1]: row.append(f"{(Decimal(str(row[-1])) / total * 100):.1f}%" if total else "")
    table[-1].append("100%")
    names = {"client": "Client", "item": "Item", "category": "Category", "month": "Month", "quarter": "Quarter"}
    measure_name = {"quantity": "Quantity", "ht": f"Sales HT ({basis})", "vat": f"VAT ({basis})", "ttc": f"Sales TTC ({basis})"}[measure]
    sections = [{"heading": f"{measure_name} by {names[rows_by].lower()} and {names[cols_by].lower()}", "headers": [names[rows_by]] + [label(c) for c in columns] + ["Total", "Share"],
                 "rows": table if row_keys else [["No sales in this period"]], "total_rows": [len(table) - 1] if row_keys else []}]
    company = db.settings()
    meta = [f"Company: {company.get('company_name') or '-'}   Measure: {measure_name}   Credit notes deducted", f"Period: {display_date(start)} to {display_date(end)}"]
    return {"title": "Sales Analysis (3D)", "meta": meta, "sections": sections}


# ---------------------------------------------------------------- top clients / suppliers
def top_parties(db, options):
    """Ranking of clients (sales) or suppliers (purchases and expenses): HT + VAT = TTC, share and number of documents."""
    start, end = _period(options); convert = _Converter(db, options.get("basis")); basis = convert.basis
    side = options.get("side", "clients"); kind = "sale" if side == "clients" else "purchase"
    try: limit = max(1, min(500, int(options.get("top") or 20)))
    except ValueError: raise ValueError("Top must be a number")
    totals = {}
    from voucher_sales import voucher_documents
    only = str(options.get("only_currency") or "").upper()
    for invoice in [*_documents(db, kind, start, end, options, lines=False), *voucher_documents(db, kind, start, end, only)]:  # 2.9.152: vouchers too
        if basis in (invoice.get("values") or {}): ht, vat = invoice["values"][basis]
        else:
            ht = convert(_d(invoice["subtotal"]) * invoice["sign"], invoice["currency"], invoice["iso_date"])
            vat = convert(_d(invoice["vat"]) * invoice["sign"], invoice["currency"], invoice["iso_date"])
        # 2.9.69: the VAT number of the client / supplier (MOF number when no VAT number was entered)
        vat_number = invoice.get("party_vat_number") or invoice.get("party_mof_number") or ""
        row = totals.setdefault(invoice["party_name"] or "-", {"account": vat_number, "ht": ZERO, "vat": ZERO, "count": 0, "last": ""})
        row["ht"] += ht; row["vat"] += vat; row["count"] += 1; row["last"] = max(row["last"], invoice["iso_date"])
    if side == "suppliers" and options.get("include_expenses", True):
        with db.connect() as connection: expenses = [dict(r) for r in connection.execute("SELECT * FROM expenses")]
        for e in expenses:
            try: day = iso_date(e["expense_date"])
            except ValueError: continue
            if not start <= day <= end: continue
            row = totals.setdefault(f"(expense) {e['description']}", {"account": "", "ht": ZERO, "vat": ZERO, "count": 0, "last": ""})
            row["ht"] += convert(_d(e["with_vat_subtotal"]) + _d(e["without_vat_subtotal"]), e["currency"], day); row["vat"] += convert(_d(e["vat"]), e["currency"], day)
            row["count"] += 1; row["last"] = max(row["last"], day)
    ranked = sorted(totals.items(), key=lambda pair: -(pair[1]["ht"] + pair[1]["vat"]))
    grand_ht = sum((v["ht"] for _k, v in ranked), ZERO); grand_vat = sum((v["vat"] for _k, v in ranked), ZERO); grand = grand_ht + grand_vat
    rows = []; cumulative = ZERO
    for rank, (name, v) in enumerate(ranked[:limit], 1):
        ttc = v["ht"] + v["vat"]; cumulative += ttc
        rows.append([rank, name, v["account"], _money(v["ht"]), _money(v["vat"]), _money(ttc), f"{(ttc / grand * 100):.1f}%" if grand else "", f"{(cumulative / grand * 100):.1f}%" if grand else "",
                     v["count"], display_date(v["last"])])
    others = ranked[limit:]
    if others:
        o_ht = sum((v["ht"] for _k, v in others), ZERO); o_vat = sum((v["vat"] for _k, v in others), ZERO)
        rows.append(["", f"Others ({len(others)})", "", _money(o_ht), _money(o_vat), _money(o_ht + o_vat),
                f"{((o_ht + o_vat) / grand * 100):.1f}%" if grand else "", "100.0%", sum(v["count"] for _k, v in others), ""])
    rows.append(["", "TOTAL", "", _money(grand_ht), _money(grand_vat), _money(grand), "100%", "", sum(v["count"] for _k, v in ranked), ""])
    who = "Client" if side == "clients" else "Supplier"
    sections = [{"heading": f"Top {limit} {who.lower()}s - {'sales' if side == 'clients' else 'purchases and expenses'} {display_date(start)} to {display_date(end)}",
                 "headers": ["Rank", who, "VAT Number", f"HT ({basis})", "VAT", "TTC", "Share", "Cumulative", "Documents", "Last Document"], "share_column": 6,
                     "rows": rows, "total_rows": [len(rows) - 1]}]
    company = db.settings()
    meta = [f"Company: {company.get('company_name') or '-'}   Amounts in {basis}   HT + VAT = TTC   Credit notes deducted", f"Period: {display_date(start)} to {display_date(end)}"]
    return {"title": f"Top {who}s", "meta": meta, "sections": sections}


REPORTS = {"receivables": lambda db, o: ageing(db, {**o, "side": "receivables"}), "payables": lambda db, o: ageing(db, {**o, "side": "payables"}),
           "item_sales_client": lambda db, o: item_sales(db, {**o, "group_by": "client"}), "item_sales_item": lambda db, o: item_sales(db, {**o, "group_by": "item"}),
           "analysis": sales_analysis, "top_clients": lambda db, o: top_parties(db, {**o, "side": "clients"}), "top_suppliers": lambda db, o: top_parties(db, {**o, "side": "suppliers"})}


def build(db, report, options):
    if report not in REPORTS: raise ValueError("Unknown report")
    return REPORTS[report](db, dict(options or {}))


def dashboard_charts(db, options):
    """Data for the dashboard charts: income, expenses and profit by month, receivables by age, top 5 clients, cash and bank.
    2.9.150: the months come from the posted ledger (salaries, depreciation and vouchers included), so they add up to the
    Profit & Loss; they used to add documents only and could show a profit where the books show a loss."""
    year = int(options.get("year") or datetime.now().year); basis = _Converter(db, options.get("basis")).basis
    start, end = f"{year}-01-01", f"{year}-12-31"; months = [[ZERO, ZERO] for _ in range(12)]
    # 2.9.152: why the profit of the chart is not the profit of the card (entries of one currency, whatever their date)
    gap = {"other_currencies": ZERO, "other_dates": ZERO, "equivalents": ZERO}; entries = {"other_currencies": set(), "other_dates": set(), "equivalents": set()}
    for line in db._converted_lines(basis):
        if line["account_type"] not in ("income", "expense"): continue
        value = _d(line["signed"].get(basis)); income = line["account_type"] == "income"
        inside = start <= line["iso_date"] <= end; own = _d(line["debit"]) - _d(line["credit"]) if line["currency"] == basis else None
        if own is None: cause, difference = "other_currencies", -value if inside else ZERO
        elif not inside: cause, difference = "other_dates", own
        else: cause, difference = "equivalents", own - value
        if difference: gap[cause] += difference; entries[cause].add(line["entry_id"])
        if not inside: continue
        months[int(line["iso_date"][5:7]) - 1][0 if income else 1] += -value if income else value
    as_of = options.get("as_of") or datetime.now().strftime("%d-%m-%Y")
    receivables = ageing(db, {"side": "receivables", "date_to": as_of, "basis": basis, "detail": False})
    buckets = [[row[0], float(row[1])] for row in receivables["sections"][0]["rows"][:6]]
    top = top_parties(db, {"side": "clients", "date_from": f"01-01-{year}", "date_to": f"31-12-{year}", "basis": basis, "top": 5})["sections"][0]["rows"]
    top = [[row[1], float(row[5])] for row in top if row[0] != ""]
    from ledger_reports import _load_lines, _digits
    # 2.9.152: what clients owe outside their invoices (sales by voucher, opening balances) has no due date: a bar of its own
    owed = sum((line["signed"][basis] for line in _load_lines(db, {"posting_status": "posted", "first_column": basis, "second_column": "none", "code_prefixes": ("411",)})
                if _digits(line["code"]).startswith("411") and line["iso_date"] <= iso_date(as_of)), ZERO)
    other = float(owed) - sum(amount for _name, amount in buckets)
    if abs(other) >= 1: buckets.append(["No invoice", other])
    cash = {}; names = {}
    column = basis
    for line in _load_lines(db, {"posting_status": "posted", "first_column": column, "second_column": "none", "code_prefixes": ("51", "53")}):
        code = _digits(line["code"])
        if code.startswith(("51", "53")) and line["iso_date"] <= end:
            names[line["code"]] = line.get("name_en") or ""; cash[line["code"]] = cash.get(line["code"], ZERO) + line["signed"][column]
    return {"gap": {cause: {"amount": float(amount), "entries": len(entries[cause])} for cause, amount in gap.items()}, "basis": basis, "year": year,
        "months": [[calendar.month_abbr[i + 1], float(m[0]), float(m[1])] for i, m in enumerate(months)],
            "receivables": buckets, "top_clients": top, "cash": sorted([[code, float(v)] for code, v in cash.items() if abs(v) >= Decimal("0.01")], key=lambda x: -abs(x[1]))[:6], "cash_names": names}
