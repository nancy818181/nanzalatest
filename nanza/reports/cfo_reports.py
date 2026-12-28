"""2.9.151: the reports a finance manager works with, all in one currency (every transaction converted).

- cfo_summary          one page: indicators, points of attention, full-year forecast, cash ahead, main clients and suppliers
- budget_performance   the month, the year to date and the full-year forecast against the company budget, by line, month and account
- cash_flow_statement  the cash of every month by origin (operating / investing / financing), tied to the cash and bank balance
- rolling_forecast     the next 12 months: profit and loss, cash, and three scenarios
- top_parties          clients and suppliers ranked: HT + VAT = Total, in USD and in LBP

Nothing is written in the books. Actual figures come from the posted ledger, the top clients and suppliers from the posted
documents, the budget from the saved company budget. A forecast is an estimate and says how it was made.
"""
from __future__ import annotations

import calendar
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP

import projection_model as pm
from database import display_date, iso_date

MONTHS = pm.MONTHS
ZERO = Decimal("0")
COSTS = ("cost_of_sales", "payroll", "operating", "depreciation", "finance", "income_tax")
# key, label, bold, "good" direction of a variance (+1 income / result, -1 cost)
PL = (("revenue", "Revenue", False, 1), ("cost_of_sales", "Cost of sales", False, -1), ("gross_profit", "GROSS PROFIT", True, 1),
      ("payroll", "Personnel charges", False, -1), ("operating", "Operating expenses", False, -1), ("other_income", "Other income", False, 1),
      ("ebitda", "EBITDA", True, 1), ("depreciation", "Depreciation & provisions", False, -1),
      ("finance", "Financial & non-operating charges", False, -1), ("profit_before_tax", "PROFIT BEFORE TAX", True, 1),
      ("income_tax", "Income tax", False, -1), ("net_profit", "NET PROFIT", True, 1))


def _r(value): return round(float(value or 0), 2)
def _cents(value): return Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
def _pct(part, whole): return round(part / whole * 100, 1) if abs(whole) > 0.004 else None
def _amount(value, currency):
    """2.9.163: the cents of USD and EUR are shown; LBP has none."""
    return f"{value:,.0f}" if currency == "LBP" else f"{value:,.2f}"
def _show(percent): return "" if percent is None else f"{percent:+,.1f}%"
def _share(part, whole): return "" if abs(whole) <= 0.004 else f"{part / whole * 100:,.1f}%"
def _month_end(year, month): return f"{year}-{month:02d}-{calendar.monthrange(year, month)[1]:02d}"
def _name(year, month): return f"{MONTHS[month - 1]} {year}"


def _step(year, month, by):
    index = year * 12 + month - 1 + by
    return index // 12, index % 12 + 1


def _number(options, key, default):
    value = options.get(key)
    if value in (None, ""): return float(default)
    try: return float(str(value).replace(",", "").rstrip("% "))
    except ValueError: raise ValueError(f"'{value}' is not a number")


def _period(options, now=None):
    """(year, month): the month chosen, else the last complete month of the year (December of a past year)."""
    today = now or datetime.now(); year = int(options.get("year") or today.year)
    if options.get("month"): month = int(options["month"])
    elif year < today.year: month = 12
    else: month = max(1, today.month - 1)
    if not 1 <= month <= 12: raise ValueError("Choose a month from 1 to 12")
    return year, month


def _currency(db, options):
    currency = str(options.get("currency") or "USD").upper()
    if currency not in db.currency_codes(): raise ValueError("Choose one of the company currencies")
    return currency


class _Books:
    """One company year read once for the whole report: the summary asks for the same posted lines several times."""
    def __init__(self, db): self._db = db; self._read = {}
    def __getattr__(self, name): return getattr(self._db, name)

    def posted(self, currency, first="0000-01-01", last="9999-12-31"):
        if currency not in self._read: self._read[currency] = self._db._converted_lines(currency)
        return [row for row in self._read[currency] if first <= row["iso_date"] <= last]

    def balances(self, currency, last):
        """[(digits, code, name, balance)] of the balance-sheet accounts (1-5), debit positive."""
        found = {}
        for row in self.posted(currency, last=last):
            digits = "".join(ch for ch in str(row["code"]) if ch.isdigit())
            if digits[:1] not in "12345": continue
            item = found.setdefault(row["code"], [digits, row["code"], row["name_en"] or "", ZERO]); item[3] += Decimal(str(row["signed"].get(currency) or 0))
        return [tuple(item) for _code, item in sorted(found.items())]

    def opening_entries(self):
        with self._db.connect() as connection:
            return {row["id"] for row in connection.execute("SELECT id FROM journal_entries WHERE source_type='opening' OR COALESCE(voucher_type,'')='04'")}


# ---------------------------------------------------------------- the books, month by month
def monthly_accounts(db, year, currency):
    """{code: {"name","type","line","months":[12]}} - the same posted lines as the Profit & Loss, read once."""
    accounts = {}
    if db is None: return accounts
    for row in db.posted(currency, f"{year}-01-01", f"{year}-12-31"):
        kind = row["account_type"]
        if kind not in ("income", "expense"): continue
        value = Decimal(str(row["signed"].get(currency) or 0))
        item = accounts.setdefault(row["code"], {"name": row["name_en"] or "", "type": kind, "line": pm.line_of(row["code"], kind), "months": [ZERO] * 12})
        item["months"][int(row["iso_date"][5:7]) - 1] += -value if kind == "income" else value
    for item in accounts.values(): item["months"] = [float(v) for v in item["months"]]
    return accounts


def monthly_budget(dbs, year, currency):
    """The company budget of the year, by account and month (an annual amount alone is spread evenly)."""
    for db in dbs:
        if db is None: continue
        accounts = {}
        for line in db.list_budgets(year, currency):
            months = [float(v or 0) for v in line["months"]]
            if not any(months) and line.get("annual"): months = [float(line["annual"]) / 12] * 12
            if not any(months): continue
            code = line["account_code"]; kind = line.get("account_type")
            if kind not in ("income", "expense"): kind = "income" if str(code).startswith("7") else "expense"
            accounts[code] = {"name": line.get("account_name") or "", "type": kind, "line": pm.line_of(code, kind), "months": months}
        if accounts: return accounts
    return {}


def _lines(accounts, months):
    totals = {key: 0.0 for key, _en, _ar in pm.LINES}
    for item in accounts.values(): totals[item["line"]] += sum(item["months"][m - 1] for m in months)
    return totals


def _statement(accounts, months): return pm._statement(_lines(accounts, months))


def _compare(actual, planned, good):
    """[actual, planned, difference, %, reading]"""
    gap = _r(_r(actual) - _r(planned))
    reading = "On budget" if abs(gap) < 0.005 else "Favourable" if gap * good > 0 else "Unfavourable"
    return [_r(actual), _r(planned), gap, _show(_pct(gap, abs(planned))), reading]


def _company(db):
    try: return db.settings().get("company_name") or "-"
    except (ValueError, KeyError, RuntimeError, OSError): return "-"


# ---------------------------------------------------------------- budget against actual, with the full-year forecast
def _forecast_months(actual, budget, month, method):
    """Months after `month`: the budget, or the average of the actual months. Returns {code: item} with 12 months."""
    result = {}
    for code in set(actual) | set(budget):
        a, b = actual.get(code), budget.get(code); base = a or b
        known = list(a["months"][:month]) if a else [0.0] * month
        if method == "budget": rest = (b["months"][month:] if b else [0.0] * (12 - month))
        else: rest = [sum(known) / month] * (12 - month)
        result[code] = {"name": base["name"] or (b or {}).get("name", ""), "type": base["type"], "line": base["line"], "months": known + list(rest)}
    return result


def budget_performance(db, options, prior_db=None, home_db=None):
    year, month = _period(options); currency = _currency(db, options)
    actual = monthly_accounts(db, year, currency); budget = monthly_budget((db, home_db), year, currency)
    if not actual and not budget: raise ValueError(f"No posted income or expense and no budget in {year} ({currency})")
    has_budget = bool(budget); method = str(options.get("forecast") or "budget")
    if not has_budget: method = "average"
    done = range(1, month + 1); forecast = _forecast_months(actual, budget, month, method)
    now, now_b = _statement(actual, [month]), _statement(budget, [month])
    ytd, ytd_b = _statement(actual, done), _statement(budget, done)
    full, full_b = _statement(forecast, range(1, 13)), _statement(budget, range(1, 13))
    before = _statement(monthly_accounts(prior_db, year - 1, currency), done) if prior_db else None
    sections = []; bold = [i for i, line in enumerate(PL) if line[2]]
    def table(heading, a, b, first):
        rows = [[label] + (_compare(a[key], b[key], good) if has_budget else [_r(a[key]), "", "", "", ""]) for key, label, _b, good in PL]
        return {"short": "Year to date", "heading": heading, "headers": ["Item", first, "Budget", "Variance", "Variance %", "Reading"], "rows": rows, "total_rows": bold}
    rows = []
    for key, label, _bold, good in PL:
        row = [label]
        for a, b in ((now, now_b), (ytd, ytd_b), (full, full_b)):
            values = _compare(a[key], b[key], good); row += values[:4] if has_budget else [values[0], "", "", ""]
        rows.append(row)
    sections.append({"short": "Budget performance", "heading": f"Budget performance ({currency})",
                     "headers": ["Item", f"{_name(year, month)}", "Budget", "Variance", "%", "Year to date", "Budget YTD", "Variance YTD", "% YTD",
                                 "Full-year forecast", "Annual budget", "Variance year", "% year"],
                     "rows": rows, "total_rows": bold,
                     "chart": {"title": f"Budget and forecast {year}", "series": ["Annual budget", "Full-year forecast"], "categories": ["Revenue", "Gross profit", "EBITDA", "Net profit"],
                               "values": [[full_b[k] for k in ("revenue", "gross_profit", "ebitda", "net_profit")], [full[k] for k in ("revenue", "gross_profit", "ebitda", "net_profit")]]}})
    if has_budget: sections.append(table(f"Year to date, Jan - {_name(year, month)}: reading of the variances", ytd, ytd_b, "Actual"))
    # month by month
    rows = []; run = run_b = 0.0
    for m in range(1, 13):
        a = _statement(forecast, [m]); b = _statement(budget, [m]); costs = a["revenue"] + a["other_income"] - a["net_profit"]
        costs_b = b["revenue"] + b["other_income"] - b["net_profit"]; run += a["net_profit"]; run_b += b["net_profit"]
        rows.append([_name(year, m), "Actual" if m <= month else "Forecast", _r(a["revenue"]), _r(b["revenue"]) if has_budget else "", _r(costs), _r(costs_b) if has_budget else "",
                     _r(a["net_profit"]), _r(b["net_profit"]) if has_budget else "", _r(run), _r(run_b) if has_budget else ""])
    costs = full["revenue"] + full["other_income"] - full["net_profit"]; costs_b = full_b["revenue"] + full_b["other_income"] - full_b["net_profit"]
    rows.append([f"YEAR {year}", "", _r(full["revenue"]), _r(full_b["revenue"]) if has_budget else "", _r(costs), _r(costs_b) if has_budget else "",
                 _r(full["net_profit"]), _r(full_b["net_profit"]) if has_budget else "", _r(run), _r(run_b) if has_budget else ""])
    sections.append({"short": "Month by month", "heading": f"Month by month ({currency})",
        "headers": ["Month", "Basis", "Revenue", "Budget revenue", "Total costs", "Budget costs", "Result", "Budget result",
                                                                              "Result to date", "Budget to date"], "rows": rows, "total_rows": [12]})
    # by account
    if has_budget:
        rows = []; unplanned = []
        for code in sorted(set(actual) | set(budget)):
            a, b = actual.get(code), budget.get(code); item = a or b; good = 1 if item["type"] == "income" else -1
            real = sum(a["months"][:month]) if a else 0.0; plan = sum(b["months"][:month]) if b else 0.0; annual = sum(b["months"]) if b else 0.0
            if not b:
                if abs(real) >= 0.005: unplanned.append([code, item["name"], item["type"].title(), _r(real)])
                continue
            values = _compare(real, plan, good)
            rows.append([code, item["name"], _r(annual), values[1], values[0], values[2], values[3], values[4], _share(real, annual), _r(annual - real)])
        sections.append({"short": "By account", "heading": f"By account, year to date ({currency})",
            "headers": ["Account", "Name", "Annual budget", "Budget YTD", "Actual YTD", "Variance", "Variance %", "Reading",
                                                                                         "Used", "Left for the year"], "rows": rows, "total_rows": []})
        if unplanned: sections.append({"short": "Without a budget", "heading": "Posted without a budget line", "headers": ["Account", "Name", "Type", f"Actual YTD ({currency})"],
                                       "rows": sorted(unplanned, key=lambda r: -abs(r[3])), "total_rows": []})
    if before is not None:
        rows = [[label, _r(ytd[key]), _r(before[key]), _r(ytd[key] - before[key]), _show(_pct(ytd[key] - before[key], abs(before[key])))] for key, label, _b, _g in PL]
        sections.append({"short": "Against last year", "heading": f"Year to date against the same months of {year - 1}",
            "headers": ["Item", str(year), str(year - 1), "Change", "Change %"], "rows": rows, "total_rows": bold})
    how = "actual months + the budget of the months left" if method == "budget" else f"actual months + the average of the {month} actual month(s) for the months left"
    meta = [f"Company: {_company(db)}   Currency: {currency}", f"Actual: posted entries Jan - {_name(year, month)}   Full-year forecast: {how}."]
    if not has_budget: meta.append(f"No company budget is saved for {year} in {currency}: the budget columns are empty (Financial Reports > Budget & Projection > Budget).")
    meta.append("Variance = actual less budget. Favourable: more income or less cost than the budget.")
    return {"title": f"Budget Performance {year}", "meta": meta, "sections": sections, "has_budget": has_budget, "year": year, "month": month, "currency": currency,
            "figures": {"month": now, "ytd": ytd, "ytd_budget": ytd_b, "year": full, "year_budget": full_b, "last_year": before}}


# ---------------------------------------------------------------- cash flow statement, month by month
CASH_ROWS = (("customers", "Received from customers", "operating"), ("suppliers", "Paid to suppliers", "operating"), ("payroll", "Salaries and NSSF", "operating"),
             ("expenses", "Expenses paid directly", "operating"), ("taxes", "VAT and taxes", "operating"), ("other", "Other operating movements", "operating"),
             ("assets", "Fixed assets bought / sold", "investing"), ("equity", "Capital, partners and loans", "financing"))


def _is_cash(digits): return digits.startswith(("51", "53"))


def _cash_origin(digits, has_income, has_cost):
    """The origin of a cash movement, from the account on the other side of the entry."""
    if digits.startswith(("41", "70", "71", "72", "73")): return "customers"
    if digits.startswith(("40", "60", "61", "3")): return "suppliers"
    if digits.startswith(("42", "43", "63")): return "payroll"
    if digits.startswith("442") and has_income: return "customers"  # the VAT of a cash sale / a cash purchase follows it
    if digits.startswith("442") and has_cost: return "expenses"
    if digits.startswith(("44", "69")): return "taxes"
    if digits.startswith("2"): return "assets"
    if digits.startswith(("1", "45", "52")): return "equity"
    if digits.startswith("6"): return "expenses"
    return "other"


def cash_movements(db, year, currency):
    """{"opening", "months": [{origin: Decimal}] * 12, "closing": [12]} - closing = the ledger balance of 51 / 53."""
    lines = db.posted(currency, last=f"{year}-12-31"); start = f"{year}-01-01"; openings = db.opening_entries()
    opening = ZERO; months = [{key: ZERO for key, _l, _g in CASH_ROWS} for _ in range(12)]; change = [ZERO] * 12; entries = {}
    for row in lines:
        digits = "".join(ch for ch in str(row["code"]) if ch.isdigit()); value = Decimal(str(row["signed"].get(currency) or 0))
        if row["iso_date"] < start or row["entry_id"] in openings:
            if _is_cash(digits): opening += value
            continue
        entries.setdefault(row["entry_id"], []).append((digits, value, int(row["iso_date"][5:7]) - 1))
        if _is_cash(digits): change[int(row["iso_date"][5:7]) - 1] += value
    for parts in entries.values():
        if not any(_is_cash(digits) for digits, _v, _m in parts): continue
        income = any(d.startswith("7") for d, _v, _m in parts); cost = any(d.startswith("6") for d, _v, _m in parts)
        for digits, value, month in parts:
            if not _is_cash(digits): months[month][_cash_origin(digits, income, cost)] -= value
    closing = []; balance = opening
    for value in change: balance += value; closing.append(balance)
    return {"opening": opening, "months": months, "closing": closing}


def cash_flow_statement(db, options, prior_db=None, home_db=None):
    year, month = _period(options); currency = _currency(db, options); data = cash_movements(db, year, currency); count = month
    cells = {key: [_cents(data["months"][m][key]) for m in range(count)] for key, _l, _g in CASH_ROWS}
    closing = [_cents(data["closing"][m]) for m in range(count)]; opening = [_cents(data["opening"])] + closing[:-1]
    groups = {g: [sum((cells[key][m] for key, _l, group in CASH_ROWS if group == g), ZERO) for m in range(count)] for g in ("operating", "investing", "financing")}
    net = [closing[m] - opening[m] for m in range(count)]
    difference = [net[m] - sum(groups[g][m] for g in groups) for m in range(count)]
    rows = []; totals = []
    def add(label, values, bold=False, total=None):
        if bold: totals.append(len(rows))
        rows.append([label] + [float(v) for v in values] + [float(sum(values, ZERO) if total is None else total)])
    add("OPENING CASH AND BANKS", opening, True, opening[0])
    for key, label, group in CASH_ROWS:
        if group == "operating": add(label, cells[key])
    add("Cash from operations", groups["operating"], True)
    add("Fixed assets bought / sold", groups["investing"]); add("Capital, partners and loans", groups["financing"])
    if any(difference): add("Exchange and rounding difference", difference)
    add("NET CHANGE IN CASH", net, True); add("CLOSING CASH AND BANKS", closing, True, closing[-1])
    headers = ["Item"] + [_name(year, m + 1) for m in range(count)] + ["Total"]
    sections = [{"heading": f"Cash flow statement ({currency})", "headers": headers, "rows": rows, "total_rows": totals,
                 "chart": {"title": f"Cash by month {year}", "series": ["Net change", "Closing cash"], "categories": [MONTHS[m] for m in range(count)],
                           "values": [[float(v) for v in net], [float(v) for v in closing]]}}]
    negative = [_name(year, m + 1) for m in range(count) if closing[m] < 0]
    accounts = {code: (name, value) for digits, code, name, value in db.balances(currency, _month_end(year, month)) if _is_cash(digits)}
    detail = [[code, name, float(_cents(value))] for code, (name, value) in sorted(accounts.items()) if abs(value) >= Decimal("0.005")]
    detail.append(["", "TOTAL", float(closing[-1])])
    sections.append({"short": "Cash and bank accounts", "heading": f"Cash and bank accounts at {display_date(_month_end(year, month))}",
        "headers": ["Account", "Name", f"Balance ({currency})"], "rows": detail, "total_rows": [len(detail) - 1]})
    meta = [f"Company: {_company(db)}   Currency: {currency}   Period: Jan - {_name(year, month)}",
            "Posted entries on cash and banks (51 / 53), sorted by the account on the other side of the entry. Closing cash = the ledger balance."]
    if negative: meta.append("Cash is negative at the end of: " + ", ".join(negative) + ". Check the opening balance and the missing receipts.")
    return {"title": f"Cash Flow Statement {year}", "meta": meta, "sections": sections, "year": year, "month": month, "currency": currency,
            "closing": float(closing[-1]), "operating": [float(v) for v in groups["operating"]]}


# ---------------------------------------------------------------- the next 12 months
PLAN_ROWS = (("investments", "Investments to pay"), ("taxes", "Taxes to pay (VAT, income tax)"), ("financing", "Loans / capital: received +, repaid -"))


def _days_open(balance, history):
    """Days of activity (30 a month) contained in an open balance, counting back from the last month.
    Returns (days, part older than the known months)."""
    left = balance; days = 0.0
    if balance <= 0: return 0.0, balance
    for amount in list(reversed(history))[:6]:  # what is older than six months counts as an old balance
        amount = max(0.0, amount)
        if left <= amount and amount > 0: return days + 30 * left / amount, 0.0
        left -= amount; days += 30
    return days, left


def _open_for(days, activity):
    total = 0.0
    for amount in reversed(activity):
        if days <= 0: break
        total += max(0.0, amount) * min(1.0, days / 30); days -= 30
    return total


def rolling_forecast(db, options, prior_db=None, home_db=None):
    year, month = _period(options); currency = _currency(db, options)
    growth = _number(options, "revenue_pct", 0); cost_growth = _number(options, "cost_pct", 0); spread = _number(options, "spread", 10)
    tax_rate = _number(options, "tax", 17); floor = _number(options, "minimum_cash", 0)
    this = monthly_accounts(db, year, currency); last = monthly_accounts(prior_db, year - 1, currency) if prior_db else {}
    history = []  # [(year, month, lines)] of the last 12 months, from the first month with activity
    for back in range(11, -1, -1):
        y, m = _step(year, month, -back); source = this if y == year else last if y == year - 1 else {}
        history.append((y, m, _lines(source, [m]) if source else {key: 0.0 for key, _e, _a in pm.LINES}))
    while history and not any(abs(v) > 0.004 for v in history[0][2].values()): history.pop(0)
    targets = [_step(year, month, i) for i in range(1, 13)]
    budgets = {y: monthly_budget((db, home_db), y, currency) for y in {t[0] for t in targets}}
    if not history and not any(budgets.values()): raise ValueError(f"No posted income or expense up to {_name(year, month)} and no budget: there is nothing to forecast from")
    seasonal = len(history) == 12; known = {(y, m): lines for y, m, lines in history}
    average = {key: sum(lines[key] for _y, _m, lines in history) / len(history) if history else 0.0 for key, _e, _a in pm.LINES}
    balances = {"cash": 0.0, "customers": 0.0, "suppliers": 0.0}
    for digits, _code, _account, value in db.balances(currency, _month_end(year, month)):
        value = float(value)
        if _is_cash(digits): balances["cash"] += value
        elif digits.startswith("41"): balances["customers"] += value
        elif digits.startswith("40"): balances["suppliers"] -= value
    revenue_past = [lines["revenue"] for _y, _m, lines in history]; spend_past = [lines["cost_of_sales"] + lines["operating"] for _y, _m, lines in history]
    dso, old_customers = _days_open(balances["customers"], revenue_past); dpo, old_suppliers = _days_open(balances["suppliers"], spend_past)
    plan = options.get("plan") or {}
    def planned(key, index):
        values = plan.get(key) or []
        try: return float(values[index] or 0)
        except (IndexError, TypeError, ValueError): return 0.0
    def scenario(points):
        months = []; revenue, spend = list(revenue_past), list(spend_past); cash = balances["cash"]; customers, suppliers = balances["customers"], balances["suppliers"]
        for index, (y, m) in enumerate(targets):
            if budgets[y]: lines = _lines(budgets[y], [m]); basis = "Budget"; up = cost_up = 0.0
            else:
                lines = dict(known[_step(y, m, -12)]) if seasonal else dict(average); basis = "Same month last year" if seasonal else "Average"
                up, cost_up = growth, cost_growth
            up += points; revenue_before = lines["revenue"]; lines["revenue"] *= 1 + up / 100
            lines["cost_of_sales"] *= 1 + up / 100 if revenue_before else 1 + cost_up / 100
            for key in ("payroll", "operating", "finance"): lines[key] *= 1 + cost_up / 100
            if basis != "Budget" or not lines["income_tax"]:
                before = lines["revenue"] + lines["other_income"] - sum(lines[k] for k in COSTS if k != "income_tax")
                lines["income_tax"] = max(0.0, before) * tax_rate / 100
            s = pm._statement(lines); revenue.append(s["revenue"]); spend.append(s["cost_of_sales"] + s["operating"])
            new_customers = old_customers + _open_for(dso, revenue); new_suppliers = old_suppliers + _open_for(dpo, spend)
            received = s["revenue"] - (new_customers - customers); paid = s["cost_of_sales"] + s["operating"] - (new_suppliers - suppliers)
            customers, suppliers = new_customers, new_suppliers
            operating = received - paid - s["payroll"] + s["other_income"] - s["finance"]
            invest, taxes, financing = planned("investments", index), planned("taxes", index), planned("financing", index)
            opening = cash; cash = opening + operating - invest - taxes + financing
            months.append({"label": _name(y, m), "basis": basis, "statement": s, "opening": opening, "received": received, "paid": -paid, "payroll": -s["payroll"],
                           "other": s["other_income"] - s["finance"], "operating": operating, "investments": -invest, "taxes": -taxes, "financing": financing,
                           "net": cash - opening, "closing": cash})
        return months
    base = scenario(0.0); labels = [x["label"] for x in base]
    pl_rows = [["Based on"] + [x["basis"] for x in base] + [""]]; bold = []
    for key, label, strong, _good in PL:
        if strong: bold.append(len(pl_rows))
        pl_rows.append([label] + [_r(x["statement"][key]) for x in base] + [_r(sum(x["statement"][key] for x in base))])
    cash_rows = []; cash_bold = []
    for key, label, strong in (("opening", "OPENING CASH", True), ("received", "Received from customers", False), ("paid", "Paid to suppliers and expenses", False),
                               ("payroll", "Salaries and NSSF", False), ("other", "Other income less financial charges", False), ("operating", "Cash from operations", True),
                               ("investments", "Investments to pay", False), ("taxes", "Taxes to pay", False), ("financing", "Loans / capital", False),
                               ("net", "NET CHANGE IN CASH", True), ("closing", "CLOSING CASH", True)):
        if strong: cash_bold.append(len(cash_rows))
        total = base[0]["opening"] if key == "opening" else base[-1]["closing"] if key == "closing" else sum(x[key] for x in base)
        cash_rows.append([label] + [_r(x[key]) for x in base] + [_r(total)])
    scenarios = [("Pessimistic", scenario(-spread)), ("Base", base), ("Optimistic", scenario(spread))]; rows = []
    for name, months in scenarios:
        low = min(months, key=lambda x: x["closing"]); short = [x["label"] for x in months if x["closing"] < floor]
        rows.append([name, _r(sum(x["statement"]["revenue"] for x in months)), _r(sum(x["statement"]["net_profit"] for x in months)), _r(months[-1]["closing"]),
                     _r(low["closing"]), low["label"], short[0] if short else "None"])
    sections = [{"short": "Profit and loss", "heading": f"Profit and loss, next 12 months ({currency})", "headers": ["Item"] + labels + ["12 months"], "rows": pl_rows, "total_rows": bold,
                 "chart": {"title": "Next 12 months", "series": ["Revenue", "EBITDA", "Net profit"], "categories": [x[:3] for x in labels],
                           "values": [[x["statement"][k] for x in base] for k in ("revenue", "ebitda", "net_profit")]}},
                {"short": "Cash", "heading": f"Cash, next 12 months ({currency})", "headers": ["Item"] + labels + ["12 months"], "rows": cash_rows, "total_rows": cash_bold,
                 "chart": {"title": "Cash of the next 12 months", "series": ["Net change", "Closing cash"], "categories": [x[:3] for x in labels],
                           "values": [[x["net"] for x in base], [x["closing"] for x in base]]}},
                {"heading": f"Scenarios: revenue {spread:g} points lower or higher ({currency})",
                 "headers": ["Scenario", "Revenue", "Net profit", "Cash after 12 months", "Lowest cash", "In", f"First month under {_amount(floor, currency)}"], "rows": rows, "total_rows": [1],
                 "chart": {"title": "Closing cash by scenario", "series": [n for n, _m in scenarios], "categories": [x[:3] for x in labels],
                     "values": [[x["closing"] for x in m] for _n, m in scenarios]}},
                {"short": "Assumptions", "heading": "How the forecast is made", "headers": ["Assumption", "Value"], "total_rows": [], "rows": [
                    ["Months with a saved budget", "the budget of the month"],
                    ["Months without a budget", "the same month one year before" if seasonal else f"the average of the last {len(history)} month(s)"],
                    ["Revenue change % (months without a budget)", growth], ["Cost change % (months without a budget)", cost_growth], ["Income tax % of the profit", tax_rate],
                    ["Customer collection days (from the open balance)", round(dso, 0)], ["Supplier payment days (from the open balance)", round(dpo, 0)],
                    [f"Customer balances older than the known months ({currency})", _r(old_customers)], [f"Supplier balances older than the known months ({currency})", _r(old_suppliers)],
                    [f"Minimum cash wanted ({currency})", floor]]}]
    meta = [f"Company: {_company(db)}   Currency: {currency}   Start: posted books at {display_date(_month_end(year, month))}",
            "Cash: collections and payments follow the collection and payment days above; old balances stay open; VAT, income tax, investments and loans count only as typed in the plan.",
            "A forecast is an estimate, not a guarantee."]
    return {"title": f"12-Month Forecast from {labels[0]}", "meta": meta, "sections": sections, "months": base, "scenarios": {n: m for n, m in scenarios},
            "year": year, "month": month, "currency": currency, "minimum": floor}


# ---------------------------------------------------------------- top clients and suppliers, USD and LBP
def top_parties(db, options, prior_db=None, home_db=None):
    """HT + VAT = Total of every client (sales) and supplier (purchases), each document valued in USD and in LBP at the rate of
    its date. Credit notes are deducted; sales and purchases entered as journal vouchers count (2.9.152). The same documents as Business Reports > Top Clients / Top Suppliers."""
    from business_reports import _Converter, _documents
    from voucher_sales import voucher_documents
    start, end = iso_date(options.get("date_from")), iso_date(options.get("date_to"))
    if start > end: raise ValueError("Date From cannot be after Date To")
    try: limit = max(1, min(500, int(options.get("top") or 10)))
    except ValueError: raise ValueError("Top must be a number")
    notes = []; show = str(options.get("show") or "both"); usd, lbp = _Converter(db, "USD"), _Converter(db, "LBP"); sections = []; result = {}
    def d(value): return Decimal(str(value or 0))
    for side, kind, who, heading in (("clients", "sale", "Client", "Top clients - sales"), ("suppliers", "purchase", "Supplier", "Top suppliers - purchases")):
        if show not in ("both", side): continue
        totals = {}
        for doc in [*_documents(db, kind, start, end, options, lines=False), *voucher_documents(db, kind, start, end)]:
            row = totals.setdefault((doc["party_id"], doc["party_name"] or "-"), {"tax": doc.get("party_vat_number") or doc.get("party_mof_number") or "", "count": 0, "v": [ZERO] * 4})
            ht, vat = d(doc["subtotal"]) * doc["sign"], d(doc["vat"]) * doc["sign"]
            valued = doc.get("values")  # a voucher (2.9.152): as the ledger values it
            for index, value in enumerate((*valued["USD"], *valued["LBP"]) if valued else (usd(ht, doc["currency"], doc["iso_date"]), usd(vat, doc["currency"], doc["iso_date"]),
                                           lbp(ht, doc["currency"], doc["iso_date"]), lbp(vat, doc["currency"], doc["iso_date"]))): row["v"][index] += value
            row["count"] += 1
        ranked = [(name, item["tax"], item["count"], [_cents(v) for v in item["v"]]) for (_id, name), item in totals.items()]
        ranked.sort(key=lambda r: (-(r[3][0] + r[3][1]), r[0].casefold())); grand = sum((r[3][0] + r[3][1] for r in ranked), ZERO)
        def line(rank, name, tax, count, v):
            total = v[0] + v[1]
            return [rank, name, f"{total / grand * 100:.1f}%" if grand else "", v[0], v[1], total, v[2], v[3], v[2] + v[3], count, tax]
        rows = [line(i, *item) for i, item in enumerate(ranked[:limit], 1)]
        def add(label, group): return line("", label, "", sum(g[2] for g in group), [sum((g[3][i] for g in group), ZERO) for i in range(4)])
        if ranked[limit:]: rows.append(add(f"Others ({len(ranked) - limit})", ranked[limit:]))
        rows.append(add("TOTAL", ranked))
        sections.append({"short": "Clients" if side == "clients" else "Suppliers", "heading": f"{heading}, {display_date(start)} to {display_date(end)}",
                         "headers": ["Rank", who, "Share", "HT USD", "VAT USD", "Total USD", "HT LBP", "VAT LBP", "Total LBP", "Documents", "VAT No."],
                         "share_column": 2, "whole_lbp": True,
                         "rows": rows, "total_rows": [len(rows) - 1], "chart": {"title": heading, "series": ["Total USD"], "categories": [str(r[0])[:18] for r in ranked[:min(limit, 10)]],
                                                                                 "values": [[float(r[3][0] + r[3][1]) for r in ranked[:min(limit, 10)]]]}})
        people = "Clients" if side == "clients" else "Suppliers"
        if grand > 0:  # the report in one sentence, above the table
            part = lambda count: f"{sum((r[3][0] + r[3][1] for r in ranked[:count]), ZERO) / grand * 100:.1f}%"
            facts = [f"{people}: {len(ranked)}", f"Total with VAT: {grand:,.2f} USD", f"Largest: {ranked[0][0]} ({part(1)})"]
            if len(ranked) > 3: facts.append(f"First 3 together: {part(3)}")
            notes.append("   |   ".join(facts))
        else: notes.append(f"{people}: nothing in this period")
        result[side] = {"rows": [[r[0], float(r[3][0] + r[3][1])] for r in ranked], "total": float(grand)}
    meta = [f"Company: {_company(db)}   Period: {display_date(start)} to {display_date(end)}",
            *notes,
            "HT + VAT = Total. Every posted invoice and every sale or purchase entered as a journal voucher, in USD and in LBP; credit notes deducted. "
            "Expenses entered without a supplier are not included."]
    return {"title": "Top Clients and Suppliers", "meta": meta, "screen_notes": [*notes, meta[-1]], "sections": sections, "sides": result}


# ---------------------------------------------------------------- one page for the management
def cfo_summary(db, options, prior_db=None, home_db=None):
    year, month = _period(options); currency = _currency(db, options); end = _month_end(year, month); start = f"{year}-01-01"
    budget = budget_performance(db, {**options, "year": year, "month": month}, prior_db, home_db); f = budget["figures"]; ytd, plan, before = f["ytd"], f["ytd_budget"], f["last_year"]
    has_budget = budget["has_budget"]
    try: ahead = rolling_forecast(db, {**options, "year": year, "month": month}, prior_db, home_db)
    except ValueError: ahead = None
    groups = {key: 0.0 for key in ("cash", "customers", "suppliers", "stock", "loans", "receivable", "payable")}
    for digits, _code, _account, value in db.balances(currency, end):
        value = float(value)
        if digits.startswith("5"): groups["cash"] += value
        elif digits.startswith("41"): groups["customers"] += value
        elif digits.startswith("40"): groups["suppliers"] -= value
        elif digits.startswith("3"): groups["stock"] += value
        elif digits.startswith("16"): groups["loans"] -= value
        elif digits.startswith("4"): groups["receivable" if value > 0 else "payable"] += abs(value)
    days = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
    costs = ytd["revenue"] + ytd["other_income"] - ytd["net_profit"]; monthly_cost = (costs - ytd["depreciation"]) / month
    purchases = ytd["cost_of_sales"] + ytd["operating"]
    current = groups["cash"] + groups["customers"] + groups["stock"] + groups["receivable"]; due = groups["suppliers"] + groups["payable"]
    dso = groups["customers"] / ytd["revenue"] * days if ytd["revenue"] > 0 else None; dpo = groups["suppliers"] / purchases * days if purchases > 0 else None
    from business_reports import ageing
    late = {}
    for side in ("receivables", "payables"):
        rows = ageing(db, {"side": side, "date_to": display_date(end), "basis": currency, "detail": False})["sections"][0]["rows"]
        late[side] = sum(float(row[1] or 0) for row in rows if "day" in str(row[0]).lower())
    parties = top_parties(db, {"date_from": start, "date_to": end, "top": 5}); clients = parties["sides"]["clients"]
    share = clients["rows"][0][1] / clients["total"] * 100 if clients["rows"] and clients["total"] > 0 else None
    alerts = []
    def judge(condition, text):
        if condition: alerts.append(text)
        return "Attention" if condition else "Good"
    def money(value): return f"{_amount(value, currency)} {currency}"
    def row(label, value, budgeted="", earlier="", reading=""): return [label, value, budgeted, earlier, reading]
    def pl(key, label, good=1):
        gap = _pct(ytd[key] - plan[key], abs(plan[key])) if has_budget else None; reading = ""
        if gap is not None:
            bad = gap * good < -5
            reading = judge(bad, f"{label} of the year to date is {abs(gap):,.1f}% {'under' if gap < 0 else 'over'} the budget ({money(ytd[key])} against {money(plan[key])}).")
        return row(label, _r(ytd[key]), _r(plan[key]) if has_budget else "", _r(before[key]) if before else "", reading)
    def margin(s, key): return _share(s[key], s["revenue"]) if s and s["revenue"] > 0 else ""
    results = [pl("revenue", "Revenue"), pl("gross_profit", "Gross profit"),
               row("Gross margin %", margin(ytd, "gross_profit"), margin(plan, "gross_profit") if has_budget else "", margin(before, "gross_profit")),
               pl("payroll", "Personnel charges", -1), pl("operating", "Operating expenses", -1), pl("ebitda", "EBITDA"),
               row("Net profit", _r(ytd["net_profit"]), _r(plan["net_profit"]) if has_budget else "", _r(before["net_profit"]) if before else "",
                   judge(ytd["net_profit"] < 0, f"The year to date shows a loss of {money(-ytd['net_profit'])}.")),
               row("Net margin %", margin(ytd, "net_profit"), margin(plan, "net_profit") if has_budget else "", margin(before, "net_profit"))]
    low = min(ahead["months"], key=lambda x: x["closing"]) if ahead else None; floor = ahead["minimum"] if ahead else 0.0
    runway = groups["cash"] / monthly_cost if monthly_cost > 0 else None; ratio = current / due if due > 0.004 else None
    late_share = late["receivables"] / groups["customers"] * 100 if groups["customers"] > 0.004 else None
    unmatched = late["receivables"] > max(groups["customers"], 0) * 1.01 + 0.01  # receipts entered as vouchers, never linked to their invoices
    if unmatched: late_text = f"Overdue invoices ({money(late['receivables'])}) are more than the customer balance ({money(groups['customers'])}): some receipts are not matched with their invoices."
    else: late_text = f"{late_share or 0:,.0f}% of the customer balance is overdue ({money(late['receivables'])})."
    cash = [["Cash and banks", _r(groups["cash"]), judge(groups["cash"] < 0, f"Cash and banks are negative in the books: {money(groups['cash'])}.")],
            ["Months of costs covered by the cash", "" if runway is None else round(runway, 1),
                "" if runway is None else judge(runway < 1, f"The cash covers {max(runway, 0):,.1f} month(s) of costs.")]]
    if low: cash.append([f"Lowest cash of the next 12 months ({low['label']})", _r(low["closing"]),
                         judge(low["closing"] < floor, f"The forecast cash falls to {money(low['closing'])} in {low['label']}: plan collections, payments or financing.")])
    late_bills = f"Overdue supplier invoices ({money(late['payables'])}) are more than the cash available."
    cash += [["Customers", _r(groups["customers"]), ""],
             ["Customers: overdue invoices", _r(late["receivables"]), "" if late_share is None else judge(late_share > 25, late_text)],
             ["Customer collection days (DSO)", "" if dso is None else round(dso), "" if dso is None else judge(dso > 90, f"Customers pay after {dso:,.0f} days on average.")],
             ["Suppliers", _r(groups["suppliers"]), ""], ["Suppliers: overdue invoices", _r(late["payables"]), judge(late["payables"] > max(groups["cash"], 0) and late["payables"] > 0.004,
                                                                                                               late_bills)],
             ["Supplier payment days (DPO)", "" if dpo is None else round(dpo), ""], ["Stock", _r(groups["stock"]), ""], ["Loans and long-term debts (16)", _r(groups["loans"]), ""],
             ["Current ratio (current assets / current liabilities)", "" if ratio is None else round(ratio, 2),
                 "" if ratio is None else judge(ratio < 1, f"Current liabilities are more than current assets (ratio {ratio:,.2f}).")],
             ["Share of the largest client", "" if share is None else f"{share:,.1f}%",
                 "" if share is None else judge(share > 40 and len(clients["rows"]) > 1, f"One client makes {share:,.0f}% of the sales: {clients['rows'][0][0]}.")]]
    if not has_budget: alerts.append(f"No company budget is saved for {year} in {currency}.")
    if groups["stock"] and not ytd["cost_of_sales"]: alerts.append("There is stock in the books but no cost of sales: check the stock variation of the period.")
    full, full_b = f["year"], f["year_budget"]
    year_rows = [[label] + (_compare(full[key], full_b[key], good) if has_budget else [_r(full[key]), "", "", "", ""]) for key, label, strong, good in PL if strong or key == "revenue"]
    sections = [{"heading": "Points of attention", "headers": ["#", "What to look at"],
        "rows": [[i, text] for i, text in enumerate(alerts, 1)] or [["", "Nothing special in this period."]], "total_rows": []},
                {"heading": f"Results, year to date ({currency})", "headers": ["Item", "Actual", "Budget", "Last year", "Reading"], "rows": results, "total_rows": [1, 5, 6]},
                {"heading": f"Cash and working capital at {display_date(end)} ({currency})", "headers": ["Item", "Value", "Reading"], "rows": cash, "total_rows": [0]},
                {"heading": f"Full year {year}: forecast against the budget ({currency})", "headers": ["Item", "Forecast", "Budget", "Variance", "Variance %", "Reading"], "rows": year_rows,
                 "total_rows": [len(year_rows) - 1]}]
    if ahead: sections.append({"heading": f"Cash ahead ({currency})", "headers": ["Month", "Opening", "From operations", "Investments, taxes, loans", "Closing"], "total_rows": [],
                               "rows": [[x["label"], _r(x["opening"]), _r(x["operating"]), _r(x["investments"] + x["taxes"] + x["financing"]), _r(x["closing"])] for x in ahead["months"][:6]]})
    for side, label in (("clients", "Main clients"), ("suppliers", "Main suppliers")):
        data = parties["sides"][side]
        if data["rows"]: sections.append({"heading": f"{label}, year to date (HT + VAT, USD)", "headers": ["Name", "Total USD", "Share"], "total_rows": [],
                                          "rows": [[name, _r(value), _share(value, data["total"])] for name, value in data["rows"][:5]]})
    short = money
    def against(key):
        if has_budget: return f"Budget {_amount(plan[key], currency)}   {_show(_pct(ytd[key] - plan[key], abs(plan[key])))}"
        return f"Last year {_amount(before[key], currency)}   {_show(_pct(ytd[key] - before[key], abs(before[key])))}" if before else ""
    tiles = [{"label": "REVENUE TO DATE", "value": short(ytd["revenue"]), "note": against("revenue"), "reading": results[0][4]},
             {"label": "NET PROFIT TO DATE", "value": short(ytd["net_profit"]), "note": against("net_profit"), "reading": results[6][4]},
             {"label": f"PROFIT FORECAST {year}", "value": short(full["net_profit"]), "note": f"Budget {_amount(full_b['net_profit'], currency)}" if has_budget else "",
                 "reading": "Attention" if full["net_profit"] < 0 else ""},
             {"label": "CASH AND BANKS", "value": short(groups["cash"]), "note": f"{runway:,.1f} month(s) of costs" if runway is not None and runway > 0 else "", "reading": cash[0][2]},
             {"label": "CUSTOMERS", "value": short(groups["customers"]), "note": f"Overdue {_amount(late['receivables'], currency)}", "reading": "Attention" if (late_share or 0) > 25 else ""},
             {"label": "SUPPLIERS", "value": short(groups["suppliers"]), "note": f"Overdue {_amount(late['payables'], currency)}", "reading": ""}]
    meta = [f"Company: {_company(db)}   Currency: {currency}   Jan - {_name(year, month)}", *budget["meta"][1:2],
            "Attention: more than 5% worse than the budget, a loss, cash under one month of costs or under the minimum, more than 25% of the customers overdue, DSO over 90 days, "
            "current ratio under 1, one client over 40% of the sales."]
    return {"title": f"CFO Summary - {_name(year, month)}", "meta": meta, "sections": sections, "alerts": alerts, "tiles": tiles, "year": year, "month": month, "currency": currency}


REPORTS = {"summary": cfo_summary, "budget": budget_performance, "cash_flow": cash_flow_statement, "forecast": rolling_forecast, "top_parties": top_parties}


def build(db, report, options, prior_db=None, home_db=None):
    if report not in REPORTS: raise ValueError("Unknown report")
    same = home_db is db; db = _Books(db); prior_db = _Books(prior_db) if prior_db is not None else None
    return REPORTS[report](db, dict(options or {}), prior_db, db if same else home_db)
