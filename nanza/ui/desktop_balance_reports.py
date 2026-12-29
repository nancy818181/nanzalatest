"""Balance des Comptes panel: Trial Balance and Statement of Account (moved out of desktop_brains.py in 2.9.42, unchanged)."""
from __future__ import annotations

from desktop_brains_common import (  # 2.9.102: the names this module uses (no more 'import *')
    datetime, GOLD, LIGHT, messagebox, MUTED, NAVY, RED, tk, ttk
)
from desktop_common import DELETABLE, delete_entry, delete_voucher, digits_width, flow_toolbars, main_currency, refit_columns, share_width  # responsive controls / 2.9.134
from desktop_brains_common import _date_text, _fmt, _num
from decimal import Decimal
import logging
from multi_select import MultiSelect, chosen_values


BALANCE_VIEW_WIDTHS = (95, 130, 330, 110, 110, 110, 110, 115, 115, 115)
TRIAL_VIEW_WIDTHS = (85, 42, 210, 94, 94, 108, 108, 119, 119, 119)


def report_heading_cells(section):
    """Account number, currency and name of a statement (or the title of a trial balance) each in its own column."""
    text = str(section["heading"]); count = int(section.get("print_text_columns") or 2)
    if section.get("print_layout") == "account_detail" and count >= 3 and "   |   " in text:
        account, currency = text.split("   |   ", 1)
        code, _dash, name = account.partition(" - ")
        return [code, currency, name]
    return [""] * (count - 1) + [text] if section.get("print_layout") else [text]


def report_column_widths(viewer, sections, shown, head_font, body_font):
    """Every amount of the report (totals in bold included, however far down) is shown whole; the texts share the rest."""
    longest = viewer.__dict__.get("_report_longest") or {}
    texts = max((int(s.get("print_text_columns") or 0) for s in sections), default=0)
    count = max((len(s["headers"]) for s in sections), default=0)
    if not texts: texts = count
    description = 2 if texts >= 3 else 1 if texts == 2 else 0
    fixed, flexible = {}, {}
    for column in shown:
        index = int(column.lstrip("c"))
        if index >= count: fixed[column] = 1; continue
        words = [longest.get((kind, index), "") for kind in ("header", "row", "total")]
        need = max(digits_width(head_font, words[0]), digits_width(body_font, words[1]),
                   digits_width(head_font, words[2]) + 2, digits_width(body_font, words[2]))
        if index == description:
            title = max((digits_width(head_font, cells[index]) for cells in map(report_heading_cells, sections) if len(cells) > index), default=0)
            low = max(170, min(250, title + 18)); flexible[column] = (low, max(low, min(420, need + 18)))
        elif index < texts: fixed[column] = min(240, need + 18)
        else: fixed[column] = need + 22  # a clear gap before the next amount
    return share_width(viewer.winfo_width() - 4, fixed, flexible) if flexible else fixed


def entry_balance_status(rows, debit, credit):
    """Compare posted voucher amounts and the stored equivalents at displayed precision."""
    currency = rows[0]["currency"]
    checks = [(currency, debit - credit)]
    missing = []
    for field, label in (("amount_lbp", "LBP equivalent"), ("amount_usd", "USD equivalent")):
        if any(row.get(field) in (None, "") for row in rows):
            missing.append(label)
            continue
        net = sum((-1 if Decimal(str(row["credit"] or 0)) > 0 else 1) *
                  Decimal(str(row[field])) for row in rows)
        checks.append((label, net))
    gaps = [f"{label}: {abs(value):,.2f} ({'debit' if value > 0 else 'credit'} excess)"
            for label, value in checks if abs(value) >= Decimal("0.005")]
    status = "NOT BALANCED  |  " + "  |  ".join(gaps) if gaps else "Debit = Credit"
    if missing:
        status += "  |  Unverified: " + ", ".join(missing)
    return status, bool(gaps)


class BalanceReportsMixin:
    # ================================================================ Balance des Comptes
    def build_balance_panel(self, page, statement=False):
        notebook = ttk.Notebook(page); notebook.pack(fill="both", expand=True, padx=6, pady=4)
        options_page = tk.Frame(notebook, bg=LIGHT); notebook.add(options_page, text="  Options  "); page = options_page
        year = getattr(self, "current_fiscal_year", datetime.now().year)
        v = {"account_from": tk.StringVar(), "account_to": tk.StringVar(), "date_from": tk.StringVar(value=f"01-01-{year}"), "date_to": tk.StringVar(value=f"31-12-{year}"),
             "print_date": tk.StringVar(value=datetime.now().strftime("%d-%m-%Y")), "branch": tk.StringVar(value="All Branches"), "summary_digits": tk.StringVar(value="4"),
             "posting": tk.StringVar(value="Saved only"), "first_column": tk.StringVar(value="account" if statement else "USD"), "second_column": tk.StringVar(value=main_currency(self, 2) if statement else "LBP"), "party": tk.StringVar()}
        flags = {name: tk.BooleanVar(value=default) for name, default in (("summary", False), ("by_due_date", False), ("reference", statement), ("with_branch", False),
                 ("detailed", statement), ("include_zero", False), ("order_by_description", False), ("non_zero_only", False), ("chapters", False), ("sub_chapters", False),
                 ("balance_sheet_only", False), ("profit_loss_only", False), ("tax_basis", False), ("balance_format", False), ("carry_forward", statement), ("monthly", False),
                 ("without_opening", not statement), ("without_closing", False))}
        currencies = {code: tk.BooleanVar(value=True) for code in self.currency_codes}
        box = tk.LabelFrame(page, text="Statement of Account - options" if statement else "Balance des Comptes - options", bg=LIGHT, padx=6, pady=4)
        box.pack(fill="x", padx=10, pady=(8, 4))
        row0 = tk.Frame(box, bg=LIGHT); row0.pack(fill="x")
        if statement:
            tk.Label(row0, text="Customer / Supplier", bg=LIGHT, font=("Segoe UI", 9, "bold")).pack(side="left")
            party_box = ttk.Combobox(row0, textvariable=v["party"], width=34); party_box.pack(side="left", padx=(4, 12)); v["party_box"] = party_box
            party_box.bind("<<ComboboxSelected>>", lambda _e: self.balance_party_chosen(v)); party_box.bind("<KeyRelease>", lambda _e: self.balance_party_search(v))
        rows_box = tk.Frame(box, bg=LIGHT); rows_box.pack(fill="x", pady=(4, 0))
        for label, key in (("Account From", "account_from"), ("Account To", "account_to")):
            line = tk.Frame(rows_box, bg=LIGHT); line.pack(fill="x", pady=1)
            tk.Label(line, text=label, bg=LIGHT, width=12, anchor="w", font=("Segoe UI", 9, "bold")).pack(side="left")
            account_box=self.account_range_box(line, v[key], v.setdefault(f"{key}_name", tk.StringVar()), v)
            account_box.pack(side="left", padx=(4, 6)); v[f"{key}_box"]=account_box
            tk.Label(line, textvariable=v[f"{key}_name"], bg="#dfe6ee", fg=NAVY, width=46, anchor="w", padx=6).pack(side="left")
            if key == "account_from":
                tk.Button(line, text="Same as From  >", command=lambda: v["account_to"].set(v["account_from"].get()), bg=NAVY, fg="white", border=0, padx=8).pack(side="left", padx=8)
        if statement:
            v["_auto_account_to"]=None
            v["account_from"].trace_add("write",lambda *_args:self.statement_account_from_changed(v))

        row1 = tk.Frame(box, bg=LIGHT); row1.pack(fill="x", pady=(4, 0))
        # 2.9.109: View Year - read another fiscal year of the company (read only) without switching
        v["view_year"] = tk.StringVar(value=str(year))
        years = sorted({str(item["year"]) for item in (getattr(self, "current_company", None) or {}).get("years", [])} | {str(year)})
        tk.Label(row1, text="View Year", bg=LIGHT, font=("Segoe UI", 9, "bold")).pack(side="left")
        year_box = ttk.Combobox(row1, textvariable=v["view_year"], values=years, state="readonly", width=6); year_box.pack(side="left", padx=(4, 10))
        def year_chosen(_event=None):
            chosen = v["view_year"].get()
            try:
                choices = self.client.fiscal_year_report_choices(chosen) if chosen != str(year) else None
                parties = choices["parties"] if choices else (self.client.parties() if statement else [])
            except (RuntimeError, ValueError, KeyError) as exc:
                v["view_year"].set(v.get("_choices_year", str(year)))
                return messagebox.showerror("View Year", str(exc))
            v["_choices_year"] = chosen
            v["_historical_choices"] = choices
            v["_historical_accounts"] = {str(a["code"]): a["name_en"] for a in choices["accounts"]} if choices else None
            v["date_from"].set(f"01-01-{chosen}"); v["date_to"].set(f"31-12-{chosen}")
            v["party"].set("")
            for key in ("branch", "department", "project"):
                v[key].set("All")
            for key in ("account_from", "account_to"):
                v[key + "_box"].refresh_report_accounts()
                v[key + "_name"].set(self.balance_account_names(v).get(v[key].get().split(" - ", 1)[0].strip(), ""))
            if statement:
                self.set_statement_parties(v, parties)
            year_mode.configure(text="Read-only" if choices else "")
        year_box.bind("<<ComboboxSelected>>", year_chosen)
        tk.Label(row1, text="Date From", bg=LIGHT).pack(side="left"); self.date_entry(row1, v["date_from"], 11).pack(side="left", padx=(4, 8))
        tk.Label(row1, text="To", bg=LIGHT).pack(side="left"); self.date_entry(row1, v["date_to"], 11).pack(side="left", padx=(4, 8))
        tk.Label(row1, text="Print Date", bg=LIGHT).pack(side="left"); self.date_entry(row1, v["print_date"], 11).pack(side="left", padx=(4, 8))
        tk.Label(row1, text="Branch", bg=LIGHT).pack(side="left"); self.branch_multi_selector(row1, v["branch"], v).pack(side="left", padx=(4, 8))
        ttk.Combobox(row1, textvariable=v["posting"], values=["Saved only", "Saved + Not saved", "Not saved only"], state="readonly", width=15).pack(side="left", padx=4)

        year_mode = tk.Label(row1, text="", bg=LIGHT, fg=MUTED)
        year_mode.pack(side="left", padx=4)

        options = tk.Frame(box, bg=LIGHT); options.pack(fill="x", pady=(4, 0))
        groups = [("Lines", [("summary", "Summary (Resume)"), ("by_due_date", "By Due Date"), ("reference", "Reference"), ("with_branch", "With Branch")]),
                  ("Accounts", [("detailed", "Detailed Account (statement)"), ("include_zero", "All accounts"), ("order_by_description",
                          "Order by Description"), ("non_zero_only", "Non-zero Balances only")]),
                  ("Grouping", [("chapters", "Chapters (class)"), ("sub_chapters", "Sub-chapters"), ("balance_sheet_only", "Balance Sheet (1-5)"), ("profit_loss_only", "Profit & Loss (6-7)"),
                                ("tax_basis", "P&L tax basis (without non-deductible expenses)")]),
                  ("Format", [("balance_format", "Format Balance (Dr / Cr balance)"), ("carry_forward", "Include balance before Date From"), ("monthly", "Monthly"),
                              ("without_opening", "Include opening vouchers"), ("without_closing", "Without Closing entries")])]
        option_frames=[]
        for title, items in groups:
            frame = tk.LabelFrame(options, text=title, bg=LIGHT, padx=4, pady=1)
            option_frames.append(frame)
            for name, label in items:
                tk.Checkbutton(frame, text=label, variable=flags[name], onvalue=(name != "without_opening"), offvalue=(name == "without_opening"), bg=LIGHT, anchor="w", justify="left", padx=2, pady=0).pack(anchor="w")
            if title == "Grouping":
                digits = tk.Frame(frame, bg=LIGHT); digits.pack(anchor="w")
                tk.Label(digits, text="Summary digits", bg=LIGHT).pack(side="left"); ttk.Combobox(digits, textvariable=v["summary_digits"], values=["1", "2",
                        "3", "4", "5", "6"], width=3, state="readonly").pack(side="left", padx=3)
        option_layout={"columns":None,"pending":False}
        def arrange_options(_event=None):
            if option_layout["pending"]: return
            option_layout["pending"]=True
            def apply():
                option_layout["pending"]=False
                if not options.winfo_exists(): return
                width=max(1,options.winfo_width())
                columns=4 if width>=1400 else 2 if width>=700 else 1
                if option_layout["columns"]==columns: return
                option_layout["columns"]=columns
                for frame in option_frames: frame.grid_forget()
                for index,frame in enumerate(option_frames):
                    frame.grid(row=index//columns,column=index%columns,sticky="nsew",padx=3,pady=2)
                for column in range(4): options.grid_columnconfigure(column,weight=1 if column<columns else 0)
            options.after_idle(apply)
        options.bind("<Configure>",arrange_options,add="+")
        arrange_options()
        row3 = tk.Frame(box, bg=LIGHT); row3.pack(fill="x", pady=(4, 0))
        for title, key, choices in (("1st Column", "first_column", (("account", "Account Currency"),)+tuple((code,code) for code in self.currency_codes)),
                                    ("2nd Column", "second_column", (("account", "Account Currency"),)+tuple((code,code) for code in self.currency_codes)+(("none", "None"),))):
            frame = tk.LabelFrame(row3, text=title, bg=LIGHT, padx=4); frame.pack(side="left", padx=(0, 6))
            ttk.Combobox(frame,textvariable=v[key],values=[value for value,_label in choices],state="readonly",width=12).pack(side="left",padx=4,pady=3)
        # Column-format selectors stay together; report actions get a full-width
        # compact row below the filters so they do not collapse into a vertical stack.
        state = {"vars": v, "flags": flags, "currencies": currencies, "statement": statement, "result": None}
        self.add_dimension_options(state, box)
        tk.Label(state["dimension_row"], text="Currencies", bg=LIGHT).pack(side="left", padx=(10, 0))
        for code, var in currencies.items(): tk.Checkbutton(state["dimension_row"], text=code, variable=var, bg=LIGHT).pack(side="left")
        actions = tk.Frame(box, bg=LIGHT); actions.pack(fill="x", pady=(3, 0), padx=2)
        tk.Button(actions, text="Show", command=lambda: self.run_balance_report(state), bg=GOLD, fg=NAVY, border=0, padx=22, pady=7, font=("Segoe UI", 10, "bold")).pack(side="left", padx=3)
        for text, fmt in (("Print", "print"), ("Excel", "xlsx"), ("PDF", "pdf")):
            self.action_button(actions, text, lambda f=fmt: self.export_balance_report(state, f)).pack(side="left", padx=3)
        flow_toolbars(row0, rows_box, row1, options, row3, state["dimension_row"], actions)
        state["info"] = tk.Label(page, text="Choose the options and press Show. Each Show opens its own tab; double-click a line to open the transaction.", bg=LIGHT, fg=MUTED, anchor="w")
        state["info"].pack(fill="x", padx=12)
        state["notebook"] = notebook; state["options_page"] = options_page
        notebook.bind("<<NotebookTabChanged>>", lambda _e: self.result_tab_changed(state)); state["tabs"] = {}
        state["viewer"] = None
        return state

    def balance_account_names(self, filters):
        historical = filters.get("_historical_accounts")
        return self._all_accounts if historical is None else historical

    def account_range_box(self, parent, variable, name_variable, filters):
        """All accounts (parents too), searched by number or name; the account name shows beside the box."""
        if not getattr(self, "_all_accounts", None):
            try: self._all_accounts = {str(a["code"]): a["name_en"] for a in self.client.accounts()}
            except Exception: self._all_accounts = {}
        def choices(): return [f"{code} - {name}" for code, name in sorted(self.balance_account_names(filters).items())]
        box = ttk.Combobox(parent, textvariable=variable, values=choices(), width=16)
        def show_name(*_args):
            code = variable.get().split(" - ", 1)[0].strip()
            name_variable.set(self.balance_account_names(filters).get(code, "" if not code else "(account not found)"))
        def search(event=None):
            if event is not None and event.keysym in ("Up", "Down", "Return", "Escape", "Tab"): return
            typed = variable.get().strip().casefold()
            available=choices()
            box["values"] = [c for c in available if typed in c.casefold()] if typed else available
            show_name()
        def choose(_event=None):
            value = variable.get()
            if " - " in value: variable.set(value.split(" - ", 1)[0].strip())
            show_name()
        box.bind("<KeyRelease>", search); box.bind("<FocusIn>", search)
        box.bind("<<ComboboxSelected>>", choose); box.bind("<FocusOut>", choose); box.bind("<Return>", choose)
        def lookup():
            historical = filters.get("_historical_choices")
            self.open_account_lookup(variable, account_rows=historical["accounts"] if historical else None)
        box._f2 = lookup
        box.refresh_report_accounts = lambda: box.configure(values=choices())
        variable.trace_add("write", show_name); show_name()
        return box

    def statement_account_from_changed(self, v):
        """Mirror a known account to the second row unless the user chose a different end account."""
        code=v["account_from"].get().split(" - ",1)[0].strip()
        if code not in self.balance_account_names(v): return
        current=v["account_to"].get().split(" - ",1)[0].strip()
        if not current or current==v.get("_auto_account_to"):
            v["_auto_account_to"]=code
            v["account_to"].set(code)

    def new_result_tab(self, state, title):
        frame = tk.Frame(state["notebook"], bg=LIGHT); state["notebook"].add(frame, text=f"  {title[:34]}  ")
        bar = tk.Frame(frame, bg=LIGHT); bar.pack(fill="x", padx=10, pady=(6, 0))
        tk.Button(bar, text="Close Tab", command=lambda: self.close_result_tab(state), bg=RED, fg="white", border=0, padx=10, pady=5).pack(side="right", padx=2)
        for text, fmt in (("PDF", "pdf"), ("Excel", "xlsx"), ("Print", "print"), ("Print Preview", "preview")):
            tk.Button(bar, text=text, command=lambda f=fmt: self.export_balance_report(state, f), bg=NAVY, fg="white", border=0, padx=10, pady=5).pack(side="right", padx=2)
        tk.Button(bar, text="< Options", command=lambda: state["notebook"].select(state["options_page"]), bg=GOLD, fg=NAVY, border=0, padx=10, pady=5).pack(side="right", padx=(2, 10))
        flow_toolbars(bar)
        # The flowing toolbar owns its children's geometry. Put the long report
        # description outside it so it cannot consume the buttons' height/width.
        info = tk.Label(frame, text="", bg=LIGHT, fg=NAVY, anchor="w", justify="left", wraplength=800, font=("Segoe UI", 9, "bold")); info.pack(fill="x", padx=12, pady=4)
        def wrap_info(_event=None):
            width=max(240,frame.winfo_width()-24)
            if int(info.cget('wraplength'))!=width: info.configure(wraplength=width)
        frame.bind('<Configure>',wrap_info,add='+')
        note = tk.Label(frame, text="Double-click a line to open the transaction (statement) or the statement of the account (trial balance).", bg=LIGHT, fg=MUTED)
        note.pack(side="bottom", anchor="w", padx=12, pady=(0, 4))  # packed first: a short window shrinks the table, not its scrollbar
        viewer = self.report_viewer(frame, BALANCE_VIEW_WIDTHS); viewer.bind("<Double-1>", lambda event: self.open_report_line(state, viewer, event)); viewer._info = info
        state["notebook"].select(frame)
        self.after_idle(lambda: self._scroll_to_top(self.main_tab_container(frame)))
        return frame, viewer

    def result_tab_changed(self, state):
        current = state["notebook"].select()
        if current in state["tabs"]: state["result"], state["viewer"] = state["tabs"][current]
        self.fit_report_notebooks()

    def fit_report_notebooks(self):
        """A report uses the height of the window, so its totals and its sideways scrollbar stay in view. (The tall
        Options page of the same notebook used to push them below the bottom of the screen.)"""
        tab = self.__dict__.get("trial_tab")
        outer = getattr(tab, "master", None)
        if not isinstance(outer, ttk.Notebook): return
        try:
            showing = False
            for name, page in (("trial_state", tab), ("statement_state", self.statement_tab)):
                state = self.__dict__.get(name)
                if not state or not state["notebook"].winfo_exists(): continue
                report = state["notebook"].select() not in ("", str(state["options_page"]))
                state["notebook"].configure(height=300 if report else 0, width=600 if report else 0)
                if outer.select() == str(page): showing = report
            showing = showing or outer.select() == str(self.__dict__.get("unposted_tab"))
            outer.configure(height=370 if showing else 0, width=640 if showing else 0)
            page = self.account_reports_tab  # its scrolled page only measures itself again when told to
            page.after_idle(lambda: page.event_generate("<Configure>") if page.winfo_exists() else None)
            if not outer.__dict__.get("_saber_report_height"):
                outer._saber_report_height = True
                outer.bind("<<NotebookTabChanged>>", lambda _event: self.fit_report_notebooks(), add="+")
        except tk.TclError: logging.getLogger("saber.ignored").debug("Ignored error", exc_info=True)

    def close_result_tab(self, state):
        current = state["notebook"].select()
        if not current or current == str(state["options_page"]): return
        state["tabs"].pop(current, None)
        state["notebook"].nametowidget(current).destroy()
        state["result"], state["viewer"] = state["tabs"].get(state["notebook"].select(), (None, None))

    def open_report_line(self, state, viewer, event):
        iid = viewer.identify_row(event.y)
        if not iid or set(viewer.item(iid, "tags")) & {"section", "header", "total"}:
            return
        values = viewer.item(iid, "values")
        if not values: return
        tab_data = next((data for data in state["tabs"].values() if data[1] is viewer), None)
        result = tab_data[0] if tab_data else {}
        options = result.get("_options")
        if not options:
            return
        detailed = result.get("title", "").startswith(("Statement", "Detailed"))
        if detailed and len(values) > 1 and values[1] and values[1] != "Voucher":
            return self.open_transaction(str(values[1]), view_year=result["_year"], return_state=state)
        code = str(values[0]).strip()
        if code and code.replace(".", "").isdigit():
            parent = state["notebook"].select()
            selected_options = {**options, "account_from": code, "account_to": code, "detailed": True}
            self.run_balance_report(state, options=selected_options)
            if state["notebook"].select() != parent:
                state.setdefault("parents", {})[state["notebook"].select()] = parent

    def open_transaction(self, entry_number, *, view_year=None, return_state=None):
        current_year = int(self.current_fiscal_year)
        year = current_year if view_year is None else int(view_year)
        read_only = year != current_year
        client = self.client
        context = client.company_id, client.fiscal_year
        try:
            rows = (client.fiscal_year_journal(year, entry_number=entry_number) if read_only
                    else client.journal(entry_number=entry_number))
        except (RuntimeError, OSError, ValueError, KeyError, TypeError) as exc:
            return messagebox.showerror("Transaction", str(exc))
        if not rows:
            return messagebox.showinfo("Transaction", f"{entry_number} was not found in this fiscal year")
        first = rows[0]
        window = tk.Toplevel(self); window.title(f"Transaction {entry_number}"); window.configure(bg=LIGHT); window.transient(self)
        self.fit_dialog(window, 860, 380, 480, 300)
        status = tk.Frame(window, bg=LIGHT); status.pack(fill="x", padx=10, pady=6)
        if read_only:
            tk.Label(status, text="Read-only", bg=LIGHT, fg=RED, font=("Segoe UI", 10, "bold")).pack(side="left", padx=(0, 8))
        tk.Label(status, text=str(year), bg=LIGHT, fg=NAVY, font=("Segoe UI", 10, "bold")).pack(side="left")
        tk.Label(window, text=f"{entry_number}   |   {_date_text(first['entry_date'])}   |   {first.get('description') or ''}", bg=LIGHT, fg=NAVY,
                font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=10, pady=(0, 8))
        buttons = tk.Frame(window, bg=LIGHT); buttons.pack(side="bottom", pady=8)
        tk.Button(buttons, text="Close (Esc)", command=window.destroy, bg=NAVY, fg="white", border=0, padx=14, pady=6).pack(side="right", padx=4)
        debit = sum(Decimal(str(r["debit"] or 0)) for r in rows)
        credit = sum(Decimal(str(r["credit"] or 0)) for r in rows)
        balance_text, has_gap = entry_balance_status(rows, debit, credit)
        tk.Label(window, text=balance_text, bg=LIGHT, fg=RED if has_gap else NAVY,
                 wraplength=460, justify="left", font=("Segoe UI", 9, "bold")).pack(side="bottom", anchor="w", padx=10)
        tk.Label(window, text=f'Total  Debit {debit:,.2f}   Credit {credit:,.2f}  {first["currency"]}',
                 bg=LIGHT, fg=NAVY).pack(side="bottom", anchor="e", padx=10)
        frame = tk.Frame(window)
        frame.pack(fill="both", expand=True, padx=10)
        tree = ttk.Treeview(frame, columns=("account", "name", "party", "debit", "credit"), show="headings", height=9)
        for key, label, width in (("account", "Account", 100), ("name", "Account Name", 220), ("party", "Customer / Supplier", 155), ("debit", "Debit", 100), ("credit", "Credit", 100)):
            tree.heading(key, text=label); tree.column(key, width=width, anchor="e" if key in ("debit", "credit") else "w")
        for row in rows:
            dr, cr = Decimal(str(row["debit"] or 0)), Decimal(str(row["credit"] or 0))
            tree.insert("", "end", values=(row["account_code"], row.get("account_name") or "", row.get("party_name") or "", f"{dr:,.2f}", f"{cr:,.2f}"))
        scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True)
        if not read_only:
            def edit(_event=None):
                if self.client is not client or (client.company_id, client.fiscal_year) != context:
                    return messagebox.showwarning("Transaction", "The company or fiscal year has changed.", parent=window)
                window.destroy()
                self.open_entry_source(first, return_state)
            tk.Button(buttons, text="Edit this entry", command=edit, bg=GOLD, fg=NAVY, border=0, padx=14, pady=6,
                      font=("Segoe UI", 9, "bold")).pack(side="left", padx=4)
            tree.bind("<Double-1>", edit)
            window.bind("<Return>", edit)
        window.bind("<Escape>", lambda _e: window.destroy())
        window.focus_set()
        return window

    # ------------------------------------------------------------ open an entry in the screen where it can be edited (2.9.47)
    def go_to_main_tab(self, page):
        """Show a main tab even when it is outside the visible group of tabs."""
        page = self.main_tab_container(page) if hasattr(self, "main_tab_container") else page
        try: self.select_main_tab(page)
        except tk.TclError:
            index = self.main_tab_pages.index(page); self.show_tab_window(max(0, index - 2), index); self.highlight_main_tab()

    def open_entry_source(self, first, return_state=None):
        """Open the document behind a journal entry where it can be changed. With return_state (a trial balance /
        statement), Escape on that screen comes back to the same report tab, refreshed."""
        source, source_id, entry_id = first.get("source_type"), first.get("source_id"), first.get("entry_id")
        self._report_return = return_state
        self._opening_step = "finding the document"
        try:
            if source in ("invoice", "invoice_payment", "journal_voucher") and source_id:
                self._opening_step = "reading the invoice list"
                invoice = next((r for r in self.client.invoices() if r["id"] == source_id), None)
                if invoice:
                    if invoice["kind"] == "sale" and invoice.get("source_file") == "Sales Invoice" and hasattr(self, "sales_tab"):
                        self.go_to_main_tab(self.sales_tab); self.load_sales_customer_list()
                        key = next((k for k, r in getattr(self, "sales_open_map", {}).items() if r["id"] == source_id), None)
                        if key: self.sales_open_choice.set(key); self.open_sales_invoice(); return True
                    if invoice["kind"] != "sale" and hasattr(self, "purchases_tab"):
                        self._opening_step = "opening the Purchases screen"
                        self.go_to_main_tab(self.purchases_tab); self.load_purchases(); f = getattr(self, "purchase_form", {})
                        key = next((k for k, i in f.get("find_map", {}).items() if i == source_id), None)
                        self._opening_step = f"loading purchase {invoice.get('invoice_number')}"
                        if key: f["find"].set(key); self.purchase_found(); return True
                    # Uploaded data (imported / manual rows): the invoice edit window.
                    self._opening_step = "opening Uploaded Data"
                    self.go_to_main_tab(self.invoices_tab); self.load_invoices()
                    from desktop_common import finish_fill
                    finish_fill(self.invoice_tree)
                    if self.invoice_tree.exists(str(source_id)):
                        self.invoice_tree.selection_set(str(source_id)); self.invoice_tree.see(str(source_id)); self.edit_selected_invoice(); return True
            if source == "journal_voucher" or (source in (None, "", "manual") and entry_id):
                self.go_to_main_tab(self.manual_tab); self.open_voucher(entry_id); return True
            if source == "payment" and hasattr(self, "transactions_tab"):
                self.go_to_main_tab(self.transactions_tab); self.load_transactions()
                for form in getattr(self, "payment_forms", {}).values():
                    if str(source_id) in form.get("rows", {}): form["tree"].selection_set(str(source_id)); self.edit_payment(form); return True
            if source == "expense" and hasattr(self, "purchases_tab"):
                self.go_to_main_tab(self.purchases_tab); self.load_expenses(); self.expense_form["tree"].selection_set(str(source_id)); self.edit_expense(); return True
            if source == "payroll" and hasattr(self, "payroll_tab"):
                self.go_to_main_tab(self.payroll_tab)
                messagebox.showinfo("Transaction", "Payroll entries come from the payroll: saved payroll is changed by a new payroll or a journal voucher."); return True
            self._report_return = None
            messagebox.showinfo("Transaction", "This entry is made automatically (opening, closing, depreciation or stock variation) and has no editing screen. Correct it with a Journal Voucher.")
        except Exception as exc:
            self._report_return = None
            logging.getLogger("saber.desktop").exception("Opening entry %s failed while %s", first.get("entry_number"), self._opening_step)
            messagebox.showerror("Transaction", f"{exc}\n\nStep: {self._opening_step} ({first.get('entry_number')}).")
        return False

    def edit_journal_selection(self, _event=None):
        """General Journal: open the selected entry in its editing screen."""
        selected = self.journal_tree.selection()
        if not selected: return messagebox.showwarning("General Journal", "Select a line of the entry you want to edit")
        from desktop_document_pane import without_clip
        number = without_clip(self.journal_tree.item(selected[0], "values")[0])
        year = self.__dict__.get("_journal_loaded_year")
        if year is not None and year != int(self.current_fiscal_year):
            return self.open_transaction(number, view_year=year)
        try: rows = [r for r in self.client.journal(entry_number=number) if r["entry_number"] == number]
        except Exception as exc: return messagebox.showerror("General Journal", str(exc))
        if not rows: return messagebox.showinfo("General Journal", f"{number} was not found")
        return self.open_entry_source(rows[0])

    # ------------------------------------------------------------ Escape in the trial balance / statement (2.9.47)
    def report_escape(self, state):
        """Step back one level without closing anything: a statement opened from a line goes back to the line's
        report, a report goes back to Options. The open tabs (the layout) stay as they are."""
        if not state: return "break"
        notebook = state["notebook"]; current = notebook.select()
        if not current or current == str(state["options_page"]): return "break"
        parent = state.get("parents", {}).get(current)
        notebook.select(parent if parent in notebook.tabs() else state["options_page"])
        return "break"

    def return_to_report(self):
        """Escape on an editing screen opened from a report: back to that report tab, refreshed."""
        state = getattr(self, "_report_return", None); self._report_return = None
        if not state: return None
        tab = self.statement_tab if state.get("statement") else self.trial_tab
        self.go_to_main_tab(self.account_reports_tab)
        try: tab.master.select(tab)
        except (tk.TclError, AttributeError): pass
        if state.get("result") is not None: self.run_balance_report(state, refresh=True)
        return "break"

    def balance_party_search(self, v):
        from desktop import row_matches_search
        typed = v["party"].get().strip(); names = list(v.get("_party_map", {}))
        v["party_box"]["values"] = [n for n in names if row_matches_search((n,), typed)] if typed else names

    def balance_party_chosen(self, v):
        party = v.get("_party_map", {}).get(v["party"].get())
        if party and party.get("account_number"):
            code=party["account_number"]
            v["account_from"].set(code); v["account_to"].set(code)
            if "_auto_account_to" in v: v["_auto_account_to"]=code

    def balance_options(self, state):
        v, flags = state["vars"], state["flags"]
        options = {name: var.get() for name, var in flags.items()}
        if options.pop("include_zero"): options["non_zero_only"] = False
        options.update(account_from=v["account_from"].get().split(" - ", 1)[0].strip(), account_to=v["account_to"].get().split(" - ", 1)[0].strip(),
                       date_from=v["date_from"].get().strip(), date_to=v["date_to"].get().strip(), print_date=v["print_date"].get().strip(),
                       first_column=v["first_column"].get(), second_column=v["second_column"].get(), summary_digits=v["summary_digits"].get(),
                       currencies=[code for code, var in state["currencies"].items() if var.get()], statement=state["statement"],
                       posting_status={"Saved only": "posted", "Saved + Not saved": "all", "Not saved only": "review"}[v["posting"].get()],
                       departments=[self.dimension_code(x) for x in chosen_values(v["department"].get())],
                       projects=[self.dimension_code(x) for x in chosen_values(v["project"].get())])
        if len(options["currencies"]) == len(state["currencies"]): options["currencies"] = []
        view_year = v["view_year"].get() if "view_year" in v else ""
        current = str(getattr(self, "current_fiscal_year", "") or "")
        options["view_year"] = view_year if view_year and view_year != current else ""  # 2.9.109: another year, read only
        if options["view_year"]: options["filter_text"] = (options.get("filter_text", "") + f"   Fiscal year {view_year} (read only)").strip()
        if options.get("tax_basis"):  # 2.9.112: said on the report, so it is never mistaken for the accounting P&L
            options["profit_loss_only"] = True
            basis = "   TAX BASIS - without expenses not deductible for income tax (no official invoice) | على الأساس الضريبي"
            options["filter_text"] = (options.get("filter_text", "") + basis).strip()
        branches = chosen_values(v["branch"].get())
        if branches:  # 2.9.62: one or several branches ticked
            historical = v.get("_historical_choices")
            try: known = {row["name"]: row["id"] for row in (historical["branches"] if historical else self.client.branches())}
            except Exception: known = {}
            options["branch_ids"] = [known[name] for name in branches if name in known]
        shown = [f"{label}: {', '.join(values)}" for label, values in (("Branch", branches), ("Department", options["departments"]), ("Project", options["projects"])) if values]
        if shown: options["filter_text"] = "   ".join(filter(None, [options.get("filter_text"), *shown]))
        for key in ("date_from", "date_to", "print_date"):
            if options[key]:
                try: datetime.strptime(options[key], "%d-%m-%Y")
                except ValueError: raise ValueError(f"{key.replace('_', ' ').title()} must be DD-MM-YYYY")
        return options

    def branch_multi_selector(self, parent, variable, filters=None):
        """2.9.62: tick one or several branches (empty = all)."""
        def names():
            historical = (filters or {}).get("_historical_choices")
            try: return [row["name"] for row in (historical["branches"] if historical else self.client.branches())] if self.client else []
            except Exception: return []
        if variable.get() in ("", "All Branches"): variable.set("All")
        def reload(box): box["values"] = names()
        return MultiSelect(parent, variable, names(), width=16, title="Branch", before_open=reload, bg=LIGHT)

    def run_balance_report(self, state, refresh=False, *, options=None):
        current = state["notebook"].select()
        existing = state["tabs"].get(current) if refresh else None
        try:
            if options is None:
                options = existing[0]["_options"] if existing else self.balance_options(state)
            if state["statement"] and not options["account_from"]:
                raise ValueError("Choose a customer / supplier (or an account range) first")
            result = self.client.account_report(options)
        except (RuntimeError, OSError, ValueError, KeyError, TypeError) as exc:
            return messagebox.showerror("Statement of Account" if state["statement"] else "Trial Balance", str(exc))
        year = int(options.get("view_year") or self.current_fiscal_year)
        result.update(_year=year, _options=options)
        if existing:
            viewer = existing[1]
        else:
            first, last = options["account_from"], options["account_to"]
            party = state["vars"]["party"].get().split(" | ")[0] if first == last else ""
            name = party or (first if first == last and first else f"{first or 'first'} - {last or 'last'}")
            title = "Statement" if state["statement"] or options.get("detailed") else "TB"
            frame, viewer = self.new_result_tab(state, f"{title} {year} {name}")
            current = str(frame)
        state["result"], state["viewer"] = result, viewer
        state["tabs"][current] = (result, viewer)
        from report_export import classic_trial_columns, tidy_sections
        sections = result["sections"]
        classic = sections and all(section.get("classic_trial") for section in sections)
        widths = TRIAL_VIEW_WIDTHS if classic else BALANCE_VIEW_WIDTHS
        if classic:
            sections = [classic_trial_columns(section, currency_labels=True) for section in sections]
        texts = max((int(section.get("print_text_columns") or 0) for section in sections), default=0)
        for index, width in enumerate(widths):
            viewer.column(f"c{index}", width=width, anchor="e" if texts and index >= texts else "w")
        viewer._saber_own_fit = lambda *fonts: report_column_widths(viewer, tidy_sections(sections), *fonts)
        self.show_sections(viewer, sections, report_heading_cells)
        refit_columns(viewer)
        self.fit_report_notebooks()
        if getattr(viewer, "_info", None):
            from arabic_ui import active, translate
            access = translate("Read-only") if active() else "Read-only"
            historical = f"  |  {year} {access}" if options.get("view_year") else ""
            viewer._info.config(text=f"{result['title']}  |  {result['account_count']} account(s)  |  {result['meta'][2]}{historical}")
        state["info"].config(text=f"{result['title']}  |  {result['account_count']} account(s)  |  " + "   ".join(result["meta"][1:3]), fg=NAVY)

    def export_balance_report(self, state, format_name):
        if not state.get("result"): self.run_balance_report(state)
        result = state.get("result")
        if not result: return
        name = ("Statement_" + (state["vars"]["party"].get() or state["vars"]["account_from"].get())) if state["statement"] else "Trial_Balance"
        self.output_sections(result["title"], result["meta"], result["sections"], name.replace(" ", "_")[:60], format_name)

    # ------------------------------------------------------------ everything not posted yet, in one place
    UNPOSTED_COLUMNS = (("type", "Type", 130, "w"), ("number", "Number", 130, "w"), ("date", "Date", 85, "center"), ("description", "Description", 260, "w"),
                        ("currency", "Curr", 50, "center"), ("amount", "Amount", 120, "e"), ("status", "Status", 170, "w"),
                        ("reason", "Reason", 130, "w"), ("prepared_by", "Prepared by", 100, "w"))
    UNPOSTED_TYPES = {"journal_voucher": "Journal Voucher", "invoice": "Invoice", "payment": "Payment / Receipt", "expense": "Expense", "payroll": "Payroll",
                      "opening": "Opening voucher", "year_close": "Year closing", "stock": "Inventory"}

    def build_unposted(self):
        page = self.unposted_tab; self.unposted_rows = {}
        self.fit_report_notebooks()
        bar = tk.Frame(page, bg=LIGHT); bar.pack(fill="x", padx=10, pady=(8, 2))
        self.action_button(bar, "Refresh", self.load_unposted).pack(side="left", padx=2)
        tk.Button(bar, text="Open", command=self.open_unposted, bg=GOLD, fg=NAVY, border=0, padx=16, pady=5, font=("Segoe UI", 9, "bold")).pack(side="left", padx=2)
        tk.Button(bar, text="Delete", command=self.delete_unposted, bg=RED, fg="white", border=0, padx=12, pady=5).pack(side="left", padx=2)
        for text, fmt in (("Print", "print"), ("Excel", "xlsx"), ("PDF", "pdf")):
            self.action_button(bar, text, lambda f=fmt: self.export_unposted(f)).pack(side="left", padx=2)
        flow_toolbars(bar)
        self.unposted_info = tk.Label(page, text="", bg=LIGHT, fg=NAVY, anchor="w", font=("Segoe UI", 9, "bold")); self.unposted_info.pack(fill="x", padx=12, pady=4)
        frame = tk.Frame(page, bg=LIGHT); frame.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        tree = self.unposted_tree = ttk.Treeview(frame, columns=[c[0] for c in self.UNPOSTED_COLUMNS], show="headings", height=12)
        for key, label, width, anchor in self.UNPOSTED_COLUMNS: tree.heading(key, text=label); tree.column(key, width=width, anchor=anchor)
        yscroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview); xscroll = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
        tree.grid(row=0, column=0, sticky="nsew"); yscroll.grid(row=0, column=1, sticky="ns"); xscroll.grid(row=1, column=0, sticky="ew")
        frame.grid_rowconfigure(0, weight=1); frame.grid_columnconfigure(0, weight=1)
        frame.configure(width=700, height=360); frame.grid_propagate(False)
        tree.bind("<Double-1>", lambda event: self.open_unposted() if tree.identify_row(event.y) else None); tree.bind("<Return>", lambda _e: self.open_unposted())
        page.bind("<Map>", lambda event: self.load_unposted() if event.widget is page else None, add="+")  # always current when it is shown

    def load_unposted(self):
        try: rows = self.client.unposted_entries()
        except (RuntimeError, OSError, ValueError, KeyError) as exc:
            self.unposted_info.config(text=str(exc), fg=RED); return
        self.unposted_tree.delete(*self.unposted_tree.get_children()); self.unposted_rows = {}; totals = {}
        for row in rows:
            iid = self.unposted_tree.insert("", "end", values=self.unposted_values(row)); self.unposted_rows[iid] = row
            totals[row["currency"]] = totals.get(row["currency"], Decimal(0)) + Decimal(str(row["amount"]))
        self.unposted_info.config(fg=RED if rows else NAVY, text="Everything is saved." if not rows else
            f"{len(rows)} not saved - in no trial balance, statement or VAT return:   " + "   ".join(f"{value:,.2f} {code}" for code, value in sorted(totals.items())))

    def unposted_values(self, row):
        kind = self.UNPOSTED_TYPES.get(row["source_type"], str(row["source_type"] or "Entry").replace("_", " ").title())
        return (kind, row["number"], row["date"], row["description"], row["currency"], f'{row["amount"]:,.2f}', row["status"], row["reason"], row["prepared_by"])

    def open_unposted(self):
        selected = self.unposted_tree.selection()
        if not selected: return messagebox.showwarning("Not Saved Entries", "Select an entry first")
        row = self.unposted_rows.get(selected[0])
        if row["source_type"] == "payroll" and hasattr(self, "payroll_tab"): return self.go_to_main_tab(self.payroll_tab)
        self.open_entry_source({**row, "entry_number": row["number"]})

    def delete_unposted(self):
        selected = self.unposted_tree.selection()
        if not selected: return messagebox.showwarning("Not Saved Entries", "Select an entry first")
        row = self.unposted_rows[selected[0]]; admin = (self.current_user or {}).get("role") == "admin"
        if row["source_type"] not in (DELETABLE if admin else ("journal_voucher",)):
            return messagebox.showinfo("Not Saved Entries", "Open this document and delete it on its own screen.")
        if not messagebox.askyesno("Not Saved Entries", f"Delete {row['number']}   {row['date']}   {row['amount']:,.2f} {row['currency']} ?\nA copy stays in the audit log."): return
        try: delete_entry(self, row) if admin else delete_voucher(self, row["entry_id"])
        except Exception as exc: return messagebox.showerror("Not Saved Entries", str(exc))
        self.load_unposted(); self.load_manual_vouchers(); self.load_journal()

    def show_unposted(self):
        self.go_to_main_tab(self.account_reports_tab)
        self.unposted_tab.master.select(self.unposted_tab)

    def export_unposted(self, format_name):
        self.load_unposted()
        rows = [list(self.unposted_values(row)[:5]) + [row["amount"], row["status"], row["reason"], row["prepared_by"]] for row in self.unposted_rows.values()]
        if not rows: return messagebox.showinfo("Not Saved Entries", "Everything is saved.")
        company = (getattr(self, "current_company", None) or {}).get("name", "")
        self.output_sections("Not Saved Entries", [f"Company: {company}", f"Fiscal year: {self.current_fiscal_year}   Printed: {datetime.now():%d-%m-%Y}"],
                             [{"heading": "Entries not saved", "headers": [c[1] for c in self.UNPOSTED_COLUMNS], "rows": rows, "total_rows": []}],
                             f"Unposted_{self.current_fiscal_year}", format_name)

    # ---- tabs
    def build_trial(self):
        self.trial_state = self.build_balance_panel(self.trial_tab, statement=False)
        self.bind_report_escape()
        self.trial_rows = []

    def load_trial(self):
        state = getattr(self, "trial_state", None)
        if state and state.get("result") and state["notebook"].winfo_exists(): self.run_balance_report(state, refresh=True)

    def build_statement(self):
        self.statement_state = self.build_balance_panel(self.statement_tab, statement=True)
        self.load_statement_parties()
        self.bind_report_escape()

    def bind_report_escape(self):
        if not getattr(self,"_statement_escape_bound",False):
            self.bind("<Escape>",self.statement_escape,add="+")
            self._statement_escape_bound=True

    def statement_escape(self,event):
        """Escape: inside the trial balance / statement, step back one level (layout kept); on a screen opened
        from a report line, go back to that report."""
        for state_name, tab_name in (("statement_state","statement_tab"),("trial_state","trial_tab")):
            tab=getattr(self,tab_name,None); widget=event.widget
            while widget is not None and tab is not None:
                if widget is tab: return self.report_escape(getattr(self,state_name,None))
                widget=getattr(widget,"master",None)
        if getattr(self,"_report_return",None): return self.return_to_report()
        return None

    def load_statement_parties(self):
        state = getattr(self, "statement_state", None)
        if not state: return
        filters = state["vars"]
        historical = filters.get("_historical_choices")
        try: parties = historical["parties"] if historical else self.client.parties()
        except RuntimeError: parties = []
        if not historical:
            self.party_rows = parties
        self.set_statement_parties(filters, parties)

    @staticmethod
    def set_statement_parties(filters, parties):
        filters["_party_map"] = {f'{p["name"]} | {p.get("account_number") or ""} | {p["kind"]}': p for p in parties}
        filters["party_box"]["values"] = list(filters["_party_map"])

    def refresh_statement_parties(self): self.load_statement_parties()

    def load_statement(self):
        state = getattr(self, "statement_state", None)
        if state and state.get("result") and state["notebook"].winfo_exists(): self.run_balance_report(state, refresh=True)
