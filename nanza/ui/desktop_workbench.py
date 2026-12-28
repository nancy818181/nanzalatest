"""Responsive workbench: workers do I/O; only Tk's thread reads/writes widgets."""

from __future__ import annotations
import logging
import queue
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from datetime import date, datetime
from decimal import Decimal
from client import ApiClient
from desktop_common import NAVY, GOLD, LIGHT, flow_toolbar, flow_toolbars
from i18n import tr

LOG = logging.getLogger("nanza.workbench")


def frozen_client(source):
    """A running worker must not follow a mutable selection into another company."""
    client = ApiClient(source.base_url)
    client.token, client.company_id, client.fiscal_year = source.token, source.company_id, source.fiscal_year
    return client


def context_key(app):
    c = getattr(app, "client", None)
    return (c.base_url, c.token, c.company_id, c.fiscal_year) if c is not None else None


def async_call(owner, app, work, done, status=None):
    """Bounded one-worker queue per widget, replacing obsolete pending requests."""
    owner._wb_generation = getattr(owner, "_wb_generation", 0) + 1
    generation = owner._wb_generation
    key = context_key(app)
    if not hasattr(owner, "_wb_jobs"):
        owner._wb_jobs = queue.Queue(maxsize=1)
        owner._wb_results = queue.Queue()

        def worker():
            while True:
                job = owner._wb_jobs.get()
                if job is None:
                    return
                seq, scope, client, task, callback = job
                try:
                    result = task(client)
                    owner._wb_results.put((seq, scope, callback, result, None))
                except (OSError, RuntimeError, ValueError, TypeError, KeyError, ArithmeticError) as exc:
                    LOG.warning("Workbench operation failed", exc_info=True)
                    owner._wb_results.put((seq, scope, callback, None, str(exc)))
                finally:
                    client.close()

        owner._wb_thread = threading.Thread(target=worker, name="NanzaWorkbench", daemon=True)
        owner._wb_thread.start()

        def cleanup(event):
            if event.widget is not owner:
                return
            timer = getattr(owner, "_wb_poll_id", None)
            if timer:
                owner.after_cancel(timer)
            try:
                stale_job = owner._wb_jobs.get_nowait()
                if stale_job is not None:
                    stale_job[2].close()
            except queue.Empty:
                pass
            try:
                owner._wb_jobs.put_nowait(None)
            except queue.Full:
                pass

        owner.bind("<Destroy>", cleanup, add="+")

        def poll():
            if not owner.winfo_exists():
                return
            while True:
                try:
                    seq, scope, callback, value, error = owner._wb_results.get_nowait()
                except queue.Empty:
                    break
                if seq != owner._wb_generation or context_key(app) != scope:
                    continue
                if error:
                    if status is not None:
                        status.configure(text=error, fg="#a32032")
                    else:
                        messagebox.showerror("NANZA", error, parent=owner)
                else:
                    callback(value)
            owner._wb_poll_id = owner.after(60, poll)

        owner._wb_poll_id = owner.after(60, poll)
    job = (generation, key, frozen_client(app.client), work, done)
    try:
        stale = owner._wb_jobs.get_nowait()
        if stale is not None:
            stale[2].close()
    except queue.Empty:
        pass
    owner._wb_jobs.put_nowait(job)


def tooltip(widget, text):
    state = {"window": None, "timer": None}

    def leave(_event=None):
        if state["timer"]:
            widget.after_cancel(state["timer"])
            state["timer"] = None
        if state["window"]:
            state["window"].destroy()
            state["window"] = None

    def show():
        state["timer"] = None
        w = tk.Toplevel(widget)
        w.overrideredirect(True)
        w.geometry(f"+{widget.winfo_rootx()+10}+{widget.winfo_rooty()+widget.winfo_height()+4}")
        tk.Label(w, text=text, bg=NAVY, fg="white", padx=10, pady=6).pack()
        state["window"] = w

    widget.bind("<Enter>", lambda _e: state.update(timer=widget.after(500, show)), add="+")
    widget.bind("<Leave>", leave, add="+")
    widget.bind("<Destroy>", leave, add="+")


def button(parent, text, command, hint=""):
    b = tk.Button(
        parent,
        text=text,
        command=command,
        bg=NAVY,
        fg="white",
        activebackground=GOLD,
        activeforeground=NAVY,
        relief="flat",
        padx=12,
        pady=7,
        cursor="hand2",
    )
    b.pack(side="left", padx=4, pady=4)
    if hint:
        tooltip(b, hint)
    return b


def table(parent, headers):
    frame = tk.Frame(parent, bg="white")
    frame.pack(fill="both", expand=True, padx=10, pady=8)
    tree = ttk.Treeview(frame, columns=list(range(len(headers))), show="headings", height=12)
    for i, h in enumerate(headers):
        tree.heading(i, text=h)
        tree.column(i, width=125, minwidth=75)
    y = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    x = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
    tree.configure(yscrollcommand=y.set, xscrollcommand=x.set)
    tree.grid(row=0, column=0, sticky="nsew")
    y.grid(row=0, column=1, sticky="ns")
    x.grid(row=1, column=0, sticky="ew")
    frame.grid_rowconfigure(0, weight=1)
    frame.grid_columnconfigure(0, weight=1)

    def fit_columns(event):
        # Keep totals visible at laptop widths; horizontal scrolling remains for very narrow windows.
        width = max(60, (event.width - 20) // max(1, len(headers)))
        for column in tree["columns"]:
            tree.column(column, width=width, minwidth=60, stretch=True)

    frame.bind("<Configure>", fit_columns, add="+")
    return tree


def show_rows(tree, rows):
    tree.delete(*tree.get_children())
    for row in rows:
        tree.insert("", "end", values=[f"{v:,.2f}" if isinstance(v, Decimal) else v for v in row])


def write_export(path, title, headers, rows, extension, language, totals=(), note=""):
    from report_export import export_sections_excel, export_sections_pdf

    if extension == "xlsx":
        rows = [
            [
                (
                    "'" + value
                    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@"))
                    else value
                )
                for value in row
            ]
            for row in rows
        ]
    sections = [
        {"heading": title, "headers": headers, "rows": rows, "total_rows": list(totals), "report_language": language}
    ]
    writer = export_sections_excel if extension == "xlsx" else export_sections_pdf
    writer(path, title, [note] if note else [], sections)
    return path


def export_current(owner, title, headers, rows, extension="xlsx", totals=(), note=""):
    if not rows:
        return
    path = filedialog.asksaveasfilename(
        parent=owner, defaultextension="." + extension, filetypes=[(extension.upper(), "*." + extension)]
    )
    if not path:
        return
    app = getattr(owner, "app", None) or getattr(owner.master, "app", None)
    if app is None:
        raise RuntimeError("Export needs a selected application session")
    language = app.language.get()
    if language == "ar":
        import arabic_ui

        title = arabic_ui.translate(title)
        headers = [arabic_ui.translate(h) for h in headers]
    # Independent owner: changing filters does not cancel an explicitly requested export.
    job = tk.Frame(owner)
    owner._wb_export_done = False

    def completed(_result):
        owner._wb_export_done = True
        if hasattr(owner, "status"):
            owner.status.configure(text="تم حفظ الملف" if app.language.get()=='ar' else "Export saved", fg=NAVY)
        job.destroy()

    async_call(
        job,
        app,
        lambda _client: write_export(path, title, headers, rows, extension, language, totals, note),
        completed,
        getattr(owner, "status", None),
    )


class WorkbenchWindow(tk.Toplevel):
    def __init__(self, app, title):
        super().__init__(app)
        self.app, self.scope = app, context_key(app)
        self.title(title)
        self.configure(bg=LIGHT)
        self.geometry("1120x680")
        self.minsize(780, 500)
        self.status = tk.Label(
            self,
            text="",
            bg=LIGHT,
            fg=NAVY,
            anchor="e" if app.language.get() == "ar" else "w",
            wraplength=1000,
        )
        self.status.pack(side="bottom", fill="x", padx=12, pady=8)
        self.bind("<Control-w>", lambda _e: app.open_whatsapp_summary())
        self._wb_scope_id = self.after(300, self.check_scope)

    def check_scope(self):
        if context_key(self.app) != self.scope:
            self.destroy()
            return
        self._wb_scope_id = self.after(300, self.check_scope)

    def destroy(self):
        for timer in (getattr(self, "_wb_scope_id", None), getattr(self, "pending", None)):
            if timer:
                self.after_cancel(timer)
        super().destroy()


class AgeingWindow(WorkbenchWindow):
    def __init__(self, app):
        super().__init__(app, "Ageing • أعمار الذمم")
        self.data = None
        self.visible = []
        self.drill = None
        controls = tk.Frame(self, bg=LIGHT)
        controls.pack(fill="x", padx=8)
        self.day = tk.StringVar(value=app.fiscal_today())
        ttk.Entry(controls, textvariable=self.day, width=12).pack(side="left", padx=4)
        self.kind = tk.StringVar(value="sale")
        self.currency = tk.StringVar(value="")
        ttk.Combobox(
            controls, textvariable=self.kind, values=["sale", "purchase"], state="readonly", width=10
        ).pack(side="left")
        self.kind.trace_add("write", lambda *_: self.load())
        button(
            controls,
            "Refresh / تحديث",
            self.load,
            "تحديث الذمم حسب تاريخ الاستحقاق والدفعات في التاريخ المختار",
        )
        button(controls, "Excel", self.export, "تصدير العرض الحالي إلى إكسل — Ctrl+E")
        self.bind("<Control-e>", lambda _e: self.export())
        chips = tk.Frame(self, bg=LIGHT)
        chips.pack(fill="x", padx=8)
        self.bucket = "All"
        from nanza_delivery.ageing_report import BUCKETS, COLORS

        for b in ("All", *BUCKETS):
            chip = tk.Button(
                chips,
                text=b,
                bg=COLORS.get(b, "white"),
                relief="flat",
                padx=18,
                pady=8,
                command=lambda value=b: self.filter(value),
            )
            chip.pack(side="left", padx=4, pady=4)
            tooltip(chip, "فلتر بنقرة واحدة؛ 90+ يعني أكثر من 90 يوماً")
        self.headers = ["Customer / Supplier", "Currency", *BUCKETS, "Credit", "Total", "Overdue"]
        self.tree = table(self, self.headers)
        for b, color in COLORS.items():
            self.tree.tag_configure(b, background=color)
        self.tree.bind("<Double-1>", self.open_invoices)
        self.load()

    def load(self):
        day, kind = self.day.get(), self.kind.get()
        self.status.configure(text="Loading")
        async_call(
            self, self.app, lambda c: c.workbench("ageing", date=day, kind=kind), self.loaded, self.status
        )

    def loaded(self, result):
        self.data = result
        self.filter(self.bucket)

    def filter(self, bucket):
        self.bucket = bucket
        if self.data is None:
            return
        from nanza_delivery.ageing_report import BUCKETS

        self.visible = [
            r for r in self.data["parties"] if bucket == "All" or Decimal(str(r["buckets"][bucket])) > 0
        ]
        self.rows = [
            [
                r["party_name"],
                r["currency"],
                *(Decimal(str(r["buckets"][b])) for b in BUCKETS),
                Decimal(str(r["credit"])),
                Decimal(str(r["total"])),
                Decimal(str(r["overdue"])),
            ]
            for r in self.visible
        ]
        self.tree.delete(*self.tree.get_children())
        for index, (row, party) in enumerate(zip(self.rows, self.visible)):
            self.tree.insert(
                "",
                "end",
                iid=str(index),
                values=[f"{v:,.2f}" if isinstance(v, Decimal) else v for v in row],
                tags=(party["severity"],),
            )
        totals = "; ".join(f"{c}: {Decimal(str(r['overdue'])):,.2f}" for c, r in self.data["totals"].items())
        self.status.configure(
            text=f'Overdue / المتأخر: {totals or "0"} | Double-click to view invoices. 0-30 includes not due; credits separate.',
            fg=NAVY,
        )

    def export(self):
        export_current(self, "Ageing", self.headers, getattr(self, "rows", []))

    def open_invoices(self, _event=None):
        selection = self.tree.selection()
        if not selection:
            return
        party = self.visible[int(selection[0])]
        dialog = tk.Toplevel(self)
        dialog.title(party["party_name"])
        dialog.geometry("920x450")
        headers = ["Invoice", "Date", "Due", "Currency", "Outstanding", "Days", "Bucket"]
        rows = [
            [
                r["invoice_number"],
                r["invoice_date"],
                r.get("due_date") or "",
                r["currency"],
                Decimal(str(r["outstanding"])),
                r["days_overdue"],
                r["bucket"],
            ]
            for r in party["invoices"]
        ]
        actions = tk.Frame(dialog)
        actions.pack(fill="x")
        button(actions, "Excel", lambda: export_current(dialog, "Customer invoices", headers, rows))
        show_rows(table(dialog, headers), rows)


class CustomReportWindow(WorkbenchWindow):
    """2.9.157: one screen for every custom report - type, period, columns, accounts, filters, grouping, sorting, subtotals, comparison,
    currency; saved under a name, reopened, exported. The figures come from custom_layout (posted entries and invoices only)."""

    KINDS = (("sales", "Sales"), ("purchases", "Purchases"), ("pnl", "Profit and loss"), ("movement", "Account movement"), ("balance", "Account balances"))
    COMPARES = (("none", "No comparison"), ("previous_period", "Previous period"), ("previous_year", "Same period last year"))
    PERIODS = ("Month to date", *(date(2000, m, 1).strftime("%B") for m in range(1, 13)), "Quarter 1", "Quarter 2", "Quarter 3", "Quarter 4", "Whole year", "Other dates")
    FILTERS = (("customer", "Customer / Supplier"), ("product", "Product"), ("warehouse", "Warehouse"), ("branch", "Branch"), ("department", "Department"),
               ("project", "Project"), ("currency", "Currency"))

    def __init__(self, app):
        self.language = app.language.get()
        super().__init__(app, tr(self.language, "Custom reports"))
        self.after_idle(self._maximize_window)
        self.pending = None; self.page = 0; self.result = None; self.matches = {}; self.account_matches = {}; self.templates = {}
        self._applying = True
        self.minsize(min(780, max(1, self.winfo_screenwidth())), min(500, max(1, self.winfo_screenheight())))
        self.vars = {k: tk.StringVar() for k in ("date_from", "date_to", *(name for name, _label in self.FILTERS))}
        from desktop_common import parse_user_date
        day = parse_user_date(app.fiscal_today()).date(); self.fiscal_year = day.year; self.today = day
        self.vars["date_from"].set(day.replace(day=1).strftime("%d-%m-%Y")); self.vars["date_to"].set(day.strftime("%d-%m-%Y"))
        self.report_kind = tk.StringVar(value="sales"); self.kind_shown = tk.StringVar(); self.period = tk.StringVar(value=self.word("Month to date"))
        self.compare = tk.StringVar(value=self.word("No comparison")); self.reporting_currencies = tk.StringVar(value=self.word("Original currency"))
        self.report_accounts = tk.StringVar(); self.account_choice = tk.StringVar(); self.sort_by = tk.StringVar(value=self.word("As grouped"))
        self.descending = tk.BooleanVar(); self.subtotals = tk.BooleanVar()
        self._build_controls(); self._build_actions()
        from nanza_delivery.custom_report_builder import HEADERS
        self.tree = table(self, HEADERS)
        for mark, colour in (("total", "#dfe7f2"), ("subtotal", "#f1f4f9")): self.tree.tag_configure(mark, background=colour, font=("Segoe UI", 9, "bold"))
        self.kind_changed(); self._applying = False
        for var in (*self.vars.values(), self.compare, self.reporting_currencies, self.report_accounts, self.sort_by, self.descending, self.subtotals):
            var.trace_add("write", self.changed)
        self.bind("<Control-e>", lambda _e: self.export("xlsx"))
        # Metadata owner is separate: preview requests must not cancel dropdown population.
        self.meta_owner = tk.Frame(self)
        async_call(self.meta_owner, app, lambda c: {
            "customers": c.parties(), "products": c.inventory_items(), "warehouses": c.warehouses(), "currencies": c.currencies(), "accounts": c.accounts(),
            "branches": c.branches(), "departments": c.departments(), "projects": c.projects(), "templates": c.workbench("templates")["items"],
        }, self.metadata, self.status)
        self.changed()

    # ------------------------------------------------------------ words
    def word(self, text):
        if self.language != "ar": return tr(self.language, text)
        import arabic_ui
        return arabic_ui.translate(text)

    def label_of(self, key):
        from custom_layout import LABELS
        return self.word("Date" if key == "date" else "Change" if key == "change" else LABELS[key])

    def key_of(self, shown, pairs): return next((key for key, text in pairs if self.word(text) == shown), pairs[0][0])

    # ------------------------------------------------------------ the controls
    def card(self, parent, label):
        frame = tk.Frame(parent, bg="white", padx=6, pady=4, highlightthickness=1, highlightbackground="#dce2eb")
        head = tk.Label(frame, text=self.word(label), bg="white", fg=NAVY); head.pack(anchor="w")
        return frame, head

    def _build_controls(self):
        self.controls = tk.Frame(self, bg=LIGHT); self.controls.pack(side="top", fill="x", padx=8, pady=(6, 0))
        first = tk.Frame(self.controls, bg=LIGHT); first.pack(fill="x"); self.cards = []; self.boxes = {}; self.dragging = None
        def choice(label, variable, values, command=None, width=16, state="readonly"):
            frame, _head = self.card(first, label); box = ttk.Combobox(frame, textvariable=variable, values=values, state=state, width=width); box.pack(fill="x")
            if command: box.bind("<<ComboboxSelected>>", command)
            return frame, box
        top = [choice("Report type", self.kind_shown, [self.word(text) for _k, text in self.KINDS], self.kind_picked)[0],
               choice("Period", self.period, [self.word(p) for p in self.PERIODS], self.period_picked)[0]]
        for key, label in (("date_from", "Date From"), ("date_to", "Date To")):
            frame, _head = self.card(first, label); entry = ttk.Entry(frame, textvariable=self.vars[key], width=12); entry.pack(fill="x"); top.append(frame)
            entry.bind("<KeyRelease>", lambda _e: self.period.set(self.word("Other dates"))); self.boxes[key] = entry
        top.append(choice("Compare with", self.compare, [self.word(text) for _k, text in self.COMPARES], width=20)[0])
        frame, self.currencies_box = choice("Show amounts in", self.reporting_currencies, [self.word("Original currency"), "USD", "LBP", "USD,LBP"], state="normal"); top.append(frame)
        for index, frame in enumerate(top): frame.grid(row=0, column=index, sticky="nsew", padx=3, pady=3); first.grid_columnconfigure(index, weight=1, uniform="top")
        self.filters_bar = tk.Frame(self.controls, bg=LIGHT); self.filters_bar.pack(fill="x")
        for key, label in self.FILTERS:
            frame, head = self.card(self.filters_bar, label); head.configure(text="⋮⋮ " + head["text"], cursor="fleur"); frame.field = key
            head.bind("<ButtonPress-1>", lambda _e, c=frame: setattr(self, "dragging", c)); head.bind("<ButtonRelease-1>", self.drop_filter)
            tooltip(head, self.word("Drag a filter heading to reorder it; type to search choices"))
            box = ttk.Combobox(frame, textvariable=self.vars[key], width=15); box.pack(fill="x"); box.bind("<KeyRelease>", lambda _e, field=key: self.search_choices(field))
            self.boxes[key] = box; self.cards.append(frame)
        frame, _head = self.card(self.filters_bar, "Accounts (blank = all)"); frame.field = "accounts"; self.cards.append(frame)
        entry = ttk.Entry(frame, textvariable=self.report_accounts, width=18); entry.pack(side="left", fill="x", expand=True)
        tooltip(entry, self.word("Account numbers separated by commas: 6 = all of class 6, 4111, 601-609, 626340001"))
        self.account_box = ttk.Combobox(frame, textvariable=self.account_choice, width=22); self.account_box.pack(side="left", fill="x", expand=True, padx=(4, 0))
        self.account_box.bind("<KeyRelease>", self.search_accounts); self.account_box.bind("<<ComboboxSelected>>", lambda _e: self.add_selected_account())
        self.account_box.bind("<Return>", lambda _e: (self.add_selected_account(), "break")[1])
        tooltip(self.account_box, self.word("Select account"))
        layout = tk.Frame(self.controls, bg=LIGHT); layout.pack(fill="x"); self.layout_boxes = {}
        for index, (field, label) in enumerate((("group_by", "Group by"), ("columns", "Columns"))):
            frame, _head = self.card(layout, label); frame.grid(row=0, column=index, sticky="nsew", padx=3, pady=3); layout.grid_columnconfigure(index, weight=2, uniform="layout")
            box = tk.Listbox(frame, height=5, width=24, selectmode="multiple", exportselection=False, activestyle="none"); box.pack(side="left", fill="both", expand=True)
            bar = ttk.Scrollbar(frame, orient="vertical", command=box.yview); bar.pack(side="right", fill="y"); box.configure(yscrollcommand=bar.set)
            box.bind("<<ListboxSelect>>", self.layout_changed); box.bind("<ButtonPress-1>", lambda e, b=box: setattr(b, "_drag_index", b.nearest(e.y)), add="+")
            box.bind("<ButtonRelease-1>", lambda e, b=box: self.drop_layout(e, b)); self.layout_boxes[field] = box
            tooltip(box, self.word("Click to choose or remove; drag a line up or down to change the order"))
        frame, _head = self.card(layout, "Sort by"); frame.grid(row=0, column=2, sticky="nsew", padx=3, pady=3); layout.grid_columnconfigure(2, weight=2, uniform="layout")
        self.sort_box = ttk.Combobox(frame, textvariable=self.sort_by, state="readonly", width=22); self.sort_box.pack(fill="x")
        for text, variable in (("Largest / latest first", self.descending), ("Subtotals for the first group", self.subtotals)):
            tk.Checkbutton(frame, text=self.word(text), variable=variable, bg="white", anchor="w").pack(fill="x")

    def _build_actions(self):
        actions = tk.Frame(self, bg=LIGHT); self.actions = actions; actions.pack(fill="x", padx=8)
        button(actions, tr(self.language, "Excel"), lambda: self.export("xlsx"), tr(self.language, "Export all matching results — Ctrl+E"))
        button(actions, tr(self.language, "PDF"), lambda: self.export("pdf"), tr(self.language, "Export all matching results to PDF"))
        button(actions, tr(self.language, "Save template"), self.save_template, tr(self.language, "Save these filters as a reusable template"))
        self.template = tk.StringVar(); self.template_box = ttk.Combobox(actions, textvariable=self.template, state="readonly", width=28); self.template_box.pack(side="left", padx=4)
        self.template_box.bind("<<ComboboxSelected>>", self.apply_template); tooltip(self.template_box, self.word("Open a saved report"))
        button(actions, "←", lambda: self.change_page(-1), "الصفحة السابقة"); button(actions, "→", lambda: self.change_page(1), "الصفحة التالية"); flow_toolbar(actions)

    def _maximize_window(self):
        try: self.state("zoomed")
        except tk.TclError:  # window managers without a zoomed state still get the full display bounds
            self.update_idletasks(); self.geometry(f"{self.winfo_screenwidth()}x{self.winfo_screenheight()}+0+0")

    # ------------------------------------------------------------ type and period
    def kind_picked(self, _event=None): self.report_kind.set(self.key_of(self.kind_shown.get(), self.KINDS)); self.kind_changed(); self.changed()

    def fill_layout(self, field, chosen, choices):
        """The list shows words; the names used by the report are kept beside it in the same order."""
        box = self.layout_boxes[field]; box.keys = [*chosen, *(c for c in choices if c not in chosen)]; box.delete(0, "end")
        box.insert("end", *(self.label_of(key) for key in box.keys))
        if chosen: box.selection_set(0, len(chosen) - 1)

    def chosen(self, field): box = self.layout_boxes[field]; return [box.keys[i] for i in box.curselection()]

    def kind_changed(self):
        import custom_layout as engine
        kind = self.report_kind.get(); self.kind_shown.set(self.word(dict(self.KINDS)[kind])); invoices = kind in engine.INVOICE_KINDS
        self.fill_layout("group_by", engine.default_groups(kind), engine.dimensions_of(kind)); self.fill_layout("columns", engine.default_columns(kind), engine.measures_of(kind))
        self.hidden = {"department", "project", "accounts"} if invoices else {"product", "warehouse"}
        self.arrange_filter_cards(); self.sort_choices(); self.fill_parties()

    def arrange_filter_cards(self, _event=None):
        for card in self.cards: card.grid_forget()
        for column in range(9): self.filters_bar.grid_columnconfigure(column, weight=0, uniform="")
        shown = [card for card in self.cards if card.field not in self.hidden]
        for index, card in enumerate(shown):
            card.grid(row=0, column=index, sticky="nsew", padx=3, pady=3); self.filters_bar.grid_columnconfigure(index, weight=2 if card.field == "accounts" else 1)

    def sort_choices(self):
        self.sort_keys = {self.word("As grouped"): "", **{self.label_of(k): k for k in (*self.chosen("group_by"), *self.chosen("columns"))}}
        if self.key_of(self.compare.get(), self.COMPARES) != "none": self.sort_keys[self.label_of("change")] = "change"
        self.sort_box.configure(values=list(self.sort_keys))
        if self.sort_by.get() not in self.sort_keys: self.sort_by.set(self.word("As grouped"))

    def layout_changed(self, _event=None): self.changed()

    def period_picked(self, _event=None):
        import calendar
        index = [self.word(p) for p in self.PERIODS].index(self.period.get()); year = self.fiscal_year
        if index == len(self.PERIODS) - 1: return
        if index == 0: start, end = self.today.replace(day=1), self.today
        elif index <= 12: start = date(year, index, 1); end = date(year, index, calendar.monthrange(year, index)[1])
        elif index <= 16: last = (index - 12) * 3; start = date(year, last - 2, 1); end = date(year, last, calendar.monthrange(year, last)[1])
        else: start, end = date(year, 1, 1), date(year, 12, 31)
        self.vars["date_from"].set(start.strftime("%d-%m-%Y")); self.vars["date_to"].set(end.strftime("%d-%m-%Y"))

    # ------------------------------------------------------------ accounts, lists and dragging
    def search_accounts(self, event=None):
        if event is not None and event.keysym in ("Up", "Down", "Return", "Escape", "Tab"): return
        query = self.account_choice.get().strip().casefold()
        self.account_box.configure(values=[label for label in self.account_matches if not query or query in label.casefold()])

    def add_selected_account(self):
        value = self.account_choice.get().strip(); code = self.account_matches.get(value)
        if code is None:
            code = value.split(" · ", 1)[0].split(" - ", 1)[0].strip()
            if code not in set(self.account_matches.values()):
                self.status.configure(text=tr(self.language, "Select an account from the list"), fg="#a32032"); return
        codes = [item.strip() for item in self.report_accounts.get().split(",") if item.strip()]
        if code not in codes: codes.append(code)
        self.report_accounts.set(",".join(codes)); self.account_choice.set(""); self.status.configure(text="")

    def drop_layout(self, event, box):
        source = getattr(box, "_drag_index", None); target = box.nearest(event.y)
        if source is None or source == target: return
        selected = {box.keys[i] for i in box.curselection()}; keys = list(box.keys); keys.insert(target, keys.pop(source)); box.keys = keys
        box.delete(0, "end"); box.insert("end", *(self.label_of(key) for key in keys))
        for index, key in enumerate(keys):
            if key in selected: box.selection_set(index)
        self.changed()

    def drop_filter(self, event):
        dragged = self.dragging; target = self.winfo_containing(event.x_root, event.y_root)
        while target is not None and target not in self.cards: target = getattr(target, "master", None)
        if dragged is not None and target is not None and dragged is not target:
            self.cards.remove(dragged); self.cards.insert(self.cards.index(target), dragged); self.arrange_filter_cards()
        self.dragging = None

    def fill_parties(self):
        kinds = {"sales": ("customer", "both"), "purchases": ("supplier", "both")}.get(self.report_kind.get())
        rows = [r for r in getattr(self, "parties", []) if kinds is None or r.get("kind") in kinds]
        self.matches["customer"] = {f"{r['name']} · {r['id']}": str(r["id"]) for r in rows}; self.boxes["customer"].configure(values=["", *self.matches["customer"]])

    def metadata(self, data):
        self.parties = data["customers"]
        coded = lambda rows: {f"{r['code']} · {r['name']}": str(r["id"]) for r in rows}
        self.matches = {"product": {f"{r['sku']} · {r['name']}": r["sku"] for r in data["products"]}, "warehouse": coded(data["warehouses"]),
                        "currency": {r["code"]: r["code"] for r in data["currencies"]}, "department": coded(data["departments"]), "project": coded(data["projects"]),
                        "branch": {r["name"]: str(r["id"]) for r in data["branches"]}}
        self.account_matches = {}
        for account in data.get("accounts", []):
            code = str(account.get("code") or ""); name = (account.get("name_ar") if self.language == "ar" else "") or account.get("name_en")
            if code: self.account_matches[f"{code} · {name or ''}"] = code
        self.account_box.configure(values=list(self.account_matches)); self.fill_parties()
        self.currencies_box.configure(values=[self.word("Original currency"), *self.matches["currency"], "USD,LBP"])
        for field, choices in self.matches.items(): self.boxes[field].configure(values=["", *choices])
        self.templates = {r["name"]: r["filters"] for r in data["templates"]}; self.template_box.configure(values=list(self.templates)); self.changed()

    def search_choices(self, field):
        text = self.vars[field].get().casefold(); self.boxes[field].configure(values=["", *(label for label in self.matches.get(field, {}) if text in label.casefold())])

    # ------------------------------------------------------------ the report
    def filters(self):
        import json
        import custom_layout as engine
        from database_common import iso_date
        kind = self.report_kind.get(); chosen = {}
        for key, _label in self.FILTERS:
            value = self.vars[key].get().strip()
            if not value or key in self.hidden: continue
            if key in self.matches and value not in self.matches[key]: raise ValueError("Select a matching " + key + " / اختر قيمة من القائمة")
            chosen[key] = self.matches.get(key, {}).get(value, value)
        try: dates = {k: iso_date(self.vars[k].get().strip()) for k in ("date_from", "date_to")}
        except ValueError: raise ValueError("Write the dates as day-month-year, for example 31-03-2026") from None
        shown = self.reporting_currencies.get().strip(); sort = self.sort_keys.get(self.sort_by.get(), "")
        groups, columns = self.chosen("group_by"), self.chosen("columns")
        if not groups or not columns: raise ValueError("Choose at least one group and one column")
        layout = {"version": 2, "kind": kind, **dates, "group_by": groups, "columns": columns,
                  "currencies": ["native"] if shown in ("", "native", self.word("Original currency")) else [c.strip().upper() for c in shown.split(",") if c.strip()],
                  "accounts": [] if "accounts" in self.hidden else [c.strip() for c in self.report_accounts.get().split(",") if c.strip()],
                  "filters": {("party" if key == "customer" else key): value for key, value in chosen.items()},
                  "sort_by": sort, "descending": self.descending.get(), "compare": self.key_of(self.compare.get(), self.COMPARES), "subtotals": self.subtotals.get()}
        layout = engine.validate(layout)
        plain = (kind == "sales" and groups == engine.default_groups(kind) and columns == engine.default_columns(kind) and layout["currencies"] == ["native"]
                 and not sort and layout["compare"] == "none" and not layout["subtotals"] and "branch" not in chosen)
        return {**dates, **chosen} if plain else {**dates, "definition": json.dumps(layout, ensure_ascii=False)}

    def report_rows(self, result):
        wide = result.get("number_columns") or (len(result["definition"]["columns"]) if result.get("definition") else 4)
        start = len(result["headers"]) - wide
        if len(result["rows"]) > 1 and result.get("summary_rows"):  # the plain sales list: its total under more than one line
            result["row_kinds"] = ["line"] * len(result["rows"]) + ["total"] * len(result["summary_rows"]); result["rows"] = [*result["rows"], *result.pop("summary_rows")]
        return [[*row[:start], *("" if v in ("", None) else Decimal(str(v)) for v in row[start:])] for row in result["rows"]]

    def named_totals(self, rows, kinds):
        return [[self.word(row[0]), *row[1:]] if kinds[index:index + 1] not in ([], ["line"]) else row for index, row in enumerate(rows)]

    def changed(self, *_):
        if self._applying: return
        self._applying = True
        try: self.sort_choices()
        finally: self._applying = False
        self.page = 0; self.result = None
        if self.pending: self.after_cancel(self.pending)
        # Invalidate the active request immediately, before debounce elapses.
        self._wb_generation = getattr(self, "_wb_generation", 0) + 1
        self.pending = self.after(350, self.refresh)

    def refresh(self):
        self.pending = None
        try:
            filters = self.filters()
            from nanza_delivery.custom_report_builder import validate_filters
            validate_filters(filters)
        except ValueError as exc:
            self.result = None; self.tree.delete(*self.tree.get_children()); self.status.configure(text=str(exc), fg="#a32032"); return
        self.status.configure(text="Updating preview"); page = self.page
        async_call(self, self.app, lambda c: c.workbench("report", **filters, limit=500, offset=page * 500), self.loaded, self.status)

    def loaded(self, result):
        self.result = result; result["rows"] = self.report_rows(result); headers = [self.word(h) for h in result["headers"]]; kinds = result.get("row_kinds") or []
        self.tree.configure(columns=list(range(len(headers)))); numbers = result.get("number_columns") or 4
        for index, header in enumerate(headers):
            right = index >= len(headers) - numbers
            self.tree.heading(index, text=header, anchor="e" if right else "w"); self.tree.column(index, width=125, minwidth=60, anchor="e" if right else "w")
        self.tree.delete(*self.tree.get_children())
        for index, row in enumerate(self.named_totals(result["rows"], kinds)):
            mark = kinds[index] if index < len(kinds) else "line"
            self.tree.insert("", "end", values=[f"{v:,.2f}" if isinstance(v, Decimal) else v for v in row], tags=(mark,))
        totals = "; ".join(f"{code}: {Decimal(str(value)):,.2f}" for code, value in result["totals"].items())
        self.status.configure(text=f"{self.word('Page')} {self.page + 1} • {totals} • {result['note']}", fg=NAVY)

    def change_page(self, direction):
        if direction < 0 and self.page > 0 or direction > 0 and self.result and self.result["has_more"]:
            self.page += direction; self.result = None; self.refresh()

    def export(self, extension):
        self._wb_export_done = False
        if not self.result: return
        filters = dict(self.result["filters"]); self.status.configure(text="Preparing complete export")

        def done(result):
            rows = self.report_rows(result); kinds = result.get("row_kinds") or []
            title = self.template.get() or f"Custom report - {result['title']}"
            export_current(self, title, result["headers"], self.named_totals(rows, kinds), extension, totals=[i for i, mark in enumerate(kinds) if mark != "line"], note=result["note"])
            self.status.configure(text=f"Complete export: {len(rows)} lines / تصدير كامل")
        async_call(self, self.app, lambda c: c.workbench("report-export", **filters), done, self.status)

    # ------------------------------------------------------------ saved reports
    def save_template(self):
        try: filters = self.filters()
        except ValueError as exc: self.status.configure(text=str(exc), fg="#a32032"); return
        name = simpledialog.askstring("Template", "Name", parent=self)
        if not name: return

        def saved(result):
            self.templates[result["name"]] = result["filters"]; self.template_box.configure(values=list(self.templates)); self.template.set(result["name"])
            self.status.configure(text="تم حفظ القالب" if self.app.language.get() == 'ar' else "Template saved")
        async_call(self.meta_owner, self.app, lambda c: c.save_custom_report(name, filters), saved, self.status)

    def apply_template(self, _event=None):
        import json
        import custom_layout as engine
        filters = getattr(self, "templates", {}).get(self.template.get(), {}); self._applying = True
        layout = json.loads(filters["definition"]) if filters.get("definition") else {}
        self.report_kind.set(layout.get("kind") or "sales"); self.kind_changed(); kind = self.report_kind.get()
        for field, choices in (("group_by", engine.dimensions_of(kind)), ("columns", engine.measures_of(kind))):
            if layout.get(field): self.fill_layout(field, [k for k in layout[field] if k in choices], choices)
        self.reporting_currencies.set(self.word("Original currency") if layout.get("currencies", ["native"]) == ["native"] else ",".join(layout["currencies"]))
        self.report_accounts.set(",".join(layout.get("accounts") or layout.get("account_codes") or []))
        self.compare.set(self.word(dict(self.COMPARES)[layout.get("compare") or "none"])); self.sort_choices()
        self.sort_by.set(self.label_of(layout["sort_by"]) if layout.get("sort_by") else self.word("As grouped"))
        self.descending.set(bool(layout.get("descending"))); self.subtotals.set(bool(layout.get("subtotals"))); self.period.set(self.word("Other dates"))
        saved = {**filters, **{("customer" if k == "party" else k): v for k, v in (layout.get("filters") or {}).items()}}
        for key, var in self.vars.items():
            raw = str(saved.get(key, ""))
            if key.startswith("date_"): raw = "-".join(reversed(raw.split("-"))) if raw[4:5] == "-" else raw
            var.set(next((label for label, value in self.matches.get(key, {}).items() if value == raw), raw))
        self._applying = False; self.changed()


class WhatsAppWindow(WorkbenchWindow):
    def __init__(self, app):
        super().__init__(app, "WhatsApp summary • ملخّص واتساب")
        self.geometry("850x590")
        self.ready = False
        controls = tk.Frame(self, bg=LIGHT)
        controls.pack(fill="x", padx=8)
        year = int(getattr(app, "current_fiscal_year", date.today().year))
        # 2.9.157: a past year opens on its last day (it opened on 1 January: nothing but zeros)
        self.day = tk.StringVar(value=f"31-12-{year}" if year < date.today().year else app.fiscal_today())
        self.currency = tk.StringVar(value="USD")
        ttk.Entry(controls, textvariable=self.day, width=13).pack(side="left", padx=4)
        currency_box = ttk.Combobox(
            controls, textvariable=self.currency, values=["USD", "LBP", "EUR"], width=9
        )
        currency_box.pack(side="left")
        button(controls, "Preview / معاينة", self.load, "معاينة قبل النسخ؛ لا يتم إرسال أي بيانات تلقائياً")
        self.copy_button = button(
            controls, "Copy / نسخ", self.copy, "نسخ النص المعروض للمشاركة يدوياً — Ctrl+W"
        )
        self.copy_button.configure(state="disabled")
        self.open_button = button(
            controls, "Open WhatsApp / فتح واتساب", self.open_whatsapp, "ينسخ النص ويفتح واتساب: اختر الشخص ثم الصق Ctrl+V — لا يُرسل شيء تلقائياً"
        )
        self.open_button.configure(state="disabled")
        self.reminder = tk.BooleanVar(value=getattr(app, "_wb_reminder", False))
        bar = tk.Frame(self, bg=LIGHT)
        bar.pack(side="bottom", fill="x", padx=12)  # 2.9.157: under the text it was cut off on a small screen
        self.text = tk.Text(self, wrap="word", font=("Segoe UI", 12), padx=18, pady=15, bg="white", fg=NAVY, height=8)
        self.text.pack(fill="both", expand=True, padx=12, pady=8)
        ttk.Checkbutton(
            bar,
            text="6pm local reminder",
            variable=self.reminder,
            command=self.save_reminder,
        ).pack(anchor="w")
        auto = ttk.Checkbutton(
            bar,
            text="Auto-send at 6pm",
            state="disabled",
        )
        auto.pack(anchor="w")
        tooltip(auto, "الإرسال التلقائي غير مهيأ؛ النسخ والتذكير محليان ومجانيان")
        self.bind("<Control-w>", lambda _e: self.copy())
        self.day.trace_add("write", lambda *_: self.invalidate())
        self.currency.trace_add("write", lambda *_: self.invalidate())
        self.load()

    def invalidate(self):
        self.ready = False
        self.copy_button.configure(state="disabled")
        self.open_button.configure(state="disabled")
        self._wb_generation = getattr(self, "_wb_generation", 0) + 1

    def load(self):
        day, currency, language = self.day.get(), self.currency.get(), self.app.language.get()
        self.invalidate()
        self.status.configure(text="Preparing local preview")
        async_call(
            self,
            self.app,
            lambda c: c.workbench("summary", date=day, currency=currency, language=language),
            self.loaded,
            self.status,
        )

    def loaded(self, result):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", result["text"])
        self.text.configure(state="disabled")
        self.ready = True
        self.copy_button.configure(state="normal")
        self.open_button.configure(state="normal")
        self.status.configure(
            text="Review then copy. Nothing is sent automatically.", fg=NAVY
        )

    def copy(self):
        if self.ready:
            self.clipboard_clear()
            self.clipboard_append(self.text.get("1.0", "end-1c"))
            self.status.configure(text="Copied")

    def open_whatsapp(self):
        """2.9.157: the text is copied and WhatsApp opened; the person chooses the contact, pastes and sends. No figure is put in the link."""
        if not self.ready:
            return
        import os
        import webbrowser

        self.copy()
        try:
            os.startfile("whatsapp:")  # WhatsApp Desktop on Windows
        except (AttributeError, OSError):
            webbrowser.open("https://web.whatsapp.com")
        self.status.configure(text="Copied. In WhatsApp choose the contact, press Ctrl+V, then send.")

    def save_reminder(self):
        enabled = self.reminder.get()
        last_day = getattr(self.app, "_wb_last_day", None)
        async_call(
            self,
            self.app,
            lambda c: c.save_workbench_preferences(enabled, last_day),
            self.preferences_saved,
            self.status,
        )

    def preferences_saved(self, result):
        self.app._wb_reminder = result["reminder_6pm"]
        self.status.configure(text="تم حفظ التذكير" if self.app.language.get()=='ar' else "Reminder saved")


class WorkbenchMixin:
    def build_workbench_tools(self, parent):
        panel = tk.Frame(parent, bg="white", highlightbackground="#dce2eb", highlightthickness=1)
        panel.pack(fill="x", padx=12, pady=8)
        language = self.language.get()
        tk.Label(panel, text=tr(language, "workbench_tools_title"), bg="white", fg="#5f6b76",
                 font=("Segoe UI", 8, "bold"), anchor="w").pack(fill="x", padx=10, pady=(5, 0))
        actions = tk.Frame(panel, bg="white")
        actions.pack(fill="x", padx=8)
        button(
            actions,
            tr(language, "custom_reports_title"),
            self.open_custom_reports,
            tr(language, "custom_reports_hint"),
        )
        ai_button = button(actions, tr(language, "ai_accountant_title"), self.open_ai_accountant,
                           tr(language, "ai_accountant_hint"))
        ai_button.configure(bg=GOLD, fg=NAVY, activebackground="#e3c178", activeforeground=NAVY)
        button(
            actions, tr(language,"Ageing"), self.open_ageing_workbench, tr(language,"Review outstanding balances and invoice details")
        )
        button(
            actions,
            tr(language,"Explain P&L"),
            self.open_profit_explanation,
            tr(language,"Explain profit changes from posted accounts"),
        )
        button(
            actions, tr(language,"Copy WhatsApp Summary"), self.open_whatsapp_summary, tr(language,"Preview and copy the daily summary — Ctrl+W")
        )
        self._wb_badge = tk.Label(
            actions, text="Overdue…", bg="#ffe1e5", fg="#a32032", padx=10, pady=7, cursor="hand2"
        )
        # 2.9.150: not packed: the Overdue card and "Needs attention" above already show it (the text is still kept)
        self._wb_badge.bind("<Button-1>", lambda _e: self.open_ageing_workbench())
        self._wb_canvas = tk.Canvas(panel, height=1, bg="white", highlightthickness=0)  # opens when there is something to draw
        self._wb_canvas.pack(fill="x", padx=12, pady=(4, 0))
        self._wb_status = tk.Label(
            panel, text="30-day cash illustration", bg="white", fg=NAVY, anchor="w"
        )
        self._wb_status.pack(fill="x", padx=12, pady=(0, 5))
        self.bind("<Control-w>", lambda _e: self.open_whatsapp_summary())
        self.bind("<Control-W>", lambda _e: self.open_whatsapp_summary())
        self.bind("<Control-e>", self.export_workbench_shortcut)
        self._wb_canvas.bind(
            "<Configure>", lambda _e: self.draw_workbench_forecast(getattr(self, "_wb_forecast", {}))
        )
        flow_toolbars(actions)
        self.refresh_workbench()
        if not getattr(self, "_wb_clock_started", False):
            self._wb_clock_started = True
            self._wb_clock_id = self.after(60000, self.workbench_clock)
            self.bind("<Destroy>", self.cancel_workbench_clock, add="+")

    def export_workbench_shortcut(self, _event=None):
        self.open_custom_reports()

    def refresh_workbench(self):
        owner = getattr(self, "_wb_canvas", None)
        if owner is None or not owner.winfo_exists():
            return
        day = self.fiscal_today()
        currency = self.dashboard_base_currency.get()
        if currency == "All Currencies":
            currency = "USD"
        self._wb_canvas.delete("all")
        self._wb_forecast = {}
        self._wb_reminder = False
        self._wb_last_day = None
        self._wb_badge.configure(text="Overdue…")

        def work(c):
            return {
                "ageing": c.workbench("ageing", date=day, kind="sale", totals_only="1"),
                "forecast": c.workbench("forecast", date=day, currency=currency),
                "preferences": c.workbench("preferences"),
            }

        async_call(owner, self, work, self.fill_workbench, self._wb_status)

    def fill_workbench(self, result):
        totals = result["ageing"]["totals"]
        self._wb_badge.configure(
            text=tr(self.language.get(),"Overdue")+": "
            + ("; ".join(f"{code} {Decimal(str(r['overdue'])):,.2f}" for code, r in totals.items()) or "0")
        )
        self._wb_forecast = result["forecast"]
        self.draw_workbench_forecast(self._wb_forecast)
        self._wb_reminder = result["preferences"]["reminder_6pm"]
        self._wb_last_day = result["preferences"]["last_day"]

    def draw_workbench_forecast(self, result):
        canvas = getattr(self, "_wb_canvas", None)
        if canvas is None or not canvas.winfo_exists():
            return
        canvas.delete("all")
        points = result.get("points", [])
        width = max(400, canvas.winfo_width())
        if not points:  # one line of text, not an empty box
            canvas.configure(height=1)
            self._wb_status.configure(text="30-day cash illustration: " + tr(self.language.get(),"Insufficient cash history"), fg=NAVY)
            return
        canvas.configure(height=85)
        values = [float(p["balance"]) for p in points]
        lower, upper = min(values), max(values)
        spread = upper - lower or max(1, abs(upper) * 0.1)
        coords = []
        for i, value in enumerate(values):
            coords.extend([12 + i * (width - 24) / 30, 65 - (value - lower) / spread * 45])
        canvas.create_line(*coords, fill="#187d67", width=3)
        canvas.create_text(12, 77, anchor="w", text=f"Today {values[0]:,.2f} {result['currency']}", fill=NAVY)
        canvas.create_text(
            width - 12, 77, anchor="e", text=f"Day 30 {values[-1]:,.2f} {result['currency']}", fill=NAVY
        )
        self._wb_status.configure(
            text=f"30-day illustration • {result['currency']} • {result['assumption']}", fg=NAVY
        )

    def workbench_clock(self):
        from nanza_delivery.whatsapp_daily_summary import reminder_due

        if getattr(self, "client", None) and reminder_due(
            datetime.now(), getattr(self, "_wb_reminder", False), getattr(self, "_wb_last_day", None)
        ):
            self._wb_last_day = date.today().isoformat()
            day = self._wb_last_day
            owner = getattr(self, "_wb_canvas", None)
            if owner is not None and owner.winfo_exists():
                async_call(
                    owner,
                    self,
                    lambda c: c.save_workbench_preferences(True, day),
                    lambda _r: self.open_whatsapp_summary(),
                    self._wb_status,
                )
        self._wb_clock_id = self.after(60000, self.workbench_clock)

    def cancel_workbench_clock(self, event):
        if event.widget is self and getattr(self, "_wb_clock_id", None):
            self.after_cancel(self._wb_clock_id)

    def open_profit_explanation(self):
        window = WorkbenchWindow(self, "Profit explanation / تفسير الربح")
        text = tk.Text(window, wrap="word", padx=15, pady=15, font=("Segoe UI", 12))
        text.pack(fill="both", expand=True, padx=12, pady=12)
        from desktop_common import parse_user_date

        end = parse_user_date(self.fiscal_today()).date()
        start = end.replace(day=1)
        currency = self.dashboard_base_currency.get()
        if currency == "All Currencies":
            currency = "USD"
        language = self.language.get()

        def done(result):
            text.insert("1.0", result["text"])
            text.configure(state="disabled")
            window.status.configure(text="Posted P&L only; preceding equal-length period")

        async_call(
            window,
            self,
            lambda c: c.workbench(
                "explain",
                date_from=start.isoformat(),
                date_to=end.isoformat(),
                currency=currency,
                language=language,
            ),
            done,
            window.status,
        )
        return window

    def open_board_dashboard(self):
        notebook = getattr(self, "main_notebook", None)
        if (
            getattr(self, "client", None) is None
            or not getattr(self, "current_user", None)
            or notebook is None
            or not notebook.winfo_exists()
        ):
            return None
        from nanza_delivery.complete_board_dashboard import open_board

        return open_board(self)

    def open_ageing_workbench(self):
        return AgeingWindow(self)

    def open_custom_reports(self):
        return CustomReportWindow(self)

    def open_ai_accountant(self):
        """Open Financial Reports directly on the AI Accountant page."""
        container = self.main_tab_container(self.reports_tab)
        if container not in getattr(self, "main_tab_pages", ()):
            return self.select_main_tab(self.reports_tab)
        self.select_main_tab(container)
        page = getattr(self, "ai_accountant_page", None)
        notebook = getattr(self, "financial_notebook", None)
        if page is not None and notebook is not None:
            self.after_idle(lambda: notebook.select(page) if notebook.winfo_exists() else None)

    def open_whatsapp_summary(self):
        return WhatsAppWindow(self)
