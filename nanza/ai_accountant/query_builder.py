"""Parameterised ledger queries for supported accountant-assistant filters."""
from __future__ import annotations

from datetime import date, timedelta

from nanza.ai_accountant import books_answers
from nanza.ai_accountant.nlu import ACCOUNT_KEYWORDS, PERIOD_KEYWORDS, INTENT_KEYWORDS, _normalize, contains_word, parse_question
from nanza.ai_accountant.question_words import ACCOUNT_PREFIXES
from nanza.reports import cash_forecast_13_week


SUPPORTED_FILTERS = ("account", "vendor", "project", "period")
PAYROLL_KEYWORDS = ("salary", "salaries", "payroll", "wage", "wages", "staff",
                    "personnel", "salaire", "salaires", "رواتب", "راتب", "أجور")


def _table_names(connection, table):
    return {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}


def _matching_account_ids(connection, category):
    aliases = ACCOUNT_KEYWORDS.get(category)
    if not aliases:
        raise ValueError(f"Cannot filter by account {category!r}")
    account_columns = _table_names(connection, "accounts")
    name_columns = [column for column in ("name_en", "name_ar", "name_fr")
                    if column in account_columns]
    if not name_columns:
        raise ValueError("Account names are unavailable for account filtering")
    # 2.9.157: by the words of the name, or by the number of the Lebanese chart ("Lighting Expenses" 6263.4 is the electricity). A main account
    # that has entries of its own counts too (it was left out when it had sub-accounts).
    prefixes = ACCOUNT_PREFIXES.get(category, ())
    rows = connection.execute(f"SELECT a.id,a.code,{','.join('a.'+column for column in name_columns)} FROM accounts a WHERE a.type='expense' AND COALESCE(a.active,1)=1").fetchall()
    return [int(row["id"]) for row in rows if str(row["code"]).replace(".", "").startswith(prefixes or ("?",))
            or any(contains_word(row[column], word) for column in name_columns for word in aliases)]


def _named_expense_accounts(connection, question):
    """'electricity last month': the posting expense accounts whose name has every subject word of the question."""
    known = {word for groups in (PERIOD_KEYWORDS, INTENT_KEYWORDS) for phrases in groups.values() for phrase in phrases
             for word in _normalize(phrase).split()}
    text = _normalize(question)
    words = [word for word in "".join(ch if ch.isalnum() else " " for ch in text).split()
             if len(word) > 3 and not word.isdigit() and word not in known and word not in books_answers._FILLER]
    if not words: return [], []
    columns = [c for c in ("name_en", "name_ar", "name_fr") if c in _table_names(connection, "accounts")]
    rows = connection.execute(f"SELECT a.id,a.name_en,{','.join('a.'+c+' n_'+c for c in columns)} FROM accounts a WHERE a.type='expense' "
                              "AND COALESCE(a.active,1)=1 AND EXISTS (SELECT 1 FROM journal_lines l WHERE l.account_id=a.id)").fetchall()
    for word in words:  # the first word that names an account decides
        found = [row for row in rows if any(contains_word(row["n_"+c], word) for c in columns)]
        if found: return [int(row["id"]) for row in found], sorted({row["name_en"] for row in found})
    return [], []


def _match_named_entity(connection, table, candidate):
    if table not in ("parties", "projects"):
        raise ValueError("Unsupported named-entity filter")
    name_column = "name"
    if name_column not in _table_names(connection, table):
        return None
    rows = connection.execute(
        f"SELECT id,name FROM {table} WHERE LOWER(name)=? OR LOWER(name) LIKE ? ORDER BY LENGTH(name),id LIMIT 1",
        (candidate.casefold(), f"%{candidate.casefold()}%")).fetchone()
    return dict(rows) if rows else None


def _employee_named(connection, question):
    text = _normalize(question)
    for row in connection.execute("SELECT full_name FROM employees") if _table_names(connection, "employees") else ():
        name = _normalize(row["full_name"]).strip()
        if len(name) > 2 and (contains_word(text, name) or (len(name.split()[0]) > 2 and contains_word(text, name.split()[0]))): return row["full_name"]
    return ""


def query_expenses(database, question, user=None, today=None, parsed=None):
    parsed = parsed or parse_question(question, today=today)
    if parsed["intent"] != "expense_report":
        supported = "expense report"
        return {"ok": False, "message": f"That request is not supported yet. Supported: {supported}.",
                "intent": parsed["intent"], "filters_applied": [], "rows": [], "totals": {}}
    entities = parsed["entities"]
    account_filter = entities.get("account")
    if isinstance(entities.get("period"), list):
        return {"ok": False, "message": "Choose one reporting period per question.",
                "intent": parsed["intent"], "filters_applied": [], "rows": [], "totals": {}}
    if isinstance(account_filter, list):
        return {"ok": False, "message": "Choose one account category per question.",
                "intent": parsed["intent"], "filters_applied": [], "rows": [], "totals": {}}
    if account_filter == "salary" and user and (
            user["role"] == "viewer" or not database.user_can(user, "payroll")):
        return {"ok": False, "message": "You do not have permission to view payroll accounts.",
                "intent": parsed["intent"], "filters_applied": [], "rows": [], "totals": {}}

    if not entities.get("date_from"):  # 2.9.157: like every other answer, the year up to today when no time is named
        day = books_answers.reference_day(database, today)
        entities = {**entities, "date_from": f"{day.year}-01-01", "date_to": day.isoformat()}
    if account_filter == "salary":
        with database.connect() as connection: employee = _employee_named(connection, question)
        if employee:
            return {"ok": False, "message": f"I do not answer the salary of one person. Open Payroll and choose {employee}.",
                    "intent": parsed["intent"], "filters_applied": [], "rows": [], "totals": {}}
    conditions = ["a.type='expense'", "COALESCE(a.active,1)=1", "e.posting_status='posted'",
                  "(e.source_type!='invoice' OR i.status IN ('posted','cancelled','void') OR i.status IS NULL)"]
    parameters = []
    filters = []
    unknown = []
    if not entities.get("vendor") and not entities.get("project"):
        parties, unknown = books_answers.subject_parties(database, question)
        if len(parties) == 1: entities = {**entities, "vendor": _normalize(parties[0]["name"])}
    with database.connect() as connection:
        if user and (user["role"] == "viewer" or not database.user_can(user, "payroll")):
            conditions.append("e.source_type!='payroll'")
            conditions.append(
                "NOT EXISTS (SELECT 1 FROM salary_payments sp WHERE sp.entry_id=e.id)")
            account_columns = _table_names(connection, "accounts")
            name_columns = [column for column in ("name_en", "name_ar", "name_fr")
                            if column in account_columns]
            if name_columns:
                payroll_terms = [f"LOWER(COALESCE(a.{column},'')) LIKE ?"
                                 for column in name_columns for _ in PAYROLL_KEYWORDS]
                conditions.append(f"NOT ({' OR '.join(payroll_terms)})")
                parameters.extend(f"%{word.casefold()}%" for _column in name_columns
                                  for word in PAYROLL_KEYWORDS)
        account_ids = None
        if account_filter:
            account_ids = _matching_account_ids(connection, account_filter)
            if not account_ids:
                return {"ok": False, "message": f"No active posting expense account matched {account_filter!r}.",
                        "intent": parsed["intent"], "filters_applied": [], "rows": [], "totals": {}}
            conditions.append(f"a.id IN ({','.join('?' for _ in account_ids)})")
            parameters.extend(account_ids)
            filters.append(f"account={account_filter}")
        elif not entities.get("vendor") and not entities.get("project"):
            named_ids, named = _named_expense_accounts(connection, question)
            if named_ids:
                conditions.append(f"a.id IN ({','.join('?' for _ in named_ids)})"); parameters.extend(named_ids)
                unknown = []; account_filter = ", ".join(named[:5]); filters.append(f"account={account_filter}")
        if entities.get("vendor"):
            vendor = _match_named_entity(connection, "parties", entities["vendor"])
            if not vendor:
                return {"ok": False, "message": f"Cannot filter by vendor {entities['vendor']!r}; supported filters: {', '.join(SUPPORTED_FILTERS)}.",
                        "intent": parsed["intent"], "filters_applied": [], "rows": [], "totals": {}}
            conditions.append("j.party_id=?")
            parameters.append(vendor["id"])
            filters.append(f"vendor={vendor['name']}")
        if entities.get("project"):
            project = _match_named_entity(connection, "projects", entities["project"])
            if not project:
                return {"ok": False, "message": f"Cannot filter by project {entities['project']!r}; supported filters: {', '.join(SUPPORTED_FILTERS)}.",
                        "intent": parsed["intent"], "filters_applied": [], "rows": [], "totals": {}}
            conditions.append("j.project_id=?")
            parameters.append(project["id"])
            filters.append(f"project={project['name']}")
        start = entities.get("date_from")
        end = entities.get("date_to")
        normalized_date = ("CASE WHEN e.entry_date GLOB '??-??-????' "
                           "THEN substr(e.entry_date,7,4)||'-'||substr(e.entry_date,4,2)||'-'||substr(e.entry_date,1,2) "
                           "ELSE e.entry_date END")
        if start:
            conditions.append(f"{normalized_date}>=?")
            parameters.append(start)
            filters.append(f"from={start}")
        if end:
            conditions.append(f"{normalized_date}<=?")
            parameters.append(end)
            filters.append(f"to={end}")
        if not account_filter:
            filters.append("account=all active expense posting accounts")
        rows = [dict(row) for row in connection.execute(
            f"""SELECT e.id journal_id,e.entry_number,e.entry_date,e.description,
                a.code account_code,a.name_en account_name,COALESCE(p.name,'') vendor,
                COALESCE(pr.name,'') project,COALESCE(j.line_currency,e.currency) currency,
                CASE WHEN j.line_currency IS NOT NULL AND j.amount IS NOT NULL
                     THEN CAST(j.amount AS REAL) * CASE WHEN CAST(j.debit AS REAL)-CAST(j.credit AS REAL)<0 THEN -1 ELSE 1 END
                     ELSE CAST(j.debit AS REAL)-CAST(j.credit AS REAL) END amount,
                CASE WHEN CAST(j.debit AS REAL)<CAST(j.credit AS REAL) THEN -1 ELSE 1 END*CAST(j.amount_usd AS REAL) amount_usd
                FROM journal_lines j JOIN journal_entries e ON e.id=j.entry_id
                JOIN accounts a ON a.id=j.account_id
                LEFT JOIN invoices i ON e.source_type='invoice' AND i.id=e.source_id
                LEFT JOIN parties p ON p.id=j.party_id
                LEFT JOIN projects pr ON pr.id=j.project_id
                WHERE {' AND '.join(conditions)}
                ORDER BY {normalized_date},e.entry_number,a.code""", parameters)]
    for row in rows:
        row["entry_date"] = str(row["entry_date"] or "")[:10]
        row["amount"] = round(float(row["amount"] or 0), 2)
    totals = {}
    for row in rows:
        currency = str(row.get("currency") or "USD").upper()
        totals[currency] = round(totals.get(currency, 0.0) + row["amount"], 2)
    return {"ok": True, "intent": parsed["intent"], "filters_applied": filters,
            "period": {"from": start, "to": end}, "rows": rows, "totals": totals, "unknown": unknown,
            "together": books_answers.together(database, [(row["amount"], row["currency"], row["entry_date"], row["amount_usd"]) for row in rows])}


def _aging(database, kind, today=None, currency=None):
    reference_day = today or date.today()
    if not isinstance(reference_day, date):
        reference_day = date.fromisoformat(str(reference_day)[:10])
    as_of = reference_day.isoformat()
    items = database.aging_report(as_of, kind, currency)
    grouped = {}
    for item in items:
        days = int(item.get("days_overdue") or 0)
        bucket = "current" if days == 0 else "1_30" if days <= 30 else (
            "31_60" if days <= 60 else "61_90" if days <= 90 else "over_90")
        key = (item.get("party_name") or "Unassigned", item.get("currency") or "USD")
        summary = grouped.setdefault(key, {
            "party": key[0], "currency": key[1], "current": 0.0, "1_30": 0.0,
            "31_60": 0.0, "61_90": 0.0, "over_90": 0.0, "balance": 0.0,
        })
        amount = float(item.get("outstanding") or 0)
        summary[bucket] += amount
        summary["balance"] += amount
    rows = sorted(grouped.values(), key=lambda row: (row["currency"], row["party"].casefold()))
    currency_totals = {}
    for row in rows:
        currency_totals[row["currency"]] = currency_totals.get(row["currency"], 0.0) + row["balance"]

    account_prefixes = ("41", "1100") if kind == "sale" else ("40", "20", "2000")
    account_type = "asset" if kind == "sale" else "liability"
    with database.connect() as connection:
        control_accounts = [row["id"] for row in connection.execute(
            "SELECT id,code FROM accounts WHERE type=? AND active=1 ORDER BY code",
            (account_type,)) if str(row["code"]).startswith(account_prefixes)]
        if control_accounts:
            placeholders = ",".join("?" for _ in control_accounts)
            normalized_day = ("CASE WHEN e.entry_date GLOB '??-??-????' "
                              "THEN substr(e.entry_date,7,4)||'-'||substr(e.entry_date,4,2)||'-'||substr(e.entry_date,1,2) "
                              "ELSE e.entry_date END")
            balances = connection.execute(f"""SELECT e.currency,
                DSUM(CAST(j.debit AS REAL)-CAST(j.credit AS REAL)) balance
                FROM journal_lines j JOIN journal_entries e ON e.id=j.entry_id
                WHERE j.account_id IN ({placeholders}) AND e.posting_status='posted'
                  AND {normalized_day}<=?
                  AND (e.source_type!='invoice' OR EXISTS(
                    SELECT 1 FROM invoices i WHERE i.id=e.source_id
                      AND i.status IN ('posted','cancelled','void')))
                GROUP BY e.currency""", (*control_accounts, as_of)).fetchall()
        else:
            balances = []
    gl_sign = 1 if kind == "sale" else -1
    gl_by_currency = {
        row["currency"]: round(float(row["balance"] or 0) * gl_sign, 2)
        for row in balances
    }
    reconciliation = {
        code: {"aging": round(amount, 2), "gl": gl_by_currency.get(code, 0.0),
               "difference": round(amount-gl_by_currency.get(code, 0.0), 2),
               "matches": abs(amount-gl_by_currency.get(code, 0.0)) <= 0.01}
        for code, amount in currency_totals.items()
    }
    return {
        "ok": True, "intent": "ar_aging" if kind == "sale" else "ap_aging",
        "as_of": as_of, "rows": rows, "totals": currency_totals,
        "reconciliation": reconciliation,
        "filters_applied": [f"as_of={as_of}", f"kind={kind}"],
    }


def _profit_comparison(database, today=None, user=None):
    today = today or date.today()
    if not isinstance(today, date):
        today = date.fromisoformat(str(today)[:10])
    current_from = today.replace(day=1)
    prior_end = current_from - timedelta(days=1)
    prior_from = prior_end.replace(day=1)
    normalized_day = ("CASE WHEN e.entry_date GLOB '??-??-????' "
                      "THEN substr(e.entry_date,7,4)||'-'||substr(e.entry_date,4,2)||'-'||substr(e.entry_date,1,2) "
                      "ELSE e.entry_date END")
    with database.connect() as connection:
        rows = connection.execute(f"""SELECT a.code account_code,a.name_en account_name,a.type,
            e.currency,
            SUM(CASE WHEN {normalized_day} BETWEEN ? AND ? THEN
                CASE WHEN a.type='income' THEN CAST(j.credit AS REAL)-CAST(j.debit AS REAL)
                     ELSE CAST(j.debit AS REAL)-CAST(j.credit AS REAL) END ELSE 0 END) current_amount,
            SUM(CASE WHEN {normalized_day} BETWEEN ? AND ? THEN
                CASE WHEN a.type='income' THEN CAST(j.credit AS REAL)-CAST(j.debit AS REAL)
                     ELSE CAST(j.debit AS REAL)-CAST(j.credit AS REAL) END ELSE 0 END) prior_amount
            FROM journal_lines j JOIN journal_entries e ON e.id=j.entry_id
            JOIN accounts a ON a.id=j.account_id
            WHERE e.posting_status='posted' AND a.type IN ('income','expense')
              AND (({normalized_day} BETWEEN ? AND ?) OR ({normalized_day} BETWEEN ? AND ?))
            GROUP BY a.code,a.name_en,a.type,e.currency
            ORDER BY e.currency,a.code""",
            (current_from.isoformat(), today.isoformat(), prior_from.isoformat(),
             prior_end.isoformat(), current_from.isoformat(), today.isoformat(),
             prior_from.isoformat(), prior_end.isoformat())).fetchall()
    result_rows = []
    totals = {}
    hide_payroll = not books_answers.may_see_payroll(database, user)
    for row in rows:
        current = round(float(row["current_amount"] or 0), 2)
        prior = round(float(row["prior_amount"] or 0), 2)
        if not (hide_payroll and books_answers.is_payroll_account(row["account_name"])): result_rows.append({
            "account_code": row["account_code"], "account_name": row["account_name"],
            "type": row["type"], "currency": row["currency"],
            "current_month": current, "previous_month": prior,
            "change": round(current-prior, 2),
        })
        currency_totals = totals.setdefault(row["currency"], {"current_month": 0.0, "previous_month": 0.0})
        sign = 1 if row["type"] == "income" else -1  # 2.9.157: the result (income less expenses), not their sum
        currency_totals["current_month"] += sign * current
        currency_totals["previous_month"] += sign * prior
    return {
        "ok": True, "intent": "profit_why", "rows": result_rows,
        "totals": {currency: {key: round(value, 2) for key, value in values.items()}
                   for currency, values in totals.items()},
        "filters_applied": [f"current_month={current_from.isoformat()}..{today.isoformat()}",
                            f"previous_month={prior_from.isoformat()}..{prior_end.isoformat()}"],
    }


EXAMPLES = ("net profit this year", "sales last month", "top customers", "overdue invoices", "cash and bank balance",
            "balance of <customer name>", "electricity expenses this year", "VAT this quarter", "stock value", "duplicate invoices")


def query_accountant(database, question, user=None, today=None):
    today = books_answers.reference_day(database, today)
    parsed = parse_question(question, today=today)
    intent = parsed["intent"]
    if intent == "order":
        return books_answers.refused(intent,
            "I only read the books: I do not enter, change, delete or post anything. Use the screen of this document; it asks you before it saves.")
    if intent == "income_tax":
        return books_answers.refused(intent,
            "I do not calculate the income tax here. The net profit is in my answers; the tax itself is in the income tax report, with the expenses that are not deductible.")
    if intent == "future":
        return books_answers.refused(intent,
            "I do not know: this time has not come and nothing is posted for it. Financial Projection and Cash Budget calculate an estimate from your own percentages.")
    if parsed["entities"].get("account") and not any(contains_word(_normalize(question), word) for word in INTENT_KEYWORDS["expense_report"]):
        if books_answers.named_party(database, question):  # "balance of Cedar Insurance": a supplier, not the insurance expense
            parsed = {**parsed, "intent": "account_balance", "entities": {k: v for k, v in parsed["entities"].items() if k != "account"}}; intent = "account_balance"
    away = books_answers.other_year(database, parsed["entities"])
    if away and intent not in ("unknown", "order", "ar_aging", "ap_aging", "duplicate_check", "cash_forecast"): return books_answers.refused(intent, away)
    ranges = parsed["entities"].get("ranges") or []
    if len(ranges) == 2 and intent in ("expense_report", "net_profit", "sales_total", "purchases_total"): return _two_periods(database, question, parsed, user, today)
    return _one_answer(database, question, parsed, user, today)


def _two_periods(database, question, parsed, user, today):
    """2.9.157: 'sales march vs april': the same answer for each period, and the difference."""
    from nanza.ai_accountant.responder import respond
    answers = []
    for name, start, end in parsed["entities"]["ranges"]:
        entities = {k: v for k, v in parsed["entities"].items() if k != "ranges"} | {"period": name, "date_from": start, "date_to": end}
        result = _one_answer(database, question, {**parsed, "entities": entities}, user, today)
        if not result.get("ok"): return result
        answers.append((f"{books_answers.shown(start)} to {books_answers.shown(end)}", respond(result)))
    totals = [answer.get("totals") or {} for _period, answer in answers]; codes = sorted({*totals[0], *totals[1]})
    change = {code: round(float(totals[0].get(code, 0)) - float(totals[1].get(code, 0)), 2) for code in codes}
    headline = " | ".join(f"{period}: {answer.get('headline') or answer['message']}" for period, answer in answers)
    rows = [[code, float(totals[0].get(code, 0)), float(totals[1].get(code, 0)), change[code]] for code in codes]
    tables = [books_answers.table("Comparison", ["Currency", answers[0][0], answers[1][0], "Change"], rows)]
    for period, answer in answers: tables += [{**item, "heading": item["heading"] if period in item["heading"] else f"{item['heading']} - {period}"} for item in answer.get("tables") or []]
    return {"ok": True, "intent": parsed["intent"], "headline": headline, "tables": tables, "where": answers[0][1].get("where", ""), "filters_applied": [p for p, _a in answers],
            "notes": list(dict.fromkeys(note for _p, answer in answers for note in answer.get("notes") or [])), "rows": [], "totals": change}


def _one_answer(database, question, parsed, user, today):
    intent = parsed["intent"]
    if intent == "expense_report":
        return query_expenses(database, question, user=user, today=today, parsed=parsed)
    if intent in ("ar_aging", "ap_aging"):
        return _aging(database, "sale" if intent == "ar_aging" else "purchase",
                      today=today)
    if intent == "cash_forecast":
        forecast = cash_forecast_13_week.build(database, today=today)
        return {"ok": True, "intent": intent, "rows": forecast["rows"],
                "totals": {}, "filters_applied": ["13-week cash forecast"],
                "assumptions": forecast["assumptions"]}
    if intent == "duplicate_check":
        from nanza.ai_accountant.anomaly import find_duplicates
        rows = find_duplicates(database, today=today)
        return {"ok": True, "intent": intent, "rows": rows, "totals": {},
                "filters_applied": ["same supplier, currency and amount within 7 days"]}
    if intent == "profit_why":
        return _profit_comparison(database, today=today, user=user)
    result = books_answers.answer(database, parsed, question, user=user, today=today)
    if result: return result
    if intent == "unknown":  # "electricity last month": no verb, but it names an expense account
        with database.connect() as connection: named, _names = _named_expense_accounts(connection, question)
        if named: return query_expenses(database, question, user=user, today=today, parsed={**parsed, "intent": "expense_report"})
    return {"ok": False, "intent": intent, "message": "I do not know: I did not understand this question, or the books do not hold it. You can ask, for example: " + "; ".join(EXAMPLES) + ".",
            "filters_applied": [], "rows": [], "totals": {}}
