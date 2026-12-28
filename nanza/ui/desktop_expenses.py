"""Expenses page (moved out of desktop_stage3.py in 2.9.42, unchanged)."""
from __future__ import annotations

from desktop_stage3_common import (  # 2.9.102: the names this module uses (no more 'import *')
    bulk_action, filedialog, GOLD, LIGHT, messagebox, mimetypes, MUTED, NAVY, Path, prepare_pdf_reading, PURCHASE_USES,
    read_invoice_pdf, run_with_progress, RED, tk, ttk
)
from tkinter import simpledialog
from i18n import tr
from desktop_common import reports_changed, vat_rate, vat_rate_text, vat_currency  # 2.9.72
from desktop_common import main_currency  # 2.9.71
from datetime import datetime
from desktop_stage3_common import _dd, _num


def _suggested_expense_field(form):
    # The two portions may intentionally use different accounts. Change only
    # the portion being entered, retaining the other accountant's selection.
    without = _num(form['without_vat'].get()) or 0
    with_vat = _num(form['with_vat'].get()) or 0
    return 'no_vat_account' if without and not with_vat else 'account'


class ExpensesMixin:
    # ---- expenses
    def build_expenses_page(self, page):
        f = {"id": None, "pdf": None, "vars": {k: tk.StringVar() for k in ("date", "description", "category", "currency", "with_vat", "without_vat", "vat", "account", "no_vat_account",
                                                                          "vat_account", "payment_account", "reference")}}
        v = f["vars"]; v["date"].set(self.fiscal_today()); v["currency"].set(main_currency(self, 1)); v["category"].set("General")
        # 2.9.80: no automatic expense account (it was 601100000 Purchase of Goods, which put rent, fuel ... in purchases):
        # the account is chosen (F2), then kept for the next expense
        from desktop_common import default_account_code  # 2.9.81
        v["vat_account"].set(default_account_code(self, "expense_vat")); v["payment_account"].set(default_account_code(self, "cash"))
        f["department"] = tk.StringVar(); f["project"] = tk.StringVar(); f["non_deductible"] = tk.BooleanVar(value=False); f["vat_typed"] = False; self.expense_form = f
        f["tax_non_deductible"] = tk.BooleanVar(value=False)  # 2.9.110: no official invoice -> added back to the taxable profit
        f["use"] = tk.StringVar(value="Mixed (partial deduction)")
        box = tk.LabelFrame(page, text="Expense", bg=LIGHT, padx=8, pady=5); box.pack(fill="x", padx=8, pady=6)
        r1 = tk.Frame(box, bg=LIGHT); r1.pack(fill="x")
        f["number_label"] = tk.Label(r1, text="New expense", bg=LIGHT, fg=NAVY, font=("Segoe UI", 9, "bold")); f["number_label"].pack(side="left", padx=(0, 10))
        tk.Label(r1, text="Date", bg=LIGHT).pack(side="left"); self.date_entry(r1, v["date"], 11).pack(side="left", padx=(4, 8))
        tk.Label(r1, text="Description", bg=LIGHT, font=("Segoe UI", 9, "bold")).pack(side="left"); tk.Entry(r1, textvariable=v["description"], width=32).pack(side="left", padx=(4, 8))
        tk.Label(r1, text="Category", bg=LIGHT).pack(side="left"); tk.Entry(r1, textvariable=v["category"], width=13).pack(side="left", padx=(4, 8))
        ttk.Combobox(r1, textvariable=v["currency"], values=self.currency_codes, state="readonly", width=5).pack(side="left", padx=4)
        tk.Label(r1, text="Reference", bg=LIGHT).pack(side="left"); tk.Entry(r1, textvariable=v["reference"], width=13).pack(side="left", padx=4)
        f["org"] = tk.StringVar(value="Yes")
        tk.Label(r1, text="Org", bg=LIGHT).pack(side="left")
        ttk.Combobox(r1, textvariable=f["org"], values=("Yes", "No"), state="readonly", width=4).pack(side="left")
        r2 = tk.Frame(box, bg=LIGHT); r2.pack(fill="x", pady=(5, 0))
        for label, key, width in (("With VAT (before VAT)", "with_vat", 12), ("Without VAT", "without_vat", 11), ("VAT", "vat", 10)):
            tk.Label(r2, text=label, bg=LIGHT).pack(side="left"); entry = tk.Entry(r2, textvariable=v[key], width=width); entry.pack(side="left", padx=(4, 8))
            entry.bind("<KeyRelease>", lambda e, k=key: self.expense_amounts_changed(k))
        f["total"] = tk.Label(r2, text="Total: 0.00", bg=LIGHT, fg=NAVY, font=("Segoe UI", 10, "bold")); f["total"].pack(side="left", padx=6)
        tk.Checkbutton(r2, text="VAT not deductible", variable=f["non_deductible"], bg=LIGHT).pack(side="left", padx=8)
        from desktop_tax_flag import tax_tick, place as place_tick  # 2.9.113: Settings can hide it
        place_tick(tax_tick(r2, f["tax_non_deductible"], LIGHT), side="left", padx=8)
        r3 = tk.Frame(box, bg=LIGHT); r3.pack(fill="x", pady=(5, 0))
        for label, key in (("Expense A/C (626-69)", "account"), ("No-VAT A/C", "no_vat_account"), ("VAT A/C", "vat_account"), ("Paid from", "payment_account")):
            tk.Label(r3, text=label, bg=LIGHT).pack(side="left")
            if key in ("account", "no_vat_account", "payment_account"):
                box_widget = ttk.Combobox(r3, textvariable=v[key], width=24 if key == "account" else 14); box_widget.pack(side="left", padx=(4, 8)); f[f"{key}_box"] = box_widget
            else: self.account_search_box(r3, v[key], 9).pack(side="left", padx=(4, 8))
        tk.Button(r3, text="Suggest A/C", command=self.suggest_expense_account,
                  bg=GOLD, fg=NAVY, border=0).pack(side="left", padx=4)
        tk.Button(r3, text="AI Suggest A/C", command=self.ai_suggest_expense_account,
                  bg=NAVY, fg="white", border=0).pack(side="left", padx=4)
        r4 = tk.Frame(box, bg=LIGHT); r4.pack(fill="x", pady=(5, 0))
        self.dimension_selectors(r4, f["department"], f["project"])
        tk.Label(r4, text="VAT used for", bg=LIGHT).pack(side="left"); ttk.Combobox(r4, textvariable=f["use"], values=list(PURCHASE_USES), state="readonly", width=24).pack(side="left", padx=4)
        r5 = tk.Frame(box, bg=LIGHT); r5.pack(fill="x", pady=(5, 0))
        # what the reader recognised is a sentence: a line of its own, shown whole (it was cut at the end of the row above)
        f["pdf_label"] = tk.Label(box, text="No PDF", bg=LIGHT, fg=MUTED, anchor="w", justify="left"); f["pdf_label"].pack(fill="x", pady=(5, 0))
        f["pdf_label"].bind("<Configure>", lambda event: event.widget.configure(wraplength=max(200, event.width - 10)))
        self.action_button(r5, "New", self.new_expense).pack(side="left", padx=(0, 3))
        tk.Button(r5, text="Save Expense", command=self.save_expense, bg=GOLD, fg=NAVY, border=0, padx=18, pady=6, font=("Segoe UI", 9, "bold")).pack(side="left", padx=3)
        tk.Button(r5, text="Delete", command=self.delete_expense, bg=RED, fg="white", border=0, padx=12, pady=6).pack(side="left", padx=3)
        upload = self.action_button(r5, "Upload PDF", self.choose_expense_pdf); upload.pack(side="left", padx=3)
        self.action_button(r5, "Attachments", self.expense_attachments_window).pack(side="left", padx=3)
        self.azure_button(r5, self.azure_read_expense, upload)  # 2.9.120: only where Azure is set up
        self.action_button(r5, "Import Expenses Excel", self.import_expenses_excel).pack(side="left", padx=3)
        self.action_button(r5, "Non-deductible Expenses Report", self.non_deductible_report).pack(side="left", padx=3)  # 2.9.110
        f["tree"] = ttk.Treeview(page, columns=[f"c{i}" for i in range(12)])  # kept hidden: the Find box replaces the list
        find = tk.Frame(page, bg=LIGHT); find.pack(fill="x", padx=8, pady=(0, 4), before=box); f["find"] = tk.StringVar()
        tk.Label(find, text="Find expense (No., description, date)", bg=LIGHT, font=("Segoe UI", 9, "bold")).pack(side="left")
        f["org_filter"] = tk.StringVar(value="All")
        tk.Label(find, text="Find Org", bg=LIGHT).pack(side="left")
        org_filter = ttk.Combobox(find, textvariable=f["org_filter"], values=("All", "Yes", "No"), state="readonly", width=4)
        org_filter.pack(side="left")
        org_filter.bind("<<ComboboxSelected>>", lambda _event: self.load_expenses())
        f["find_box"] = ttk.Combobox(find, textvariable=f["find"], width=50); f["find_box"].pack(side="left", padx=6)
        f["find_box"].bind("<<ComboboxSelected>>", lambda _e: self.expense_found())
        f["find_box"].bind("<KeyRelease>", lambda _e: self.filter_found_expenses())
        f["find_box"].bind("<Return>", lambda _e: self.expense_found())

        self.install_offline_expense_hint(page, f)

    def install_offline_expense_hint(self, page, form):
        from desktop_workbench import async_call
        hint = tk.Label(page, text="", bg=LIGHT, fg=NAVY, anchor="w")
        hint.pack(fill="x", padx=12, pady=3)
        state = {"timer": None}
        def changed(*_):
            if state["timer"]:
                hint.after_cancel(state["timer"])
            hint._wb_generation = getattr(hint, "_wb_generation", 0) + 1
            text = form["vars"]["description"].get().strip()
            hint.configure(text="")
            if len(text) < 3:
                return
            def show(result):
                code = result.get("account_code")
                hint.configure(text=(f"Suggested / مقترح: {code} · {result.get('account_name', '')} · rule-based; review / راجع" if code else "No unambiguous account suggestion / لا يوجد اقتراح مؤكد"))
            def request():
                state["timer"] = None
                async_call(hint, self, lambda c: c.workbench("suggest", description=text), show, hint)
            state["timer"] = hint.after(450, request)
        trace_id = form["vars"]["description"].trace_add("write", changed)
        def cleanup(event):
            if event.widget is hint:
                if state["timer"]:
                    hint.after_cancel(state["timer"])
                form["vars"]["description"].trace_remove("write", trace_id)
        hint.bind("<Destroy>", cleanup, add="+")

    def expense_amounts_changed(self, key):
        f = self.expense_form; v = f["vars"]
        if key == "vat": f["vat_typed"] = True
        if key == "with_vat" and not f.get("pdf_vat_review"): f["vat_typed"] = False
        base = _num(v["with_vat"].get()) or 0
        if not f["vat_typed"] and not f.get("pdf_vat_review"): v["vat"].set(f"{base * vat_rate(self) / 100:.2f}" if base else "")
        total = base + (_num(v["without_vat"].get()) or 0) + (_num(v["vat"].get()) or 0)
        f["total"].config(text=f"Total: {total:,.2f} {v['currency'].get()}")

    def new_expense(self):
        f = self.expense_form; v = f["vars"]; f["id"] = None; f["pdf"] = None; f["vat_typed"] = False; f["pdf_vat_review"] = False; f["pdf_suggested_type"] = ""
        f["read_as"] = ""; f["supplier_hint"] = ""  # 2.9.120: the supplier read on the PDF (the posting rule is learned for it)
        f["use"].set("Mixed (partial deduction)"); f["utilities_answer"] = None  # 2.9.157: the VAT use of the expense before is not this one's
        f["carried_accounts"] = {key: v[key].get() for key in ("account", "no_vat_account")}  # kept for typing; a PDF brings its own
        f["org"].set("Yes")
        for key in ("description", "with_vat", "without_vat", "vat", "reference"): v[key].set("")
        v["date"].set(self.fiscal_today()); f["non_deductible"].set(False); f["tax_non_deductible"].set(False); f["department"].set("(none)"); f["project"].set("(none)")
        f["pdf_label"].config(text="No PDF", fg=MUTED); f["total"].config(text="Total: 0.00"); f["number_label"].config(text="New expense")
        from desktop_document_pane import nothing_beside
        nothing_beside(self, f.get("find_box"))

    def choose_expense_pdf(self):
        path = filedialog.askopenfilename(filetypes=[("PDF", "*.pdf"), ("Images", "*.png *.jpg *.jpeg")])
        if not path: return
        f = self.expense_form
        if path.lower().endswith((".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp")) and not f["id"]:
            prepare_pdf_reading(self)
            return run_with_progress(self, "Expense invoice", lambda _progress, _cancel: read_invoice_pdf(path, cancel=_cancel),
                                     lambda data: ExpensesMixin.fill_expense_from_reading(self, path, data))
        else:
            f["pdf"] = path; f["pdf_suggested_type"] = ""
            from desktop_document_pane import show_file_beside
            show_file_beside(self, f.get("find_box"), "To save", path)
            f["pdf_label"].config(text=Path(path).name, fg=NAVY)

    def fill_expense_from_reading(self, path, data):
        """The reading of the PDF (local, or 2.9.120 Azure) in the new expense."""
        from desktop_stage3_common import review_handwriting
        data = review_handwriting(self, path, data, force=True, direct=True)  # 2.9.157: no window when the reading is sure
        if data is None: return
        f = self.expense_form; v = f["vars"]; f["pdf"] = path
        from desktop_document_pane import show_file_beside
        show_file_beside(self, f.get("find_box"), data.get("read_note") or "To save", path)
        f["pdf_suggested_type"] = data.get("suggested_type") or ""
        f["pdf_vat_review"] = True
        f["vat_typed"] = True
        v["vat"].set(f'{data["vat"]:.2f}' if data.get("vat") is not None else "")
        if data.get("invoice_number") and not v["reference"].get(): v["reference"].set(data["invoice_number"])
        if data.get("invoice_date"): v["date"].set(data["invoice_date"])
        elif v["date"].get() == self.fiscal_today(): v["date"].set("")
        if data.get("currency"): v["currency"].set(data["currency"])
        supplier = data.get("supplier_hint") or data.get("party_name") or ""  # 2.9.97: the issuer (Pegasus), not the buyer named on it
        if not v["description"].get():
            v["description"].set(" - ".join(part for part in (data.get("expense_category"), supplier) if part) or data.get("party_name") or "")
        amounts = ExpensesMixin.expense_amounts_from_pdf(data)
        for key in ("with_vat", "without_vat"):
            if amounts[key] is not None and not v[key].get(): v[key].set(f"{amounts[key]:.2f}")
        if amounts["vat"] is not None: v["vat"].set(f"{amounts['vat']:.2f}")
        for key, value in (f.get("carried_accounts") or {}).items():
            if value and v[key].get() == value: v[key].set("")  # 2.9.150: the account of the expense saved before is not this one's
        f["carried_accounts"] = {}
        account = ExpensesMixin.expense_account_from_pdf(self, data)  # 2.9.97: travel -> 626420000, electricity -> 626340000 (opened if missing)
        if account:
            from desktop_common import account_label
            label = account_label(self, account)
            if " - " not in label and account == data.get("suggested_account_9") and data.get("suggested_account_name"): label = f"{account} - {data['suggested_account_name']}"  # opened just now
            if not v["account"].get().strip(): v["account"].set(label)
            if amounts["without_vat"] and not v["no_vat_account"].get().strip(): v["no_vat_account"].set(label)
        f["supplier_hint"] = supplier
        from posting_rules import reading_key
        f["read_as"] = reading_key(data.get("text") or "", [v["description"].get()])
        rule_note = ExpensesMixin.apply_expense_rule(self, supplier, data.get("text") or "", [v["description"].get()]) if supplier else ""
        self.expense_amounts_changed("none")
        rule_note = rule_note or ExpensesMixin.expense_recognition_note(data)
        from desktop_stage3_common import utilities_use
        rule_note = "; ".join(note for note in (utilities_use(f, data), rule_note) if note)
        suggestion=f["pdf_suggested_type"]
        f["pdf_label"].config(text=f"{Path(path).name}: {data.get('notes', '')}" +
                              (f"; Suggested Type: {suggestion} (review before Save)" if suggestion else
                               "; Type unclear; confirm this is a paid Expense before Save") + (f"; {rule_note}" if rule_note else ""), fg=NAVY)

    @staticmethod
    def expense_recognition_note(data):
        """2.9.150: which expense the document is and why, or what to choose between; never a silent guess."""
        found = data.get("expense_classification") or {}; candidates = found.get("candidates") or []
        if found.get("status") == "suggested" and candidates:
            return f"Expense recognised: {candidates[0]['category'][0]} ({', '.join(candidates[0]['evidence'][:3])}) - check before Save"
        if candidates: return "Expense not certain: " + " or ".join(c["category"][0] for c in candidates[:3]) + " - choose the account"
        return "Expense not recognised - choose the account; the next one of this supplier is filled the same way"

    def apply_expense_rule(self, supplier, text="", lines=()):
        """2.9.120: an expense of a supplier already posted before is filled with the same accounts. Returns what was done."""
        from desktop_common import account_label
        f = self.expense_form; v = f["vars"]
        try: found = self.client.posting_suggestion("expense", supplier, None, text, lines)
        except (RuntimeError, OSError, ValueError, AttributeError): return ""
        if not isinstance(found, dict): return ""  # an old data service
        if found.get("review_required"):
            return "; ".join(found.get("review_warnings") or ["Review the expense accounts before Save"])
        rule = (found or {}).get("rule")
        if not rule:
            account=found.get("account") or {}
            if account.get("code") and float(account.get("confidence") or 0)>=0.6 and not v["account"].get().strip():
                v["account"].set(account_label(self,account["code"]))
                if _num(v["without_vat"].get()) and not v["no_vat_account"].get().strip():
                    v["no_vat_account"].set(account_label(self,account["code"]))
                return f"Account {account['code']} suggested ({account.get('source') or 'classification'}) - check before Save"
            return ""
        data = rule["data"]
        for key, field in (("expense_account", "account"), ("expense_without_vat_account", "no_vat_account"), ("vat_account", "vat_account"),
                           ("payment_account", "payment_account")):
            if data.get(key): v[field].set(account_label(self, data[key]))
        if data.get("category"): v["category"].set(data["category"])
        use = next((label for label, key in PURCHASE_USES.items() if key == data.get("vat_use")), None)
        if use: f["use"].set(use)
        f["non_deductible"].set(not data.get("vat_recoverable", True)); f["tax_non_deductible"].set(not data.get("tax_deductible", True))
        for key, variable, choices in (("department", f["department"], self.department_choices), ("project", f["project"], self.project_choices)):
            code = data.get(key) or ""
            match = next((c for c in choices() if self.dimension_code(c) == code), None) if code else None
            if match: variable.set(match)
        return (f"Posted like {rule.get('last_reference') or 'the last expense'} of {rule['label']} "
                f"(learned from {rule['times']} expense(s)) - check before Save")

    @staticmethod
    def expense_amounts_from_pdf(data):
        """2.9.97: {with_vat, without_vat, vat} from what the PDF reading found.
        No VAT on the document (air tickets, commissions): the whole total is 'without VAT' and the VAT is 0.
        A utility bill: the base with VAT, and the stamp / rounding without VAT."""
        total, vat, subtotal = data.get("total"), data.get("vat"), data.get("subtotal")
        if data.get("taxable_subtotal") is not None and data.get("exempt_subtotal") is not None and vat is not None:
            return {"with_vat": data["taxable_subtotal"], "without_vat": data["exempt_subtotal"], "vat": vat}
        if vat is None and total is not None:
            return {"with_vat": None, "without_vat": round(total, 2), "vat": 0.0}
        if subtotal is None and total is not None and vat is not None: subtotal = round(total - vat, 2)
        return {"with_vat": subtotal, "without_vat": None, "vat": vat}

    def expense_account_from_pdf(self, data):
        """The 9-digit account of the expense category, opened under its chart account when it does not exist yet."""
        nine, parent, name = data.get("suggested_account_9"), data.get("suggested_account"), data.get("suggested_account_name")
        if not nine: return parent or ""
        try:
            known = {str(a.get("code")) for a in self.client.accounts()}
            if nine not in known:
                self.client.save_account({"code": nine, "name_en": name or f"Expense {nine}", "type": "expense", "parent_code": parent if parent in known else ""})
            return nine
        except Exception:
            return parent or ""

    def expense_payload(self):
        v = self.expense_form["vars"]; f = self.expense_form
        if f.get("pdf_vat_review") and not v["vat"].get().strip():
            raise ValueError("Confirm VAT from the PDF before saving; type 0 if there is no VAT")
        if not v["description"].get().strip(): raise ValueError("Enter the expense description")
        amounts = {k: _num(v[k].get()) for k in ("with_vat", "without_vat", "vat")}
        if None in amounts.values() or min(amounts.values()) < 0: raise ValueError("Amounts must be positive numbers")
        if not amounts["with_vat"] and not amounts["without_vat"]: raise ValueError("Enter the expense amount")
        for key, amount_key, label in (("account", "with_vat", "Expense A/C"), ("no_vat_account", "without_vat", "No-VAT A/C")):
            if amounts[amount_key] and not v[key].get().split(" - ", 1)[0].strip():
                raise ValueError(f"Choose the {label}: the class 6 account of this expense (F2 to search), for example 6263.1 rent")
        return {"org": f["org"].get(), "expense_date": v["date"].get().strip(), "description": v["description"].get().strip(), "category": v["category"].get().strip(), "currency": v["currency"].get(),
                "with_vat_subtotal": amounts["with_vat"], "without_vat_subtotal": amounts["without_vat"], "vat": amounts["vat"], "reference": v["reference"].get().strip(),
                "expense_account": v["account"].get().split(" - ", 1)[0].strip(), "expense_without_vat_account": v["no_vat_account"].get().split(" - ", 1)[0].strip(),
                "vat_account": v["vat_account"].get().split(" - ", 1)[0].strip(), "payment_account": v["payment_account"].get().split(" - ", 1)[0].strip(),
                "vat_recoverable": not f["non_deductible"].get(), "department": self.dimension_code(f["department"].get()), "project": self.dimension_code(f["project"].get()),
                "vat_use": PURCHASE_USES.get(f["use"].get(), "mixed"), "tax_deductible": not f["tax_non_deductible"].get(),
                "read_as": f.get("read_as") or "", "supplier": f.get("supplier_hint") or ""}  # 2.9.120: only to learn the posting rule of this supplier

    def non_deductible_report(self):
        """2.9.110: the expenses of the year marked not deductible for income tax - the amount to add back to the taxable profit."""
        year = str(getattr(self, "current_fiscal_year", "") or datetime.now().year)
        try: rows = self.client.non_deductible_expenses(year)
        except Exception as exc: return messagebox.showerror("Non-deductible Expenses", str(exc))
        lines = [[r.get("expense_number") or "", _dd(r["expense_date"]), r["description"], r.get("category") or "", r["expense_account"], r["currency"],
                  r["subtotal"], r.get("reference") or ""] for r in rows]
        totals = {}
        for r in rows: totals[r["currency"]] = totals.get(r["currency"], 0) + float(r["subtotal"] or 0)
        for currency, amount in sorted(totals.items()): lines.append(["TOTAL", "", "To add back to the taxable profit", "", "", currency, amount, ""])
        sections = [{"heading": f"Expenses not deductible for income tax - {year}",
                     "headers": ["No.", "Date", "Description", "Category", "Account", "Currency", "Amount (before VAT)", "Reference"],
                     "rows": lines or [["No expense marked not deductible in this year", "", "", "", "", "", "", ""]],
                     "total_rows": list(range(len(rows), len(lines)))}]
        try: exempt = self.client.exempt_income(year)  # 2.9.113: income not subject to income tax, deducted with its legal reason
        except (RuntimeError, OSError, ValueError): exempt = []
        if exempt:
            rows2 = [[r["entry_number"], _dd(r["date"]), r["description"], r["reason"], r["account"], r["currency"], r["amount"], ""] for r in exempt]
            sums = {}
            for r in exempt: sums[r["currency"]] = sums.get(r["currency"], 0) + float(r["amount"] or 0)
            for currency, amount in sorted(sums.items()): rows2.append(["TOTAL", "", "To deduct from the taxable profit", "", "", currency, amount, ""])
            sections.append({"heading": f"Income not subject to income tax - {year}",
                             "headers": ["No.", "Date", "Description", "Legal reason", "Account", "Currency", "Amount", ""],
                             "rows": rows2, "total_rows": list(range(len(exempt), len(rows2)))})
        meta = [f"Fiscal year {year}", "These expenses stay in the books (profit and loss); they are added back to the accounting profit in the income tax computation."]
        self.output_sections("Non-deductible Expenses", meta, sections, f"Non_deductible_expenses_{year}", "preview")

    def save_expense(self):
        f = self.expense_form
        from desktop_stage3_common import ask_utilities_use
        if isinstance(self, tk.Misc) and not ask_utilities_use(self, f, f["vars"]["account"].get(), _num(f["vars"]["vat"].get()), f["vars"]["date"].get()): return  # 2.9.157
        try: payload = self.expense_payload()
        except ValueError as exc: return messagebox.showwarning("Expenses", str(exc))
        suggestion=f.get("pdf_suggested_type")
        if suggestion and suggestion != "Expenses":
            if not messagebox.askyesno("Review PDF type",
                    f"This PDF suggests {suggestion}, but this form records a PAID Expense.\n"
                    "Confirm it was paid and is not a supplier invoice or a capital asset.\n\nSave as a paid Expense anyway?"):
                return
        if not f["id"] and not self.confirm_cash_enough(payload["payment_account"], payload["currency"], payload["expense_date"],
                (payload["with_vat_subtotal"] or 0) + (payload["without_vat_subtotal"] or 0) + (payload["vat"] or 0), "Expenses"): return
        try:
            expense_id = self.client.update_expense(f["id"], payload) if f["id"] else self.client.add_expense(payload)["expense_id"]
            if f["pdf"]: self.client.upload_expense_attachment(expense_id, Path(f["pdf"]).name, mimetypes.guess_type(f["pdf"])[0] or "application/pdf", Path(f["pdf"]).read_bytes())
        except Exception as exc: return messagebox.showerror("Expenses", str(exc))
        messagebox.showinfo("Expenses", "Expense saved" + (" with its PDF" if f["pdf"] else ""))
        self.new_expense(); self.load_expenses(); reports_changed(self); self.load_profit_loss()

    def load_expenses(self):
        f = getattr(self, "expense_form", None)
        if not f or not f["tree"].winfo_exists(): return
        try: rows = self.client.expenses()
        except Exception: rows = []
        if f["org_filter"].get() != "All":
            rows = [row for row in rows if row["org"] == f["org_filter"].get()]
        lists = self.dimension_lists(); departments = {d["id"]: d["code"] for d in lists["departments"]}; projects = {p["id"]: p["code"] for p in lists["projects"]}
        f["rows"] = {str(r["id"]): r for r in rows}; f["tree"].delete(*f["tree"].get_children())
        f["find_map"] = {f'{r.get("expense_number") or r["id"]} | {_dd(r["expense_date"])} | {r["description"]} | {r["total"]:,.2f} {r["currency"]}': r["id"] for r in \
            rows}; f["find_box"]["values"] = list(f["find_map"])
        if not getattr(self, "_expense_accounts", None):
            try:
                accounts = self.client.accounts()
                def in_range(code): code = str(code); return code[:3] in ("626", "627", "628", "629") or code[:2] in ("63", "64", "65", "66", "67", "68", "69")
                self._expense_accounts = [f'{a["code"]} - {a["name_en"]}' for a in accounts if in_range(a["code"]) and str(a["code"]).replace(".", "").isdigit()]
                self._cash_accounts = self._cash_accounts if getattr(self, "_cash_accounts",
                        None) else [f'{a["code"]} - {a["name_en"]}' for a in accounts if str(a["code"]).startswith(("511", "512", "519", "53"))]
            except Exception: self._expense_accounts = []
        f["account_box"]["values"] = self._expense_accounts; f["no_vat_account_box"]["values"] = self._expense_accounts; f["payment_account_box"]["values"] = getattr(self, "_cash_accounts", [])
        for r in rows:
            f["tree"].insert("", "end", iid=str(r["id"]), values=(r.get("expense_number") or f"EXP-{r['id']}", _dd(r["expense_date"]), r["description"], r.get("category") or "", r["currency"],
                f'{r.get("with_vat_subtotal") or 0:,.2f}', f'{r.get("without_vat_subtotal") or 0:,.2f}', f'{r["vat"]:,.2f}', f'{r["total"]:,.2f}',
                "Yes" if r.get("vat_recoverable", 1) else "NO", r.get("attachment_count") or "", " / ".join(x for x in (departments.get(r.get("department_id")),
                        projects.get(r.get("project_id"))) if x)))

    def suggest_expense_account(self):
        form = self.expense_form["vars"]
        language = self.language.get()
        target = _suggested_expense_field(form)
        label = 'No-VAT A/C' if target == 'no_vat_account' else 'Expense A/C (626-69)'
        if language == 'ar':
            import arabic_ui
            label = arabic_ui.translate(label)
        from nanza.ai_accountant.classifier import suggest_account
        try:
            accounts = self.client.accounts()
            suggestion = suggest_account(form["description"].get(), accounts)
        except (OSError, RuntimeError, ValueError, TypeError, KeyError) as exc:
            return messagebox.showerror(tr(language, "account_suggestion"), str(exc))
        if suggestion.get("ambiguous"):
            candidates = suggestion["candidates"]
            choices = "\n".join(
                f"{index}. {item.get('account_code')} - {item.get('name') or ''}"
                for index, item in enumerate(candidates, 1)
            )
            choice = simpledialog.askinteger(
                tr(language, "account_suggestion"),
                label + '\n' + tr(language, "choose_account_candidate").format(choices=choices),
                parent=self, minvalue=1, maxvalue=len(candidates))
            if choice is not None:
                form[target].set(candidates[choice - 1]["account_code"])
            return
        if suggestion.get("abstain"):
            return messagebox.showinfo(
                tr(language, "account_suggestion"), tr(language, "account_suggestion_abstained"))
        if messagebox.askyesno(
            tr(language, "account_suggestion"),
            label + '\n' + tr(language, "account_suggestion_confirm").format(
                code=suggestion["account_code"], name=suggestion["account_name"])):
            form[target].set(suggestion["account_code"])

    def ai_suggest_expense_account(self):
        from ai_service import suggest_account
        form=self.expense_form["vars"]
        target = _suggested_expense_field(form)
        description=form["description"].get().strip()
        accounts=list(getattr(self,"_expense_accounts",[]))
        def show(suggestion):
            if messagebox.askyesno("AI account suggestion",f"{suggestion['code']} - {suggestion['name']}\n{suggestion['reason']}\n\nUse this account?"):
                form[target].set(suggestion["code"])
        self.run_ai_task(lambda key:suggest_account(description,accounts,key),show)

    def filter_found_expenses(self):
        from desktop import row_matches_search
        f=self.expense_form
        f["find_box"]["values"]=[label for label in f.get("find_map",{}) if row_matches_search((label,),f["find"].get())]

    def expense_found(self):
        f = self.expense_form; expense_id = f.get("find_map", {}).get(f["find"].get())
        if not expense_id:
            matches=list(f["find_box"]["values"])
            if len(matches)==1: f["find"].set(matches[0]); expense_id=f.get("find_map",{}).get(matches[0])
        if expense_id: f["tree"].selection_set(str(expense_id)); self.edit_expense()

    def edit_expense(self):
        f = self.expense_form; selected = f["tree"].selection()
        if not selected: return
        r = f["rows"][selected[0]]; v = f["vars"]; f["id"] = r["id"]; f["pdf"] = None; f["supplier_hint"] = f["read_as"] = ""; f["vat_typed"] = True
        f["org"].set(r["org"])
        for key, value in (("date", _dd(r["expense_date"])), ("description", r["description"]), ("category", r.get("category") or ""), ("currency", r["currency"]),
                           ("with_vat", f'{r.get("with_vat_subtotal") or 0:.2f}'), ("without_vat", f'{r.get("without_vat_subtotal") or 0:.2f}'), ("vat", f'{r["vat"]:.2f}'),
                           ("reference", r.get("reference") or ""), ("account", r["expense_account"]), ("no_vat_account", r.get("expense_without_vat_account") or "601100001"),
                           ("vat_account", r["vat_account"]), ("payment_account", r["payment_account"])):
            v[key].set(value)
        f["non_deductible"].set(not r.get("vat_recoverable", 1)); lists = self.dimension_lists()
        f["tax_non_deductible"].set(not int(r.get("tax_deductible", 1) if r.get("tax_deductible") is not None else 1))
        f["use"].set(next((k for k, val in PURCHASE_USES.items() if val == (r.get("vat_use") or "mixed")), "Mixed (partial deduction)"))
        f["department"].set(next((f'{d["code"]} - {d["name"]}' for d in lists["departments"] if d["id"] == r.get("department_id")), "(none)"))
        f["project"].set(next((f'{p["code"]} - {p["name"]}' for p in lists["projects"] if p["id"] == r.get("project_id")), "(none)"))
        f["number_label"].config(text=f"Editing {r.get('expense_number') or r['id']}"); f["pdf_label"].config(text=f"{r.get('attachment_count') or 0} document(s) attached", fg=NAVY)
        self.expense_amounts_changed("none")
        from desktop_document_pane import documents_of_entry  # 2.9.155: the invoice beside its entry
        documents_of_entry(self, f.get("find_box"), str(r.get("expense_number") or r["id"]), r.get("attachment_count"), lambda: self.client.expense_attachments(r["id"]),
                           lambda item: self.client.download_expense_attachment(item["id"])["content"])

    def delete_expense(self):
        f = self.expense_form; selected = f["tree"].selection()
        if len(selected) > 1:  # 2.9.69: several selected
            items = [(f["rows"][iid]["id"], f["rows"][iid].get("expense_number") or iid) for iid in selected if iid in f["rows"]]
            if not messagebox.askyesno("Expenses", f"Delete {len(items)} expenses and their journal entries?"): return
            bulk_action("Expenses", items, self.client.delete_expense)
            self.new_expense(); self.load_expenses(); reports_changed(self); return
        target = f["id"] or (f["rows"][selected[0]]["id"] if selected else None)
        if not target: return messagebox.showwarning("Expenses", "Select an expense first")
        if not messagebox.askyesno("Expenses", "Delete this expense and its journal entry?"): return
        try: self.client.delete_expense(target)
        except Exception as exc: return messagebox.showerror("Expenses", str(exc))
        self.new_expense(); self.load_expenses(); reports_changed(self)

    def expense_attachments_window(self):
        f = self.expense_form; selected = f["tree"].selection()
        if f.get("pdf") and not f["id"] and Path(f["pdf"]).is_file():  # 2.9.156: chosen, not saved yet
            from desktop_document_pane import show_file_beside
            return show_file_beside(self, f.get("find_box"), "To save", f["pdf"])
        target = f["id"] or (f["rows"][selected[0]]["id"] if selected else None)
        if not target: return messagebox.showwarning("Expenses", "Select an expense first")
        try: items = self.client.expense_attachments(target)
        except Exception as exc: return messagebox.showerror("Expenses", str(exc))
        if not items: return messagebox.showinfo("Attachments", "No documents attached to this expense", parent=self)
        from desktop_document_pane import show_beside  # 2.9.155: beside the entry
        show_beside(self, f.get("find_box"), "Expense", items, lambda record: self.client.download_expense_attachment(record["id"])["content"], wanted=True)

    def import_expenses_excel(self):
        path = filedialog.askopenfilename(filetypes=[("Excel files", "*.xlsx *.xlsm")])
        if not path: return
        self.select_main_tab(self.import_tab.master.master)
        self.import_type.set("Expenses")
        self.choose_import(path)
