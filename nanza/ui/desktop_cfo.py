"""2.9.151: Financial Reports for the management - CFO Summary, Top Clients & Suppliers, Budget Performance, Cash Flow
Statement, 12-Month Forecast - and the Financial Statements on a page of their own. Each report is ready when its tab is
opened, follows the entries saved meanwhile, and goes to Excel, PDF or the printer."""
from __future__ import annotations

import json
import logging
import threading
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk

from desktop_common import main_currency

NAVY, GOLD, LIGHT, MUTED = "#0A1931", "#D4A017", "#F4F7FA", "#5f6b76"
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
FORECASTS = {"Months left = the budget": "budget", "Months left = average of the actual months": "average"}
PARTIES = {"Clients and suppliers": "both", "Clients only": "clients", "Suppliers only": "suppliers"}
log = logging.getLogger("saber")


def shown_text(line):
    import arabic_ui
    return arabic_ui.translate(str(line)) if arabic_ui.active() else str(line).replace("Company: -   ", "")


class CfoReportsMixin:
    @staticmethod
    def _cfo_bar(page):
        card = tk.Frame(page, bg="white", highlightbackground="#D7DEE8", highlightthickness=1); card.pack(fill="x", padx=10, pady=(8, 4))
        bar = tk.Frame(card, bg="white"); bar.pack(fill="x", padx=9, pady=5); return bar

    # ------------------------------------------------------------ one frame for the five reports
    def _cfo_page(self, nested, key, title, help_text):
        page = tk.Frame(nested, bg=LIGHT); nested.add(page, text=title)
        bar = self._cfo_bar(page)
        state = self.__dict__.setdefault("cfo", {})[key] = {"page": page, "bar": bar, "title": title, "help": help_text, "vars": {}, "result": None, "stale": True, "run": 0}
        return page, state

    def _cfo_field(self, state, key, label, value, values=None, width=8, date=False):
        variable = state["vars"][key] = tk.StringVar(value=str(value)); bar = state["bar"]
        tk.Label(bar, text=label, bg="white", fg=NAVY).pack(side="left")
        if values is not None:
            box = ttk.Combobox(bar, textvariable=variable, values=list(values), state="readonly", width=width); box.bind("<<ComboboxSelected>>", lambda _e: self.show_cfo_report(state["key"]))
        elif date: box = self.date_entry(bar, variable, width)
        else: box = tk.Entry(bar, textvariable=variable, width=width); box.bind("<Return>", lambda _e: self.show_cfo_report(state["key"]))
        box.pack(side="left", padx=(4, 12))
        return variable

    def _cfo_finish(self, key, charts=True, widths=None, viewer=True, extra=()):
        state = self.cfo[key]; bar = state["bar"]
        tk.Button(bar, text="Show", command=lambda: self.show_cfo_report(key), bg=GOLD, fg=NAVY, border=0, padx=20, pady=6, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 4))
        for label, mode in (("Excel", "xlsx"), ("PDF", "pdf"), ("Print", "print")):
            self.action_button(bar, label, lambda m=mode: self.export_cfo_report(key, m)).pack(side="left", padx=2)
        for label, command in extra: self.action_button(bar, label, command).pack(side="left", padx=2)
        if charts: self.action_button(bar, "Charts", lambda: self.cfo_charts(key)).pack(side="left", padx=2)
        state["info"] = tk.Label(state["page"], text=state["help"], bg=LIGHT, fg=MUTED, anchor="w", justify="left"); state["info"].pack(fill="x", padx=12)
        state["info"].bind("<Configure>", lambda event: event.widget.configure(wraplength=max(200, event.width - 8)))
        state["viewer"] = self.report_viewer(state["page"], widths, book=True) if viewer else None
        from desktop_common import flow_toolbars
        flow_toolbars(bar)

    def _cfo_period(self, state, currency=True):
        year = int(getattr(self, "current_fiscal_year", datetime.now().year)); now = datetime.now()
        month = 12 if year < now.year else max(1, now.month - 1)
        self._cfo_field(state, "year", "Year", year, [str(y) for y in range(year - 4, year + 2)], 6)
        self._cfo_field(state, "month", "Up to", MONTHS[month - 1], MONTHS, 5)
        if currency: self._cfo_field(state, "currency", "Currency", main_currency(self, 1), list(getattr(self, "currency_codes", None) or ["USD", "LBP"]), 6)

    # ------------------------------------------------------------ the pages
    def build_cfo_pages(self, nested):
        self.cfo = {}; year = int(getattr(self, "current_fiscal_year", datetime.now().year))
        _page, s = self._cfo_page(nested, "summary", "CFO Summary",
            "The state of the company on one page: what needs attention, results against the budget, cash, main clients and suppliers."); s["key"] = "summary"
        self._cfo_period(s); self._cfo_field(s, "minimum_cash", "Minimum cash", "0", width=11); self._cfo_finish("summary", charts=False, viewer=False)
        s["board"] = tk.Frame(s["page"], bg=LIGHT); s["board"].pack(fill="both", expand=True, padx=10, pady=(4, 8))
        _page, s = self._cfo_page(nested, "top_parties", "Top Clients & Suppliers", "HT + VAT = Total of every client and supplier, in USD and in LBP."); s["key"] = "top_parties"
        self._cfo_field(s, "date_from", "From", f"01-01-{year}", width=11, date=True); self._cfo_field(s, "date_to", "To", f"31-12-{year}", width=11, date=True)
        self._cfo_field(s, "show", "Show", "Clients and suppliers", PARTIES, 21); self._cfo_field(s, "top", "Top", "10", [str(n) for n in (5, 10, 20, 50, 100)], 5); self._cfo_finish("top_parties")
        _page, s = self._cfo_page(nested, "budget", "Budget Performance", "The month, the year to date and the full-year forecast against the saved budget."); s["key"] = "budget"
        self._cfo_period(s); self._cfo_field(s, "forecast", "Forecast", next(iter(FORECASTS)), FORECASTS, 38); self._cfo_finish("budget")
        _page, s = self._cfo_page(nested, "cash_flow", "Cash Flow Statement",
            "Where the cash of every month came from and where it went; the closing cash is the ledger balance."); s["key"] = "cash_flow"
        self._cfo_period(s); self._cfo_finish("cash_flow")
        self._build_forecast_page(nested)

    def _build_forecast_page(self, nested):
        from desktop_brains import EditableSheet
        page, s = self._cfo_page(nested, "forecast", "12-Month Forecast",
            "Profit and cash of the next 12 months, from the budget or from the last 12 months, with three scenarios."); s["key"] = "forecast"
        self._cfo_period(s)
        for key, label, value in (("revenue_pct", "Revenue %", "0"), ("cost_pct", "Costs %", "0"), ("spread", "Scenario \u00b1 %", "10"),
            ("tax", "Income tax %", "17")): self._cfo_field(s, key, label, value, width=5)
        self._cfo_field(s, "minimum_cash", "Minimum cash", "0", width=11)
        plan = tk.LabelFrame(page, text="Planned payments and loans - double-click a month", bg=LIGHT, padx=2, pady=0)
        def fold():
            if plan.winfo_manager(): plan.pack_forget()
            else: plan.pack(fill="x", padx=10, pady=(0, 2), before=s["info"])
        s["fold"] = fold
        columns = [("name", "Item", 250, "w")] + [(f"m{i}", "", 78, "e") for i in range(1, 13)]
        s["sheet"] = EditableSheet(self, plan, columns, [c[0] for c in columns[1:]], self._forecast_plan_changed, height=3)
        self._cfo_finish("forecast", extra=[("Planned payments", fold)]); self._load_forecast_plan(); self._forecast_months()

    # ------------------------------------------------------------ planned cash items (kept per company on this computer)
    def _forecast_file(self):
        import app_runtime
        return app_runtime.data_dir() / "forecast_plan.json"

    def _forecast_plan(self):
        try: value = json.loads(self._forecast_file().read_text(encoding="utf-8")).get(self._projection_key())
        except (OSError, UnicodeError, ValueError, AttributeError): value = None
        return value if isinstance(value, dict) else {}

    def _forecast_targets(self):
        values = self.cfo["forecast"]["vars"]; index = int(values["year"].get()) * 12 + MONTHS.index(values["month"].get())
        return [((index + i) // 12, (index + i) % 12 + 1) for i in range(1, 13)]

    def _forecast_months(self):
        sheet = self.cfo["forecast"]["sheet"]
        for i, (year, month) in enumerate(self._forecast_targets(), 1): sheet.tree.heading(f"m{i}", text=f"{MONTHS[month - 1]} {year % 100:02d}")

    def _load_forecast_plan(self):
        """{"currency", item: {"2027-03": amount}}: an amount stays with its month when the forecast moves on."""
        from cfo_reports import PLAN_ROWS
        sheet = self.cfo["forecast"]["sheet"]; plan = self._forecast_plan(); sheet.clear()
        if plan.get("currency"): self.cfo["forecast"]["vars"]["currency"].set(plan["currency"])
        for key, label in PLAN_ROWS:
            row = {"key": key, "name": label}
            for i, (year, month) in enumerate(self._forecast_targets(), 1): row[f"m{i}"] = (plan.get(key) or {}).get(f"{year}-{month:02d}") or 0.0
            sheet.insert(self._forecast_row(row))

    @staticmethod
    def _forecast_row(row):
        row["_display"] = {f"m{i}": f"{float(row.get(f'm{i}') or 0):,.2f}".removesuffix(".00") if row.get(f"m{i}") else "" for i in range(1, 13)}
        return row

    def _forecast_plan_changed(self, iid, key, text):
        sheet = self.cfo["forecast"]["sheet"]; row = sheet.rows[iid]
        try: value = float(str(text).replace(",", "") or 0)
        except ValueError: messagebox.showwarning("12-Month Forecast", "Enter an amount"); return False
        if value < 0 and row["key"] != "financing": messagebox.showwarning("12-Month Forecast", "Enter what will be paid as a positive amount"); return False
        row[key] = value; self._forecast_row(row)
        try: stored = json.loads(self._forecast_file().read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError): stored = {}
        plan = self._forecast_plan(); plan["currency"] = self.cfo["forecast"]["vars"]["currency"].get()
        targets = self._forecast_targets()
        for item in sheet.ordered():
            months = plan.setdefault(item["key"], {})
            for i, (year, month) in enumerate(targets, 1):
                if item.get(f"m{i}"): months[f"{year}-{month:02d}"] = item[f"m{i}"]
                else: months.pop(f"{year}-{month:02d}", None)
        stored[self._projection_key()] = plan
        try: self._forecast_file().write_text(json.dumps(stored, indent=1), encoding="utf-8")
        except OSError as exc: messagebox.showerror("12-Month Forecast", f"The plan could not be saved: {exc}")
        self.after(80, lambda: self.show_cfo_report("forecast"))

    # ------------------------------------------------------------ show, export
    def cfo_options(self, key):
        options = {name: variable.get().strip() for name, variable in self.cfo[key]["vars"].items()}
        if "month" in options: options["month"] = MONTHS.index(options["month"]) + 1; options["year"] = int(options["year"])
        if "forecast" in options: options["forecast"] = FORECASTS.get(options["forecast"], "budget")
        if "show" in options: options["show"] = PARTIES.get(options["show"], "both")
        if key == "summary": options["plan"] = self._plan_values(options["currency"])
        if key == "forecast":
            self._forecast_months()
            if options["currency"] != (self._forecast_plan().get("currency") or options["currency"]):
                messagebox.showinfo("12-Month Forecast", f"The planned payments are in {self._forecast_plan()['currency']}; they are left out of the forecast in {options['currency']}.")
            options["plan"] = self._plan_values(options["currency"])
        return options

    def _plan_values(self, currency):
        plan = self._forecast_plan()
        if plan.get("currency") != currency: return {}
        try: targets = self._forecast_targets()
        except ValueError: return {}
        return {key: [float((plan.get(key) or {}).get(f"{y}-{m:02d}") or 0) for y, m in targets] for key in ("investments", "taxes", "financing")}

    def show_cfo_report(self, key, wait=False):
        """The report is calculated away from the screen; a newer request (another month, another currency) wins."""
        state = self.cfo[key]
        try: options = self.cfo_options(key)
        except ValueError as exc: return messagebox.showwarning(state["title"], str(exc))
        if key == "forecast": self._load_plan_for_shown_months()
        state["run"] += 1; run = state["run"]; state["stale"] = False; client = self.client; generation = self.__dict__.get("_page_generation"); answer = {}
        def fetch():
            try: answer["result"] = client.cfo_report(key, options)
            except (RuntimeError, OSError, ValueError, KeyError, TypeError) as exc: answer["error"] = str(exc)
        def apply():
            if run != state["run"] or generation != self.__dict__.get("_page_generation") or not state["page"].winfo_exists(): return
            if "error" in answer:
                state["result"] = None; state["info"].config(text=answer["error"], fg="#a32020")
                if state["viewer"] is None: self._show_summary({"sections": [], "tiles": []})
                else: state["viewer"].delete(*state["viewer"].get_children())
                return
            result = state["result"] = answer["result"]
            if state["viewer"] is None: self._show_summary(result)
            else: self.show_sections(state["viewer"], result["sections"])
            notes = result.get("screen_notes")
            if notes: text = "\n".join("   |   ".join(shown_text(part) for part in line.split("   |   ")) for line in notes)
            else: text = "   |   ".join(shown_text(line) for line in result["meta"][:3])
            state["info"].config(text=text, fg="#33475B" if notes else MUTED)
        if wait: fetch(); apply(); return state["result"]
        state["info"].config(text="Calculating...", fg=MUTED)
        thread = threading.Thread(target=fetch, name=f"cfo-{key}", daemon=True); thread.start()
        def poll():
            try:
                if not state["page"].winfo_exists(): return
                if thread.is_alive(): state["page"].after(40, poll)
                else: apply()
            except tk.TclError: pass  # the screen was closed
        state["page"].after(40, poll)

    def _show_summary(self, result):
        """The summary as a board: figures on top, the points of attention, then one card per table, two side by side."""
        from desktop_final import _fmt, fit_report_columns, in_screen_language, reading_tag
        board = self.cfo["summary"]["board"]
        for child in board.winfo_children(): child.destroy()
        for column in range(2): board.grid_columnconfigure(column, weight=1, uniform="cfo")
        tiles = tk.Frame(board, bg=LIGHT); tiles.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        for index, tile in enumerate(result.get("tiles", [])):
            tiles.grid_columnconfigure(index, weight=1, uniform="tile"); bad = tile.get("reading") == "Attention"
            box = tk.Frame(tiles, bg="white", highlightbackground="#D7DEE8", highlightthickness=1); box.grid(row=0, column=index, sticky="nsew", padx=(0 if index == 0 else 6, 0))
            tk.Frame(box, bg="#a32020" if bad else GOLD, height=3).pack(fill="x")
            tk.Label(box, text=tile["label"], bg="white", fg=MUTED, font=("Segoe UI", 9, "bold"), anchor="w").pack(fill="x", padx=10, pady=(6, 0))
            tk.Label(box, text=tile["value"], bg="white", fg="#a32020" if bad else NAVY, font=("Segoe UI", 15, "bold"), anchor="w").pack(fill="x", padx=10)
            tk.Label(box, text=tile.get("note") or " ", bg="white", fg=MUTED, font=("Segoe UI", 8), anchor="w").pack(fill="x", padx=10, pady=(0, 6))
        def card(title, row, column, span=1):
            box = tk.Frame(board, bg="white", highlightbackground="#D7DEE8", highlightthickness=1)
            box.grid(row=row, column=column, columnspan=span, sticky="nsew", padx=(0 if column == 0 else 3, 0 if column or span > 1 else 3), pady=3)
            tk.Label(box, text=title, bg="white", fg=NAVY, font=("Segoe UI", 10, "bold"), anchor="w").pack(fill="x", padx=10, pady=(6, 3)); return box
        sections = list(result["sections"])
        if sections:
            box = card(sections[0]["heading"], 1, 0, 2)
            for number, text in sections[0]["rows"]:
                line = tk.Frame(box, bg="white"); line.pack(fill="x", padx=10, pady=1)
                tk.Label(line, text="\u25cf" if number != "" else "\u2713", bg="white", fg="#a32020" if number != "" else "#287547").pack(side="left", anchor="n")
                words = tk.Label(line, text=text, bg="white", fg=NAVY, anchor="w", justify="left"); words.pack(side="left", fill="x", expand=True)
                words.bind("<Configure>", lambda event: event.widget.configure(wraplength=max(200, event.width - 8)))
            tk.Frame(box, bg="white", height=6).pack()
        for index, section in enumerate(sections[1:]):
            box = card(section["heading"], 2 + index // 2, index % 2); count = len(section["headers"])
            tree = ttk.Treeview(box, columns=[f"c{i}" for i in range(20)], displaycolumns=[f"c{i}" for i in range(count)], show="headings", height=max(1, len(section["rows"])), selectmode="none")
            tree.tag_configure("total", background="#e8edf2", font=("Segoe UI", 9, "bold")); tree.tag_configure("bad", foreground="#a32020"); tree.tag_configure("good", foreground="#287547")
            fit_report_columns(tree, [{**in_screen_language(section), "heading": ""}], _fmt); tree.pack(fill="x", padx=8, pady=(0, 8))
            for i, header in enumerate(section["headers"]):
                tree.heading(f"c{i}", text=header, anchor=str(tree.column(f"c{i}", "anchor"))); tree.column(f"c{i}", stretch=i == 0, minwidth=130 if i == 0 else int(tree.column(f"c{i}", "width")))
            totals = set(section.get("total_rows") or [])
            for i, (row, shown) in enumerate(zip(section["rows"], in_screen_language(section)["rows"])):
                tree.insert("", "end", values=[_fmt(v) for v in shown], tags=(("total",) if i in totals else ()) + reading_tag([_fmt(v) for v in row]))
        self.reports_tab.after_idle(lambda: self.reports_tab.event_generate("<Configure>") if self.reports_tab.winfo_exists() else None)

    def _load_plan_for_shown_months(self):
        shown = self.cfo["forecast"].get("months"); targets = self._forecast_targets()
        if shown not in (None, targets):
            currency = self.cfo["forecast"]["vars"]["currency"].get(); self._load_forecast_plan(); self.cfo["forecast"]["vars"]["currency"].set(currency)
        self.cfo["forecast"]["months"] = targets

    def cfo_page_shown(self, page):
        """A report tab was opened: calculated the first time, and again after a save."""
        for key, state in self.__dict__.get("cfo", {}).items():
            if str(state["page"]) == str(page) and state["stale"]: self.show_cfo_report(key)

    def refresh_cfo_reports(self):
        """After a save, an edit or a delete: the open report now, the others when their tab is opened."""
        for state in self.__dict__.get("cfo", {}).values(): state["stale"] = True
        notebook = self.__dict__.get("financial_notebook")
        if notebook is not None: self.cfo_page_shown(notebook.select())

    def export_cfo_report(self, key, mode):
        result = self.show_cfo_report(key, wait=True)
        if not result: return
        # The figures come first on paper; the charts have their own button
        sections = [{key: value for key, value in section.items() if key != "chart"} for section in result["sections"]]
        self.output_sections(result["title"], result["meta"], sections, result["title"].replace(" ", "_").replace("-", ""), mode)

    def cfo_charts(self, key):
        result = self.cfo[key]["result"] or self.show_cfo_report(key, wait=True)
        charts = [(s["chart"]["title"], s["chart"]) for s in (result or {}).get("sections", []) if s.get("chart") and s["chart"]["categories"]]
        if not charts: return messagebox.showinfo(self.cfo[key]["title"], "Nothing to draw in this report")
        from desktop_projection import show_3d_charts
        return show_3d_charts(self, charts, self.cfo[key]["title"])

    # ------------------------------------------------------------ the official financial statements, on their own page
    def build_financial_statements_page(self, nested):
        """Balance sheet, profit or loss, equity, cash flow, notes and auditor's report (they were behind Business Reports)."""
        page = tk.Frame(nested, bg=LIGHT); nested.add(page, text="Financial Statements"); self.financial_statements_page = page
        bar = self._cfo_bar(page)
        def label(text): tk.Label(bar, text=text, bg="white", fg=NAVY).pack(side="left")
        self.br_fs_report = tk.StringVar(value="Financial statements")
        label("Report"); ttk.Combobox(bar, textvariable=self.br_fs_report, values=["Financial statements", "Reconciliation checks"], state="readonly", width=21).pack(side="left", padx=(4, 12))
        # 2.9.69: two years, or a period with the same period one year before
        self.br_fs_mode = tk.StringVar(value="Years"); self.br_fs_compare = tk.BooleanVar(value=True)
        mode = ttk.Combobox(bar, textvariable=self.br_fs_mode, values=["Years", "Period (From - As of)"], state="readonly", width=19); mode.pack(side="left", padx=(0, 6))
        by_year = tk.Frame(bar, bg="white"); tk.Label(by_year, text="Years (2025 or 2025,2026)", bg="white", fg=NAVY).pack(side="left")
        tk.Entry(by_year, textvariable=self.br["years"], width=11).pack(side="left", padx=(4, 0)); by_year.pack(side="left", padx=(0, 12))
        by_dates = tk.Frame(bar, bg="white")
        for text, variable in (("From", self.br["from"]), ("As of", self.br["to"])):
            tk.Label(by_dates, text=text, bg="white", fg=NAVY).pack(side="left"); self.date_entry(by_dates, variable, 11).pack(side="left", padx=(4, 8))
        tk.Checkbutton(by_dates, text="With the same period last year", variable=self.br_fs_compare, bg="white").pack(side="left"); by_dates.pack(side="left", padx=(0, 12))
        self.br_fs_language = tk.StringVar(value="English")  # 2.9.109: statements, notes and auditor's report in three languages
        label("Language"); ttk.Combobox(bar, textvariable=self.br_fs_language, values=["English", "Fran\u00e7ais", "\u0627\u0644\u0639\u0631\u0628\u064a\u0629"],
            state="readonly", width=9).pack(side="left", padx=(4, 12))
        self.br_fs_audit = tk.BooleanVar(value=True)  # 2.9.121: management accounts without the auditor's report
        tk.Checkbutton(bar, text="With the auditor's report", variable=self.br_fs_audit, bg="white").pack(side="left", padx=(0, 12))
        tk.Button(bar, text="Show", command=self.show_financial_statements, bg=GOLD, fg=NAVY, border=0, padx=20, pady=6, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 4))
        for text, fmt in (("Excel", "xlsx"), ("PDF", "pdf"), ("Print Preview", "preview"), ("Print", "print")):
            self.action_button(bar, text, lambda f=fmt: self.show_financial_statements(f)).pack(side="left", padx=2)
        self.action_button(bar, "Edit Notes / Audit / Mapping", self.edit_financial_report).pack(side="left", padx=(8, 2))
        self.fs_info = tk.Label(page, text="Choose the years and press Show.", bg=LIGHT, fg=MUTED, anchor="w", justify="left"); self.fs_info.pack(fill="x", padx=12)
        self.fs_info.bind("<Configure>", lambda event: event.widget.configure(wraplength=max(200, event.width - 8)))
        self.fs_viewer = self.report_viewer(page, [380, 70, 170, 170, 160], book=True); self.fs_viewer.bind("<Double-1>", lambda _e: self.view_business_report_row(viewer=self.fs_viewer))
        from desktop_common import flow_toolbars
        flow_toolbars(bar)
        def choose_mode(*_args):
            period = self.br_fs_mode.get().startswith("Period")
            for frame, hidden in ((by_year, period), (by_dates, not period)):
                frame._flow_hidden = hidden
                if hidden: frame.place_forget()
            bar._flow_schedule()
        mode.bind("<<ComboboxSelected>>", choose_mode); choose_mode()

    def show_financial_statements(self, mode=None):
        name = "Financial Statement Reconciliation" if self.br_fs_report.get().startswith("Reconciliation") else "Financial Statements + Audit + Notes"
        return self.export_business_report(mode, name) if mode else self.run_business_report(name)
