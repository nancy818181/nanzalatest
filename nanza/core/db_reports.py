"""Chart of accounts and the reports: journal, trial balance, ledger, balance sheet, P&L, cash flow, ageing, VAT report, dashboards, fiscal years.

Part of the Database class (split out of database.py in 2.9.63, code unchanged): Database inherits from ReportsStore."""
from __future__ import annotations

from database_common import (  # 2.9.102: the names this module uses (no more 'import *')
    datetime, Decimal, json, utcnow
)
from database_common import _soft_iso  # noqa: F401
from datetime import date, timedelta
from decimal import ROUND_HALF_UP  # Audit F-12
from settlements import posted_payment_sql, invoice_kind as payment_invoice_kind, settlement_sign

# 2.9.132 (H-01): the statements read POSTED entries only - the same rule as the trial balance (a draft voucher or the
# entry of an invoice in Review is not in the books yet; a cancelled invoice keeps its posted entry and its reversal).
POSTED_ONLY = ("(COALESCE(e.posting_status,'posted')='posted' AND (e.source_type!='invoice' OR EXISTS("
               "SELECT 1 FROM invoices pi WHERE pi.id=e.source_id AND pi.status IN ('posted','cancelled','void'))))")


def _present_class4_by_sign(rows):
    """2.9.134 (D5, owner approved): third-party accounts (class 4) are shown as an asset when their balance is a debit and as a
    liability when it is a credit, per account and currency - as the IFRS statements already group them (financial_statements.default_group).
    Provisions on third parties (49) stay with the receivables they correct; an equity row or a zero balance keeps its stored type.
    Only the section changes: no amount does, so assets = liabilities + equity is unaffected."""
    for row in rows:
        code = str(row.get("code") or "")
        if not code.startswith("4") or code.startswith("49") or row.get("type") not in ("asset", "liability"): continue
        balance = Decimal(str(row.get("balance") or 0))
        if balance > 0: row["type"] = "asset"
        elif balance < 0: row["type"] = "liability"
    return rows


def _exact_amount(positive, negative):
    """2.9.133 (MONEY-FLOAT-001): positive - negative worked out as exact Decimals, then turned into a number once.
    Subtracting two floats gave 110.47999999999999 instead of 110.48; both inputs are already exact to 6 decimals (DSUM)."""
    return _report_number(Decimal(str(positive or 0)) - Decimal(str(negative or 0)))


# Audit F-12: cash in / out of each line added exactly from the stored text (the side is still chosen by comparing the
# amounts; a line normally has one side). Was DSUM(CAST(debit AS REAL)-CAST(credit AS REAL)), which lost cents in REAL.
EXACT_CASH_SIDES = """DSUM_EXACT(CASE WHEN CAST(j.debit AS REAL)>CAST(j.credit AS REAL) THEN j.debit END) in_debit,
    DSUM_EXACT(CASE WHEN CAST(j.debit AS REAL)>CAST(j.credit AS REAL) THEN j.credit END) in_credit,
    DSUM_EXACT(CASE WHEN CAST(j.debit AS REAL)<CAST(j.credit AS REAL) THEN j.credit END) out_credit,
    DSUM_EXACT(CASE WHEN CAST(j.debit AS REAL)<CAST(j.credit AS REAL) THEN j.debit END) out_debit"""


JOURNAL_SECTION = """CASE WHEN e.source_type='payroll' THEN 'Payroll' WHEN e.source_type='expense' THEN 'Expenses'
    WHEN e.source_type='journal_voucher' AND e.voucher_type='07' THEN 'DOE'
    WHEN e.source_type='journal_voucher' THEN 'Journal Vouchers' WHEN e.source_type IN ('opening','year_close') THEN 'Opening / Closing'
    WHEN e.source_type='invoice' AND i.kind='sale' THEN 'Sales'
    WHEN e.source_type='invoice' AND COALESCE(i.entry_type,i.kind)='expenses' THEN 'Expenses'
    WHEN e.source_type='invoice' THEN 'Purchases' ELSE 'Other' END"""


def _exact_side(row, side):
    def value(key):
        try: return Decimal(str(row[key] or 0))
        except ArithmeticError: return Decimal("0")
    return value("in_debit") - value("in_credit") if side == "in" else value("out_credit") - value("out_debit")


def _net_sides(rows):
    """{key: {"inflow", "outflow"}} with every journal entry counted once, by what it changed in cash and bank together. 2.9.170: a transfer
    from the cash box to the bank is not money received and paid again (the totals in and out were too high; the net was right)."""
    entries = {}
    for group, entry, value in rows: entries[(group, entry)] = entries.get((group, entry), Decimal("0")) + value
    grouped = {}
    for (group, _entry), value in entries.items():
        item = grouped.setdefault(group, {"inflow": Decimal("0"), "outflow": Decimal("0")})
        if value > 0: item["inflow"] += value
        else: item["outflow"] -= value
    return grouped


def _cents(value):
    return _report_number(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _report_number(value):
    """Keep float output when it preserves the exact value; otherwise retain Decimal."""
    amount = value if isinstance(value, Decimal) else Decimal(str(value or 0))
    number = float(amount)
    try:
        if Decimal(repr(number)) == amount:
            return number
    except (ArithmeticError, ValueError):
        pass
    return amount


class ReportsStore:
    # ---------------------------------------------------------------- 2.9.80: every currency converted (planning tools)
    def _converted_lines(self, currency, from_date=None, to_date=None, without_opening=False,
                         department_id=None, project_id=None):
        """Posted journal lines with their value in `currency` (USD, LBP or any currency of the company), whatever
        the currency they were entered in. Closing entries are left out."""
        import ledger_reports
        options = {"first_column": currency, "second_column": "none", "posting_status": "posted", "without_closing": True, "exclude_closing": True}
        if without_opening: options["without_opening"] = True
        if department_id is not None: options["department_id"] = department_id
        if project_id is not None: options["project_id"] = project_id
        start = _soft_iso(from_date) or "0000-01-01"; end = _soft_iso(to_date) or "9999-12-31"
        return [row for row in ledger_reports._load_lines(self, options) if start <= row["iso_date"] <= end]

    def profit_and_loss_converted(self, from_date=None, to_date=None, currency="USD",
                                  department_id=None, project_id=None):
        """The P&L of every transaction (LBP payroll, EUR expenses ...) in one currency: same rows as profit_and_loss."""
        totals = {}
        for row in self._converted_lines(currency, from_date, to_date, department_id=department_id,
                                         project_id=project_id):
            if row["account_type"] not in ("income", "expense"): continue
            value = row["signed"].get(currency) or Decimal("0")
            item = totals.setdefault(row["code"], {"currency": currency, "code": row["code"], "name_en": row["name_en"], "type": row["account_type"], "debit": Decimal("0"), "credit": Decimal("0")})
            if value >= 0: item["debit"] += Decimal(str(value))  # 2.9.97: exact, turned into numbers once below
            else: item["credit"] -= Decimal(str(value))
        for item in totals.values(): item["debit"], item["credit"] = float(item["debit"]), float(item["credit"])
        rows = sorted(totals.values(), key=lambda r: r["code"])
        for row in rows: row["amount"] = _exact_amount(row["credit"], row["debit"]) if row["type"] == "income" else _exact_amount(row["debit"], row["credit"])
        return rows

    def cash_flow_converted(self, from_date=None, to_date=None, currency="USD"):
        """Cash and bank (51 / 53) movements of every currency in one currency, without the opening / closing entries."""
        categories = {"invoice": "Operating - Invoices", "expense": "Operating - Expenses", "payroll": "Operating - Payroll", "payment": "Operating - Receipts / Payments",
                      "invoice_payment": "Operating - Receipts / Payments"}
        moves = []
        for row in self._converted_lines(currency, from_date, to_date, without_opening=True):
            digits = "".join(ch for ch in str(row["code"]) if ch.isdigit())
            if not digits.startswith(("51", "53")) or row.get("source_type") == "opening": continue
            moves.append((categories.get(row.get("source_type"), "Other Cash Movement"), row["entry_id"], Decimal(str(row["signed"].get(currency) or 0))))  # Audit F-12
        grouped = {category: {"currency": currency, "category": category, **sides, "net": sides["inflow"] - sides["outflow"]} for category, sides in _net_sides(moves).items()}
        for item in grouped.values():
            for field in ("inflow", "outflow", "net"): item[field] = _report_number(item[field])
        return sorted(grouped.values(), key=lambda r: r["category"])

    def cash_flow_monthly(self, from_date=None, to_date=None, currency=None, convert=False):
        """Monthly cash movements by currency and origin, excluding opening and closing entries."""
        from_date = _soft_iso(from_date); to_date = _soft_iso(to_date)
        categories = {"invoice": "Operating - Invoices", "expense": "Operating - Expenses",
                      "payroll": "Operating - Payroll", "payment": "Operating - Receipts / Payments",
                      "invoice_payment": "Operating - Receipts / Payments"}
        grouped = {}
        if convert and currency:
            lines = self._converted_lines(currency, from_date, to_date, without_opening=True)
            moves = []
            for row in lines:
                digits = "".join(ch for ch in str(row.get("code") or "") if ch.isdigit())
                if not digits.startswith(("51", "53")) or row.get("source_type") in ("opening", "year_close"):
                    continue
                value = Decimal(str(row["signed"].get(currency) or 0))  # Audit F-12: Decimal, not float
                key = (row["iso_date"][:7], currency, row.get("source_type") or "other")
                moves.append((key, row["entry_id"], value))
            grouped = _net_sides(moves)
        else:
            normalized_date = """CASE WHEN e.entry_date GLOB '??-??-????'
                THEN substr(e.entry_date,7,4)||'-'||substr(e.entry_date,4,2)||'-'||substr(e.entry_date,1,2)
                ELSE e.entry_date END"""
            conditions = ["(a.code LIKE '51%' OR a.code LIKE '53%')",
                          "COALESCE(e.source_type,'other') NOT IN ('opening','year_close')", POSTED_ONLY]
            parameters = []
            if from_date: conditions.append(f"{normalized_date}>=?"); parameters.append(from_date)
            if to_date: conditions.append(f"{normalized_date}<=?"); parameters.append(to_date)
            if currency: conditions.append("e.currency=?"); parameters.append(currency)
            with self.connect() as db:
                rows = db.execute(f"""SELECT substr({normalized_date},1,7) month,e.currency,
                    COALESCE(e.source_type,'other') source, e.id entry_id,
                    {EXACT_CASH_SIDES}
                    FROM journal_lines j JOIN journal_entries e ON e.id=j.entry_id JOIN accounts a ON a.id=j.account_id
                    WHERE {' AND '.join(conditions)} GROUP BY month,e.currency,source,e.id""", parameters)
                grouped = _net_sides(((row["month"], row["currency"], row["source"]), row["entry_id"], _exact_side(row, "in") - _exact_side(row, "out")) for row in rows)
        result = []
        for (month, code, source), values in sorted(grouped.items()):
            result.append({"month": month, "currency": code, "source": source,
                           "category": categories.get(source, "Other Cash Movement"),
                           "inflow": _cents(values["inflow"]), "outflow": _cents(values["outflow"]),
                           "net": _cents(values["inflow"] - values["outflow"])})
        return result

    def balance_sheet_converted(self, to_date=None, currency="USD"):
        """Balances of classes 1-5 at to_date, every currency converted into one."""
        totals = {}
        for row in self._converted_lines(currency, None, to_date):
            if row["account_type"] not in ("asset", "liability", "equity"): continue
            value = Decimal(str(row["signed"].get(currency) or 0))  # Audit F-12: exact Decimals, numbers once at the end
            item = totals.setdefault(row["code"], {"currency": currency, "code": row["code"], "name_en": row["name_en"], "type": row["account_type"],
                                                   "debit": Decimal("0"), "credit": Decimal("0"), "balance": Decimal("0")})
            if value >= 0: item["debit"] += value
            else: item["credit"] -= value
            item["balance"] += value
        for item in totals.values():
            for field in ("debit", "credit", "balance"): item[field] = _report_number(item[field])
        return _present_class4_by_sign(sorted(totals.values(), key=lambda r: r["code"]))

    def profit_and_loss(self, from_date=None, to_date=None, currency=None, department_id=None, project_id=None):
        from_date=_soft_iso(from_date); to_date=_soft_iso(to_date)  # 2.9.63: DD-MM-YYYY or YYYY-MM-DD
        # The year-end closing brings 6 & 7 to zero; the P&L must show the year before closing.
        conditions = ["a.type IN ('income','expense')", "NOT (e.source_type='year_close' OR (e.voucher_type='05' AND e.description LIKE 'CLOSING 6&7 - %'))", POSTED_ONLY]
        parameters = []
        normalized_date = """CASE WHEN e.entry_date GLOB '??-??-????'
            THEN substr(e.entry_date,7,4)||'-'||substr(e.entry_date,4,2)||'-'||substr(e.entry_date,1,2)
            ELSE e.entry_date END"""
        if from_date: conditions.append(f"{normalized_date}>=?"); parameters.append(from_date)
        if to_date: conditions.append(f"{normalized_date}<=?"); parameters.append(to_date)
        if currency: conditions.append("e.currency=?"); parameters.append(currency)
        if department_id is not None: conditions.append("e.department_id=?"); parameters.append(int(department_id))
        if project_id is not None: conditions.append("e.project_id=?"); parameters.append(int(project_id))
        with self.connect() as db:
            rows = [dict(row) for row in db.execute(f"""SELECT e.currency,a.code,a.name_en,a.type,
                DSUM_EXACT(j.debit) debit,DSUM_EXACT(j.credit) credit
                FROM journal_lines j JOIN journal_entries e ON e.id=j.entry_id JOIN accounts a ON a.id=j.account_id
                WHERE {' AND '.join(conditions)} GROUP BY e.currency,a.id ORDER BY e.currency,a.code""", parameters)]
        for row in rows:
            row["amount"] = _exact_amount(row["credit"], row["debit"]) if row["type"] == "income" else _exact_amount(row["debit"], row["credit"])
            # 2.9.137 fix: DSUM_EXACT returns text; callers (P&L page, exports) expect numbers as before
            row["debit"] = _report_number(Decimal(str(row["debit"] or 0))); row["credit"] = _report_number(Decimal(str(row["credit"] or 0)))
        return rows

    def close_fiscal_year(self, year, user_id):
        """Close classes 6 & 7 with a 'CLOSING 6&7' Journal Voucher (type 05) per currency."""
        import year_end
        return year_end.close_year(self, year, user_id)

    def list_fiscal_years(self):
        with self.connect() as db:
            return [dict(row) for row in db.execute("SELECT * FROM fiscal_years ORDER BY year DESC")]

    def reopen_fiscal_year(self,year,user_id):
        """Delete every closing of this year (old and new style) and open it again."""
        import year_end
        return year_end.reopen_year(self, year, user_id)

    def professional_dashboard(self):
        """Aggregate dashboard figures in SQLite instead of loading every expense and invoice."""
        metrics={}
        def metric(code):
            return metrics.setdefault(code,{"currency":code,"sales":0.0,"purchases":0.0,
                "expenses":0.0,"profit":0.0,"receivables":0.0,"payables":0.0,"overdue":0})
        with self.connect() as db:
            # 2.9.119: the open invoices brought in by Start with Nanza are not sales / purchases of the year (still receivables / payables)
            has_source={row[1] for row in db.execute("PRAGMA table_info(invoices)")} >= {"source_file"}
            invoice_columns={row[1] for row in db.execute('PRAGMA table_info(invoices)')}
            document_sign="CASE WHEN doc_subtype='credit_note' THEN -1 ELSE 1 END" if 'doc_subtype' in invoice_columns else '1'
            tables={row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            has_ledger={'accounts','journal_entries','journal_lines','parties','payments','payment_allocations'}<=tables
            sales_amount="CASE WHEN COALESCE(source_file,'')='Opening balances' THEN 0 ELSE CAST(subtotal AS REAL) END" if has_source else "CAST(subtotal AS REAL)"
            not_opening=" AND COALESCE(source_file,'')<>'Opening balances'" if has_source else ""
            invoice_rows=db.execute(f"""SELECT kind,currency,
                DSUM(({document_sign})*({sales_amount})) subtotal,
                DSUM(({document_sign})*(CAST(total AS REAL)-CAST(COALESCE(amount_paid,'0') AS REAL))) outstanding
                FROM invoices WHERE status='posted'
                GROUP BY kind,currency""").fetchall()
            expense_rows=db.execute("""SELECT currency,DSUM(subtotal) subtotal
                FROM expenses GROUP BY currency""").fetchall()
            # Preserve the existing DD-MM-YYYY due date interpretation.
            overdue_rows=db.execute("""SELECT currency,COUNT(*) overdue FROM invoices
                WHERE status='posted'
                  AND CAST(total AS REAL)>CAST(COALESCE(amount_paid,'0') AS REAL)
                  AND due_date GLOB '??-??-????'
                  AND substr(due_date,7,4)||'-'||substr(due_date,4,2)||'-'||substr(due_date,1,2)<?
                GROUP BY currency""",(datetime.now().strftime("%Y-%m-%d"),)).fetchall()
            monthly=[dict(row) for row in db.execute(f"""SELECT substr(CASE WHEN invoice_date GLOB '??-??-????' THEN substr(invoice_date,7,4)||'-'||substr(invoice_date,4,2)||'-'||substr(invoice_date,1,2) ELSE invoice_date END,1,7) month,
                currency,kind,DSUM(({document_sign})*CAST(subtotal AS REAL)) amount FROM invoices WHERE status='posted'
                {not_opening} GROUP BY month,currency,kind ORDER BY month""")]  # 2.9.119: not the open invoices brought in
        for row in invoice_rows:
            values=metric(row["currency"]); amount=float(row["subtotal"] or 0)
            outstanding=float(row["outstanding"] or 0)
            if row["kind"]=="sale":
                values["sales"]+=amount; values["receivables"]+=outstanding
            else:
                values["purchases"]+=amount; values["payables"]+=outstanding
        for row in expense_rows:
            metric(row["currency"])["expenses"]+=float(row["subtotal"] or 0)
        for row in overdue_rows:
            metric(row["currency"])["overdue"]=int(row["overdue"])
        for values in metrics.values():
            values["profit"]=values["sales"]-values["purchases"]-values["expenses"]
        if has_ledger:
            # Document balances alone omit allocations/advances, payroll, depreciation
            # and manual adjustments. Use the same posted ledger as the reports.
            for values in metrics.values():values.update(expenses=0.0,profit=0.0,receivables=0.0,payables=0.0,overdue=0)
            profit={};expenses={}
            for row in self.profit_and_loss():
                code=row['currency'];amount=Decimal(str(row['amount']))
                profit[code]=profit.get(code,Decimal(0))+(amount if row['type']=='income' else -amount)
                if row['type']=='expense':expenses[code]=expenses.get(code,Decimal(0))+amount
            for code,amount in profit.items():metric(code).update(profit=_report_number(amount),expenses=_report_number(expenses.get(code,Decimal(0))))
            # 2.9.152: sales and purchases entered as journal vouchers are sales and purchases too
            import voucher_sales
            for kind,key in (('sale','sales'),('purchase','purchases')):
                added={}
                for document in voucher_sales.voucher_documents(self,kind):added[document['currency']]=added.get(document['currency'],Decimal(0))+document['subtotal']
                for code,amount in added.items():
                    if amount:metric(code)[key]=_report_number(Decimal(str(metric(code)[key]))+amount)
            with self.connect() as db:party_accounts={r['account_number']:r['kind'] for r in db.execute('SELECT account_number,kind FROM parties')}
            debt={}
            for row in self.trial_balance():
                # 2.9.152: a customer / supplier account without a card (411, 401) is owed as well
                side=party_accounts.get(row['code']) or {'411':'customer','401':'supplier'}.get(str(row['code'])[:3])
                if side not in ('customer','supplier'):continue
                key=(row['currency'],'receivables' if side=='customer' else 'payables')
                debt[key]=debt.get(key,Decimal(0))+Decimal(str(row['closing_balance']))*(1 if side=='customer' else -1)
            for (code,key),amount in debt.items():metric(code)[key]=_report_number(amount)
            for row in self.aging_report(datetime.now().strftime('%Y-%m-%d')):
                if Decimal(str(row['outstanding']))>0 and row['days_overdue']>0:metric(row['currency'])['overdue']+=1
        return {"metrics":list(metrics.values()),"monthly":monthly,'basis':'posted_ledger' if has_ledger else 'documents_only'}

    def statement_of_account(self, party_id, from_date=None, to_date=None, currency=None, include_opening=True, display_currency=None, branch_id=None):
        from_date=_soft_iso(from_date); to_date=_soft_iso(to_date)  # 2.9.63: DD-MM-YYYY or YYYY-MM-DD
        normalized_date = """CASE
            WHEN i.invoice_date GLOB '??-??-????'
                THEN substr(i.invoice_date,7,4)||'-'||substr(i.invoice_date,4,2)||'-'||substr(i.invoice_date,1,2)
            ELSE i.invoice_date END"""
        filters = ["i.party_id=?", "i.status='posted'"]  # 2.9.84: cancelled / deleted / review documents are not owed
        parameters = [party_id]
        if currency:
            filters.append("i.currency=?"); parameters.append(currency)
        if branch_id:
            filters.append("i.branch_id=?"); parameters.append(int(branch_id))
        if to_date:
            filters.append(f"{normalized_date} <= ?"); parameters.append(to_date)
        with self.connect() as db:
            party = db.execute("SELECT id,kind,name,currency FROM parties WHERE id=?", (party_id,)).fetchone()
            if not party:
                raise KeyError(party_id)
            rows = [dict(row) for row in db.execute(f"""SELECT i.id,i.invoice_number,i.invoice_date,i.kind,
                i.currency,i.total,i.branch_id,i.doc_subtype FROM invoices i WHERE {' AND '.join(filters)}
                ORDER BY {normalized_date},i.id""", parameters)]
            # 2.9.84: receipts and payments are on the statement too (they were missing, so it showed invoices only)
            if not branch_id:
                pay_filters = ["x.party_id=?", "x.voided_at IS NULL"]; pay_parameters = [party_id]  # 2.9.136: void ones are not shown
                if currency: pay_filters.append("x.currency=?"); pay_parameters.append(currency)
                for pay in db.execute(f"""SELECT x.id,x.payment_number,x.payment_date,x.kind,x.currency,
                        x.amount,COALESCE(x.exchange_difference,'0') exchange_difference FROM payments x WHERE {' AND '.join(pay_filters)}""", pay_parameters):
                    day = _soft_iso(pay["payment_date"])
                    if to_date and day > to_date: continue
                    rows.append({"id": pay["id"], "invoice_number": pay["payment_number"], "invoice_date": day, "kind": pay["kind"], "currency": pay["currency"],
                                 "total": Decimal(str(pay["amount"] or 0)) + Decimal(str(pay["exchange_difference"] or 0)), "branch_id": None, "doc_subtype": "payment"})
                rows.sort(key=lambda r: (_soft_iso(r["invoice_date"]) or "", r["doc_subtype"] == "payment"))
        opening = {}
        items = []
        for row in rows:
            normalized = row["invoice_date"]
            try:
                normalized = datetime.strptime(normalized, "%d-%m-%Y").strftime("%Y-%m-%d")
            except (TypeError, ValueError):
                pass
            amount = Decimal(str(row["total"] or 0))
            output_currency=(display_currency or row["currency"]).upper()
            amount=self._converted_amount(amount,row["currency"],output_currency,normalized)
            owed_by_party = row["kind"] in ("sale", "supplier_payment")  # a sale or a payment to the party: debit
            if row.get("doc_subtype") == "credit_note": owed_by_party = not owed_by_party
            debit = amount if owed_by_party else Decimal("0")
            credit = amount if not owed_by_party else Decimal("0")
            if from_date and normalized < from_date:
                if include_opening:
                    opening[output_currency] = opening.get(output_currency, Decimal("0")) + debit - credit
                continue
            items.append({**row, "source_currency":row["currency"],"currency":output_currency,
                          "description": ({"customer_receipt": "Receipt", "supplier_payment": "Payment"}.get(row["kind"]) or
                                          ("Credit note" if row.get("doc_subtype") == "credit_note" else f"{row['kind'].title()} invoice")) + f" {row['invoice_number']}",
                          "debit": _report_number(debit), "credit": _report_number(credit)})
        balances = dict(opening)
        for row in items:
            code = row["currency"]
            balances[code] = balances.get(code, Decimal("0")) + Decimal(str(row["debit"])) - Decimal(str(row["credit"]))
            row["balance"] = _report_number(balances[code])
        return {"party": dict(party), "opening": {key: _report_number(value) for key,value in opening.items()}, "items": items}

    def list_accounts(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute("""SELECT a.code,a.name_en,a.name_ar,a.name_fr,a.type,
                a.active is_active,
                NOT EXISTS (SELECT 1 FROM accounts c WHERE c.parent_id=a.id) is_posting,
                p.code parent_code FROM accounts a LEFT JOIN accounts p ON p.id=a.parent_id
                ORDER BY CASE WHEN instr(a.code,'.')>0 THEN replace(a.code,'.','') ELSE a.code END""")]

    def next_party_account_number(self,prefix):
        """Next free 9-digit customer/supplier account under a 4-digit prefix (e.g. 4111 -> 411100007)."""
        prefix="".join(character for character in str(prefix or "") if character.isdigit())
        if len(prefix)!=4: raise ValueError("Enter the first 4 account digits")
        with self.connect() as db:
            used=[int(row["value"]) for row in db.execute("""SELECT account_number value FROM parties WHERE length(account_number)=9 AND account_number LIKE ?
                UNION SELECT code FROM accounts WHERE length(code)=9 AND code GLOB '[0-9]*' AND code LIKE ?""",(prefix+"%",prefix+"%")) if str(row["value"]).isdigit()]
        import year_carry
        number=max(max(used,default=int(prefix+"00000")),int(prefix+"00000")+year_carry.highest_elsewhere(self.other_years(),"parties","account_number",prefix))+1
        if number>int(prefix+"99999"): raise ValueError(f"No account numbers remain under prefix {prefix}")
        return str(number).zfill(9)

    def next_account_number(self,prefix):
        prefix="".join(character for character in str(prefix or "") if character.isdigit())
        if len(prefix)!=4: raise ValueError("Enter the first 4 account digits")
        with self.connect() as db:
            if not db.execute("SELECT 1 FROM accounts WHERE code=?",(prefix,)).fetchone(): raise ValueError("The 4-digit parent account was not found")
            values=[int(row["code"]) for row in db.execute("SELECT code FROM accounts WHERE length(code)=9 AND code GLOB '[0-9]*' AND code LIKE ?",(prefix+"%",))]
        return str(max(values,default=int(prefix+"00000"))+1).zfill(9)

    def save_account(self,item,user_id):
        code=str(item.get("code") or "").strip(); name=str(item.get("name_en") or "").strip()
        name_ar=str(item.get("name_ar") or "").strip()
        name_fr=str(item.get("name_fr") or "").strip()
        account_type=str(item.get("type") or "expense").strip().lower(); parent=str(item.get("parent_code") or "").strip() or None
        if not name or account_type not in ("asset","liability","equity","income","expense"): raise ValueError("Enter a valid account name and type")
        with self.connect() as db:
            if len(code)==4 and code.isdigit():
                parent=parent or code; code=""
            parent_id=None
            if parent:
                row=db.execute("SELECT id FROM accounts WHERE code=?",(parent,)).fetchone()
                if not row: raise ValueError("Parent account was not found")
                parent_id=row["id"]
            if not code:
                prefix="".join(character for character in (parent or "") if character.isdigit())
                if prefix and len(prefix)<9:
                    if len(prefix)==4: code=self.next_account_number(prefix)
                    else:
                        values=[int(row["code"]) for row in db.execute("SELECT code FROM accounts WHERE length(code)=9 AND code GLOB '[0-9]*' AND code LIKE ?",(prefix+"%",))]
                        code=str(max(values,default=int(prefix+"0"*(9-len(prefix))))+1).zfill(9)
                else:
                    values=[int(row["code"]) for row in db.execute("SELECT code FROM accounts WHERE length(code)=9 AND code GLOB '[0-9]*'")]
                    code=str(max(values,default=100000000)+1).zfill(9)
            if len(code)!=9 or not code.isdigit(): raise ValueError("Enter a 4-digit prefix for automatic numbering, a full 9-digit number, or leave it blank")
            if db.execute("SELECT 1 FROM accounts WHERE code=?",(code,)).fetchone(): raise ValueError(f"Account {code} already exists; duplicate accounts are not allowed")
            import account_types  # 2.9.153: class 2 is never an expense
            account_type=account_types.right_type(db,code,account_type)
            db.execute("INSERT INTO accounts(code,name_en,name_ar,name_fr,type,parent_id) VALUES(?,?,?,?,?,?)",
                       (code,name,name_ar or None,name_fr or None,account_type,parent_id))
            db.execute("INSERT INTO audit_log(user_id,action,entity,details,created_at) VALUES(?,?,?,?,?)",
                (user_id,"save","account",json.dumps({"code":code,"name":name,"name_ar":name_ar,"name_fr":name_fr}),utcnow()))
        return {"code":code,"name_en":name,"type":account_type,"parent_code":parent}

    def rename_account(self,code,name,user_id,name_fr=None,name_ar=None,account_type=None):
        """Edit an account: English name (required), and when given the French / Arabic names and the type."""
        code=str(code or "").strip(); name=str(name or "").strip()
        if not name: raise ValueError("Account name is required")
        if account_type is not None and str(account_type) not in ("asset","liability","equity","income","expense"):
            raise ValueError("Account type must be asset, liability, equity, income or expense")
        with self.connect() as db:
            row=db.execute("SELECT * FROM accounts WHERE code=?",(code,)).fetchone()
            if not row: raise KeyError(code)
            changes={"name_en":name}
            if name_fr is not None: changes["name_fr"]=str(name_fr).strip() or None
            if name_ar is not None: changes["name_ar"]=str(name_ar).strip() or None
            if account_type is not None:
                import account_types
                right=account_types.right_type(db,code,str(account_type))
                if right!=str(account_type): raise ValueError(f"Account {code} is of type {right} in the Lebanese chart of accounts, not {account_type}")
                changes["type"]=right
            db.execute(f"UPDATE accounts SET {','.join(k+'=?' for k in changes)} WHERE code=?",(*changes.values(),code))
            db.execute("INSERT INTO audit_log(user_id,action,entity,details,created_at) VALUES(?,?,?,?,?)",
                (user_id,"edit","account",json.dumps({"code":code,"before":{k:row[k] for k in changes},"after":changes},ensure_ascii=False),utcnow()))
            saved=dict(db.execute("SELECT * FROM accounts WHERE code=?",(code,)).fetchone())
        return saved

    def dashboard(self):
        with self.connect() as db:
            rows = db.execute("""SELECT kind,currency,DSUM(subtotal) subtotal,
                DSUM(vat) vat,DSUM(total) total,COUNT(*) count,
                DSUM(CASE WHEN kind='sale' THEN CAST(total AS REAL) ELSE 0 END) debit,
                DSUM(CASE WHEN kind='purchase' THEN CAST(total AS REAL) ELSE 0 END) credit
                FROM invoices WHERE status NOT IN ('cancelled','deleted','void') AND COALESCE(source_file,'')<>'Opening balances' GROUP BY kind,currency""").fetchall()
            return [dict(r) for r in rows]

    def journal(self, from_date=None, to_date=None, currency=None, limit=None, branch_id=None, entry_number=None, account_code=None, source_type=None,
                posted_only=False, running_balance=True, native_fx=False):
        """Return journal lines with a running balance per account and currency.
        2.9.51: no line limit any more (5,000 lines used to hide later entries from the journal, the general ledger and
        'open transaction'); one entry, one account or one kind of entry can be asked for directly."""
        from_date=_soft_iso(from_date); to_date=_soft_iso(to_date)  # 2.9.63: DD-MM-YYYY or YYYY-MM-DD
        conditions = []
        parameters = []
        if entry_number: conditions.append("e.entry_number=?"); parameters.append(str(entry_number))
        if account_code: conditions.append("a.code=?"); parameters.append(str(account_code))
        if source_type: conditions.append("e.source_type=?"); parameters.append(str(source_type))
        if posted_only: conditions.append(POSTED_ONLY)  # 2.9.132 (H-01): the general ledger; the journal list itself still shows drafts
        normalized_date = """CASE
            WHEN e.entry_date GLOB '??-??-????'
                THEN substr(e.entry_date,7,4)||'-'||substr(e.entry_date,4,2)||'-'||substr(e.entry_date,1,2)
            ELSE e.entry_date END"""
        if from_date:
            conditions.append(f"{normalized_date} >= ?")
            parameters.append(from_date)
        if to_date:
            conditions.append(f"{normalized_date} <= ?")
            parameters.append(to_date)
        # Journal keeps the balanced voucher currency; the native General Ledger
        # follows each FX line's document currency, as Trial Balance does.
        fx = "e.source_type IN ('payment_fx','payment_fx_reversal')"
        line_currency = f"CASE WHEN {fx} THEN COALESCE(j.line_currency,e.currency) ELSE e.currency END" if native_fx else "e.currency"
        debit = f"CASE WHEN {fx} THEN CASE WHEN CAST(j.debit AS REAL)>0 THEN j.amount ELSE '0' END ELSE j.debit END" if native_fx else "j.debit"
        credit = f"CASE WHEN {fx} THEN CASE WHEN CAST(j.credit AS REAL)>0 THEN j.amount ELSE '0' END ELSE j.credit END" if native_fx else "j.credit"
        if currency:
            conditions.append(f"{line_currency} = ?")
            parameters.append(currency)
        if branch_id:
            conditions.append("e.branch_id=?"); parameters.append(int(branch_id))
        where_clause = " WHERE " + " AND ".join(conditions) if conditions else ""
        parameters.append(int(limit) if limit else -1)  # SQLite: LIMIT -1 = every line
        with self.connect() as db:
            cursor = db.execute(f"""SELECT e.id entry_id,e.entry_number,e.entry_date,
                e.description,e.source_type,e.source_id,e.voucher_type,COALESCE(e.posting_status,'posted') posting_status,e.reversal_of,{line_currency} currency,e.branch_id,COALESCE(b.name,'Head Office') branch_name,a.code account_code,a.name_en account_name,
                {JOURNAL_SECTION} journal_category,
                COALESCE(p.name,'') party_name,COALESCE(j.description,'') line_description,i.invoice_number,x.payment_number source_payment_number,j.amount_lbp,j.amount_usd,{debit} debit,{credit} credit,
                COALESCE(pr.code,'') project_code,COALESCE(dp.code,'') department_code
                FROM journal_lines j JOIN journal_entries e ON e.id=j.entry_id
                JOIN accounts a ON a.id=j.account_id LEFT JOIN parties p ON p.id=j.party_id LEFT JOIN branches b ON b.id=e.branch_id
                LEFT JOIN projects pr ON pr.id=j.project_id LEFT JOIN departments dp ON dp.id=j.department_id
                LEFT JOIN invoices i ON e.source_type IN ('invoice','invoice_payment') AND i.id=e.source_id
                LEFT JOIN payments x ON e.source_type='payment' AND x.id=e.source_id
                {where_clause}
                ORDER BY {normalized_date},e.id,j.id LIMIT ?""", parameters)
            fields = tuple(column[0] for column in cursor.description)
            rows = [dict(zip(fields, row)) for row in cursor]
        balances = {}
        for row in rows:
            row["debit"] = _report_number(Decimal(str(row["debit"] or 0)))
            row["credit"] = _report_number(Decimal(str(row["credit"] or 0)))
            if not running_balance: continue  # 2.9.132 (performance): the general ledger computes its own balances
            key = (row["currency"], row["account_code"])
            balances[key] = balances.get(key, Decimal("0")) + Decimal(str(row["debit"] or 0)) - Decimal(str(row["credit"] or 0))
            row["balance"] = _report_number(balances[key])
        return rows

    def trial_balance(self, from_date=None, to_date=None, account_code=None, include_subaccounts=True, account_from=None, account_to=None, branch_id=None, posting_status="posted"):
        from_date=_soft_iso(from_date); to_date=_soft_iso(to_date)  # 2.9.63: DD-MM-YYYY or YYYY-MM-DD
        conditions = []
        parameters = []
        normalized_date = """CASE
            WHEN e.entry_date GLOB '??-??-????'
                THEN substr(e.entry_date,7,4)||'-'||substr(e.entry_date,4,2)||'-'||substr(e.entry_date,1,2)
            ELSE e.entry_date END"""
        if to_date:
            conditions.append(f"{normalized_date} <= ?")
            parameters.append(to_date)
        if account_code:
            conditions.append("a.code LIKE ?" if include_subaccounts else "a.code=?")
            parameters.append(str(account_code)+"%" if include_subaccounts else str(account_code))
        if account_from:
            conditions.append("CAST(REPLACE(a.code,'.','') AS INTEGER)>=?"); parameters.append(int(''.join(c for c in str(account_from) if c.isdigit())))
        if account_to:
            conditions.append("CAST(REPLACE(a.code,'.','') AS INTEGER)<=?"); parameters.append(int(''.join(c for c in str(account_to) if c.isdigit())))
        if branch_id: conditions.append("e.branch_id=?"); parameters.append(int(branch_id))
        if posting_status=="posted": conditions.append("(e.posting_status='posted' AND (e.source_type!='invoice' OR i.status IN ('posted','cancelled','void')))")  # cancelled / void invoices retain their original posted entry and reversal
        elif posting_status=="review": conditions.append("(e.source_type='invoice' AND i.status='review')")
        where_clause = " WHERE " + " AND ".join(conditions) if conditions else ""
        with self.connect() as db:
            # 2.9.58: summed per account, currency and day by the database (one row per day instead of per line)
            raw=[dict(r) for r in db.execute(f"""SELECT a.code,a.name_en,
                CASE WHEN e.source_type IN ('payment_fx','payment_fx_reversal') THEN COALESCE(j.line_currency,e.currency) ELSE e.currency END currency,e.entry_date,
                DSUM_EXACT(CASE WHEN e.source_type IN ('payment_fx','payment_fx_reversal') THEN CASE WHEN CAST(j.debit AS REAL)>0 THEN j.amount ELSE '0' END ELSE j.debit END) debit,
                DSUM_EXACT(CASE WHEN e.source_type IN ('payment_fx','payment_fx_reversal') THEN CASE WHEN CAST(j.credit AS REAL)>0 THEN j.amount ELSE '0' END ELSE j.credit END) credit,
                CASE WHEN e.source_type IN ('payment_fx','payment_fx_reversal') THEN e.source_type WHEN j.amount_usd IS NOT NULL AND j.amount_lbp IS NOT NULL THEN 'stored_equivalent' ELSE '' END fx_type,
                DSUM_EXACT(CASE WHEN (CASE WHEN CAST(j.credit AS REAL)>0 THEN -1 ELSE 1 END)*CAST(j.amount_usd AS REAL)>0 THEN ltrim(j.amount_usd,'-+') ELSE '0' END) fx_usd_debit,
                DSUM_EXACT(CASE WHEN (CASE WHEN CAST(j.credit AS REAL)>0 THEN -1 ELSE 1 END)*CAST(j.amount_usd AS REAL)<0 THEN ltrim(j.amount_usd,'-+') ELSE '0' END) fx_usd_credit,
                DSUM_EXACT(CASE WHEN (CASE WHEN CAST(j.credit AS REAL)>0 THEN -1 ELSE 1 END)*CAST(j.amount_lbp AS REAL)>0 THEN ltrim(j.amount_lbp,'-+') ELSE '0' END) fx_lbp_debit,
                DSUM_EXACT(CASE WHEN (CASE WHEN CAST(j.credit AS REAL)>0 THEN -1 ELSE 1 END)*CAST(j.amount_lbp AS REAL)<0 THEN ltrim(j.amount_lbp,'-+') ELSE '0' END) fx_lbp_credit
                FROM journal_lines j JOIN accounts a ON a.id=j.account_id JOIN journal_entries e ON e.id=j.entry_id
                LEFT JOIN invoices i ON e.source_type='invoice' AND i.id=e.source_id
                {where_clause} GROUP BY a.code,a.name_en,
                CASE WHEN e.source_type IN ('payment_fx','payment_fx_reversal') THEN COALESCE(j.line_currency,e.currency) ELSE e.currency END,
                e.entry_date,CASE WHEN e.source_type IN ('payment_fx','payment_fx_reversal') THEN e.source_type WHEN j.amount_usd IS NOT NULL AND j.amount_lbp IS NOT NULL THEN 'stored_equivalent' ELSE '' END
                ORDER BY e.currency,a.code""",parameters)]
        totals={}
        # 2.9.132 (performance): a day's ISO form and a (currency, day) rate are worked out once per report, not once per row;
        # the values are the same (same strptime rule, same _converted_amount factor, same Decimal products)
        days={}
        def iso_day(text):
            if text not in days:
                try: days[text]=datetime.strptime(text,"%d-%m-%Y").strftime("%Y-%m-%d")
                except ValueError: days[text]=text
            return days[text]
        def convert(amount,currency,target,day):
            return self._converted_amount(amount,currency,target,day)
        for row in raw:
            key=(row["code"],row["name_en"],row["currency"])
            # 2.9.97: added as exact Decimals, turned into numbers once at the end (floats drifted: 600.0000000000002)
            item=totals.get(key)
            if item is None:  # 2.9.132 (performance): the 15 zero totals are made once per account, not once per row
                item=totals[key]={"code":row["code"],"name_en":row["name_en"],"currency":row["currency"],
                    **{field:Decimal("0") for field in ("opening","debit","credit","balance","closing_balance","usd_opening","usd_debit","usd_credit",
                       "usd_balance","usd_closing_balance","lbp_opening","lbp_debit","lbp_credit","lbp_balance","lbp_closing_balance")}}
            date=iso_day(str(row["entry_date"] or ""))
            debit=Decimal(str(row["debit"] or 0)); credit=Decimal(str(row["credit"] or 0))
            if row['fx_type'] in ('payment_fx','payment_fx_reversal','stored_equivalent'):
                usd_d=Decimal(str(row['fx_usd_debit'] or 0)); usd_c=Decimal(str(row['fx_usd_credit'] or 0))
                lbp_d=Decimal(str(row['fx_lbp_debit'] or 0)); lbp_c=Decimal(str(row['fx_lbp_credit'] or 0))
            else:
                usd_d=convert(debit,row["currency"],"USD",date); usd_c=convert(credit,row["currency"],"USD",date)
                lbp_d=convert(debit,row["currency"],"LBP",date); lbp_c=convert(credit,row["currency"],"LBP",date)
            if from_date and date<from_date:
                item["opening"]+=debit-credit; item["usd_opening"]+=usd_d-usd_c; item["lbp_opening"]+=lbp_d-lbp_c  # already exact Decimals
                continue
            for field,value in (("debit",debit),("credit",credit),("usd_debit",usd_d),("usd_credit",usd_c),("lbp_debit",lbp_d),("lbp_credit",lbp_c)): item[field]+=value
        if not (account_code or account_from or account_to):  # a trial balance of chosen accounts shows only those accounts
            self._settlement_fx_memo_rows(where_clause,parameters,from_date,totals,iso_day)
        for item in totals.values():
            item["balance"]=item["debit"]-item["credit"]
            item["usd_balance"]=item["usd_debit"]-item["usd_credit"]
            item["lbp_balance"]=item["lbp_debit"]-item["lbp_credit"]
            item["closing_balance"]=item["opening"]+item["balance"]
            item["usd_closing_balance"]=item["usd_opening"]+item["usd_balance"]
            item["lbp_closing_balance"]=item["lbp_opening"]+item["lbp_balance"]
            for field,value in list(item.items()):
                if isinstance(value,Decimal): item[field]=_report_number(value)
        return list(totals.values())

    SETTLEMENT_FX_CODE="FX-SETTLE"  # Audit F-03 (owner's choice 1, 21-12-2026): not an account, a memo line of the trial balance

    def _settlement_fx_memo_rows(self,where_clause,parameters,from_date,totals,iso_day):
        """Audit F-03 (owner's choice 1): an automatic settlement exchange difference ('payment_fx') is booked in the entry
        currency (USD: 0.01 loss), but its customer / supplier line is kept in the party's own currency with native amount 0,
        so the party balance stays free of FX cents (design kept). The native trial balance of the entry currency therefore
        lacked one side. One memo line per currency, 'Settlement exchange differences', shows that side: in the entry
        currency the party lines' amount (and equivalents); in the party currency only the opposite equivalents (native 0).
        Each currency then balances on its own, natively and in equivalents; the grand totals of the equivalents and every
        account row are unchanged, nothing is written to the books."""
        fx="e.source_type IN ('payment_fx','payment_fx_reversal') AND COALESCE(j.line_currency,e.currency)<>e.currency"
        where=(where_clause+" AND " if where_clause else " WHERE ")+fx
        signed_usd="(CASE WHEN CAST(j.credit AS REAL)>0 THEN -1 ELSE 1 END)*CAST(j.amount_usd AS REAL)"
        signed_lbp="(CASE WHEN CAST(j.credit AS REAL)>0 THEN -1 ELSE 1 END)*CAST(j.amount_lbp AS REAL)"
        with self.connect() as db:
            rows=[dict(r) for r in db.execute(f"""SELECT e.currency entry_currency,COALESCE(j.line_currency,e.currency) party_currency,e.entry_date,
                DSUM_EXACT(j.debit) debit,DSUM_EXACT(j.credit) credit,
                DSUM_EXACT(CASE WHEN {signed_usd}>0 THEN ltrim(j.amount_usd,'-+') ELSE '0' END) usd_debit,
                DSUM_EXACT(CASE WHEN {signed_usd}<0 THEN ltrim(j.amount_usd,'-+') ELSE '0' END) usd_credit,
                DSUM_EXACT(CASE WHEN {signed_lbp}>0 THEN ltrim(j.amount_lbp,'-+') ELSE '0' END) lbp_debit,
                DSUM_EXACT(CASE WHEN {signed_lbp}<0 THEN ltrim(j.amount_lbp,'-+') ELSE '0' END) lbp_credit
                FROM journal_lines j JOIN accounts a ON a.id=j.account_id JOIN journal_entries e ON e.id=j.entry_id
                LEFT JOIN invoices i ON e.source_type='invoice' AND i.id=e.source_id
                {where} GROUP BY e.currency,COALESCE(j.line_currency,e.currency),e.entry_date""",parameters)]
        fields=("opening","debit","credit","balance","closing_balance","usd_opening","usd_debit","usd_credit","usd_balance",
                "usd_closing_balance","lbp_opening","lbp_debit","lbp_credit","lbp_balance","lbp_closing_balance")
        def memo(currency,name):
            key=(self.SETTLEMENT_FX_CODE,name,currency)
            if key not in totals:
                totals[key]={"code":self.SETTLEMENT_FX_CODE,"name_en":name,"currency":currency,"memo":True,**{f:Decimal("0") for f in fields}}
            return totals[key]
        for row in rows:
            value={k:Decimal(str(row[k] or 0)) for k in ("debit","credit","usd_debit","usd_credit","lbp_debit","lbp_credit")}
            entry=memo(row["entry_currency"],f"Settlement exchange differences (party lines kept in {row['party_currency']})")
            party=memo(row["party_currency"],f"Settlement exchange differences (booked in {row['entry_currency']})")
            if from_date and iso_day(str(row["entry_date"] or ""))<from_date:
                entry["opening"]+=value["debit"]-value["credit"]
                for target in ("usd","lbp"):
                    entry[f"{target}_opening"]+=value[f"{target}_debit"]-value[f"{target}_credit"]
                    party[f"{target}_opening"]-=value[f"{target}_debit"]-value[f"{target}_credit"]
                continue
            entry["debit"]+=value["debit"]; entry["credit"]+=value["credit"]
            for target in ("usd","lbp"):
                entry[f"{target}_debit"]+=value[f"{target}_debit"]; entry[f"{target}_credit"]+=value[f"{target}_credit"]
                party[f"{target}_debit"]+=value[f"{target}_credit"]; party[f"{target}_credit"]+=value[f"{target}_debit"]
        for key in [k for k,v in totals.items() if v.get("memo") and not any(v[f] for f in fields)]: del totals[key]

    def general_ledger(self, account_code=None, from_date=None, to_date=None, currency=None):
        from_date=_soft_iso(from_date); to_date=_soft_iso(to_date)  # 2.9.63: DD-MM-YYYY or YYYY-MM-DD
        rows=self.journal(None,to_date,currency,account_code=account_code,posted_only=True,running_balance=False,native_fx=True)
        opening={}; items=[]; balances={}; days={}  # 2.9.132 (performance): each day parsed once
        for row in rows:
            normalized=str(row["entry_date"] or "")
            if normalized not in days:
                try: days[normalized]=datetime.strptime(normalized,"%d-%m-%Y").strftime("%Y-%m-%d")
                except ValueError: days[normalized]=normalized
            normalized=days[normalized]
            key=(row["currency"],row["account_code"])
            movement=Decimal(str(row["debit"] or 0))-Decimal(str(row["credit"] or 0))
            if from_date and normalized<from_date:
                opening[key]=opening.get(key,Decimal("0"))+movement; continue
            balances[key]=balances.get(key,opening.get(key,Decimal("0")))+movement
            # journal() already returned the exact report representation for debit and credit.
            row["balance"]=_report_number(balances[key]); items.append(row)
        return {"opening":[{"currency":k[0],"account_code":k[1],"amount":float(v)} for k,v in opening.items()],"items":items}

    def general_ledger_converted(self, account_code=None, from_date=None, to_date=None, currency="USD"):
        """2.9.170 (owner): the ledger of every currency in one: each line at the rate of its date, as the trial balance values it."""
        start=_soft_iso(from_date); opening={}; balances={}; items=[]
        with self.connect() as db:  # the Section filter of the screen, as journal() names it
            sections={row["id"]:row["section"] for row in db.execute(
                f"SELECT e.id,{JOURNAL_SECTION} section FROM journal_entries e LEFT JOIN invoices i ON e.source_type='invoice' AND e.source_id=i.id")}
        for row in sorted(self._converted_lines(currency,None,to_date),key=lambda r:(r["iso_date"],r["entry_id"],r["id"])):
            code=row["code"]; value=Decimal(str(row["signed"].get(currency) or 0))
            if account_code and not str(code).startswith(str(account_code)): continue
            if start and row["iso_date"]<start:
                opening[code]=opening.get(code,Decimal("0"))+value; continue
            balances[code]=balances.get(code,opening.get(code,Decimal("0")))+value; amount=_cents(abs(value))
            items.append({"department_code":row.get("department_code"),"project_code":row.get("project_code"),"journal_category":sections.get(row["entry_id"]),
                "id":row["id"],"entry_id":row["entry_id"],"entry_date":row["entry_date"],"entry_number":row["entry_number"],"account_code":code,
                "account_name":row["name_en"],"currency":currency,"description":row["line_description"] or row["entry_description"] or "","source_type":row["source_type"],
                "branch_name":row.get("branch_name"),"party_name":row.get("party_name"),"debit":amount if value>0 else 0.0,"credit":amount if value<0 else 0.0,
                "balance":_cents(balances[code])})
        return {"opening":[{"currency":currency,"account_code":code,"amount":float(value)} for code,value in opening.items()],"items":items}

    def balance_sheet(self, to_date=None, currency=None):
        to_date=_soft_iso(to_date)  # 2.9.63: DD-MM-YYYY or YYYY-MM-DD
        conditions=["a.type IN ('asset','liability','equity')",POSTED_ONLY]
        parameters=[]
        normalized_date="""CASE WHEN e.entry_date GLOB '??-??-????'
            THEN substr(e.entry_date,7,4)||'-'||substr(e.entry_date,4,2)||'-'||substr(e.entry_date,1,2)
            ELSE e.entry_date END"""
        if to_date: conditions.append(f"{normalized_date}<=?"); parameters.append(to_date)
        if currency: conditions.append("e.currency=?"); parameters.append(currency)
        with self.connect() as db:
            rows=[dict(row) for row in db.execute(f"""SELECT e.currency,a.code,a.name_en,a.type,
                DSUM_EXACT(j.debit) debit,DSUM_EXACT(j.credit) credit
                FROM journal_lines j JOIN journal_entries e ON e.id=j.entry_id JOIN accounts a ON a.id=j.account_id
                WHERE {' AND '.join(conditions)} GROUP BY e.currency,a.id ORDER BY e.currency,a.type,a.code""",parameters)]
        for row in rows:
            row["balance"] = _report_number(Decimal(str(row["debit"] or 0)) - Decimal(str(row["credit"] or 0)))
            row["debit"] = _report_number(Decimal(str(row["debit"] or 0)))
            row["credit"] = _report_number(Decimal(str(row["credit"] or 0)))
        pnl=self.profit_and_loss(None,to_date,currency)
        current_results={}
        for row in pnl:
            current_results.setdefault(row["currency"],Decimal("0"))
            amount=Decimal(str(row["amount"] or 0))
            current_results[row["currency"]]+=amount if row["type"]=="income" else -amount
        for code,result in current_results.items():
            if result:
                rows.append({"currency":code,"code":"13","name_en":"Current Year Net Result","type":"equity",
                    "debit":_report_number(-result) if result<0 else 0.0,"credit":_report_number(result) if result>0 else 0.0,"balance":_report_number(-result)})
        return _present_class4_by_sign(rows)

    def cash_flow(self,from_date=None,to_date=None,currency=None):
        """Cash and bank movements (classes 51 / 53) by origin. 2.9.51: summed by the database itself - every line
        counts (the report used to read at most 50,000 journal lines and silently miss the rest)."""
        from_date=_soft_iso(from_date); to_date=_soft_iso(to_date)  # 2.9.63: DD-MM-YYYY or YYYY-MM-DD
        normalized_date="""CASE WHEN e.entry_date GLOB '??-??-????'
            THEN substr(e.entry_date,7,4)||'-'||substr(e.entry_date,4,2)||'-'||substr(e.entry_date,1,2) ELSE e.entry_date END"""
        conditions=["(a.code LIKE '51%' OR a.code LIKE '53%')",POSTED_ONLY]; parameters=[]
        if from_date: conditions.append(f"{normalized_date}>=?"); parameters.append(from_date)
        if to_date: conditions.append(f"{normalized_date}<=?"); parameters.append(to_date)
        if currency: conditions.append("e.currency=?"); parameters.append(currency)
        with self.connect() as db:
            lines=db.execute(f"""SELECT e.currency,COALESCE(e.source_type,'other') source,e.id entry_id,
                {EXACT_CASH_SIDES}
                FROM journal_lines j JOIN journal_entries e ON e.id=j.entry_id JOIN accounts a ON a.id=j.account_id
                WHERE {' AND '.join(conditions)} GROUP BY e.currency,COALESCE(e.source_type,'other'),e.id""",parameters).fetchall()
        grouped={}
        sides=_net_sides(((line["currency"],line["source"]),line["entry_id"],_exact_side(line,"in")-_exact_side(line,"out")) for line in lines)
        for (code,source),side in sides.items():
            line={"currency":code,"source":source}
            category={"invoice":"Operating - Invoices","expense":"Operating - Expenses","payroll":"Operating - Payroll",
                "payment":"Operating - Receipts / Payments","invoice_payment":"Operating - Receipts / Payments","opening":"Opening Balance","year_close":"Year Closing"}.get(line["source"],"Other Cash Movement")
            item=grouped.setdefault((line["currency"],category),{"currency":line["currency"],"category":category,"inflow":Decimal("0"),"outflow":Decimal("0"),"net":Decimal("0")})
            item["inflow"]+=side["inflow"]; item["outflow"]+=side["outflow"]; item["net"]=item["inflow"]-item["outflow"]
        for item in grouped.values():  # 2.9.97: exact sums, numbers at the end (Audit F-12: kept exact when a float cannot hold them)
            for field in ("inflow","outflow","net"): item[field]=_report_number(item[field])
        return sorted(grouped.values(),key=lambda row:(row["currency"],row["category"]))

    def aging_report(self,as_of_date=None,kind=None,currency=None):
        as_of=datetime.now().date()
        if as_of_date:
            parsed=False
            for pattern in ("%Y-%m-%d","%d-%m-%Y"):
                try: as_of=datetime.strptime(as_of_date,pattern).date(); parsed=True; break
                except ValueError: pass
            if not parsed: raise ValueError("As of Date must be DD-MM-YYYY")
        invoice_day="CASE WHEN i.invoice_date GLOB '??-??-????' THEN substr(i.invoice_date,7,4)||'-'||substr(i.invoice_date,4,2)||'-'||substr(i.invoice_date,1,2) ELSE i.invoice_date END"
        payment_day="CASE WHEN x.payment_date GLOB '??-??-????' THEN substr(x.payment_date,7,4)||'-'||substr(x.payment_date,4,2)||'-'||substr(x.payment_date,1,2) ELSE x.payment_date END"
        conditions=["i.status='posted'",f"{invoice_day}<=?"] ; parameters=[as_of.isoformat(),as_of.isoformat()]
        if kind in ("sale","purchase"): conditions.append("i.kind=?"); parameters.append(kind)
        if currency: conditions.append("i.currency=?"); parameters.append(currency)
        with self.connect() as db:
            rows=[dict(row) for row in db.execute(f"""SELECT i.id,i.party_id,i.invoice_number,i.invoice_date,i.due_date,i.kind,i.currency,i.doc_subtype,p.name party_name,p.account_number,p.due_days,
                i.total,COALESCE(i.amount_paid,'0') amount_paid,
                (SELECT COALESCE(DSUM_EXACT(a.amount),'0') FROM payment_allocations a JOIN payments x ON x.id=a.payment_id
                 WHERE a.invoice_id=i.id AND {payment_day}<=? AND {posted_payment_sql(as_of=as_of.isoformat())}) allocated FROM invoices i LEFT JOIN parties p ON p.id=i.party_id
                WHERE {' AND '.join(conditions)} ORDER BY p.name,i.due_date,i.invoice_date""",parameters)]
        for row in rows:
            sign = Decimal("-1") if row.get("doc_subtype") == "credit_note" else Decimal("1")
            row["outstanding"] = sign * (Decimal(str(row["total"] or 0)) - Decimal(str(row["amount_paid"] or 0)) - Decimal(str(row["allocated"] or 0)))
            row.pop("total", None); row.pop("amount_paid", None); row.pop("allocated", None)
        rows=self._apply_unallocated(rows,as_of.isoformat(),kind,currency)  # 2.9.80
        rows=[row for row in rows if abs(row["outstanding"])>=Decimal("0.01")]
        for row in rows: row["outstanding"] = _report_number(row["outstanding"])
        for row in rows:
            raw=str(row.get("due_date") or row.get("invoice_date")); terms=0 if row.get("due_date") else int(row.pop("due_days",0) or 0); row.pop("due_days",None)
            if raw[2:3]=="-": raw=f"{raw[6:10]}-{raw[3:5]}-{raw[:2]}"
            try: due=date.fromisoformat(raw[:10])+timedelta(days=terms)  # 2.9.150: no due date = the payment terms of the party, as in the ageing by party
            except ValueError: due=as_of
            days=max(0,(as_of-due).days); row["days_overdue"]=days
            row["bucket"]="Current" if days==0 else "1-30" if days<=30 else "31-60" if days<=60 else "61-90" if days<=90 else "Over 90"
        return rows

    def _apply_unallocated(self,rows,as_of,kind=None,currency=None):
        """2.9.80: receipts / payments not allocated to an invoice and open credit notes settle the oldest invoices of the
        same customer / supplier and currency (as in the ledger); what is left is shown as one 'On account' line,
        so the ageing of each party agrees with its account balance (invoices and receipts / payments)."""
        payment_day="CASE WHEN x.payment_date GLOB '??-??-????' THEN substr(x.payment_date,7,4)||'-'||substr(x.payment_date,4,2)||'-'||substr(x.payment_date,1,2) ELSE x.payment_date END"
        with self.connect() as db:
            payments=[dict(r) for r in db.execute(f"""SELECT x.id,x.party_id,x.kind,x.currency,x.party_account,p.kind party_kind,p.name party_name,p.account_number,
                x.amount,COALESCE(x.exchange_difference,'0') exchange_difference,COALESCE((SELECT DSUM_EXACT(a.amount) FROM payment_allocations a
                JOIN invoices inv ON inv.id=a.invoice_id WHERE a.payment_id=x.id AND
                (CASE WHEN inv.invoice_date GLOB '??-??-????' THEN substr(inv.invoice_date,7,4)||'-'||substr(inv.invoice_date,4,2)||'-'||substr(inv.invoice_date,1,2) ELSE inv.invoice_date END)<=?),'0') allocated
                FROM payments x LEFT JOIN parties p ON p.id=x.party_id WHERE {payment_day}<=? AND {posted_payment_sql(as_of=as_of)}""",(as_of,as_of))]
            party_of={r["id"]:r["party_id"] for r in rows}
        credits={}  # (party_id, kind, currency) -> amount that settles invoices
        advance_vat=self.unapplied_advance_vat(as_of)
        for pay in payments:
            target_kind=payment_invoice_kind(pay)
            free = Decimal(str(pay["amount"] or 0)) + Decimal(str(pay["exchange_difference"] or 0)) - Decimal(str(pay["allocated"] or 0)) - advance_vat.get(pay['id'],Decimal(0))
            if (kind and target_kind!=kind) or (currency and pay["currency"]!=currency) or abs(free)<Decimal("0.005"): continue
            key=(pay["party_id"],target_kind,pay["currency"])
            entry=credits.setdefault(key,{"amount":Decimal("0"),"party_name":pay["party_name"],"account_number":pay["account_number"]})
            entry["amount"]+=free*settlement_sign(pay,target_kind)
        def day(row):
            for value in (row.get("due_date"),row.get("invoice_date")):
                try: return _soft_iso(value) or ""
                except Exception: continue
            return ""
        def key_of(row): return (party_of.get(row["id"]),row["kind"],row["currency"])
        invoices=sorted([row for row in rows if row["outstanding"]>0],key=day)  # oldest first
        notes=sorted([row for row in rows if row["outstanding"]<0],key=day)
        def settle(key,amount):
            for row in invoices:
                if amount<=Decimal("0.005"): break
                if key_of(row)!=key or row["outstanding"]<=Decimal("0.005"): continue
                used=min(amount,row["outstanding"]); row["outstanding"]-=used; amount-=used
            return amount
        for note in notes:  # an open credit note settles the oldest invoices; what is left stays on the note
            note["outstanding"]=-settle(key_of(note),-note["outstanding"])
        kept=list(rows)
        for (party_id,invoice_kind,code),entry in credits.items():  # receipts / payments not allocated
            left=settle((party_id,invoice_kind,code),entry["amount"]) if entry["amount"]>0 else entry["amount"]
            if abs(left)<0.005: continue
            kept.append({"id":None,"invoice_number":"On account (not allocated)","invoice_date":as_of,"due_date":as_of,"kind":invoice_kind,"currency":code,
                         "party_name":entry["party_name"],"account_number":entry["account_number"],"outstanding":_report_number(-left)})
        return kept

    def comparative_reports(self,from_date,to_date,currency=None,prior_db=None,convert=False):
        """Current period against the same period one year earlier. 2.9.52: the prior year is read from its own
        fiscal-year file when the company keeps one file per year (it used to show 0 for every account)."""
        from_date=_soft_iso(from_date); to_date=_soft_iso(to_date)  # 2.9.63: DD-MM-YYYY or YYYY-MM-DD
        start=datetime.strptime(from_date,"%Y-%m-%d"); end=datetime.strptime(to_date,"%Y-%m-%d")
        try: prior_start=start.replace(year=start.year-1).strftime("%Y-%m-%d")
        except ValueError: prior_start=start.replace(year=start.year-1,day=28).strftime("%Y-%m-%d")
        try: prior_end=end.replace(year=end.year-1).strftime("%Y-%m-%d")
        except ValueError: prior_end=end.replace(year=end.year-1,day=28).strftime("%Y-%m-%d")
        def result(db,*days): return db.profit_and_loss_converted(*days,currency) if convert and currency else db.profit_and_loss(*days,currency)
        current=result(self,from_date,to_date); prior=result(self,prior_start,prior_end)
        if prior_db is not None and prior_db is not self and not prior: prior=result(prior_db,prior_start,prior_end)
        combined={}
        for label,rows in (("current",current),("prior",prior)):
            for row in rows:
                key=(row["currency"],row["code"],row["name_en"],row["type"]); item=combined.setdefault(key,{"currency":row["currency"],"code":row["code"],
                        "name_en":row["name_en"],"type":row["type"],"current":0.0,"prior":0.0,"variance":0.0})
                item[label]+=float(row["amount"] or 0)
        for row in combined.values(): row["variance"]=row["current"]-row["prior"]
        return {"from_date":from_date,"to_date":to_date,"prior_from":prior_start,"prior_to":prior_end,"items":sorted(combined.values(),key=lambda row:(row["currency"],row["code"]))}

    def _one_currency_trial_balance(self,from_date,to_date,currency):
        """2.9.170: the same columns with every currency converted into one, each line at the rate of its date."""
        totals={}
        for row in self._converted_lines(currency,None,to_date):
            value=Decimal(str(row["signed"].get(currency) or 0))
            item=totals.setdefault(row["code"],{"code":row["code"],"name_en":row["name_en"],"currency":currency,"opening":Decimal("0"),"debit":Decimal("0"),"credit":Decimal("0")})
            if row["iso_date"]<from_date or row["source_type"]=="opening" and row["iso_date"]==from_date: item["opening"]+=value
            elif value>0: item["debit"]+=value
            else: item["credit"]-=value
        for item in totals.values():
            item["debit"]-=item["credit"]; item["credit"]=Decimal("0")  # the movement is rounded once
            item["opening"],item["debit"]=(item[key].quantize(Decimal("0.01"),rounding=ROUND_HALF_UP) for key in ("opening","debit"))
            item["closing_balance"]=item["opening"]+item["debit"]
        return list(totals.values())

    def _native_trial_balance(self,from_date,to_date,currency=None):
        """2.9.126: balances in each line's own currency, as exact Decimals from the stored text (no exchange rate is
        needed, so a missing EUR rate cannot stop a USD comparison; no REAL cast). Same posted-entries rule as the
        trial balance. A date that cannot be read stops the report with the entry number."""
        from database_common import iso_date
        normalized="""CASE WHEN e.entry_date GLOB '??-??-????'
            THEN substr(e.entry_date,7,4)||'-'||substr(e.entry_date,4,2)||'-'||substr(e.entry_date,1,2)
            ELSE e.entry_date END"""
        conditions=["(e.posting_status='posted' AND (e.source_type!='invoice' OR i.status IN ('posted','cancelled','void')))"]; parameters=[]
        if currency: conditions.append("e.currency=?"); parameters.append(currency)
        totals={}
        with self.connect() as db:
            for row in db.execute(f"""SELECT a.code,a.name_en,e.currency,e.entry_number,{normalized} day,j.debit,j.credit,e.source_type
                    FROM journal_lines j JOIN accounts a ON a.id=j.account_id JOIN journal_entries e ON e.id=j.entry_id
                    LEFT JOIN invoices i ON e.source_type='invoice' AND i.id=e.source_id
                    WHERE {' AND '.join(conditions)}""",parameters):
                try: day=iso_date(row["day"])
                except ValueError as exc:
                    raise ValueError(f"Invalid date for entry {row['entry_number']}: correct it before reporting") from exc
                if day>to_date: continue
                try: movement=Decimal(str(row["debit"] or 0))-Decimal(str(row["credit"] or 0))
                except ArithmeticError as exc: raise ValueError(f"Invalid amount for entry {row['entry_number']}") from exc
                if not movement.is_finite(): raise ValueError(f"Invalid amount for entry {row['entry_number']}")
                item=totals.setdefault((row["code"],row["currency"]),{"code":row["code"],"name_en":row["name_en"],"currency":row["currency"],
                    "opening":Decimal("0"),"debit":Decimal("0"),"credit":Decimal("0")})
                # 2.9.170: the opening entry of the year file is the opening, not a movement of 1 January
                if day<from_date or row["source_type"]=="opening" and day==from_date: item["opening"]+=movement
                else:
                    item["debit"]+=Decimal(str(row["debit"] or 0)); item["credit"]+=Decimal(str(row["credit"] or 0))
        for item in totals.values(): item["closing_balance"]=item["opening"]+item["debit"]-item["credit"]
        return list(totals.values())

    def comparative_trial_balance(self,from_date,to_date,currency=None,prior_db=None,convert=False):
        """2.9.126: trial balance of the period against the same period one year earlier, account by account:
        opening, movement and closing (closing = every posted movement up to the end date, opening balances included).
        The prior year is read from its own fiscal-year file when the company keeps one file per year."""
        from_date=_soft_iso(from_date); to_date=_soft_iso(to_date)
        start=datetime.strptime(from_date,"%Y-%m-%d"); end=datetime.strptime(to_date,"%Y-%m-%d")
        if start>end: raise ValueError("From Date cannot be after To Date")
        def year_before(day):
            try: return day.replace(year=day.year-1)
            except ValueError: return day.replace(year=day.year-1,day=28)  # 29 February
        prior_start=year_before(start).strftime("%Y-%m-%d"); prior_end=year_before(end).strftime("%Y-%m-%d")
        def balances(db,*days): return db._one_currency_trial_balance(*days,currency) if convert and currency else db._native_trial_balance(*days,currency)
        current=balances(self,from_date,to_date)
        # One file per year: the prior-year file is THE source of the prior year (not a fallback when this file is empty).
        if prior_db is not None and prior_db is not self:
            prior=balances(prior_db,prior_start,prior_end); source="prior-year file"
        else:
            prior=balances(self,prior_start,prior_end); source="this file"
        prior_available=bool(prior)
        combined={}
        fields=("opening","movement","closing")
        for label,items in (("current",current),("prior",prior)):
            for r in items:
                key=(r["currency"],r["code"])
                item=combined.setdefault(key,{"currency":r["currency"],"code":r["code"],"name_en":r["name_en"],
                    **{f"{period}_{field}":Decimal("0") for period in ("current","prior") for field in fields}})
                if label=="current" or not item["name_en"]: item["name_en"]=r["name_en"]
                item[f"{label}_opening"]+=r["opening"]
                item[f"{label}_movement"]+=r["debit"]-r["credit"]
                item[f"{label}_closing"]+=r["closing_balance"]
        items=[]
        for item in combined.values():
            item["variance"]=item["current_closing"]-item["prior_closing"]  # signed: debit balances positive, credit negative
            if all(item[f"{p}_{f}"]==0 for p in ("current","prior") for f in fields): continue
            items.append(item)
        items.sort(key=lambda r:(r["currency"],r["code"]))
        totals={}
        for r in items:
            t=totals.setdefault(r["currency"],{k:Decimal("0") for k in ("current_closing","prior_closing","variance")})
            for k in t: t[k]+=r[k]
        # exact Decimals here; the API turns them into numbers once (json_ready logs any amount that would lose a cent)
        warning="" if prior_available else (f"Prior period {prior_start} to {prior_end} is unavailable (no saved entries in this file"
                                             +(" or in the prior-year file" if prior_db is not None and prior_db is not self else "")+"): prior columns are blank, not zero balances")
        return {"from_date":from_date,"to_date":to_date,"prior_from":prior_start,"prior_to":prior_end,"prior_available":prior_available,
                "prior_source":source if prior_available else "","warning":warning,"items":items,"totals":totals}

    def vat_report_converted(self, from_date=None, to_date=None, currency="USD"):
        """2.9.170: the VAT summary of every currency in one: each document at the rate of its date."""
        report=self.vat_report(from_date,to_date); days=set(); merged={}
        with self.connect() as db:
            for table,field in (("invoices","invoice_date"),("expenses","expense_date")):
                days|={iso for iso in (_soft_iso(row[0]) for row in db.execute(f"SELECT DISTINCT {field} FROM {table}")) if iso}
        start=_soft_iso(from_date) or "0000-01-01"; end=_soft_iso(to_date) or "9999-12-31"
        for day in sorted(days):
            if not start<=day<=end: continue
            for row in self.vat_report(day,day)["items"]:
                item=merged.setdefault(row["kind"],{"currency":currency,"kind":row["kind"],"invoices":0,**{key:Decimal("0") for key in ("subtotal","vat","total","eligible_vat")}})
                item["invoices"]+=int(row["invoices"])
                for key in ("subtotal","vat","total","eligible_vat"): item[key]+=self._converted_amount(Decimal(str(row[key] or 0)),row["currency"],currency,day)
        items=[{**row,**{key:_cents(row[key]) for key in ("subtotal","vat","total","eligible_vat")}} for row in merged.values()]
        value={key:sum(float(row[field] or 0) for row in items if row["kind"]==kind) for key,kind,field in
               (("sales_vat","sale","vat"),("purchase_vat","purchase","eligible_vat"),("expense_vat","expense","eligible_vat"))}
        recoverable=value["purchase_vat"]+value["expense_vat"]
        return {**report,"items":items,"summary":[{"currency":currency,**value,"recoverable_vat":recoverable,"vat_payable":value["sales_vat"]-recoverable}] if items else []}

    def vat_report(self, from_date=None, to_date=None, currency=None):
        from_date=_soft_iso(from_date); to_date=_soft_iso(to_date)  # 2.9.63: DD-MM-YYYY or YYYY-MM-DD
        normalized="""CASE WHEN invoice_date GLOB '??-??-????'
            THEN substr(invoice_date,7,4)||'-'||substr(invoice_date,4,2)||'-'||substr(invoice_date,1,2)
            ELSE invoice_date END"""
        conditions=["status='posted'","COALESCE(source_file,'')<>'Opening balances'"]; parameters=[]
        if from_date: conditions.append(f"{normalized}>=?"); parameters.append(from_date)
        if to_date: conditions.append(f"{normalized}<=?"); parameters.append(to_date)
        if currency: conditions.append("currency=?"); parameters.append(currency)
        with self.connect() as db:
            invoice_rows=[dict(row) for row in db.execute(f"""SELECT currency,kind,COUNT(*) invoices,
                DSUM((CASE WHEN doc_subtype='credit_note' THEN -1 ELSE 1 END)*CAST(subtotal AS REAL)) subtotal,
                DSUM((CASE WHEN doc_subtype='credit_note' THEN -1 ELSE 1 END)*CAST(vat AS REAL)) vat,
                DSUM((CASE WHEN doc_subtype='credit_note' THEN -1 ELSE 1 END)*CAST(total AS REAL)) total,
                DSUM(CASE WHEN COALESCE(vat_recoverable,1)=1 AND COALESCE(vat_use,'mixed')<>'exempt'
                     THEN (CASE WHEN doc_subtype='credit_note' THEN -1 ELSE 1 END)*CAST(vat AS REAL) ELSE 0 END) eligible_vat
                FROM invoices WHERE {' AND '.join(conditions)} GROUP BY currency,kind ORDER BY currency,kind""",parameters)]
            expense_conditions=[("EXISTS (SELECT 1 FROM journal_entries ee WHERE ee.source_type='expense' AND ee.source_id=expenses.id "
                                 "AND COALESCE(ee.approval_status,'')<>'review' "
                                 "AND EXISTS (SELECT 1 FROM journal_lines el WHERE el.entry_id=ee.id))")]; expense_parameters=[]
            expense_date="""CASE WHEN expense_date GLOB '??-??-????'
                THEN substr(expense_date,7,4)||'-'||substr(expense_date,4,2)||'-'||substr(expense_date,1,2)
                ELSE expense_date END"""
            if from_date: expense_conditions.append(f"{expense_date}>=?"); expense_parameters.append(from_date)
            if to_date: expense_conditions.append(f"{expense_date}<=?"); expense_parameters.append(to_date)
            if currency: expense_conditions.append("currency=?"); expense_parameters.append(currency)
            where=" WHERE "+" AND ".join(expense_conditions) if expense_conditions else ""
            expenses=[dict(row) for row in db.execute(f"""SELECT currency,COUNT(*) invoices,DSUM(subtotal) subtotal,
                DSUM(vat) vat,DSUM(total) total,
                DSUM(CASE WHEN COALESCE(vat_recoverable,1)=1 AND COALESCE(vat_use,'mixed')<>'exempt'
                     THEN CAST(vat AS REAL) ELSE 0 END) eligible_vat FROM expenses{where} GROUP BY currency""",expense_parameters)]
        for row in expenses: invoice_rows.append({**row,"kind":"expense"})
        totals={}
        for row in invoice_rows:
            totals.setdefault(row["currency"],{"sales_vat":0.0,"purchase_vat":0.0,"expense_vat":0.0})
            key="sales_vat" if row["kind"]=="sale" else "purchase_vat" if row["kind"]=="purchase" else "expense_vat"
            totals[row["currency"]][key]+=float((row["vat"] if key=="sales_vat" else row["eligible_vat"]) or 0)
        summary=[]
        for code,value in totals.items():
            recoverable=value["purchase_vat"]+value["expense_vat"]
            summary.append({"currency":code,**value,"recoverable_vat":recoverable,"vat_payable":value["sales_vat"]-recoverable})
        return {"items":invoice_rows,"summary":summary,"provisional":True,
                "warning":"Document VAT summary only: partial deduction, carry-forward, rounding and settlement adjustments require the quarterly VAT return."}
