"""Customers / suppliers, branches, payments and receipts, expenses, allocations.

Part of the Database class (split out of database.py in 2.9.63, code unchanged): Database inherits from PaymentsStore."""
from __future__ import annotations
from database_common import atomic  # 2.9.121

from database_common import (  # 2.9.102: the names this module uses (no more 'import *')
    closing, datetime, Decimal, DEFAULT_LEBANESE_ACCOUNTS, display_date, iso_date, json, Path, sqlite3, tempfile,
    timedelta, utcnow
)
from database_common import _soft_iso  # noqa: F401
from settlements import posted_payment_sql, settlement_amount
from decimal import ROUND_HALF_UP  # Audit F-12


class PaymentsStore:
    def list_parties(self):
        with self.connect() as db:
            return [dict(row) for row in db.execute(
                "SELECT id,kind,name,tax_number,mof_number,address,contact_number,currency,account_number,due_days,COALESCE(account_category,CASE WHEN kind='customer' THEN 'client' ELSE 'supplier' END) account_category FROM parties ORDER BY name,kind")]

    @staticmethod
    def _invoice_due_date(item, party):
        explicit = str(item.get("due_date") or "").strip()
        if explicit: return display_date(iso_date(explicit))
        days = int(party["due_days"] or 0)
        return display_date((datetime.strptime(iso_date(item["invoice_date"]), "%Y-%m-%d") + timedelta(days=days)).strftime("%Y-%m-%d"))

    def list_branches(self):
        with self.connect() as db: return [dict(row) for row in db.execute("SELECT id,name,active FROM branches WHERE active=1 ORDER BY name")]

    def save_branch(self,item,user_id):
        name=str(item.get("name") or "").strip()
        if not name: raise ValueError("Branch name is required")
        with self.connect() as db:
            db.execute("INSERT INTO branches(name,active) VALUES(?,1) ON CONFLICT(name) DO UPDATE SET active=1",(name,))
            row=db.execute("SELECT id,name,active FROM branches WHERE name=?",(name,)).fetchone()
            db.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",(user_id,"save","branch",row["id"],json.dumps({"name":name}),utcnow()))
            return dict(row)

    def save_party(self, item, user_id):
        name=str(item.get("name") or "").strip(); category=str(item.get("account_category") or item.get("kind") or "client").strip().lower().replace(" ","_")
        if category not in ("client","customer","supplier","asset_supplier","other_payable","both"): raise ValueError("Invalid client/supplier account type")
        kind="customer" if category in ("client","customer") else "both" if category=="both" else "supplier"
        category="client" if category=="customer" else category
        currency=str(item.get("currency") or "USD").upper(); tax_number=str(item.get("tax_number") or "").strip() or None
        mof_number=str(item.get("mof_number") or "").strip() or None; address=str(item.get("address") or "").strip() or None; contact_number=str(item.get("contact_number") or "").strip() or None
        requested_account=str(item.get("account_number") or "").strip() or None
        try: due_days=int(str(item.get("due_days") if item.get("due_days") not in (None, "") else 0).strip())
        except ValueError as exc: raise ValueError("Due days must be a whole number") from exc
        if not 0 <= due_days <= 3650: raise ValueError("Due days must be between 0 and 3650")
        if requested_account and (not requested_account.isdigit() or len(requested_account) not in (4,
                9)): raise ValueError("Enter the first 4 digits for automatic numbering, or the full 9-digit account number")
        if not name or kind not in ("customer","supplier","both") or currency not in self.currency_codes():
            raise ValueError("Enter a valid name, type, and currency")
        with self.connect() as db:
            if requested_account and len(requested_account)==4:
                prefix=requested_account
                last=db.execute("SELECT account_number FROM parties WHERE account_number LIKE ? AND length(account_number)=9 ORDER BY CAST(account_number AS INTEGER) DESC LIMIT 1",
                        (prefix+"%",)).fetchone()
                import year_carry
                next_suffix=max(int(last["account_number"][4:]) if last else 0,year_carry.highest_elsewhere(self.other_years(),"parties","account_number",prefix))+1
                if next_suffix>99999: raise ValueError(f"No account numbers remain under prefix {prefix}")
                requested_account=f"{prefix}{next_suffix:05d}"
            party_id=item.get("id")
            if party_id:
                if not db.execute("SELECT 1 FROM parties WHERE id=?",(int(party_id),)).fetchone(): raise KeyError(party_id)
                duplicate=db.execute("SELECT 1 FROM parties WHERE kind=? AND name=? AND id<>?",(kind,name,int(party_id))).fetchone()
                if duplicate: raise ValueError("A customer/supplier with this name and type already exists")
                if requested_account and db.execute("SELECT 1 FROM parties WHERE account_number=? AND id<>?",(requested_account,
                        int(party_id))).fetchone(): raise ValueError("Account number already exists")
                db.execute("UPDATE parties SET kind=?,name=?,tax_number=?,mof_number=?,address=?,contact_number=?,currency=?,account_number=COALESCE(?,account_number),account_category=?,due_days=? WHERE id=?",
                        (kind,name,tax_number,mof_number,address,contact_number,currency,requested_account,category,due_days,int(party_id)))
                row=db.execute("SELECT * FROM parties WHERE id=?",(int(party_id),)).fetchone()
            else:
                db.execute("""INSERT INTO parties(kind,name,tax_number,mof_number,address,contact_number,currency,due_days) VALUES(?,?,?,?,?,?,?,?)
                    ON CONFLICT(kind,name) DO UPDATE SET tax_number=excluded.tax_number,mof_number=excluded.mof_number,address=excluded.address,contact_number=excluded.contact_number,currency=excluded.currency,due_days=excluded.due_days""",
                    (kind,name,tax_number,mof_number,address,contact_number,currency,due_days))
                row=db.execute("SELECT * FROM parties WHERE kind=? AND name=?",(kind,name)).fetchone()
                db.execute("UPDATE parties SET account_category=? WHERE id=?",(category,row["id"])); row=db.execute("SELECT * FROM parties WHERE id=?",(row["id"],)).fetchone()
                if requested_account:
                    if db.execute("SELECT 1 FROM parties WHERE account_number=? AND id<>?",(requested_account,row["id"])).fetchone(): raise ValueError("Account number already exists")
                    db.execute("UPDATE parties SET account_number=? WHERE id=?",(requested_account,row["id"])); row=db.execute("SELECT * FROM parties WHERE id=?",(row["id"],)).fetchone()
            account_number=self._ensure_party_account(db,row)
            if account_number: row=db.execute("SELECT * FROM parties WHERE id=?",(row["id"],)).fetchone()
            db.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
                (user_id,"save","party",row["id"],json.dumps({"name":name,"kind":kind}),utcnow()))
            return dict(row)

    @atomic  # 2.9.121
    def add_payment(self, item, user_id, defer_posting=False):
        self.require_eur_rate(item.get("currency"), item.get("payment_date"))
        kind=str(item.get("kind") or "").strip(); date=str(item.get("payment_date") or "").strip()
        self._assert_period_open(date)
        if kind not in ("customer_receipt","supplier_payment"): raise ValueError("Invalid payment type")
        try: amount=Decimal(str(item.get("amount") or 0))
        except (ArithmeticError, ValueError, TypeError, KeyError) as exc: raise ValueError("Invalid payment amount") from exc
        if amount<=0: raise ValueError("Payment amount must be above zero")
        # Audit F-11: every journal amount has 2 decimals (owner rule 2.9.132), as on vouchers and invoices
        from decimal import ROUND_HALF_UP as _HALF_UP
        if amount.is_finite(): amount=amount.quantize(Decimal("0.01"),rounding=_HALF_UP)
        if amount<=0: raise ValueError("Payment amount must be above zero after rounding")
        if item.get('taxable_advance') is True:
            from decimal import ROUND_HALF_UP
            amount=amount.quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
            if amount <= 0:
                raise ValueError("Payment amount must be above zero after rounding")
        currency=str(item.get("currency") or "USD").upper()
        defaults=self.default_accounts()  # 2.9.81: Settings > Accounting Settings
        cash_account=str(item.get("cash_account") or defaults["cash"]).strip()
        try: commission=Decimal(str(item.get("bank_commission") or 0))
        except (ArithmeticError, ValueError, TypeError, KeyError) as exc: raise ValueError("Invalid bank commission amount") from exc
        if commission<0: raise ValueError("Bank commission cannot be negative")
        try: exchange_diff=Decimal(str(item.get("exchange_difference") or 0))
        except (ArithmeticError, ValueError, TypeError, KeyError) as exc: raise ValueError("Invalid exchange difference amount") from exc
        if commission.is_finite(): commission=commission.quantize(Decimal("0.01"),rounding=_HALF_UP)  # F-11
        if exchange_diff.is_finite(): exchange_diff=exchange_diff.quantize(Decimal("0.01"),rounding=_HALF_UP)  # F-11
        import chart_extra
        # 2.9.79: the bank commission and the exchange gain / loss go to the accounts chosen on the receipt / payment
        # (673900000 / 775100000 / 675100000 when none is chosen).
        def chosen(key, default):
            return str(item.get(key) or default).split(" - ",1)[0].strip() or default
        commission_account=chosen("commission_account",defaults["bank_commission"])
        gain_account=chosen("exchange_gain_account",defaults["exchange_gain"])
        loss_account=chosen("exchange_loss_account",defaults["exchange_loss"])
        if not commission_account.isdigit() or not commission_account.startswith("6"):
            raise ValueError("Bank commission account must be an expense account (class 6), for example 673900000")
        if not gain_account.isdigit() or not gain_account.startswith("7"):
            raise ValueError("Exchange gain account must be a revenue account (class 7), for example 775100000")
        if not loss_account.isdigit() or not loss_account.startswith("6"):
            raise ValueError("Exchange loss account must be an expense account (class 6), for example 675100000")
        party_account=str(item.get("party_account") or (DEFAULT_LEBANESE_ACCOUNTS["accounts_receivable"] if kind=="customer_receipt" else DEFAULT_LEBANESE_ACCOUNTS["accounts_payable"])).strip()
        party_id=int(item.get("party_id"))
        with self.connect() as db:
            party=db.execute("SELECT * FROM parties WHERE id=?",(party_id,)).fetchone()
            if not party: raise KeyError(party_id)
            supplier_account=self._ensure_party_account(db,party)
            if kind=="supplier_payment" and party_account==DEFAULT_LEBANESE_ACCOUNTS["accounts_payable"] and supplier_account:
                party_account=supplier_account
            if kind=="customer_receipt" and party_account==DEFAULT_LEBANESE_ACCOUNTS["accounts_receivable"] and supplier_account:
                party_account=supplier_account
            number=str(item.get("payment_number") or "").strip() or self._next_payment_number(db,kind,date)
            if db.execute("SELECT 1 FROM payments WHERE payment_number=?",(number,)).fetchone(): raise ValueError(f"Number {number} is already used")
            department_id,project_id=self._dimension_ids(db,item)
            db.execute("INSERT OR IGNORE INTO accounts(code,name_en,type) VALUES(?,?,?)",(cash_account,"Cash / Bank Account","asset"))
            db.execute("INSERT OR IGNORE INTO accounts(code,name_en,type) VALUES(?,?,?)",(party_account,"Party Control Account","asset" if kind=="customer_receipt" else "liability"))
            program_accounts={chart_extra.BANK_COMMISSION_ACCOUNT:("Bank Commissions","expense"),chart_extra.EXCHANGE_GAIN_ACCOUNT:("Gain on Exchange Difference","income"),
                      chart_extra.EXCHANGE_LOSS_ACCOUNT:("Loss on Exchange Difference","expense")}
            for code,used in ((commission_account,commission),(gain_account,exchange_diff),(loss_account,exchange_diff)):
                if not used: continue
                if code in program_accounts: db.execute("INSERT OR IGNORE INTO accounts(code,name_en,type) VALUES(?,?,?)",(code,)+program_accounts[code])
                elif not db.execute("SELECT 1 FROM accounts WHERE code=?",(code,)).fetchone():
                    raise ValueError(f"Account {code} was not found in the chart of accounts")
            result=db.execute("""INSERT INTO payments(kind,party_id,payment_date,currency,amount,cash_account,party_account,reference,description,bank_commission,commission_account,exchange_difference,created_by,created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",(kind,party_id,date,currency,str(amount),cash_account,party_account,
                str(item.get("reference") or "").strip(),str(item.get("description") or "").strip(),str(commission),commission_account,str(exchange_diff),user_id,utcnow()))
            payment_id=result.lastrowid
            db.execute("UPDATE payments SET payment_number=?,payment_method=?,department_id=?,project_id=?,exchange_gain_account=?,exchange_loss_account=? WHERE id=?",
                (number,str(item.get("payment_method") or "Cash").strip(),department_id,project_id,gain_account,loss_account,payment_id))
            posting_status="draft" if defer_posting else "posted"
            entry=db.execute("""INSERT INTO journal_entries(entry_number,entry_date,description,source_type,source_id,currency,
                created_by,created_at,posting_status,posted_at,posted_by)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",(number,date,
                        str(item.get("description") or (("Receipt from " if kind=="customer_receipt" else "Payment to ")+party["name"])).strip(),"payment",
                        payment_id,currency,user_id,utcnow(),posting_status,
                        None if defer_posting else utcnow(),None if defer_posting else user_id))
            party_settlement=amount+exchange_diff
            if kind=="customer_receipt": lines=[(cash_account,amount-commission,Decimal("0")),(party_account,Decimal("0"),party_settlement)]
            else: lines=[(party_account,party_settlement,Decimal("0")),(cash_account,Decimal("0"),amount+commission)]
            if commission: lines.append((commission_account,commission,Decimal("0")))
            balance=sum(d for _c,d,_cr in lines)-sum(cr for _c,_d,cr in lines)
            if balance>0: lines.append((gain_account,Decimal("0"),balance))
            elif balance<0: lines.append((loss_account,-balance,Decimal("0")))
            if item.get("taxable_advance") is True:
                from decimal import ROUND_HALF_UP
                if kind != 'customer_receipt': raise ValueError('Taxable advances require a customer receipt')
                if currency != (self.settings().get('base_currency') or 'USD'):
                    raise ValueError('Taxable advances currently require the book currency; foreign-currency advances require review')
                if exchange_diff: raise ValueError('A taxable advance cannot include a manual exchange adjustment')
                self._assert_vat_open(date)
                rate=Decimal(str(self.vat_rate_percent()))
                if not rate.is_finite() or rate<=0: raise ValueError('A positive configured VAT rate is required')
                base=(amount/(1+rate/100)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
                tax=amount-base
                vat_account=str(item.get('advance_vat_account') or defaults['output_vat']).strip()
                if not vat_account.startswith('4427') or not db.execute('SELECT 1 FROM accounts WHERE code=?',(vat_account,)).fetchone():
                    raise ValueError('Choose an existing output VAT account under 4427')
                import vat_ledgers
                vat_account=vat_ledgers.party_vat_account(db,party_account,vat_account,'sale')
                lines.extend([(party_account,tax,Decimal(0)),(vat_account,Decimal(0),tax)])
                db.execute('INSERT INTO payment_vat_advances VALUES(?,?,?,?,?,?,?,?)',
                    (payment_id,str(base),str(tax),str(rate),vat_account,entry.lastrowid,user_id,utcnow()))
            lines=[(code,debit,credit) for code,debit,credit in lines if Decimal(str(debit)) or Decimal(str(credit))]
            for code,debit,credit in lines:
                db.execute("INSERT INTO journal_lines(entry_id,account_id,party_id,debit,credit,department_id,project_id) VALUES(?,?,?,?,?,?,?)",
                    (entry.lastrowid,self._account_id(db,code),party_id,str(debit),str(credit),department_id,project_id))
            self._freeze_document_equivalents(db,entry.lastrowid)
            db.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
                (user_id,"create","payment",payment_id,json.dumps({"kind":kind,"number":number,"amount":str(amount),"currency":currency}),utcnow()))
            if 'allocations' in item: self.save_allocations(payment_id,item['allocations'],user_id)
            return payment_id

    def list_payments(self):
        with self.connect() as db:
            return [dict(row) for row in db.execute("""SELECT x.id,x.kind,x.payment_number,x.payment_date,x.party_id,p.name party_name,x.currency,
                CAST(x.amount AS REAL) amount,x.cash_account,x.party_account,x.reference,x.description,x.payment_method,
                CAST(x.bank_commission AS REAL) bank_commission,x.commission_account,CAST(x.exchange_difference AS REAL) exchange_difference,
                x.exchange_gain_account,x.exchange_loss_account,
                EXISTS(SELECT 1 FROM payment_vat_advances va WHERE va.payment_id=x.id) taxable_advance,
                (SELECT vat_account FROM payment_vat_advances va WHERE va.payment_id=x.id) advance_vat_account,
                x.voided_at,x.void_reason,x.reversal_entry_number,x.replaced_by,
                CASE WHEN x.voided_at IS NULL THEN 'Active' WHEN x.reversal_entry_number IS NOT NULL THEN 'Reversed' ELSE 'Void' END status,
                d.code department,pr.code project
                FROM payments x JOIN parties p ON p.id=x.party_id LEFT JOIN departments d ON d.id=x.department_id LEFT JOIN projects pr ON pr.id=x.project_id
                ORDER BY x.id DESC""")]

    @atomic  # 2.9.121
    def add_expense(self, item, user_id, defer_posting=False):
        self.require_eur_rate(item.get("currency"), item.get("expense_date"))
        date=str(item.get("expense_date") or "").strip(); self._assert_period_open(date); self._assert_vat_open(date)
        description=str(item.get("description") or "").strip()
        if not description: raise ValueError("Expense description is required")
        legacy=Decimal(str(item.get("subtotal") or 0)); with_vat=Decimal(str(item.get("with_vat_subtotal") if item.get("with_vat_subtotal") not in (None,
                "") else legacy)); without_vat=Decimal(str(item.get("without_vat_subtotal") or 0)); subtotal=with_vat+without_vat
        vat=Decimal(str(item.get("vat") or 0)); total=subtotal+vat
        if min(with_vat,without_vat,vat)<0 or total<=0: raise ValueError("Expense amounts must be valid")
        defaults=self.default_accounts()  # 2.9.81
        currency=str(item.get("currency") or "USD").upper(); expense_account=str(item.get("expense_account") or defaults["expenses_import"]).strip()
        expense_without_vat_account=str(item.get("expense_without_vat_account") or defaults["purchases_no_vat"]).strip()
        import chart_extra
        vat_account=str(item.get("vat_account") or defaults["expense_vat"]).strip(); payment_account=str(item.get("payment_account") or defaults["cash"]).strip()
        expense_side=self._side(item.get("expense_side"),"D"); expense_without_vat_side=self._side(item.get("expense_without_vat_side"),"D")
        vat_side=self._side(item.get("vat_side"),"D"); payment_side=self._side(item.get("payment_side"),"C")
        with self.connect() as db:
            for code,name,typ in ((expense_account,"Expense with VAT","expense"),(expense_without_vat_account,"Expense without VAT","expense"),(vat_account,
                    "VAT Receivable","asset"),(payment_account,"Cash / Bank Account","asset")):
                db.execute("INSERT OR IGNORE INTO accounts(code,name_en,type) VALUES(?,?,?)",(code,name,typ))
            result=db.execute("""INSERT INTO expenses(expense_date,description,category,currency,subtotal,with_vat_subtotal,without_vat_subtotal,vat,total,expense_account,expense_without_vat_account,vat_account,payment_account,expense_side,expense_without_vat_side,vat_side,payment_side,reference,created_by,created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",(date,description,str(item.get("category") or "").strip(),currency,str(subtotal),
                        str(with_vat),str(without_vat),str(vat),str(total),expense_account,expense_without_vat_account,vat_account,payment_account,expense_side,
                        expense_without_vat_side,vat_side,payment_side,str(item.get("reference") or "").strip(),user_id,utcnow()))
            expense_id=result.lastrowid
            import numbering  # 2.9.116
            number=str(item.get("expense_number") or "").strip() or self._next_number(db,"expenses","expense_number",numbering.series(db,"expense"),date)
            db.execute("UPDATE expenses SET org=?,expense_number=? WHERE id=?",(item.get("org","Yes"),number,expense_id))
            posting_status="draft" if defer_posting else "posted"
            entry=db.execute("""INSERT INTO journal_entries(entry_number,entry_date,description,source_type,source_id,currency,
                created_by,created_at,posting_status,posted_at,posted_by)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",(number if not db.execute("SELECT 1 FROM journal_entries WHERE entry_number=?",(number,)).fetchone() else f"EXP-{expense_id}",date,
                description+(f" - {str(item.get('reference')).strip()}" if str(item.get("reference") or "").strip() and str(item.get("reference")).strip() not in \
                    description else ""),  # 2.9.87: the supplier's invoice number in the entry
                "expense",expense_id,currency,user_id,utcnow(),posting_status,
                None if defer_posting else utcnow(),None if defer_posting else user_id))
            lines=[self._line_for_side(expense_account,with_vat,expense_side),self._line_for_side(expense_without_vat_account,without_vat,
                    expense_without_vat_side),self._line_for_side(vat_account,vat,vat_side),self._line_for_side(payment_account,total,payment_side)]
            difference=sum(Decimal(str(line[1]))-Decimal(str(line[2])) for line in lines)
            if difference>0: lines.append((DEFAULT_LEBANESE_ACCOUNTS["import_variance"],Decimal("0"),difference))
            elif difference<0: lines.append((DEFAULT_LEBANESE_ACCOUNTS["import_variance"],-difference,Decimal("0")))
            for code,debit,credit in lines:
                if Decimal(str(debit or credit)):
                    db.execute("INSERT INTO journal_lines(entry_id,account_id,debit,credit) VALUES(?,?,?,?)",(entry.lastrowid,self._account_id(db,code),str(debit),str(credit)))
            db.execute("UPDATE expenses SET vat_use=? WHERE id=?",(self._vat_classification(item,"purchase")[1],expense_id))
            department_id,project_id=self._dimension_ids(db,item)
            if department_id or project_id:
                db.execute("UPDATE expenses SET department_id=?,project_id=? WHERE id=?",(department_id,project_id,expense_id))
                db.execute("UPDATE journal_lines SET department_id=?,project_id=? WHERE entry_id=?",(department_id,project_id,entry.lastrowid))
            db.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
                (user_id,"create","expense",expense_id,json.dumps({"total":str(total),"currency":currency}),utcnow()))
        if str(item.get("vat_recoverable",True)).strip().lower() in ("0","false","no") or self._vat_classification(item,"purchase")[1]=="exempt":  # 2.9.157
            self.set_vat_recoverable("expense",expense_id,False,user_id)
        else:
            self.sync_utilities_vat_cost("expense", expense_id, user_id)  # Audit F-07
        deductible=0 if str(item.get("tax_deductible",True)).strip().lower() in ("0","false","no") else 1  # 2.9.110
        with self.connect() as db: db.execute("UPDATE expenses SET tax_deductible=? WHERE id=?",(deductible,expense_id))
        return expense_id

    def list_expenses(self):
        with self.connect() as db:
            return [dict(row) for row in db.execute("""SELECT id,org,expense_date,description,category,currency,
                CAST(subtotal AS REAL) subtotal,CAST(with_vat_subtotal AS REAL) with_vat_subtotal,CAST(without_vat_subtotal AS REAL) without_vat_subtotal,CAST(vat AS REAL) vat,CAST(total AS REAL) total,
                expense_account,expense_without_vat_account,vat_account,payment_account,expense_side,expense_without_vat_side,vat_side,payment_side,reference,vat_recoverable,
                expense_number,department_id,project_id,vat_use,tax_deductible,
                (SELECT COUNT(*) FROM expense_attachments a WHERE a.expense_id=expenses.id) attachment_count FROM expenses ORDER BY id DESC""")]

    TAX_FLAG_SOURCES = ("journal_voucher", "invoice", "payment")  # 2.9.113

    def set_tax_flag(self, source_type, source_id, not_deductible):
        """2.9.113: tick / untick "not deductible for income tax" on a journal voucher, purchase or payment (the entry stays in the books)."""
        if source_type not in self.TAX_FLAG_SOURCES: raise ValueError("Unknown entry type")
        with self.connect() as db:
            if not_deductible: db.execute("INSERT OR IGNORE INTO tax_flags(source_type,source_id) VALUES(?,?)", (source_type, int(source_id)))
            else: db.execute("DELETE FROM tax_flags WHERE source_type=? AND source_id=?", (source_type, int(source_id)))
        return {"source_type": source_type, "source_id": int(source_id), "not_deductible": bool(not_deductible)}

    def tax_flag_ids(self, source_type):
        with self.connect() as db:
            return [row[0] for row in db.execute("SELECT source_id FROM tax_flags WHERE source_type=?", (source_type,))]

    @atomic
    def set_income_exemption(self, source_id, reason, article="", user_id=None):
        """2.9.113: a sales invoice whose income is not subject to income tax (already taxed / exempt by law) - the reason is required."""
        from tax_adjustments import reason_text
        text = reason_text(reason, article)
        with self.connect() as db:
            source = db.execute("SELECT kind,status,invoice_date FROM invoices WHERE id=?", (int(source_id),)).fetchone()
            if not source or source["kind"] != "sale": raise ValueError("Choose an existing sales invoice")
            if source["status"] in ("cancelled", "deleted"): raise ValueError("Cancelled or deleted invoices cannot be changed")
            self._assert_period_open(source["invoice_date"])
            if text: db.execute("INSERT OR REPLACE INTO income_exemptions(source_type,source_id,reason) VALUES('invoice',?,?)", (int(source_id), text))
            else: db.execute("DELETE FROM income_exemptions WHERE source_type='invoice' AND source_id=?", (int(source_id),))
            db.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
                (user_id, "income_exemption", "invoice", int(source_id), json.dumps({"reason": text}), utcnow()))
        return {"source_id": int(source_id), "reason": text}

    def income_exemptions(self):
        with self.connect() as db:
            return [{"source_id": r[0], "reason": r[1]} for r in db.execute("SELECT source_id,reason FROM income_exemptions WHERE source_type='invoice'")]

    def exempt_income(self, year=None):
        """The income (class 7 lines) of the sales invoices marked not subject to income tax, with the legal reason."""
        with self.connect() as db:
            from db_reports import _report_number  # Audit F-12: exact Decimal, from the stored text
            rows = [{"entry_number": r[0], "date": r[1], "description": r[2], "account": r[3], "currency": r[4],
                     "amount": _report_number((Decimal(str(r[5] or 0)) - Decimal(str(r[7] or 0))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)), "reason": r[6]}
                    for r in db.execute("""SELECT e.entry_number,e.entry_date,e.description,a.code,e.currency,
                        DSUM_EXACT(j.credit),x.reason,DSUM_EXACT(j.debit) FROM journal_entries e JOIN journal_lines j ON j.entry_id=e.id
                        JOIN accounts a ON a.id=j.account_id JOIN income_exemptions x ON x.source_type='invoice' AND x.source_id=e.source_id
                        WHERE e.source_type IN ('invoice','invoice_void') AND substr(a.code,1,1)='7' GROUP BY e.id,a.code ORDER BY e.entry_date,e.id""")]
        # Audit F-02 / exemptions: an exempt invoice that is voided or edited is reversed by an 'invoice_void' entry (same
        # source_id); the reversal is listed too, so the schedule nets to what is really in the books.
        if year: rows = [r for r in rows if str(r["date"])[:4] == str(year) or str(r["date"])[6:10] == str(year)]
        return rows

    def non_deductible_expenses(self, year=None):
        """2.9.110: expenses marked not deductible for income tax (no official invoice ...), to add back to the taxable profit.
        2.9.113: with the expense lines (class 6) of the journal vouchers, purchases and payments ticked the same way."""
        from db_reports import _report_number
        with self.connect() as db:
            raw=[dict(row) for row in db.execute("""SELECT id,expense_number,expense_date,description,category,currency,CAST(subtotal AS REAL) subtotal,
                CAST(vat AS REAL) vat,CAST(total AS REAL) total,expense_account,reference,
                with_vat_subtotal,without_vat_subtotal,expense_without_vat_account
                FROM expenses WHERE tax_deductible=0 AND EXISTS(
                    SELECT 1 FROM journal_entries e JOIN journal_lines l ON l.entry_id=e.id
                    WHERE e.source_type='expense' AND e.source_id=expenses.id AND e.posting_status='posted')
                ORDER BY expense_date,id""")]
            rows=[]
            for row in raw:
                with_vat=Decimal(str(row.pop('with_vat_subtotal') or 0))
                without=Decimal(str(row.pop('without_vat_subtotal') or 0))
                without_account=row.pop('expense_without_vat_account')
                # Preserve the before-VAT total while identifying the actual
                # account of each portion; old unsplit rows keep their account.
                if not with_vat and not without:
                    rows.append(row)
                else:
                    parts={row['expense_account']:with_vat}
                    parts[without_account]=parts.get(without_account,Decimal(0))+without
                    for code,amount in parts.items():
                        if amount: rows.append({**row,'expense_account':code,'subtotal':_report_number(amount)})
            for row in db.execute("""SELECT e.id,e.entry_number,e.entry_date,e.description,e.source_type,e.currency,a.code,
                    DSUM_EXACT(j.debit) debit,DSUM_EXACT(j.credit) credit FROM journal_entries e JOIN journal_lines j ON j.entry_id=e.id
                    JOIN accounts a ON a.id=j.account_id JOIN tax_flags t ON t.source_type=e.source_type
                    AND t.source_id=CASE WHEN e.source_type='journal_voucher' THEN e.id ELSE e.source_id END
                    WHERE substr(a.code,1,1)='6' GROUP BY e.id,a.code ORDER BY e.entry_date,e.id"""):
                label = {"journal_voucher": "Journal voucher", "invoice": "Purchase", "payment": "Payment"}.get(row["source_type"], row["source_type"])
                amount = _report_number((Decimal(str(row["debit"] or 0)) - Decimal(str(row["credit"] or 0))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))  # Audit F-12
                rows.append({"id": None, "entry_id": row["id"], "expense_number": row["entry_number"], "expense_date": row["entry_date"],
                             "description": row["description"], "category": label, "currency": row["currency"], "subtotal": amount,
                             "vat": 0.0, "total": amount, "expense_account": row["code"], "reference": ""})
        if year: rows=[r for r in rows if str(r["expense_date"])[:4]==str(year) or str(r["expense_date"])[6:10]==str(year)]
        return rows

    def _next_payment_number(self, db, kind, date):
        import numbering  # 2.9.116: the prefix chosen in Settings > Numbering (RV / PV by default)
        return self._next_number(db, "payments", "payment_number", numbering.series(db, "customer_receipt" if kind == "customer_receipt" else "supplier_payment"), date)

    # ---------------------------------------------------------------- receipts and payments: edit / delete
    def _remove_entries(self, db, source_type, source_id, extra_numbers=()):
        db.execute("DELETE FROM journal_entries WHERE source_type=? AND source_id=?", (source_type, int(source_id)))
        for number in extra_numbers: db.execute("DELETE FROM journal_entries WHERE entry_number=?", (number,))

    # 2.9.136 (F1, owner decision 25-10-2026): a POSTED receipt / payment is never removed from the books.
    # - Admin "Delete" = VOID: the record, its number and its posted journal entry stay; it leaves the statement of account,
    #   the ageing and the open allocations; a reason is required and the audit log keeps every line and allocation.
    #   Only in an open period. The ledger keeps the voided entry (owner accepted) - see voided_payments_in_gl().
    # - Anyone else corrects a posted receipt / payment by EDITING it: the original entry is reversed (dated on the edit date,
    #   linked with reversal_of) and a new document with a NEW number is posted.
    # - A draft (never posted) is still deleted as before.
    def _assert_books_unlocked(self, value):
        """The books lock (closed month / quarter): a document dated on or before it cannot be voided or edited."""
        with self.connect() as db:
            row = db.execute("SELECT value FROM app_settings WHERE key='books_locked_until' AND value<>''").fetchone()
        if row and iso_date(value, "Date") <= str(row[0])[:10]:
            raise ValueError("PERIOD LOCKED: the books are closed up to this date. An administrator must unlock the period first")

    def _payment_entry(self, db, payment_id):
        return db.execute("SELECT * FROM journal_entries WHERE source_type='payment' AND source_id=? ORDER BY id LIMIT 1", (int(payment_id),)).fetchone()

    def _payment_is_posted(self, db, payment_id):
        entry = self._payment_entry(db, payment_id)
        return bool(entry and entry["posting_status"] == "posted"
                    and db.execute("SELECT 1 FROM journal_lines WHERE entry_id=? LIMIT 1", (entry["id"],)).fetchone())

    def _payment_snapshot(self, db, row, entry):
        lines = [dict(r) for r in db.execute("""SELECT j.*,a.code account_code FROM journal_lines j
            JOIN accounts a ON a.id=j.account_id WHERE j.entry_id=? ORDER BY j.id""", (entry["id"],))] if entry else []
        allocations = [dict(r) for r in db.execute("""SELECT a.invoice_id,i.invoice_number,a.amount FROM payment_allocations a
            LEFT JOIN invoices i ON i.id=a.invoice_id WHERE a.payment_id=? ORDER BY a.id""", (int(row["id"]),))]
        return {"number": row["payment_number"], "kind": row["kind"], "date": row["payment_date"], "party_id": row["party_id"],
                "currency": row["currency"], "amount": row["amount"], "entry_number": entry["entry_number"] if entry else None,
                "journal_lines": lines, "allocations": allocations}

    @atomic  # 2.9.121
    def delete_payment(self, payment_id, user_id, reason=None, role="admin"):
        with self.connect() as db:
            row = db.execute("SELECT * FROM payments WHERE id=?", (int(payment_id),)).fetchone()
            if not row: raise KeyError("Payment not found")
            if row["voided_at"]: raise ValueError(f"{row['payment_number']} is already void")
            posted = self._payment_is_posted(db, payment_id)
        self._assert_period_open(row["payment_date"]); self._assert_books_unlocked(row["payment_date"])
        if posted:
            if role != "admin":
                raise PermissionError("Only an administrator can void a posted receipt / payment. Edit it instead: "
                                      "the original is reversed and a new document is posted.")
            reason = str(reason or "").strip()
            if not reason: raise ValueError("Enter the reason for voiding this receipt / payment")
            with self.connect() as db:
                entry = self._payment_entry(db, payment_id)
                snapshot = self._payment_snapshot(db, row, entry)
                if db.execute('SELECT 1 FROM payment_vat_advances WHERE payment_id=?',(payment_id,)).fetchone():
                    day=display_date(self._default_reversal_date(row["payment_date"]))
                    reversal=self._reverse_payment_entry(db,row,user_id,day)
                    db.execute('UPDATE payments SET reversal_entry_number=? WHERE id=?',(reversal,payment_id))
                if not db.execute('SELECT 1 FROM payment_vat_advances WHERE payment_id=?',(payment_id,)).fetchone():
                    db.execute("DELETE FROM payment_allocations WHERE payment_id=?", (int(payment_id),))  # released; kept in the audit log
                db.execute("UPDATE payments SET voided_at=?,voided_by=?,void_reason=? WHERE id=?", (utcnow(), user_id, reason, int(payment_id)))
                db.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
                    (user_id, "void", "payment", int(payment_id), json.dumps({**snapshot, "reason": reason}, default=str), utcnow()))
            return {"voided": int(payment_id), "number": row["payment_number"]}
        with self.connect() as db:  # a draft: no posted entry - removed as before, with its full content in the audit log
            snapshot = self._payment_snapshot(db, row, self._payment_entry(db, payment_id))
            db.execute('DELETE FROM payment_vat_advances WHERE payment_id=?',(payment_id,))
            self._remove_entries(db, "payment", payment_id); db.execute("DELETE FROM payments WHERE id=?", (int(payment_id),))
            db.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
                (user_id, "delete", "payment", int(payment_id), json.dumps(snapshot, default=str), utcnow()))
        return {"deleted": int(payment_id)}

    def update_payment(self, payment_id, item, user_id):
        with self.connect() as db:
            advance=db.execute('SELECT * FROM payment_vat_advances WHERE payment_id=?',(payment_id,)).fetchone()
            if advance:
                row=db.execute('SELECT * FROM payments WHERE id=?',(payment_id,)).fetchone()
                if row['voided_at']: raise ValueError('A reversed taxable advance cannot be edited')
                changed=[]
                numeric={'amount','bank_commission','exchange_difference','party_id'}
                fields={'kind','payment_number','payment_date','party_id','currency','amount','cash_account','reference',
                    'description','payment_method','bank_commission','commission_account','exchange_difference',
                    'exchange_gain_account','exchange_loss_account'}
                for key in fields & item.keys():
                    wanted,old=item[key],row[key]
                    if key in numeric: equal=Decimal(str(wanted or 0))==Decimal(str(old or 0))
                    elif key=='payment_date': equal=iso_date(wanted)==iso_date(old)
                    else: equal=str(wanted or '').strip()==str(old or '').strip()
                    if not equal: changed.append(key)
                if item.get('taxable_advance',True) is not True: changed.append('taxable_advance')
                if item.get('advance_vat_account',advance['vat_account']) != advance['vat_account']: changed.append('advance_vat_account')
                if 'department' in item or 'project' in item:
                    if self._dimension_ids(db,item)!=(row['department_id'],row['project_id']): changed.append('dimensions')
                if changed:
                    raise ValueError('Reverse the taxable advance and enter a corrected receipt; only allocations can be edited on a posted taxable advance')
                if 'allocations' in item:self.save_allocations(payment_id,item['allocations'],user_id)
                return payment_id
        return self._safe_replacement("payment", payment_id, item, user_id)

    def _reverse_payment_entry(self, db, row, user_id, reversal_date):
        """A balanced opposite entry of the payment's posted entry (debit <-> credit), linked with reversal_of."""
        if db.execute('SELECT 1 FROM payment_vat_advances WHERE payment_id=?',(row['id'],)).fetchone():
            self._assert_period_open(reversal_date);self._assert_books_unlocked(reversal_date);self._assert_vat_open(reversal_date)
        entry = self._payment_entry(db, row["id"])
        if db.execute("SELECT 1 FROM journal_entries WHERE reversal_of=? LIMIT 1", (entry["id"],)).fetchone():
            raise ValueError(f"{row['payment_number']} has already been reversed")
        lines = [dict(r) for r in db.execute("SELECT * FROM journal_lines WHERE entry_id=? ORDER BY id", (entry["id"],))]
        number = f"REV-{row['payment_number']}"
        new = db.execute("""INSERT INTO journal_entries(entry_number,entry_date,description,source_type,source_id,currency,created_by,created_at,
            posting_status,posted_at,posted_by,reversal_of) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (number, reversal_date, f"Reversal of {row['payment_number']}", "payment_reversal", int(row["id"]), entry["currency"],
             user_id, utcnow(), "posted", utcnow(), user_id, entry["id"])).lastrowid
        total_debit = total_credit = Decimal("0")
        columns = [column["name"] for column in db.execute("PRAGMA table_info(journal_lines)")]
        columns = [column for column in columns if column not in ("id", "entry_id")]
        insert_columns = ["entry_id", *columns]
        placeholders = ",".join("?" for _ in insert_columns)
        insert_sql = f"INSERT INTO journal_lines({','.join(insert_columns)}) VALUES({placeholders})"
        for line in lines:
            debit, credit = Decimal(str(line["credit"] or 0)), Decimal(str(line["debit"] or 0))
            total_debit += debit; total_credit += credit
            values = {column: line[column] for column in columns}
            values["debit"], values["credit"] = str(debit), str(credit)
            self._reverse_equivalent_values(values)
            db.execute(insert_sql, (new, *(values[column] for column in columns)))
        if total_debit != total_credit: raise ValueError("Reversal does not balance - nothing was saved")
        # Realized exchange entries belong to the same settlement. Reverse their
        # original equivalent fields too, so the foreign amount remains zero.
        for fx in db.execute("SELECT * FROM journal_entries WHERE source_type IN ('payment_fx','payment_vat_apply') AND source_id=?", (int(row['id']),)).fetchall():
            if db.execute("SELECT 1 FROM journal_entries WHERE reversal_of=?", (fx['id'],)).fetchone(): continue
            fx_id=db.execute("""INSERT INTO journal_entries(entry_number,entry_date,description,source_type,source_id,currency,
                created_by,created_at,posting_status,posted_at,posted_by,reversal_of)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",(f"REV-{fx['entry_number']}",reversal_date,f"Reversal of {fx['entry_number']}",
                fx['source_type']+'_reversal',int(row['id']),fx['currency'],user_id,utcnow(),'posted',utcnow(),user_id,fx['id'])).lastrowid
            for line in db.execute("SELECT * FROM journal_lines WHERE entry_id=?",(fx['id'],)).fetchall():
                values={column:line[column] for column in columns}
                values['debit'],values['credit']=line['credit'],line['debit']
                self._reverse_equivalent_values(values)
                db.execute(insert_sql,(fx_id,*(values[column] for column in columns)))
        return number

    @atomic
    def _replace_payment_on_stage(self, payment_id, item, user_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM payments WHERE id=?", (int(payment_id),)).fetchone()
            if not row: raise KeyError("Payment not found")
            if row["voided_at"]: raise ValueError(f"{row['payment_number']} is void and cannot be edited")
            posted = self._payment_is_posted(db, payment_id)
        self._assert_period_open(row["payment_date"]); self._assert_books_unlocked(row["payment_date"])
        if not posted:  # a draft keeps its number and is replaced as before
            item = {**item, "kind": row["kind"], "payment_number": row["payment_number"]}
            self.delete_payment(payment_id, user_id)
            return self.add_payment(item, user_id)
        reversal_date = display_date(self._default_reversal_date(row["payment_date"]))
        self._assert_period_open(reversal_date)
        item = {**item, "kind": row["kind"]}; item.pop("payment_number", None)  # the corrected document gets a NEW number
        # Exclude the old settlement from the new allocation's capacity check;
        # the outer transaction rolls this flag back on any failure.
        with self.connect() as db:
            db.execute('UPDATE payments SET voided_at=? WHERE id=?',(utcnow(),payment_id))
        new_id = self.add_payment(item, user_id)
        with self.connect() as db:
            entry = self._payment_entry(db, payment_id); snapshot = self._payment_snapshot(db, row, entry)
            reversal = self._reverse_payment_entry(db, row, user_id, reversal_date)
            new_number = db.execute("SELECT payment_number FROM payments WHERE id=?", (new_id,)).fetchone()[0]
            if not db.execute('SELECT 1 FROM payment_vat_advances WHERE payment_id=?',(payment_id,)).fetchone():
                db.execute("DELETE FROM payment_allocations WHERE payment_id=?", (int(payment_id),))
            db.execute("UPDATE payments SET voided_at=?,voided_by=?,void_reason=?,reversal_entry_number=?,replaced_by=? WHERE id=?",
                       (utcnow(), user_id, f"Corrected by {new_number}", reversal, new_id, int(payment_id)))
            db.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
                (user_id, "reverse_and_replace", "payment", int(payment_id),
                 json.dumps({**snapshot, "reversal_entry": reversal, "reversal_date": reversal_date, "new_payment_id": new_id,
                             "new_number": new_number}, default=str), utcnow()))
        return new_id

    def voided_payments_in_gl(self):
        """2.9.136: payments voided WITHOUT a reversal - their entry is still in the ledger (owner decision), per account and currency."""
        with self.connect() as db:
            return [dict(r) for r in db.execute("""SELECT x.payment_number,x.payment_date,x.currency,x.void_reason,a.code account,
                CAST(j.debit AS REAL) debit,CAST(j.credit AS REAL) credit FROM payments x
                JOIN journal_entries e ON e.source_type='payment' AND e.source_id=x.id JOIN journal_lines j ON j.entry_id=e.id
                JOIN accounts a ON a.id=j.account_id WHERE x.voided_at IS NOT NULL AND x.reversal_entry_number IS NULL
                ORDER BY x.payment_date,x.payment_number,j.id""")]

    def _safe_replacement(self, kind, record_id, item, user_id):
        """Validate destructive edits on a snapshot; publish only a complete result."""
        with self._lock, tempfile.TemporaryDirectory() as directory:
            stage_path=Path(directory)/"edited.db"
            with closing(sqlite3.connect(self.path)) as source, closing(sqlite3.connect(stage_path)) as stage:
                source.backup(stage)
            stage_db=type(self)(stage_path)
            stage_db.selected_fiscal_year = getattr(self, "selected_fiscal_year", None)
            operation=stage_db._replace_payment_on_stage if kind=="payment" else stage_db._replace_expense_on_stage
            new_id=operation(record_id,item,user_id)
            self.backup("safety")
            with closing(sqlite3.connect(stage_path)) as source, closing(sqlite3.connect(self.path)) as target:
                source.backup(target)
            return new_id

    # ---------------------------------------------------------------- expenses: edit / delete / attachments
    @atomic  # 2.9.121
    def delete_expense(self, expense_id, user_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM expenses WHERE id=?", (int(expense_id),)).fetchone()
            if not row: raise KeyError("Expense not found")
        self._assert_period_open(row["expense_date"]); self._assert_vat_open(row["expense_date"])
        with self.connect() as db:
            self._remove_entries(db, "expense", expense_id, (f"VATND-EXP-{int(expense_id)}",)); db.execute("DELETE FROM expenses WHERE id=?", (int(expense_id),))
            db.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
                (user_id, "delete", "expense", int(expense_id), json.dumps({"number": row["expense_number"], "total": row["total"]}), utcnow()))
        return {"deleted": int(expense_id)}

    def update_expense(self, expense_id, item, user_id):
        return self._safe_replacement("expense", expense_id, item, user_id)

    def _replace_expense_on_stage(self, expense_id, item, user_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM expenses WHERE id=?", (int(expense_id),)).fetchone()
            if not row: raise KeyError("Expense not found")
            files = [dict(r) for r in db.execute("SELECT file_name,mime_type,content FROM expense_attachments WHERE expense_id=?", (int(expense_id),))]
        self._assert_period_open(row["expense_date"]); self._assert_vat_open(row["expense_date"], item.get("expense_date"))
        self.delete_expense(expense_id, user_id)
        new_id = self.add_expense({"org":row["org"], **item, "expense_number": row["expense_number"]}, user_id)
        for f in files: self.add_expense_attachment(new_id, f["file_name"], f["mime_type"], f["content"], user_id)
        return new_id

    def add_expense_attachment(self, expense_id, file_name, mime_type, content, user_id):
        if not file_name or not content: raise ValueError("Attachment file is required")
        if len(content) > 15 * 1024 * 1024: raise ValueError("Attachment cannot exceed 15 MB")
        with self.connect() as db:
            if not db.execute("SELECT 1 FROM expenses WHERE id=?", (int(expense_id),)).fetchone(): raise KeyError("Expense not found")
            return db.execute("INSERT INTO expense_attachments(expense_id,file_name,mime_type,content,uploaded_by,uploaded_at) VALUES(?,?,?,?,?,?)",
                (int(expense_id), file_name, mime_type or "application/octet-stream", content, user_id, utcnow())).lastrowid

    def list_expense_attachments(self, expense_id):
        with self.connect() as db:
            return [dict(r) for r in db.execute("SELECT id,file_name,mime_type,length(content) size,uploaded_at FROM expense_attachments WHERE expense_id=? ORDER BY id DESC", (int(expense_id),))]

    def get_expense_attachment(self, attachment_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM expense_attachments WHERE id=?", (int(attachment_id),)).fetchone()
        if not row: raise KeyError("Attachment not found")
        return dict(row)

    def open_documents(self, party_id):
        """Invoices of a customer / supplier with what is still unpaid (after amounts paid and allocations)."""
        with self.connect() as db:
            rows = [dict(r) for r in db.execute(f"""SELECT i.id,i.invoice_number,i.invoice_date,i.kind,i.doc_subtype,i.currency,i.total,
                COALESCE(i.amount_paid,'0') paid,
                (SELECT COALESCE(DSUM_EXACT(a.amount),'0') FROM payment_allocations a JOIN payments x ON x.id=a.payment_id
                 WHERE a.invoice_id=i.id AND {posted_payment_sql()}) allocated
                FROM invoices i WHERE i.party_id=? AND i.status='posted' ORDER BY i.id""", (int(party_id),))]
        from db_reports import _report_number
        for row in rows:
            # Audit F-12: the open amount is worked out in Decimal (it is what Auto Allocate applies), not in REAL
            def exact(value):
                try:
                    number = Decimal(str(value if value not in (None, "") else 0).strip())
                    return number if number.is_finite() else Decimal("0")
                except ArithmeticError: return Decimal("0")
            sign = -1 if row.get("doc_subtype") == "credit_note" else 1
            total, paid, allocated = exact(row["total"]), exact(row["paid"]), exact(row["allocated"])
            row["open_amount"] = _report_number((sign * (total - paid - allocated)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
            row["total"], row["paid"], row["allocated"] = float(total), float(paid), float(allocated)  # shown only, as before
        rows.sort(key=lambda r: (iso_date(r["invoice_date"]) if r["invoice_date"] else "", r["id"]))  # 2.9.159: oldest first = by date, not by order of entry
        return [r for r in rows if abs(Decimal(str(r["open_amount"]))) >= Decimal("0.01")]

    @atomic  # 2.9.121
    def save_allocations(self, payment_id, allocations, user_id):
        # An offset between documents needs its own party-control journal entry;
        # payment allocations represent cash settlement only.
        settlement_kind = {
            ("sale", False): "customer_receipt",
            ("sale", True): "supplier_payment",
            ("purchase", False): "supplier_payment",
            ("purchase", True): "customer_receipt",
        }
        with self.connect() as db:
            payment = db.execute("SELECT * FROM payments WHERE id=?", (int(payment_id),)).fetchone()
            if not payment: raise KeyError("Payment not found")
            self._assert_period_open(payment['payment_date']); self._assert_books_unlocked(payment['payment_date'])
            affected={r[0] for r in db.execute('SELECT invoice_id FROM payment_allocations WHERE payment_id=?',(payment_id,))}
            db.execute("DELETE FROM payment_allocations WHERE payment_id=?", (int(payment_id),))
            total = Decimal("0")
            for entry in allocations or []:
                amount = Decimal(str(entry.get("amount") or 0).replace(",", ""))
                if not amount.is_finite(): raise ValueError("Invalid allocation amount")
                if amount <= 0: continue
                invoice = db.execute("SELECT * FROM invoices WHERE id=?", (int(entry["invoice_id"]),)).fetchone()
                if not invoice or invoice["party_id"] != payment["party_id"]: raise ValueError("Allocate only to documents of the same customer / supplier")
                if invoice["status"] != "posted": raise ValueError("Allocate only to posted documents")
                if invoice["currency"] != payment["currency"]: raise ValueError(f"{invoice['invoice_number']} is in {invoice['currency']}; the payment is in {payment['currency']}")
                expected = settlement_kind.get((invoice["kind"], invoice["doc_subtype"] == "credit_note"))
                if expected != payment["kind"]:
                    action = "an outgoing payment/refund" if expected == "supplier_payment" else "an incoming receipt/refund"
                    raise ValueError(f"{invoice['invoice_number']} cannot be settled with this payment type; use {action}. To offset a credit note against an invoice, record a separate journal adjustment.")
                total += amount
                affected.add(invoice['id'])
                db.execute("INSERT INTO payment_allocations(payment_id,invoice_id,amount,created_at) VALUES(?,?,?,?)", (int(payment_id), invoice["id"], str(amount), utcnow()))
                # 2.9.121: never more than what is still open on the document (all payments together) - the rest stays unapplied
                allocated = Decimal(str(db.execute("SELECT COALESCE(DSUM(a.amount),0) FROM payment_allocations a JOIN payments p ON p.id=a.payment_id WHERE a.invoice_id=? AND p.voided_at IS NULL", (invoice["id"],)).fetchone()[0] or 0))
                open_amount = Decimal(str(invoice["total"] or 0)) - Decimal(str(invoice["amount_paid"] or 0))
                if allocated > open_amount + Decimal("0.005"):
                    left = max(Decimal("0"), open_amount - (allocated - amount))
                    raise ValueError(f"{invoice['invoice_number']}: only {left:,.2f} {invoice['currency']} is still open - allocate at most that; "
                                     "the rest of the payment stays unapplied (an advance) on the account")
            if total > settlement_amount(payment) + Decimal("0.005"):
                raise ValueError(f"Allocated {total:,.2f} is more than the payment party settlement {settlement_amount(payment):,.2f}")
            self._settle_related_payment_fx(db, payment_id, affected, user_id)
            self._post_advance_applications(db,payment,user_id)
        return self.payment_allocations(payment_id)

    def _settle_related_payment_fx(self, db, payment_id, invoice_ids, user_id):
        """Settle the payment and update cumulative shares on the same invoices."""
        related = {payment_id}
        if invoice_ids:
            marks = ",".join("?" for _ in invoice_ids)
            related.update(row[0] for row in db.execute(
                f"SELECT DISTINCT payment_id FROM payment_allocations WHERE invoice_id IN ({marks})",
                tuple(invoice_ids)))
        for related_id in sorted(related):
            payment = db.execute("SELECT * FROM payments WHERE id=? AND voided_at IS NULL",
                                 (related_id,)).fetchone()
            if payment:
                self._post_allocation_fx(db, payment, user_id)

    def _post_advance_applications(self, db, payment, user_id):
        """Append only the VAT change on application. Repeated saves are inert."""
        advance=db.execute('SELECT * FROM payment_vat_advances WHERE payment_id=?',(payment['id'],)).fetchone()
        if not advance: return
        if payment['voided_at']:
            raise ValueError('Reversed or void taxable advances cannot be applied')
        if not self._payment_is_posted(db,payment['id']):
            if db.execute('SELECT 1 FROM payment_allocations WHERE payment_id=?',(payment['id'],)).fetchone():
                raise ValueError('Save an unallocated advance draft first; apply it after approval')
            return
        from decimal import ROUND_HALF_UP
        desired={int(r['invoice_id']):Decimal(str(r['amount'])) for r in db.execute(
            'SELECT invoice_id,DSUM_EXACT(amount) amount FROM payment_allocations WHERE payment_id=? GROUP BY invoice_id',(payment['id'],))}
        previous={}
        for row in db.execute('SELECT * FROM payment_vat_advance_applications WHERE advance_payment_id=?',(payment['id'],)):
            item=previous.setdefault(row['invoice_id'],[Decimal(0),Decimal(0)])
            item[0]+=Decimal(row['gross_applied']);item[1]+=Decimal(row['vat_applied'])
        for invoice_id in sorted(set(desired)|set(previous)):
            gross=desired.get(invoice_id,Decimal(0));old_gross,old_tax=previous.get(invoice_id,[Decimal(0),Decimal(0)])
            tax=(gross*Decimal(advance['vat_amount'])/Decimal(payment['amount'])).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
            delta_gross,delta_tax=gross-old_gross,tax-old_tax
            if not delta_gross and not delta_tax: continue
            invoice=db.execute('SELECT * FROM invoices WHERE id=?',(invoice_id,)).fetchone()
            if invoice['kind']!='sale' or invoice['doc_subtype']=='credit_note': raise ValueError('Apply taxable advances to final sales invoices only')
            other_tax=Decimal(str(db.execute("""SELECT COALESCE(DSUM_EXACT(a.vat_applied),'0') FROM payment_vat_advance_applications a
                JOIN payments p ON p.id=a.advance_payment_id WHERE a.invoice_id=? AND a.advance_payment_id<>? AND p.voided_at IS NULL""",
                (invoice_id,payment['id'])).fetchone()[0]))
            if Decimal(str(invoice['vat'] or 0)) < tax+other_tax: raise ValueError('Advance VAT exceeds VAT on the final invoice')
            day=max(iso_date(invoice['invoice_date']),iso_date(payment['payment_date']))
            self._assert_period_open(day);self._assert_books_unlocked(day);self._assert_vat_open(day)
            sequence=db.execute('SELECT COUNT(*) FROM payment_vat_advance_applications WHERE advance_payment_id=?',(payment['id'],)).fetchone()[0]+1
            entry=db.execute("""INSERT INTO journal_entries(entry_number,entry_date,description,source_type,source_id,currency,
                created_by,created_at,posting_status,posted_at,posted_by) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (f"VA-{payment['payment_number']}-{sequence}",day,f"VAT advance applied to {invoice['invoice_number']}",
                 'payment_vat_apply',payment['id'],payment['currency'],user_id,utcnow(),'posted',utcnow(),user_id)).lastrowid
            for account,debit,credit,party in ((advance['vat_account'],max(delta_tax,Decimal(0)),max(-delta_tax,Decimal(0)),None),
                    (payment['party_account'],max(-delta_tax,Decimal(0)),max(delta_tax,Decimal(0)),payment['party_id'])):
                db.execute('INSERT INTO journal_lines(entry_id,account_id,party_id,debit,credit) VALUES(?,?,?,?,?)',
                    (entry,self._account_id(db,account),party,str(debit),str(credit)))
            db.execute("""INSERT INTO payment_vat_advance_applications(advance_payment_id,invoice_id,gross_applied,
                base_applied,vat_applied,application_date,settlement_entry_id,created_by) VALUES(?,?,?,?,?,?,?,?)""",
                (payment['id'],invoice_id,str(delta_gross),str(delta_gross-delta_tax),str(delta_tax),day,entry,user_id))
            db.execute('INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)',
                (user_id,'apply','vat_advance',payment['id'],json.dumps({'invoice_id':invoice_id,'gross':str(delta_gross),'vat':str(delta_tax),'entry_id':entry}),utcnow()))

    def unapplied_advance_vat(self, as_of):
        """One bulk read for historical ageing, never one query per payment."""
        with self.connect() as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='payment_vat_advances'").fetchone(): return {}
            remaining={}
            for row in db.execute("""SELECT a.payment_id,a.vat_amount,e.entry_date FROM payment_vat_advances a
                    JOIN journal_entries e ON e.id=a.recognition_entry_id WHERE e.posting_status='posted'"""):
                if iso_date(row['entry_date'])<=iso_date(as_of): remaining[row['payment_id']]=Decimal(row['vat_amount'])
            for row in db.execute("""SELECT a.advance_payment_id,a.vat_applied,e.entry_date,e.reversal_of
                    FROM payment_vat_advance_applications a JOIN journal_entries e
                    ON (e.id=a.settlement_entry_id OR e.reversal_of=a.settlement_entry_id) WHERE e.posting_status='posted'"""):
                if row['advance_payment_id'] in remaining and iso_date(row['entry_date'])<=iso_date(as_of):
                    remaining[row['advance_payment_id']]-=Decimal(row['vat_applied'])*(-1 if row['reversal_of'] else 1)
            return remaining

    def _allocated_book_values(self, db, payment):
        """Approved cents policy for documents with frozen equivalents.

        Cumulative shares give the final allocation the remaining book cents.
        Payment IDs define a stable allocation order, including retries/edits.
        Historical documents without stored equivalents keep their old policy.
        """
        from decimal import ROUND_HALF_UP
        cent=lambda value:value.quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
        targets=('USD','LBP')
        control=db.execute('''SELECT j.amount_usd,j.amount_lbp FROM journal_entries e
            JOIN journal_lines j ON j.entry_id=e.id JOIN accounts a ON a.id=j.account_id
            WHERE e.source_type='payment' AND e.source_id=? AND a.code=? ORDER BY j.id LIMIT 1''',
            (payment['id'],payment['party_account'])).fetchone()
        if not control or any(control['amount_'+c.lower()] is None for c in targets):return None
        allocations=db.execute('''SELECT DSUM_EXACT(a.amount) allocated_amount,i.*
            FROM payment_allocations a JOIN invoices i ON i.id=a.invoice_id
            WHERE a.payment_id=? GROUP BY i.id ORDER BY i.id''',(payment['id'],)).fetchall()
        invoice_shares={c:Decimal(0) for c in targets};native_total=Decimal(0)
        for row in allocations:
            native=Decimal(str(row['allocated_amount']));native_total+=native
            invoice_control=db.execute('''SELECT j.amount_usd,j.amount_lbp FROM journal_entries e
                JOIN journal_lines j ON j.entry_id=e.id JOIN accounts a ON a.id=j.account_id
                WHERE e.source_type='invoice' AND e.source_id=? AND a.code=? ORDER BY j.id LIMIT 1''',
                (row['id'],row['supplier_account'])).fetchone()
            if not invoice_control or any(invoice_control['amount_'+c.lower()] is None for c in targets):return None
            prior=Decimal(str(row['amount_paid'] or 0))
            for other in db.execute('''SELECT a.amount FROM payment_allocations a JOIN payments x ON x.id=a.payment_id
                WHERE a.invoice_id=? AND x.id<? AND x.voided_at IS NULL
                AND EXISTS (SELECT 1 FROM journal_entries e WHERE e.source_type='payment'
                            AND e.source_id=x.id AND e.posting_status='posted')''',(row['id'],payment['id'])):
                prior+=Decimal(str(other['amount']))
            total=Decimal(str(row['total']))
            for c in targets:
                book=Decimal(str(invoice_control['amount_'+c.lower()]))
                invoice_shares[c]+=cent(book*(prior+native)/total)-cent(book*prior/total)
        direction=Decimal(1) if payment['kind']=='customer_receipt' else Decimal(-1)
        paid=settlement_amount(payment)
        return {c:cent(direction*(cent(Decimal(str(control['amount_'+c.lower()]))*native_total/paid)-invoice_shares[c])) for c in targets}

    def _post_allocation_fx(self, db, payment, user_id):
        """Owner-approved realized FX: only allocated cash, no native-amount movement.

        Existing explicit exchange_difference is a manual settlement and is not
        processed a second time. Repeated allocations append only a changed
        difference; no posted journal line is rewritten.
        """
        if Decimal(str(payment['exchange_difference'] or 0)) or not self._payment_is_posted(db,payment['id']): return
        basis=self.settings().get('base_currency','USD') or 'USD'
        if payment['currency']==basis: return
        from decimal import ROUND_HALF_UP
        previous=Decimal(str(db.execute("""SELECT COALESCE(DSUM_EXACT(j.debit),0) FROM journal_entries e
            JOIN journal_lines j ON j.entry_id=e.id JOIN accounts a ON a.id=j.account_id
            WHERE e.source_type='payment_fx' AND e.source_id=? AND a.code=?""",(payment['id'],payment['party_account'])).fetchone()[0]))
        previous-=Decimal(str(db.execute("""SELECT COALESCE(DSUM_EXACT(j.credit),0) FROM journal_entries e
            JOIN journal_lines j ON j.entry_id=e.id JOIN accounts a ON a.id=j.account_id
            WHERE e.source_type='payment_fx' AND e.source_id=? AND a.code=?""",(payment['id'],payment['party_account'])).fetchone()[0]))
        book_values=self._allocated_book_values(db,payment) if basis in ('USD','LBP') else None
        deltas=None
        if book_values is not None:
            prior_values={c:Decimal(0) for c in book_values}
            for old in db.execute('''SELECT j.debit,j.credit,j.amount_usd,j.amount_lbp FROM journal_entries e
                JOIN journal_lines j ON j.entry_id=e.id JOIN accounts a ON a.id=j.account_id
                WHERE e.source_type='payment_fx' AND e.source_id=? AND a.code=?''',(payment['id'],payment['party_account'])):
                sign=Decimal(-1) if Decimal(str(old['credit']))>0 else Decimal(1)
                for c in prior_values:prior_values[c]+=sign*Decimal(str(old['amount_'+c.lower()] or 0))
            deltas={c:book_values[c]-prior_values[c] for c in book_values}
            desired=book_values[basis]
        else:
            desired=Decimal('0')
            direction=Decimal('1') if payment['kind']=='customer_receipt' else Decimal('-1')
            for row in db.execute("""SELECT a.amount,i.invoice_date FROM payment_allocations a
                    JOIN invoices i ON i.id=a.invoice_id WHERE a.payment_id=?""",(payment['id'],)):
                native=Decimal(str(row['amount']))
                desired+=direction*(self._converted_amount(native,payment['currency'],basis,payment['payment_date'])-
                    self._converted_amount(native,payment['currency'],basis,row['invoice_date']))
            desired=desired.quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
        difference=(desired-previous).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
        if not difference and not (deltas and any(deltas.values())): return
        self._assert_period_open(payment['payment_date']); self._assert_books_unlocked(payment['payment_date'])
        defaults=self.default_accounts()
        direction=difference or next(v for v in deltas.values() if v)
        offset=(payment['exchange_gain_account'] or defaults['exchange_gain']) if direction>0 else (payment['exchange_loss_account'] or defaults['exchange_loss'])
        value=abs(difference); zero=Decimal('0')
        if deltas:
            factor=Decimal(1) if difference>=0 else Decimal(-1)
            usd=deltas['USD']*factor;lbp=deltas['LBP']*factor
        else:
            usd=self._converted_amount(value,basis,'USD',payment['payment_date']).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
            lbp=self._converted_amount(value,basis,'LBP',payment['payment_date']).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
        sequence=db.execute("SELECT COUNT(*) FROM journal_entries WHERE source_type='payment_fx' AND source_id=?",(payment['id'],)).fetchone()[0]+1
        number=f"FX-{payment['payment_number']}-{sequence}"
        entry=db.execute("""INSERT INTO journal_entries(entry_number,entry_date,description,source_type,source_id,currency,
            created_by,created_at,posting_status,posted_at,posted_by) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (number,payment['payment_date'],f"Realized exchange on {payment['payment_number']}",'payment_fx',payment['id'],basis,
                user_id,utcnow(),'posted',utcnow(),user_id)).lastrowid
        for account,debit,credit,native,currency in [(payment['party_account'],value if difference>0 else zero,value if difference<0 else zero,zero,payment['currency']),
                (offset,value if difference<0 else zero,value if difference>0 else zero,value,basis)]:
            line_usd,line_lbp=usd,lbp
            if not difference and account==offset:line_usd,line_lbp=-usd,-lbp
            db.execute("""INSERT INTO journal_lines(entry_id,account_id,party_id,debit,credit,line_currency,amount,amount_usd,amount_lbp,
                revalue_currency,revalue_amount,reference) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (entry,self._account_id(db,account),payment['party_id'] if account==payment['party_account'] else None,str(debit),str(credit),currency,str(native),
                str(line_usd),str(line_lbp),basis if basis not in ('USD','LBP') and not native else None,
                str(value) if basis not in ('USD','LBP') and not native else None,payment['payment_number']))
        db.execute("INSERT INTO audit_log(user_id,action,entity,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
            (user_id,'realized_fx','payment',payment['id'],json.dumps({'entry':number,'currency':basis,'difference':str(difference)}),utcnow()))

    def payment_allocations(self, payment_id):
        with self.connect() as db:
            return [dict(r) for r in db.execute("""SELECT a.invoice_id,i.invoice_number,i.invoice_date,CAST(a.amount AS REAL) amount FROM payment_allocations a
                JOIN invoices i ON i.id=a.invoice_id WHERE a.payment_id=? ORDER BY a.id""", (int(payment_id),))]
