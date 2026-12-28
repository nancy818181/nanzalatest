"""2.9.150: answers to the everyday questions (result, sales, purchases, balances, cash, VAT, stock, overdue, best clients).

Every figure comes from the same functions as the reports of the program (Profit & Loss, Trial Balance, Ageing, VAT
summary, Inventory), so the answer always agrees with the screen it names in "where". Nothing is written or posted.
Each answer: a one-line `headline`, the `tables` to show and the report where the same figures can be checked.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from nanza.ai_accountant.nlu import PERIOD_KEYWORDS, _normalize, contains_word, unknown_words

ZERO = Decimal("0")
INVOICE_DAY = ("CASE WHEN i.invoice_date GLOB '??-??-????' THEN substr(i.invoice_date,7,4)||'-'||substr(i.invoice_date,4,2)||'-'||"
               "substr(i.invoice_date,1,2) ELSE i.invoice_date END")
MAX_ROWS = 200  # a table on the screen, not an export
PAYROLL_WORDS = ("salary", "salaries", "payroll", "wage", "wages", "staff", "personnel", "salaire", "salaires", "رواتب", "راتب", "أجور")


def number(value):
    return Decimal(str(value or 0))


def money(value):
    return f"{number(value):,.2f}"


def shown(value):
    """DD-MM-YYYY as everywhere in the program."""
    text = str(value or "")[:10]
    return f"{text[8:10]}-{text[5:7]}-{text[:4]}" if text[4:5] == "-" else text


def by_currency(totals):
    return "; ".join(f"{code} {money(totals[code])}" for code in sorted(totals)) or "0.00"


def reference_day(database, today=None):
    """The day the question is asked from: today, or the last day of an older fiscal year that is open."""
    if today:
        return today if isinstance(today, date) else date.fromisoformat(str(today)[:10])
    now = date.today(); year = getattr(database, "selected_fiscal_year", None)
    try: year = int(year) if year else now.year
    except (TypeError, ValueError): year = now.year
    return now if year == now.year else date(year, 12, 31) if year < now.year else date(year, 1, 1)


def _range(entities, day):
    """The period asked for, or the year up to `day` when the question names none."""
    start = entities.get("date_from") or f"{day.year}-01-01"
    end = entities.get("date_to") or day.isoformat()
    return start, end, f"{shown(start)} to {shown(end)}"


def table(heading, headers, rows, totals=()):
    """A section of the report viewer: the total rows come last and are marked by their position."""
    plain = [[float(round(value, 4)) if isinstance(value, Decimal) else value for value in row] for row in [*rows, *totals]]
    return {"heading": heading, "headers": headers, "rows": plain, "total_rows": list(range(len(rows), len(plain)))}


def _answer(intent, headline, tables, where, filters, notes=(), totals=None):
    tables = [table(item["heading"], item["headers"], item["rows"], item["total_rows"]) for item in tables]
    return {"ok": True, "intent": intent, "headline": headline, "tables": tables, "where": where, "filters_applied": list(filters),
            "notes": list(notes), "rows": [], "totals": totals or {}}


def refused(intent, message):
    return {"ok": False, "intent": intent, "message": message, "filters_applied": [], "rows": [], "totals": {}}


def together(database, items):
    """2.9.157: amounts of several currencies as one USD total (amount, currency, day, USD kept on the entry or None); None when they are all in one
    currency, or when a rate is missing - a total is never guessed."""
    if len({item[1] for item in items}) < 2: return None
    total = ZERO
    for amount, currency, day, usd in items:
        if usd in (None, ""):
            try: usd = database._converted_amount(number(amount), currency, "USD", str(day)[:10])
            except ValueError: return None
        total += number(usd)
    return total


def with_total(headline, total): return headline if total is None else f"{headline}. All together: USD {money(total)}"


def other_year(database, entities):
    """The sentence to answer when the time asked for is in a year whose books are not open, '' when it is in the open year."""
    year = getattr(database, "selected_fiscal_year", None); spans = [r[1:] for r in entities.get("ranges") or []] or [(entities.get("date_from"), entities.get("date_to"))]
    asked = sorted({day[:4] for span in spans for day in span if day}); missing = [y for y in asked if str(year) != y]
    if not year or not missing: return ""
    return f"I do not know: this is about {' and '.join(missing)} and the books of {year} are open. Use Switch Company / Year, then ask again."


def subject_parties(database, question):
    """(the customers / suppliers the question names, the words nobody knows): 'sales of alpha' is Alpha Trading, 'sales of zorro' is said unknown."""
    text = _normalize(question)
    with database.connect() as connection: parties = [dict(row) for row in connection.execute("SELECT id,name FROM parties")]
    exact = [party for party in parties if len(_normalize(party["name"]).strip()) > 2 and contains_word(text, party["name"])]
    if exact:
        longest = max(len(party["name"]) for party in exact); exact = [party for party in exact if len(party["name"]) == longest]
        named = set(_normalize(exact[0]["name"]).split()); return exact, [word for word in unknown_words(question) if word not in named]
    unknown = unknown_words(question); found = [party for party in parties if unknown and all(contains_word(party["name"], word) for word in unknown)]
    return (found, []) if found else ([], unknown)


def without(words, headline):
    return f'I do not know "{" ".join(words)}" (no customer, supplier or account has this name). The answer without it: {headline}' if words else headline


def named_party(database, question):
    text = _normalize(question)
    with database.connect() as connection: names = [row["name"] for row in connection.execute("SELECT name FROM parties")]
    return next((name for name in names if len(_normalize(name).strip()) > 2 and contains_word(text, name)), "")


def may_see_payroll(database, user):
    return user is None or (user["role"] != "viewer" and database.user_can(user, "payroll"))


def is_payroll_account(name):
    return any(contains_word(name, word) for word in PAYROLL_WORDS)


def net_profit(database, entities, day, user):
    start, end, period = _range(entities, day)
    totals = {}; accounts = {}
    for row in database.profit_and_loss(start, end):
        amount = number(row["amount"]); item = totals.setdefault(row["currency"], {"income": ZERO, "expense": ZERO})
        item[row["type"]] += amount
        accounts.setdefault(row["currency"], []).append((row["type"], row["code"], row["name_en"], amount))
    net = {code: values["income"] - values["expense"] for code, values in totals.items()}
    tables = [{"heading": f"Result {period}", "headers": ["Currency", "Income", "Expenses", "Net profit"],
               "rows": [[code, totals[code]["income"], totals[code]["expense"], net[code]] for code in sorted(totals)], "total_rows": []}]
    notes = []; all_usd = None
    if len(totals) > 1:
        lines = [row for row in database._converted_lines("USD", start, end) if row["account_type"] in ("income", "expense")]
        if all(row["signed"].get("USD") is not None for row in lines):
            total = -sum((number(row["signed"]["USD"]) for row in lines), ZERO)
            tables[0]["total_rows"].append(["All in USD", "", "", total]); all_usd = total
        else: notes.append("The total in one currency needs an exchange rate for every day used.")
    hidden = False; rows = []
    for code in sorted(accounts):
        for kind, account, name, amount in sorted((a for a in accounts[code] if a[0] == "expense"), key=lambda a: -a[3])[:10]:
            if is_payroll_account(name) and not may_see_payroll(database, user): hidden = True; continue
            rows.append([account, name, code, amount])
    if rows: tables.append({"heading": "Largest expenses", "headers": ["Account", "Account Name", "Currency", "Amount"], "rows": rows, "total_rows": []})
    if hidden: notes.append("Payroll accounts are not listed: you do not have the payroll permission.")
    headline = "No income or expenses are posted in this period." if not totals else \
        "; ".join(f"Net {'profit' if net[code] >= 0 else 'loss'} {code} {money(abs(net[code]))}" for code in sorted(net))
    if all_usd is not None: headline += f". All together: net {'profit' if all_usd >= 0 else 'loss'} USD {money(abs(all_usd))}"
    return _answer("net_profit", headline, tables, "Profit & Loss", [period], notes, {code: float(value) for code, value in net.items()})


def _documents(database, kind, start, end):
    """The invoices, and the sales / purchases entered as journal vouchers (2.9.152), newest first."""
    from voucher_sales import voucher_documents
    vouchers = [{"invoice_number": v["number"], "day": v["iso_date"], "currency": v["currency"], "subtotal": v["subtotal"], "vat": v["vat"], "total": v["total"],
                 "doc_subtype": "", "party": v["party_name"]} for v in voucher_documents(database, kind, start, end)]
    with database.connect() as connection:
        invoices = [dict(row) for row in connection.execute(f"""SELECT i.invoice_number,{INVOICE_DAY} day,i.currency,i.subtotal,i.vat,i.total,
            COALESCE(i.doc_subtype,'') doc_subtype,i.entry_type,COALESCE(p.name,'') party FROM invoices i LEFT JOIN parties p ON p.id=i.party_id
            WHERE i.status='posted' AND i.kind=? AND COALESCE(i.source_file,'')<>'Opening balances' AND {INVOICE_DAY} BETWEEN ? AND ?
            ORDER BY day DESC,i.id DESC""", (kind, start, end))]
    return sorted(invoices + vouchers, key=lambda row: row["day"], reverse=True) if vouchers else invoices


def documents_total(database, entities, day, kind, intent, question=""):
    start, end, period = _range(entities, day)
    documents = _documents(database, kind, start, end); totals = {}
    parties, unknown = subject_parties(database, question)
    if parties:  # 2.9.157: "sales of Client B" gave the sales of everybody
        names = {party["name"] for party in parties}; documents = [row for row in documents if row["party"] in names]
        period += " - " + ", ".join(sorted(names)[:5])
    for row in documents:
        sign = -1 if row["doc_subtype"] == "credit_note" else 1
        item = totals.setdefault(row["currency"], [0, ZERO, ZERO, ZERO]); item[0] += 1
        for index, field in enumerate(("subtotal", "vat", "total"), 1):
            row[field] = sign * number(row[field]); item[index] += row[field]
    word = "Sales" if kind == "sale" else "Purchases"
    tables = [{"heading": f"{word} {period}", "headers": ["Currency", "Documents", "Net", "VAT", "Total"],
               "rows": [[code, *totals[code]] for code in sorted(totals)], "total_rows": []}]
    if documents:
        more = f" (last {MAX_ROWS} of {len(documents)})" if len(documents) > MAX_ROWS else ""
        tables.append({"heading": f"Documents{more}", "headers": ["Number", "Date", "Customer" if kind == "sale" else "Supplier", "Currency", "Net", "VAT", "Total"],
                       "rows": [[r["invoice_number"], shown(r["day"]), r["party"], r["currency"], r["subtotal"], r["vat"], r["total"]] for r in documents[:MAX_ROWS]], "total_rows": []})
    headline = with_total(f"{word} before VAT: {by_currency({c: v[1] for c, v in totals.items()})} ({len(documents)} document(s))",
                          together(database, [(r["subtotal"], r["currency"], r["day"], None) for r in documents]))
    if parties: headline = f"{', '.join(sorted(names)[:3])}: {headline}"
    if not documents: headline = f"No {word.lower()}{' of ' + ', '.join(sorted(names)[:3]) if parties else ''} are posted in this period."
    headline = without(unknown, headline)
    notes = ["Credit notes are deducted. Cancelled documents and documents under review are left out."]; assets = {}
    for r in documents:
        if kind == "purchase" and r.get("entry_type") == "assets": assets[r["currency"]] = assets.get(r["currency"], ZERO) + r["subtotal"]
    if assets: notes.append(f"Of which fixed assets: {by_currency(assets)} (they are not in the expenses of the Profit & Loss).")
    return _answer(intent, headline, tables, "Uploaded Data", [period], notes,
                   {code: float(values[1]) for code, values in totals.items()})


def top_parties(database, entities, day, kind, intent):
    start, end, period = _range(entities, day); totals = {}
    for row in _documents(database, kind, start, end):
        key = (row["currency"], row["party"] or "No name"); item = totals.setdefault(key, [0, ZERO])
        item[0] += 1; item[1] += (-1 if row["doc_subtype"] == "credit_note" else 1) * number(row["total"])
    word = "customers" if kind == "sale" else "suppliers"; rows = []; first = []
    for code in sorted({key[0] for key in totals}):
        ranked = sorted(((name, *values) for (currency, name), values in totals.items() if currency == code), key=lambda r: -r[2])
        whole = sum((r[2] for r in ranked), ZERO)
        if ranked: first.append(f"{ranked[0][0]} ({code} {money(ranked[0][2])})")
        rows += [[place, name, code, count, amount, f"{amount / whole * 100:.1f}%" if whole else ""]
                 for place, (name, count, amount) in enumerate(ranked[:10], 1)]
    headline = f"Largest {word[:-1]}: {'; '.join(first)}" if first else f"No {'sales' if kind == 'sale' else 'purchases'} in this period."
    return _answer(intent, headline, [{"heading": f"Top {word} {period} (VAT included)", "headers": ["No.", "Name", "Currency", "Documents", "Total", "Share"], "rows": rows, "total_rows": []}],
                   "Dashboard", [period])


def cash_balance(database, day):
    rows = []; totals = {}
    for row in database.trial_balance(to_date=day.isoformat()):
        if not str(row["code"]).startswith(("51", "53")): continue
        balance = number(row["closing_balance"])
        if not balance: continue
        rows.append([row["code"], row["name_en"], row["currency"], balance]); totals[row["currency"]] = totals.get(row["currency"], ZERO) + balance
    notes = ["A cash account below zero means a payment was recorded without enough cash: check the missing receipt or transfer."] \
        if any(row[3] < 0 and row[0].startswith("53") for row in rows) else []
    headline = with_total(f"Cash and banks: {by_currency(totals)}", together(database, [(value, code, day.isoformat(), None) for code, value in totals.items()]))
    if len(totals) > 1: notes.append("The total in USD is at the rate of that day.")
    return _answer("cash_balance", headline,
                   [{"heading": f"Cash and banks at {shown(day.isoformat())}", "headers": ["Account", "Account Name", "Currency", "Balance"], "rows": rows,
                     "total_rows": [["TOTAL", "", code, totals[code]] for code in sorted(totals)]}], "Trial Balance", [f"at {shown(day.isoformat())}"], notes,
                   {code: float(value) for code, value in totals.items()})


def vat_summary(database, entities, day, user):
    if user is not None and not database.user_can(user, "vat"): return refused("vat_summary", "You do not have permission to view VAT.")
    if not entities.get("date_from"):  # VAT is declared by quarter
        entities = {**entities, "date_from": date(day.year, 3 * ((day.month - 1) // 3) + 1, 1).isoformat(), "date_to": day.isoformat()}
    start, end, period = _range(entities, day)
    # 2.9.157: from the quarterly return itself, so sales booked by voucher, the partial deduction and the credit are in (it read invoices only)
    import vat_return
    first, last = int(start[:4]) * 4 + (int(start[5:7]) - 1) // 3, int(end[:4]) * 4 + (int(end[5:7]) - 1) // 3
    before = database.previous_year_db()  # 2.9.162: the credit of the year before was missing in Q1 and in the quarters after it
    results = [vat_return.build_vat_return(database, i // 4, i % 4 + 1, None, False, before) for i in range(first, min(last, first + 7) + 1)]
    money = lambda value, r: f"{r['vat_currency']} {number(value):,.0f}" if r["vat_currency"] == "LBP" else f"{r['vat_currency']} {number(value):,.2f}"
    names = [f"Q{r['quarter']} {r['year']}" for r in results]; rows = []
    for name, r in zip(names, results):
        t = r["totals_lbp"]
        rows.append([name, number(t["total_output"]), number(t["total_input"]), number(r["credit_brought_forward_lbp"]),
                     number(r["payable_lbp"]), number(r["credit_carried_forward_lbp"]), r["status"]])
    said = [f"{name}: " + (f"VAT payable {money(r['payable_lbp'], r)}" if r["payable_lbp"] else f"VAT credit {money(r['credit_carried_forward_lbp'], r)}"
                           if r["credit_carried_forward_lbp"] else "no VAT due") for name, r in zip(names, results)]
    notes = ["VAT is declared by whole quarters."] if (start[5:], end[5:]) not in ((f"{q * 3 - 2:02d}-01", vat_return.quarter_range(2025, q)[1][5:]) for q in range(1, 5)) else []
    notes += [warning for r in results for warning in r["warnings"] if warning.startswith(("PROVISIONAL", "Q"))][:3]
    code = results[0]["vat_currency"]
    return _answer("vat_summary", "; ".join(said), [{"heading": f"VAT return {names[0]}" + (f" to {names[-1]}" if len(names) > 1 else "") + f" ({code})",
        "headers": ["Quarter", "VAT on sales", "Deductible VAT", "Credit brought forward", "Payable", "Credit carried forward", "Status"], "rows": rows, "total_rows": []}],
        "Quarterly VAT", [period], notes, {code: float(sum((r["payable_lbp"] for r in results), Decimal("0")) or -results[-1]["credit_carried_forward_lbp"])})


def stock_value(database, day):
    import inventory
    currency = inventory.settings(database)["currency"]
    items = [item for item in inventory.list_items(database, day.isoformat()) if item["quantity"] or item["stock_value"]]
    items.sort(key=lambda item: -item["stock_value"]); total = sum((number(item["stock_value"]) for item in items), ZERO)
    low = [item for item in items if item["reorder_level"] and item["quantity"] <= item["reorder_level"]]
    notes = [f"{len(low)} item(s) at or under the reorder level: " + ", ".join(str(item.get("name") or item["sku"]) for item in low[:5])] if low else []
    return _answer("stock_value", f"Stock at cost: {currency} {money(total)} ({len(items)} item(s) in stock)",
                   [{"heading": f"Stock at {shown(day.isoformat())}", "headers": ["Item", "Name", "Quantity", "Average cost", "Value"],
                     "rows": [[item["sku"], item.get("name") or "", *(number(item[key]) for key in ("quantity", "average_cost", "stock_value"))]
                              for item in items[:MAX_ROWS]],
                     "total_rows": [["TOTAL", "", "", "", total]]}], "Inventory", [f"at {shown(day.isoformat())}"], notes, {currency: float(total)})


def overdue(database, day, question):
    text = _normalize(question)
    supplier = any(contains_word(text, word) for word in ("supplier", "suppliers", "vendor", "vendors", "bills", "we owe",
                                                             "fournisseur", "fournisseurs", "mwarred", "mwardin", "مورد", "موردين"))
    rows = [row for row in database.aging_report(day.isoformat(), "purchase" if supplier else "sale") if number(row["outstanding"]) > 0 and row["days_overdue"] > 0]
    rows.sort(key=lambda row: -row["days_overdue"]); totals = {}
    for row in rows: totals[row["currency"]] = totals.get(row["currency"], ZERO) + number(row["outstanding"])
    who = "suppliers" if supplier else "customers"
    return _answer("overdue", f"Overdue from {who}: {by_currency(totals)} ({len(rows)} invoice(s))" if not supplier else f"Overdue to {who}: {by_currency(totals)} ({len(rows)} invoice(s))",
                   [{"heading": f"Overdue invoices at {shown(day.isoformat())}", "headers": ["Name", "Invoice", "Due date", "Days late", "Currency", "Open amount"],
                     "rows": [[row["party_name"] or "", row.get("invoice_number") or "", shown(row.get("due_date") or row.get("invoice_date")),
                               row["days_overdue"], row["currency"], number(row["outstanding"])] for row in rows[:MAX_ROWS]],
                     "total_rows": [["TOTAL", "", "", "", code, totals[code]] for code in sorted(totals)]}], "Ageing", [f"at {shown(day.isoformat())}"], (),
                   {code: float(value) for code, value in totals.items()})


# words of a question that are never part of a name
_FILLER = {word for phrase in ("""what is the of a an for in on at to from by with my our me we us show give tell list please how much many does do did is are was were
    has have account balance statement total amount owe owes owed due client customer supplier vendor quel est le la les du de des un une solde client compte montre releve
    combien kam addeh adde shou shu raseed rasid taba3 taba3o 3a 3al men min 3and 3ando 3anda badna baddna l el al hseb 7sab 7seb zboun company sarl sal
    ما هو هي كم رصيد حساب كشف عند على من الى زبون مورد عميل""",) for word in phrase.split()}


def find_party(database, question):
    """The customers / suppliers named in the question: whole name first, else every one that has the words that are left."""
    text = _normalize(question).strip(" ?.!؟")
    with database.connect() as connection:
        parties = [dict(row) for row in connection.execute("SELECT id,name,kind,account_number,currency FROM parties")]
    exact = [party for party in parties if len(_normalize(party["name"]).strip()) > 1 and contains_word(text, party["name"])]
    if exact:
        longest = max(len(party["name"]) for party in exact)
        return [party for party in exact if len(party["name"]) == longest]
    period_words = {word for words in PERIOD_KEYWORDS.values() for phrase in words for word in _normalize(phrase).split()}
    words = [word for word in text.replace("?", " ").replace(",", " ").split() if len(word) > 2 and word not in _FILLER and word not in period_words]
    return [party for party in parties if words and all(contains_word(party["name"], word) for word in words)]


def account_balance(database, question, day):
    text = _normalize(question)
    for words, screen in ((("balance sheet", "bilan"), "Financial Reports > Balance Sheet"), (("trial balance", "balance generale"), "Financial Reports > Trial Balance")):
        if any(contains_word(text, word) for word in words): return refused("account_balance", f"Open {screen}: it shows every account.")
    parties = find_party(database, question); codes = {str(party["account_number"]): party for party in parties if party.get("account_number")}
    if not codes:
        codes = {word: None for word in text.replace("?", " ").split() if word.isdigit() and len(word) >= 3}
    if not codes:
        return refused("account_balance", "Name the customer, the supplier or the account number, for example: balance of <customer name>.")
    if len(codes) > 25: return refused("account_balance", "More than 25 names match. Write more of the name.")
    rows = []; totals = {}; names = []
    for code, party in codes.items():
        for row in database.trial_balance(to_date=day.isoformat(), account_code=code, include_subaccounts=party is None):
            balance = number(row["closing_balance"])
            if party is None and not balance: continue
            meaning = "settled" if not balance else ("they owe us", "we owe them")[balance < 0] if party else ("debit", "credit")[balance < 0]
            rows.append([row["code"], row["name_en"], row["currency"], abs(balance), meaning])
            totals[row["currency"]] = totals.get(row["currency"], ZERO) + balance; names.append(row["name_en"])
        if party and not any(row[0] == code for row in rows): rows.append([code, party["name"], party.get("currency") or "", ZERO, "no entries"]); names.append(party["name"])
    if not rows: return refused("account_balance", "No entries were found on this account.")
    if len(rows) == 1: headline = f"{rows[0][1]}: {rows[0][2]} {money(rows[0][3])} ({rows[0][4]})"
    else: headline = f"{len(set(names))} account(s): " + "; ".join(f"{code} {money(abs(value))} {'debit' if value >= 0 else 'credit'}" for code, value in sorted(totals.items()))
    return _answer("account_balance", headline, [{"heading": f"Balance at {shown(day.isoformat())}",
                    "headers": ["Account", "Account Name", "Currency", "Balance", "Meaning"], "rows": rows, "total_rows": []}],
                   "Accounts & Statements", [f"at {shown(day.isoformat())}"], (), {code: float(value) for code, value in totals.items()})


def answer(database, parsed, question, user=None, today=None):
    """The answer of one of the everyday intents, or None when the intent is not one of them."""
    intent, entities = parsed["intent"], parsed["entities"]; day = reference_day(database, today)
    if isinstance(entities.get("period"), list) and intent not in ("cash_balance", "stock_value", "overdue", "account_balance"):
        return refused(intent, "Choose one reporting period per question.") if intent in ("net_profit", "sales_total", "purchases_total", "vat_summary", "top_customers", "top_suppliers") else None
    # a balance is asked "at the end of" the period named
    at = min(day, date.fromisoformat(entities["date_to"])) if entities.get("date_to") else day
    result = None
    if intent == "net_profit": result = net_profit(database, entities, day, user)
    elif intent == "sales_total": result = documents_total(database, entities, day, "sale", intent, question)
    elif intent == "purchases_total": result = documents_total(database, entities, day, "purchase", intent, question)
    elif intent == "top_customers": result = top_parties(database, entities, day, "sale", intent)
    elif intent == "top_suppliers": result = top_parties(database, entities, day, "purchase", intent)
    elif intent == "cash_balance": result = cash_balance(database, at)
    elif intent == "vat_summary": result = vat_summary(database, entities, day, user)
    elif intent == "stock_value": result = stock_value(database, at)
    elif intent == "overdue": result = overdue(database, at, question)
    elif intent == "account_balance": result = account_balance(database, question, at)
    elif intent == "unknown" and find_party(database, question): result = account_balance(database, question, at)
    if result and result["ok"] and intent in ("net_profit", "cash_balance", "vat_summary", "stock_value", "overdue", "top_customers", "top_suppliers"):
        parties, unknown = subject_parties(database, question)  # 2.9.157: a name that this answer cannot use is said, never left out in silence
        result["headline"] = without(unknown or [word for party in parties[:1] for word in [party["name"]]], result["headline"]) if unknown or parties and intent != "overdue" else result["headline"]
    year = getattr(database, "selected_fiscal_year", None)
    if result and result["ok"] and year and entities.get("date_from") and str(year) not in (entities["date_from"][:4], entities["date_to"][:4]):
        result["notes"].append(f"Fiscal year {year} is open. For another year, use Switch Company / Year and ask again.")
    return result
