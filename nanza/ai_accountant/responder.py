"""Answers with totals and source journal entries returned by the filtered query."""
from __future__ import annotations

from nanza.ai_accountant.books_answers import with_total, without


def _day(value):
    text = str(value or "")[:10]
    return f"{text[8:10]}-{text[5:7]}-{text[:4]}" if text[4:5] == "-" else text


def _table(heading, headers, rows, totals=()):
    return {"heading": heading, "headers": headers, "rows": [*rows, *totals], "total_rows": list(range(len(rows), len(rows)+len(totals)))}


def _plain_filters(result):
    """'Rent | 01-01-2026 to 22-12-2026' instead of 'account=rent, from=2026-01-01, ...'."""
    parts = [part.split("=", 1)[1] for part in result.get("filters_applied") or [] if part.split("=", 1)[0] in ("account", "vendor", "project")]
    period = result.get("period") or {}
    if period.get("from"): parts.append(f"{_day(period['from'])} to {_day(period['to'])}")
    return " | ".join(part[:1].upper()+part[1:] for part in parts)


def respond(result):
    """The answer of the screen: `message` in one or two lines, and `tables` with every figure behind it."""
    if result.get("headline") is not None:  # the everyday questions (books_answers)
        notes = [note for note in result.get("notes") or [] if note]
        period = ", ".join(result.get("filters_applied") or [])
        return {"message": result["headline"], "period": period, "notes": notes, "where": result.get("where", ""), "tables": result["tables"],
                "filters_applied": result.get("filters_applied", []), "sources": [], "totals": result.get("totals") or {}, "confidence": "Exact ledger query"}
    if not result.get("ok"):
        return {"message": result.get("message", "The request could not be answered."),
                "filters_applied": result.get("filters_applied", []),
                "sources": [], "confidence": "Unavailable"}
    rows = result.get("rows") or []
    totals = result.get("totals") or {}
    labels = ", ".join(result.get("filters_applied") or []) or "no additional filters"
    intent = result.get("intent")
    if intent in ("ar_aging", "ap_aging"):
        reconciliation = result.get("reconciliation") or {}
        mismatches = [f"{currency}: aging {value['aging']:,.2f}, GL {value['gl']:,.2f}, "
                      f"difference {value['difference']:,.2f}"
                      for currency, value in reconciliation.items() if not value["matches"]]
        total_text = "; ".join(f"{code} {amount:,.2f}" for code, amount in sorted(totals.items())) or "0.00"
        message = f"{'AR' if intent == 'ar_aging' else 'AP'} aging as of {result['as_of']}: {total_text}."
        message += (" UNRECONCILED - " + "; ".join(mismatches) if mismatches
                    else " Aging agrees with the selected GL control accounts.")
        return {"message": message, "filters_applied": result.get("filters_applied", []),
                "tables": [_table("Ageing by name", ["Name", "Currency", "Current", "1-30", "31-60", "61-90", "Over 90", "Balance"],
                    [[row["party"], row["currency"], *(round(row[key], 2) for key in ("current", "1_30", "31_60", "61_90", "over_90", "balance"))] for row in rows],
                    [["TOTAL", code, "", "", "", "", "", round(amount, 2)] for code, amount in sorted(totals.items())])],
                "where": "Ageing", "sources": [], "rows": rows, "reconciliation": reconciliation,
                "totals": totals, "confidence": "Exact ledger query"}
    if intent == "cash_forecast":
        currencies = sorted({str(row.get("currency") or "") for row in rows})
        message = f"13-week cash forecast: {len(rows)} weekly currency rows across {len(currencies)} currencies."
        return {"message": message, "filters_applied": result.get("filters_applied", []),
                "tables": [_table(f"Cash forecast {code}", ["Week", "From", "To", "Opening", "Cash in", "Cash out", "Net", "Closing"],
                    [[row["week"], _day(row["from"]), _day(row["to"]), *(float(row[key]) for key in ("opening", "cash_in", "cash_out", "net", "closing"))]
                     for row in rows if str(row.get("currency") or "") == code]) for code in currencies],
                "notes": result.get("assumptions", []),
                "sources": [], "rows": rows, "assumptions": result.get("assumptions", []),
                "confidence": "Exact ledger query"}
    if intent == "duplicate_check":
        message = f"{len(rows)} possible duplicate(s): same supplier and amount within 7 days. Check them before paying." if rows else "No possible duplicate invoices found."
        return {"message": message, "filters_applied": result.get("filters_applied", []),
                "tables": [_table("Possible duplicate invoices", ["Supplier", "Currency", "Amount", "Invoice", "Date", "Second invoice", "Second date", "Days between"],
                    [[row["vendor"], row["currency"], row["amount"], row["invoices"][0]["number"], _day(row["invoices"][0]["date"]), row["invoices"][1]["number"],
                      _day(row["invoices"][1]["date"]), row["date_gap_days"]] for row in rows])] if rows else [],
                "sources": [], "rows": rows, "confidence": "Exact ledger query"}
    if intent == "profit_why":
        changes = sorted(rows, key=lambda row: abs(row["change"]), reverse=True)
        names = [f"{row['account_name']} {row['currency']} {row['change']:+,.2f}" for row in changes[:3] if row["change"]]
        message = ("Largest changes against last month: " + "; ".join(names) + ".") if names else "No posted income or expense changed between the two months."
        return {"message": message, "filters_applied": result.get("filters_applied", []),
                "tables": [_table("Income and expense accounts", ["Account", "Account Name", "Currency", "This month", "Last month", "Change"],
                    [[row["account_code"], row["account_name"], row["currency"], row["current_month"], row["previous_month"], row["change"]] for row in changes])],
                "where": "Profit & Loss", "sources": [], "rows": rows, "totals": totals,
                "confidence": "Exact ledger query"}
    amounts = "; ".join(f"{currency} {amount:,.2f}" for currency, amount in sorted(totals.items()))
    if not amounts:
        amounts = "0.00"
    source_lines = [
        f"- {row['entry_number']}: {row['currency']} {row['amount']:,.2f} on "
        f"{row['entry_date']} {row['description'] or ''} ({row['account_code']})"
        for row in rows
    ]
    source_text = "\n".join(source_lines) if source_lines else "- No matching journal entries"
    by_account = {}
    for row in rows:
        key = (row["account_code"], row["account_name"], row["currency"]); by_account[key] = round(by_account.get(key, 0.0) + row["amount"], 2)
    return {
        "headline": without(result.get("unknown"), with_total(f"Expenses: {amounts} ({len(rows)} line(s))", result.get("together")) if rows
                            else "No expenses are posted for this question."),
        "period": _plain_filters(result), "where": "Trial Balance",
        "tables": [_table("Expenses by account", ["Account", "Account Name", "Currency", "Amount"],
                          [[*key, amount] for key, amount in sorted(by_account.items(), key=lambda item: -item[1])],
                          [["TOTAL", "", currency, amount] for currency, amount in sorted(totals.items())])] if rows else [],
        "message": (f"Filtered expense total: {amounts}.\nSources:\n{source_text}\n"
                    f"Filters: {labels}.\nExact ledger query ({len(rows)} source line(s))."),
        "filters_applied": result.get("filters_applied", []),
        "sources": [{
            "journal_id": row["journal_id"], "entry_number": row["entry_number"],
            "date": row["entry_date"], "description": row["description"] or "",
            "account_code": row["account_code"], "account_name": row["account_name"],
            "vendor": row["vendor"], "project": row["project"],
            "currency": row["currency"], "amount": row["amount"],
        } for row in rows],
        "totals": totals,
        "confidence": "Exact ledger query" if rows else "Unavailable",
    }
