"""Purchases & Expenses tab and the purchases page (moved out of desktop_stage3.py in 2.9.42, unchanged)."""
from __future__ import annotations
from desktop_common import reports_changed, ask_permanent_delete, bulk_action, search_arrows  # 2.9.78
from desktop_tax_flag import tax_tick, save_tax_flag, load_tax_flag, place as place_tick  # 2.9.113
import logging
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from desktop_stage3_common import (  # 2.9.102: the names this module uses (no more 'import *')
    ask_new_item_details, asked_item_details, filedialog, GOLD, LIGHT, messagebox,
    mimetypes, MUTED, NAVY, notify_new_items, Path, prepare_pdf_reading, PURCHASE_USES, read_customs_costs,
    read_invoice_pdf, RED, resolve_item, run_with_progress, simpledialog, tk, ttk
)
from desktop_common import flow_toolbars, vat_rate, vat_rate_text, vat_currency  # compact responsive invoice fields
from desktop_common import account_label, default_account_code, invoice_discount_editor, main_currency  # 2.9.71
from desktop_stage3_common import _dd, _num


PURCHASE_DOCUMENTS = ("Invoice", "Return", "Credit Note", "Debit Note")
PAID_BY = ["On Account (Not Cash)", "Cash", "Bank Transfer", "Cheque", "Card"]


def _decimal(value):
    return Decimal(str(value or 0).replace(',', ''))


def _cent(value):
    return _decimal(value).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)


def _discounted_bases(taxable, exempt, discount, legacy=False):
    gross = taxable + exempt
    taxable_share = discount if legacy else _cent(discount * taxable / gross) if gross else Decimal(0)
    return taxable - taxable_share, exempt - (discount - taxable_share)


def total_card(parent, label, accent=False):
    """One amount of the totals strip: small caption above the figure (the total in a gold frame)."""
    background = "#F7EACB" if accent else "white"
    card = tk.Frame(parent, bg=background, padx=10 if accent else 6, pady=2,
                    highlightthickness=1 if accent else 0, highlightbackground=GOLD)
    top = tk.Frame(card, bg=background); top.pack(anchor="w")
    caption = tk.Label(top, text=label, bg=background, fg=NAVY if accent else MUTED, font=("Segoe UI", 9, "bold" if accent else "normal"))
    caption.pack(side="left")
    value = tk.Label(card, text="0.00", bg=background, fg=NAVY, font=("Segoe UI", 14 if accent else 11, "bold"))
    value.pack(anchor="w")
    return value, background, caption


def totals_strip(frame, cards):
    """The cards share the full width in one row, or in two / three rows where one row cannot show the figures whole."""
    state = {"key": None, "pending": False}

    def arrange():
        state["pending"] = False
        if not frame.winfo_exists() or frame.winfo_width() <= 1: return
        needs = [card.winfo_reqwidth() + 6 for card in cards]
        for rows in (1, 2, 3):
            size = -(-len(cards) // rows)
            widths = [max(needs[column::size]) for column in range(size)]
            if sum(widths) <= frame.winfo_width(): break
        if size == state["key"]: return
        state["key"] = size
        for column in range(len(cards)): frame.grid_columnconfigure(column, weight=1 if column < size else 0)
        for index, card in enumerate(cards):
            row, column = divmod(index, size)
            card.grid(row=row, column=column, sticky="nsew", padx=2, pady=1)

    def schedule(_event=None):
        if not state["pending"]:
            state["pending"] = True; frame.after_idle(arrange)
    for index, card in enumerate(cards):
        card.grid(row=0, column=index, sticky="nsew", padx=2, pady=1); card.bind("<Configure>", schedule, add="+")
    frame.bind("<Configure>", schedule, add="+"); schedule()


def _allocate_purchase_amount(total, weights):
    """Cumulative cents give the final line exactly the remaining amount."""
    base = sum(weights)
    cumulative = previous = Decimal(0)
    for index, weight in enumerate(weights):
        cumulative += weight
        current = total if index == len(weights) - 1 else _cent(total * cumulative / base) if base else Decimal(0)
        yield current - previous
        previous = current


class PurchasesMixin:
    # ================================================================ Purchases & Expenses
    def build_purchases_expenses(self):
        nested = ttk.Notebook(self.purchases_tab); nested.pack(fill="both", expand=True, padx=8, pady=8)
        self.purchase_notebook=nested
        purchases_outer=tk.Frame(nested,bg=LIGHT)
        purchase_totals=tk.Frame(purchases_outer,bg=LIGHT); purchase_totals.pack(side="bottom",fill="x")
        purchase_body_outer, purchase_body = self.scrollable_page(purchases_outer, fit_width=True, fill_height=True)
        purchase_body_outer.pack(fill="both", expand=True)
        purchase_costs = tk.Frame(nested, bg=LIGHT)
        expenses_outer, expenses = self.scrollable_page(nested)
        nested.add(purchases_outer, text="Purchase Invoice")
        self.purchase_invoice_page=purchases_outer
        purchase_tab = self.purchases_tab
        resize_view = getattr(purchase_tab, "_resize_purchase_view", None)
        if resize_view is not None:
            def fit_invoice_view(_event=None):
                purchase_tab._fit_purchase_invoice = nested.select() == str(purchases_outer)
                resize_view()
            nested.bind("<<NotebookTabChanged>>", fit_invoice_view, add="+")
            fit_invoice_view()
        nested.add(purchase_costs,text="Cost on Purchase")
        assets_outer=tk.Frame(nested,bg=LIGHT); nested.add(assets_outer,text="Assets & Depreciation")
        assets_tabs=ttk.Notebook(assets_outer); assets_tabs.pack(fill="both",expand=True,padx=4,pady=4); self.assets_tabs=assets_tabs
        asset_accounts_page=tk.Frame(assets_tabs,bg=LIGHT); assets_tabs.add(asset_accounts_page,text="1. Asset Accounts & Depreciation %")
        assets_page=tk.Frame(assets_tabs,bg=LIGHT); assets_tabs.add(assets_page,text="2. Asset Data Entry")
        depreciation_page=tk.Frame(assets_tabs,bg=LIGHT); assets_tabs.add(depreciation_page,text="3. Monthly Depreciation Table")
        self.build_asset_accounts_page(asset_accounts_page); self.build_depreciation_table_page(depreciation_page)
        nested.add(expenses_outer, text="Expenses")
        self.build_purchases_page(purchase_body,purchase_totals,purchase_costs); self.build_expenses_page(expenses)
        self.build_assets_page(assets_page); self.add_asset_category_selector(assets_page)
        import desktop_design
        desktop_design.tab_bar(nested,min_tabs=4)
        self.load_purchases(); self.load_expenses()

    # ---- purchases
    @staticmethod
    def _keep_button_heights_even(row):
        """Even the row's button heights when it is shown and whenever a button changes size (the design pass adds
        icons and padding later); once they are equal nothing more changes."""
        state = {"pending": False}
        def run():
            state["pending"] = False
            PurchasesMixin._even_button_heights(row)
        def schedule(_event=None):
            if state["pending"]: return
            state["pending"] = True
            row.after_idle(run)
        row.bind("<Map>", schedule, add="+")
        for button in row.winfo_children():
            if isinstance(button, tk.Button): button.bind("<Configure>", schedule, add="+")

    @staticmethod
    def _even_button_heights(row):
        """Give every button of a row the height of the tallest one. On Windows a button with an icon (New, Save, Delete)
        is drawn 2 px lower than a text-only one with the same padding; an icon button's height option is in pixels,
        a text button grows one pixel of pady at a time. Runs after the design pass (icons and padding are set then)."""
        try:
            if not row.winfo_exists(): return
            buttons = [b for b in row.winfo_children() if isinstance(b, tk.Button) and b.winfo_ismapped()]
            if len(buttons) < 2: return
            target = max(b.winfo_reqheight() for b in buttons)
            for button in buttons:
                if button.winfo_reqheight() >= target: continue
                if str(button.cget("image")):
                    button.configure(height=20); offset = button.winfo_reqheight() - 20  # border, focus ring and padding
                    button.configure(height=max(1, target - offset))
                else:
                    pady = int(round(button.winfo_fpixels(str(button.cget("pady")) or "0")))
                    for _step in range(8):
                        if button.winfo_reqheight() >= target: break
                        pady += 1; button.configure(pady=pady)
        except (tk.TclError, ValueError):
            logging.getLogger("saber.ignored").debug("Button heights left as they were", exc_info=True)

    def _fit_panel_to_view(self, panel, margin):
        """Keep a full-width panel inside the part of the page the user sees. Another tab of the same notebook can make
        the scrolled page wider than the window; the panel then ends at the visible edge (its toolbars wrap there)
        instead of running under the edge. In Arabic the extra space goes on the left (arabic_ui mirrors padx)."""
        state = {"extra": None, "pending": False}

        def scroll_parts():
            page = panel
            while page is not None and not getattr(page.master, "_saber_scroll_page", False): page = page.master
            return (page, page.master) if page is not None else (None, None)

        def fit():
            state["pending"] = False
            page, view = scroll_parts()
            if page is None or not panel.winfo_exists(): return
            extra = max(0, page.winfo_width() - view.winfo_width())
            if extra == state["extra"]: return
            state["extra"] = extra
            panel.pack_configure(padx=(margin, margin + extra))

        def schedule(_event=None):
            if state["pending"]: return
            state["pending"] = True
            panel.after_idle(fit)
        page, view = scroll_parts()
        if page is not None:
            page.bind("<Configure>", schedule, add="+"); view.bind("<Configure>", schedule, add="+")
        schedule()

    def _purchase_header_grid(self, parent, short_fields, wide_fields):
        """The Purchase Invoice header as ONE grid: label | field pairs in columns of equal width, labels right-aligned
        next to their field (mirrored in Arabic by arabic_ui), every input the same height. It shows 4, 2 or 1 pairs
        per row, chosen from the width the page actually shows (not the scrolled page width), so nothing is pushed
        out of view at 100-200% display scaling. The account / payment fields span a label and a field in 4-pair rows.
        Widgets are created in the same order as before and kept in purchase_form["header_widgets"] by label."""
        from tkinter import font as tkfont
        f = self.purchase_form
        grid = tk.Frame(parent, bg=LIGHT); grid.pack(side="left", anchor="nw")
        label_font = ("Segoe UI", 9, "bold")
        cells = []
        f["header_widgets"] = widgets = {}
        for kind, specs in (("short", short_fields), ("wide", wide_fields)):
            for text, make_widget in specs:
                label = tk.Label(grid, text=text, bg=LIGHT, fg=NAVY, font=label_font, anchor="e")
                label._purchase_field_key = text
                widget = make_widget(grid)
                # Let the grid allocate account widths; a large requested combo
                # width otherwise forces every column wide and creates extra rows.
                if isinstance(widget, (tk.Entry, ttk.Combobox)):
                    widget.configure(font=("Segoe UI", 9))
                    if kind == "wide": widget.configure(width=1)
                widgets[text] = widget
                cells.append((kind, label, widget))
        state = {"key": None, "pending": False, "details": False}

        def view_width():
            return max(1, parent.winfo_width())  # the panel is kept inside the visible page width (_fit_panel_to_view)

        def layout():
            state["pending"] = False
            if not grid.winfo_exists(): return
            advanced = {"Cost / Asset A/C", "VAT A/C", "Type"}
            if f["paid_by"].get() == PAID_BY[0]: advanced.add("Paid from A/C")  # asked for only when something is paid
            current = [cell for cell in cells if state["details"] or cell[1].__dict__.get("_purchase_field_key") not in advanced]
            for cell in cells:
                if cell not in current: cell[1].grid_remove(); cell[2].grid_remove()
            names = tuple(cell[1]._purchase_field_key for cell in current)
            measure = tkfont.Font(font=label_font)
            def positions(pairs):
                slot = 0
                for kind, label, widget in current:
                    width = 2 if kind == "wide" and pairs >= 4 and state["details"] else 1
                    if slot % pairs + width > pairs:
                        slot += pairs - slot % pairs
                    row, column = divmod(slot, pairs)
                    yield label, widget, row, column, width
                    slot += width

            def label_widths(pairs):
                widths = [0] * pairs
                for label, _widget, _row, column, _width in positions(pairs):
                    widths[column] = max(widths[column], label.winfo_reqwidth())
                return sum(widths)
            pair_gap = max(10, measure.measure("00"))      # space between two label | field pairs
            label_gap = max(5, measure.measure("0") // 2 + 3)  # space between a label and its field
            field_min = max(widget.winfo_reqwidth() for kind, _l, widget in current if kind == "short")
            unspanned_min = max(widget.winfo_reqwidth() for _kind, _l, widget in current)
            available = view_width()
            # Wide account selectors span multiple columns only in a four-pair grid.
            # At three/two pairs their own requested width must fit each field column.
            def minimum(n): return field_min if n >= 4 else unspanned_min
            def needed(n): return label_widths(n) + n * (label_gap + minimum(n)) + (n - 1) * pair_gap
            pairs = next((n for n in (4, 3, 2, 1) if needed(n) <= available), 1)
            field_width = max(minimum(pairs), (available - label_widths(pairs) - pairs * label_gap - (pairs - 1) * pair_gap) // pairs)
            key = (pairs, field_width, names)
            if key == state["key"]: return
            state["key"] = key
            target = max((w.winfo_reqheight() for _k, _l, w in current if isinstance(w, ttk.Combobox)), default=0)
            for column in range(8):
                used = column < 2 * pairs
                grid.grid_columnconfigure(column, weight=0, uniform="nz_field" if used and column % 2 else "",
                                          minsize=field_width if used and column % 2 else 0)
            def place(label, widget, row, pair, span=1):
                label.grid(row=row, column=2 * pair, sticky="e", padx=(pair_gap if pair else 0, label_gap), pady=1)
                extra = {}
                if isinstance(widget, tk.Entry) and target:  # tk.Entry is shorter than a ttk.Combobox: same height in the row
                    extra["ipady"] = max(0, (target - widget.winfo_reqheight()) // 2)
                widget.grid(row=row, column=2 * pair + 1, columnspan=span, sticky="ew", pady=1, **extra)
            for label, widget, row, column, width in positions(pairs):
                place(label, widget, row, column, span=2 * width - 1)

        def schedule(*_args):
            if state["pending"] or not grid.winfo_exists(): return
            state["pending"] = True
            grid.after_idle(layout)
        def show_details(shown):
            state["details"] = bool(shown); state["key"] = None; schedule()
        f["set_posting_details"] = show_details
        f["paid_by"].trace_add("write", schedule)
        parent.bind("<Configure>", schedule, add="+")
        schedule()
        return grid

    def build_purchases_page(self, page, totals_parent=None, cost_parent=None):
        f = {"id": None, "pdf": None, "vars": {k: tk.StringVar() for k in ("supplier", "number", "date", "due", "currency", "type", "taxable", "exempt", "rate", "vat", "account", "vat_account")}}
        v = f["vars"]; v["date"].set(self.fiscal_today()); v["currency"].set(main_currency(self,
                1)); v["type"].set("Purchases"); v["rate"].set(f"{vat_rate(self):g}"); v["account"].set("601100000"); v["vat_account"].set("44210")
        f["department"] = tk.StringVar(); f["project"] = tk.StringVar(); f["vat_typed"] = False; self.purchase_form = f
        f["use"] = tk.StringVar(value="Mixed (partial deduction)"); f["reverse"] = tk.BooleanVar(value=False)
        f["discount_percent"] = tk.StringVar(value="0"); f["discount_amount"] = tk.StringVar(value="0"); f["discount_mode"] = "percent"
        f["doc"] = tk.StringVar(value="Invoice")  # 2.9.54: Invoice / Return (goods back to the supplier) / Debit Note / Credit Note
        import desktop_design as design  # 2.9.134: a framed panel with a gold-marked title instead of the plain group box
        header_parent=page; header_view=None
        if totals_parent is not None:
            page._fit_invoice_content=True
            header_view,header_parent=self.scrollable_page(page,fit_width=True)
            header_view.pack(fill="x");header_view.grid_propagate(False)
        box_outer, box = design.panel(header_parent, pady=2); box_outer.pack(fill="x", padx=8, pady=(1, 1))
        if header_view is not None:
            def fit_header(_event=None):
                # Reserve physical space for the item toolbar, heading and rows
                # even when Arabic totals wrap onto an additional line.
                # Reserve five complete rows before expanding advanced header fields.
                sheet=f.get('items_sheet')
                tree=sheet.tree if sheet is not None else None
                row_height=int(ttk.Style(tree).lookup('Treeview','rowheight') or 28) if tree is not None else 28
                table_space=5*row_height+round(page.winfo_fpixels('1.25i'))
                height=min(header_parent.winfo_reqheight(),max(80,page.winfo_height()-table_space))
                if header_view.winfo_height()!=height:header_view.configure(height=height)
            page.bind('<Configure>',fit_header,add='+')
            header_parent.bind('<Configure>',fit_header,add='+')
            page.after_idle(fit_header)
        if totals_parent is None:
            PurchasesMixin._fit_panel_to_view(self, box_outer, 8)
        heading = tk.Frame(box, bg=LIGHT); heading.pack(fill="x", pady=(0, 1))
        find = tk.Frame(heading, bg=LIGHT); find.pack(side="left", padx=(0, 6))
        f["find"] = tk.StringVar()
        tk.Label(find, text="Find purchase", bg=LIGHT, fg=NAVY, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))
        f["find_box"] = ttk.Combobox(find, textvariable=f["find"], width=18); f["find_box"].pack(side="left")
        f["find_box"].bind("<<ComboboxSelected>>", lambda _e: self.purchase_found()); f["find_box"].bind("<KeyRelease>", lambda _e: self.filter_found_purchases())
        f["find_box"].bind("<Return>", lambda _e: self.purchase_found())
        self.action_button(heading, "Import Excel", self.import_purchases_excel).pack(side="left", padx=(6, 3))
        self.action_button(heading, "Excel Template", lambda: self.save_invoice_template("purchases")).pack(side="left", padx=3)
        lookup_options = tk.Frame(header_parent, bg=LIGHT)
        f["status_label"] = tk.Label(heading, text="DRAFT", bg=LIGHT, fg=NAVY, font=("Segoe UI",9,"bold"))
        f["status_label"].pack(side="right",padx=(8,0))
        self.action_button(heading, "Upload PDF", self.choose_purchase_pdf).pack(side="left", padx=3)
        self.action_button(heading, "View PDF", lambda: self.purchase_attachments()).pack(side="left", padx=3)  # 2.9.156: before and after Save
        f["edit_accounts_button"] = self.action_button(heading, "Accounts", self.edit_purchase_accounts)
        f["edit_accounts_button"].pack(side="left",padx=3)
        for button in heading.winfo_children():
            if isinstance(button, tk.Button): button._saber_compact = True
        f["org"] = tk.StringVar(value="Yes")
        tk.Label(lookup_options, text="Org", bg=LIGHT).pack(side="left")
        ttk.Combobox(lookup_options, textvariable=f["org"], values=("Yes", "No"), state="readonly", width=4).pack(side="left")
        f["org_filter"] = tk.StringVar(value="All")
        tk.Label(lookup_options, text="Find Org", bg=LIGHT).pack(side="left")
        org_filter = ttk.Combobox(lookup_options, textvariable=f["org_filter"], values=("All", "Yes", "No"), state="readonly", width=4)
        org_filter.pack(side="left")
        org_filter.bind("<<ComboboxSelected>>", lambda _event: self.load_purchases())
        # The existing controls and callbacks stay in the same order below.
        # Save and PDF review remain reachable while scrolling/editing the items.
        actions = tk.Frame(totals_parent or box, bg=LIGHT); actions.pack(side="top" if totals_parent is not None else "bottom", fill="x", padx=6)
        fields = tk.Frame(box, bg=LIGHT); fields.pack(side="top", fill="x", expand=True)
        f["paid_by"]=tk.StringVar(value=PAID_BY[0]); f["paid_account"]=tk.StringVar()
        f["paid_amount"]=tk.StringVar(value="")
        PurchasesMixin._purchase_header_grid(self, fields, [
            ("Supplier", lambda parent: ttk.Combobox(parent, textvariable=v["supplier"], width=12)),
            ("Supplier Invoice No.", lambda parent: tk.Entry(parent, textvariable=v["number"], width=10)),
            ("Date", lambda parent: self.date_entry(parent, v["date"], 10)),
            ("Due Date", lambda parent: self.date_entry(parent, v["due"], 10)),
            ("Currency", lambda parent: ttk.Combobox(parent, textvariable=v["currency"], values=self.currency_codes, state="readonly", width=6)),
            ("Type", lambda parent: ttk.Combobox(parent, textvariable=v["type"], values=["Purchases", "Assets"], state="readonly", width=9)),
            ("Document", lambda parent: ttk.Combobox(parent, textvariable=f["doc"], values=list(PURCHASE_DOCUMENTS), state="readonly", width=10)),
        ], [
            ("Cost / Asset A/C", lambda parent: self.account_search_box(parent, v["account"], 18, name_only=True)),
            ("VAT A/C", lambda parent: self.account_search_box(parent, v["vat_account"], 18, name_only=True)),
            ("Paid", lambda parent: ttk.Combobox(parent, textvariable=f["paid_by"], values=PAID_BY, state="readonly", width=18)),
            ("Paid from A/C", lambda parent: self.account_search_box(parent, f["paid_account"], 18, name_only=True)),
            ("VAT Treatment", lambda parent: ttk.Combobox(parent,textvariable=f["use"],values=list(PURCHASE_USES),state="readonly",width=23)),
        ])
        f["header_widgets"]["VAT Treatment"].bind("<<ComboboxSelected>>",lambda _e:self.purchase_amounts_changed("use"))
        if header_view is not None:
            def reveal_field(event):
                canvas=header_parent.master;widget=event.widget
                top=widget.winfo_rooty()-canvas.winfo_rooty()
                if top<0 or top+widget.winfo_height()>canvas.winfo_height():
                    bounds=canvas.bbox('all')
                    if bounds:canvas.yview_moveto(max(0,(canvas.canvasy(0)+top-4)/max(1,bounds[3])))
            for widget in f['header_widgets'].values():widget.bind('<FocusIn>',reveal_field,add='+')
        f["supplier_box"] = f["header_widgets"]["Supplier"]
        f["supplier_box"].bind("<KeyRelease>", lambda _e: self.filter_suppliers()); f["supplier_box"].bind("<<ComboboxSelected>>", lambda _e: self.purchase_supplier_chosen())
        doc_box = f["header_widgets"]["Document"]
        doc_box.bind("<<ComboboxSelected>>",lambda _e:self.purchase_doc_changed())
        card_bg = "white"
        totals_box = tk.Frame(totals_parent or page, bg=card_bg, padx=6, pady=2,
                              highlightthickness=1, highlightbackground="#DDE4EC")
        r2 = tk.Frame(header_parent, bg=card_bg)
        # Amount overrides are advanced controls; keep the live summary fixed.
        for label, key, width in (("Taxable Amount", "taxable", 12), ("Exempt Amount", "exempt", 11),
                                  ("VAT %", "rate", 5), ("VAT", "vat", 11)):
            field = tk.Frame(r2, bg=card_bg)
            field.pack(side="left", padx=(0, 8))
            tk.Label(field, text=label, bg=card_bg, fg=MUTED).pack(side="left")
            entry = tk.Entry(field, textvariable=v[key], width=width, justify="right")
            entry.pack(side="left", padx=(4, 0))
            entry.bind("<KeyRelease>", lambda _event, k=key: self.purchase_amounts_changed(k))

        summary = tk.Frame(totals_box, bg=card_bg)
        summary.pack(fill="x", pady=2)
        pairs = []
        for key, label in (
            ("gross_summary", "Total"), ("discount_value", "Discount"),
            ("ht_summary", "Total HT"), ("vat_summary", "VAT"), ("total", "TOTAL TTC"),
            ("paid_amount_entry", "Amount Paid"), ("paid_balance", "Balance Due"),
        ):
            value, pair_bg, caption = total_card(summary, label, key == "total"); pairs.append(value.master)
            if key == "discount_value":  # the discount is typed where it is shown
                editor, f["select_discount"] = invoice_discount_editor(
                    caption.master, f["discount_percent"], f["discount_amount"], self.purchase_discount_changed, caption=False)
                editor.pack(side="left", padx=(4, 0))
            if key == "paid_amount_entry":  # beside the total: filled when the invoice is paid, and can be changed
                value.destroy()
                f[key] = tk.Entry(pairs[-1], textvariable=f["paid_amount"], width=14, justify="right", font=("Segoe UI", 11, "bold"))
                f[key].bind("<KeyRelease>", lambda _event: self.purchase_paid_changed(typed=True))
                f[key].bind("<FocusOut>", lambda _event: self.purchase_paid_changed())
                f[key].pack(anchor="w", fill="x"); continue
            f[key] = value
        totals_strip(summary, pairs)
        f["discount_summary"] = tk.Label(totals_box, text="", bg=card_bg, fg=RED)
        f["discount_summary"].pack(side="bottom", anchor="w")
        f["discount_summary"].pack_forget()
        f["paid_by"].trace_add("write", lambda *_args: self.purchase_paid_changed())
        f["doc"].trace_add("write", lambda *_args: self.purchase_paid_changed())
        # Keep the invoice header focused on supplier, account and payment details.
        # The treatment/dimension controls are placed after the items table below,
        # where they remain part of this same invoice workflow and scroll together.
        tax_options=tk.LabelFrame(header_parent,text="VAT treatment and dimensions",bg=LIGHT,padx=6,pady=3)
        r2.pack(in_=tax_options,side="bottom",fill="x")
        lookup_options.pack(in_=tax_options, fill="x", pady=(0, 3))
        dimensions=tk.Frame(tax_options,bg=LIGHT); dimensions.pack(fill="x")
        self.dimension_selectors(dimensions,f["department"],f["project"])
        treatment=tk.Frame(tax_options,bg=LIGHT); treatment.pack(fill="x",pady=(2,0))
        tk.Label(treatment,text="Mixed prorates input VAT by taxable / total use.",bg=LIGHT,fg=MUTED).pack(side="left",padx=4)
        tk.Checkbutton(treatment,text="Reverse charge",variable=f["reverse"],bg=LIGHT).pack(side="left")
        f["not_deductible"]=tk.BooleanVar(value=False); place_tick(tax_tick(treatment,f["not_deductible"],LIGHT),side="left",padx=(10,0))
        items = tk.Frame(page, bg=card_bg, padx=6, pady=2,
                         highlightthickness=1, highlightbackground="#DDE4EC")
        items.pack(fill="both",expand=True,padx=8,pady=2,after=header_view or box_outer)
        if totals_parent is not None: totals_box.pack(fill="x", padx=8, pady=(1, 3))
        else: totals_box.pack(fill="x", padx=8, pady=(2,4), after=items)
        wh = tk.Frame(items, bg=card_bg)
        wh.pack(fill="x", pady=(0, 2))
        tk.Label(wh, text="Items", bg=card_bg, fg=NAVY, font=("Segoe UI", 10, "bold")).pack(
            side="left", padx=(0, 10)
        )
        warehouse = tk.Frame(wh, bg=card_bg)
        warehouse.pack(side="left", padx=(0, 4))
        f["warehouse"] = tk.StringVar()
        tk.Label(warehouse, text="Warehouse for all lines", bg=card_bg).pack(side="left")
        f["warehouse_box"] = ttk.Combobox(
            warehouse, textvariable=f["warehouse"], state="readonly", width=20
        )
        f["warehouse_box"].pack(side="left", padx=4)
        self.action_button(wh, "Add Item Line", self.purchase_add_line).pack(side="left", padx=6)
        tk.Button(wh, text="Delete Line", command=lambda: (f["items_sheet"].delete_selected(), self.purchase_items_changed()), bg="#8B1E1E", fg="white",
                border=0, padx=10, pady=5).pack(side="left", padx=2)
        # 2.9.150: "(F2)" is in the column title, as on the sales screen; the hint took a line from the table on small screens
        from desktop_brains import EditableSheet
        f["items_sheet"] = EditableSheet(self, items, [("line", "#", 35, "center"), ("item_code", "Item (F2)", 125, "w"), ("name", "Description", 410, "w"), ("quantity", "Qty", 70, "e"),
            ("unit", "Unit", 60, "center"), ("unit_cost", "Unit Price", 95, "e"), ("discount_percent", "Discount %", 85, "e"), ("vat_flag", "VAT", 50, "center"), ("total", "Net", 105, "e")],
            ["item_code", "name", "quantity", "unit", "unit_cost", "discount_percent", "vat_flag"], self.purchase_item_changed,
                    height=8)
        f["items_sheet"].tree._saber_flexible = {"name": 150, "item_code": 90}
        f["items_sheet"].tree.bind("<F2>", lambda _e: self.purchase_item_lookup())
        f["items_sheet"].tree.master.pack_configure(expand=True, fill="both", padx=0, pady=(1, 0))
        self.action_button(tax_options, "Delete / void multiple purchases", self.delete_multiple_purchases).pack(anchor="w")
        tax_options.pack_forget()
        more_state={"shown":False}
        def toggle_purchase_more():
            more_state["shown"]=not more_state["shown"]
            f["set_posting_details"](more_state["shown"])
            if more_state["shown"]:
                tax_options.pack(fill="x",padx=8,pady=(2,3),after=box_outer if header_view is not None else items)
                if header_view is not None:
                    header_parent.master.after_idle(lambda:header_parent.master.yview_moveto(1))
                more_button.config(text="Less ▴")
            else:
                tax_options.pack_forget(); more_button.config(text="More ▾")
        r4 = tk.Frame(actions, bg=LIGHT); r4.pack(side="top", fill="x", pady=(2, 0))
        r5 = tk.Frame(header_parent, bg=LIGHT); r5.pack(in_=tax_options, side="top", fill="x", pady=(1, 0))
        more_button=self.action_button(r4,"More ▾",toggle_purchase_more); more_button.pack(side="left",padx=(0,4))
        f["pdf_label"] = tk.Label(r5, text="No PDF", bg=LIGHT, fg=MUTED)
        self.action_button(r4, "New", self.new_purchase).pack(side="left", padx=(0, 3))
        tk.Button(r4, text="Save Purchase", command=self.save_purchase, bg=GOLD, fg=NAVY, border=0, padx=18, pady=6, font=("Segoe UI", 9, "bold")).pack(side="left", padx=3)
        tk.Button(r4, text="Delete", command=self.delete_purchase, bg=RED, fg="white", border=0, padx=12, pady=6).pack(side="left", padx=3)
        tk.Button(r4, text="Return (goods back)", command=self.return_open_purchase, bg=NAVY, fg="white", border=0, padx=10, pady=6, font=("Segoe UI", 9, "bold")).pack(side="left", padx=3)
        tk.Button(r4, text="Auto Calculate", command=self.purchase_auto_calculate, bg=NAVY, fg="white", border=0, padx=12, pady=6).pack(side="left", padx=3)  # 2.9.90
        free_read = self.action_button(r5, "Free PDF Read", self.ai_read_purchase_pdf); free_read.pack(side="left", padx=3)
        self.action_button(r5, "Attachments", lambda: self.purchase_attachments()).pack(side="left", padx=3)
        tk.Button(r5, text="Cancel Purchase", command=self.cancel_purchase, bg=RED, fg="white", border=0, padx=12, pady=6).pack(side="left", padx=3)  # 2.9.97 (under More: Delete is the daily button)
        self.azure_button(r5, self.azure_read_purchase, free_read)  # 2.9.120: only where Azure is set up
        ocr_notice=tk.Label(r5, text="Review OCR values before saving.", bg=LIGHT, fg=RED, justify="left")
        ocr_notice.pack(side="left", padx=6)
        r5.bind('<Configure>',lambda _e:ocr_notice.configure(wraplength=max(180,r5.winfo_width()-540)),add='+')
        f["pdf_label"].pack(side="left", padx=8)
        for row in (heading, r4, r5, wh):
            for button in row.winfo_children():
                if isinstance(button, tk.Button):
                    button._saber_even = True
                    button._saber_compact = True
            PurchasesMixin._keep_button_heights_even(row)
        cost = tk.LabelFrame(cost_parent or page, text="Cost on Purchase (customs / freight / insurance) for the selected purchase", bg=LIGHT, padx=8, pady=4); cost.pack(fill="x", padx=8, pady=3)
        f["lc"] = {k: tk.StringVar() for k in ("freight", "insurance", "customs_duties", "customs_group_1", "customs_group_2", "broker_fees", "other_costs",
                                               "import_vat", "customs_declaration_no", "party_name")}
        f["lc"]["party_name"].set("")
        f["lc_payment_method"] = tk.StringVar(value="On Account (Not Cash)")
        f["lc_cash_account"] = tk.StringVar()
        import chart_extra
        f["lc_accounts"] = {key: tk.StringVar(value=code) for key, code in chart_extra.LANDED_COST_ACCOUNTS.items()}
        from landed_costs import COMPONENTS
        f["lc_currency"] = tk.StringVar(value="USD")
        f["lc_rate"] = tk.StringVar()
        f["lc_usd"] = {key: tk.StringVar() for key, _ in COMPONENTS}
        f["lc_lbp"] = {key: tk.StringVar() for key, _ in COMPONENTS}
        settings = tk.Frame(cost, bg=LIGHT); settings.pack(fill="x", pady=4)
        tk.Label(settings, text="Posting currency", bg=LIGHT).pack(side="left")
        ttk.Combobox(settings, textvariable=f["lc_currency"], values=["USD", "LBP"], state="readonly", width=7).pack(side="left", padx=6)
        tk.Label(settings, text="LBP per USD", bg=LIGHT).pack(side="left")
        tk.Entry(settings, textvariable=f["lc_rate"], width=14).pack(side="left", padx=6)
        tk.Label(settings, text="Enter the reviewed exchange rate for these costs.", bg=LIGHT, fg=MUTED).pack(side="left")
        grid = tk.Frame(cost, bg=LIGHT); grid.pack(fill="x", pady=4)
        for col, title in enumerate(("Cost component", "USD amount", "LBP amount", "Allocation")):
            tk.Label(grid, text=title, bg=LIGHT, fg=NAVY, font=("Segoe UI", 9, "bold")).grid(row=0, column=col, sticky="w", padx=6, pady=4)
        for index, (key, label) in enumerate(COMPONENTS, 1):
            tk.Label(grid, text=label, bg=LIGHT).grid(row=index, column=0, sticky="w", padx=6, pady=2)
            tk.Entry(grid, textvariable=f["lc_usd"][key], width=17, justify="right").grid(row=index, column=1, padx=6, pady=2)
            tk.Entry(grid, textvariable=f["lc_lbp"][key], width=17, justify="right").grid(row=index, column=2, padx=6, pady=2)
            allocation = "VAT return, excluded from item cost" if key == "import_vat" else "Items subject to customs" if key.startswith("customs_group") else "All items by purchase value"
            tk.Label(grid, text=allocation, bg=LIGHT, fg=MUTED).grid(row=index, column=3, sticky="w", padx=6)
        f["lc_preview"] = tk.Label(cost, text="", bg=LIGHT, fg=NAVY, anchor="w", justify="left")
        f["lc_preview"].pack(fill="x", pady=4)
        for var in [*f["lc_usd"].values(), *f["lc_lbp"].values(), f["lc_currency"], f["lc_rate"]]:
            var.trace_add("write", lambda *_: self.preview_landed_cost())
        c2 = tk.Frame(cost, bg=LIGHT); c2.pack(fill="x", pady=(4, 0))
        tk.Label(c2, text="Declaration No.", bg=LIGHT).pack(side="left"); tk.Entry(c2, textvariable=f["lc"]["customs_declaration_no"], width=14).pack(side="left", padx=(3, 8))
        tk.Label(c2, text="Paid to", bg=LIGHT).pack(side="left"); f["lc_party_box"] = ttk.Combobox(c2, textvariable=f["lc"]["party_name"], width=28); f["lc_party_box"].pack(side="left", padx=(3, 8))
        payment = tk.Frame(cost, bg=LIGHT); payment.pack(fill="x", pady=3)
        tk.Label(payment, text="Payment Mode", bg=LIGHT).pack(side="left")
        ttk.Combobox(payment, textvariable=f["lc_payment_method"], values=PAID_BY, state="readonly", width=22).pack(side="left", padx=6)
        tk.Label(payment, text="Paid from", bg=LIGHT).pack(side="left")
        self.account_search_box(payment, f["lc_cash_account"], 20, name_only=True).pack(side="left", padx=6)
        actions = tk.Frame(cost, bg=LIGHT); actions.pack(fill="x", pady=3)
        attachments = tk.Frame(cost, bg=LIGHT); attachments.pack(fill="x", pady=3)
        tk.Button(actions, text="Add Cost on Purchase", command=self.save_landed_cost, bg=GOLD, fg=NAVY, border=0, padx=12, pady=5, font=("Segoe UI", 9, "bold")).pack(side="left", padx=3)
        self.action_button(actions, "Edit Cost Accounts", self.edit_landed_cost_accounts).pack(side="left", padx=3)
        self.action_button(attachments, "Import Customs Excel", self.import_customs_excel).pack(side="left", padx=3)
        self.action_button(attachments, "Attach Customs PDF", self.attach_customs_pdf).pack(side="left", padx=3)
        f["lc_label"] = tk.Label(cost, text="", bg=LIGHT, fg=NAVY, anchor="w"); f["lc_label"].pack(fill="x", padx=8)
        report_bar = tk.Frame(cost, bg=LIGHT); report_bar.pack(fill="x", pady=4)
        self.action_button(report_bar, "Cost breakdown PDF", lambda: self.landed_cost_report("pdf")).pack(side="left", padx=3)
        self.action_button(report_bar, "Cost breakdown Excel", lambda: self.landed_cost_report("xlsx")).pack(side="left", padx=3)
        f["pdf_label"].configure(wraplength=600,justify="left")
        flow_toolbars(heading,treatment,r4,r5,wh,r2,summary,
                      settings,c2,payment,actions,attachments,report_bar)
        v["currency"].trace_add("write", lambda *_args: self.purchase_amounts_changed("none"))
        self.purchase_amounts_changed("none")

    def purchase_add_line(self):
        """2.9.150: a new line opens on its item cell, ready to type (the text used to go to the field used before)."""
        sheet = self.purchase_form["items_sheet"]; iid = self.purchase_item_line()
        sheet.tree.focus_set(); sheet.edit(iid, "item_code")

    def purchase_item_line(self, row=None):
        f = self.purchase_form; row = row or {"item_code": "", "name": "", "quantity": 1, "unit": "", "unit_cost": 0, "discount_percent": 0}
        row.setdefault("vat_flag", "Yes")
        self.purchase_item_total(row); iid = f["items_sheet"].insert(row); f["items_sheet"].tree.selection_set(iid); f["items_sheet"].tree.focus(iid); return iid

    def purchase_item_total(self, row):
        qty = _decimal(row.get("quantity")); cost = _decimal(row.get("unit_cost")); percent = _decimal(row.get("discount_percent"))
        row["total"] = _cent(qty * cost * (1 - percent / 100))
        price = f"{cost:,.2f}" if cost == _cent(cost) else f"{cost:,.4f}"
        row["_display"] = {"quantity": f"{qty:g}", "unit_cost": price, "discount_percent": f"{percent:g}" if percent else "", "total": f'{row["total"]:,.2f}',
                           "vat_flag": row.get("vat_flag") or "Yes"}

    def purchase_item_changed(self, iid, key, text):
        row = self.purchase_form["items_sheet"].rows[iid]
        if key in ("item_code", "name"):
            if key == "item_code":
                item = self.item_by_code(text)
            else:
                try:
                    item = next((i for i in self.inventory_lookup_rows() if i["name"].casefold() == text.strip().casefold()), None)
                except RuntimeError:
                    item = None
            if item: row.update(item_code=item["sku"], name=item["name"], unit=item["unit"], unit_cost=row.get("unit_cost") or item["average_cost"])
            elif key == "item_code" and text:  # 2.9.159: the cell is emptied and the name comes next (the message came back at every click)
                messagebox.showwarning("Purchases", f"Item {text} was not found. Type the item name instead: a new item is created on saving.")
                row["item_code"] = ""; return True
            else: row[key] = text.strip()
        elif key == "unit": row["unit"] = text.strip()
        elif key == "vat_flag": row["vat_flag"] = "No" if text.strip().casefold() in ("no", "n", "0", "0%", "exempt", "x", "-") else "Yes"
        else:
            value = _num(text, None)
            if value is None or value < 0: messagebox.showwarning("Purchases", "Enter a positive number"); return False
            row[key] = value
        self.purchase_item_total(row); self.purchase_items_changed()

    def purchase_items_changed(self):
        f = self.purchase_form; rows = [r for r in f["items_sheet"].ordered() if (r.get("item_code") or r.get("name")) and _num(r.get("quantity"))]
        if rows:
            f["vars"]["taxable"].set(f'{sum(r["total"] for r in rows if r.get("vat_flag", "Yes") != "No"):.2f}')
            if any(r.get("vat_flag") == "No" for r in rows):  # 2.9.87: lines without VAT make the exempt amount
                f["vars"]["exempt"].set(f'{sum(r["total"] for r in rows if r.get("vat_flag") == "No"):.2f}')
            self.purchase_amounts_changed("taxable")

    def purchase_auto_calculate(self):
        """2.9.90 (owner): the amounts worked out again - taxable / exempt from the item lines (VAT Yes / No), then
        VAT = (taxable - discount) x VAT %, and the total TTC. Use it when a PDF total was read wrongly."""
        f = self.purchase_form; v = f["vars"]
        self.purchase_items_changed()
        taxable = _decimal(v["taxable"].get()); rate = _decimal(v["rate"].get())
        exempt = _decimal(v["exempt"].get())
        try: discount = self.purchase_discount(taxable if f.get("legacy_discount") else taxable + exempt)
        except ValueError as exc: return messagebox.showwarning("Purchases", str(exc))
        net_taxable, _ = _discounted_bases(taxable, exempt, discount, f.get("legacy_discount"))
        v["vat"].set(f"{_cent(net_taxable * rate / 100):.2f}"); f["vat_typed"] = False; f["pdf_vat_review"] = False
        self.purchase_amounts_changed("none")
        return float(v["vat"].get())

    def purchase_discount_changed(self, mode):
        self.purchase_form["legacy_discount"] = False
        self.purchase_form["discount_mode"] = mode
        self.purchase_amounts_changed("discount")

    def purchase_discount(self, base):
        f = self.purchase_form
        mode = f["discount_mode"]
        try:
            value = _decimal(f["discount_" + mode].get())
        except ArithmeticError as exc:
            raise ValueError("Enter a numeric discount") from exc
        if not value.is_finite() or value < 0 or (mode == "percent" and value > 100):
            raise ValueError("Discount must be between 0% and 100%, or a positive amount")
        discount = _cent(base * value / 100 if mode == "percent" else value)
        if discount > base:
            raise ValueError("The discount cannot be more than the total")
        return discount

    def purchase_item_lookup(self):
        iid, row = self.purchase_form["items_sheet"].selected()
        if not row: return
        try:
            products = self.inventory_lookup_rows()
        except RuntimeError as exc:
            return messagebox.showerror("Purchases", str(exc))
        window = tk.Toplevel(self); window.title("Items - F2"); window.geometry("640x420"); window.configure(bg=LIGHT); window.transient(self); window.grab_set()
        search = tk.StringVar(); entry = tk.Entry(window, textvariable=search, width=40); entry.pack(padx=10, pady=8); entry.focus_set()
        list_frame = tk.Frame(window, bg=LIGHT); list_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        tree = ttk.Treeview(list_frame, columns=("sku", "name", "unit", "cost"), show="headings")
        yscroll = ttk.Scrollbar(list_frame, orient="vertical", command=tree.yview)
        xscroll = ttk.Scrollbar(list_frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
        tree.grid(row=0, column=0, sticky="nsew"); yscroll.grid(row=0, column=1, sticky="ns"); xscroll.grid(row=1, column=0, sticky="ew")
        list_frame.grid_rowconfigure(0, weight=1); list_frame.grid_columnconfigure(0, weight=1)
        for key, label, width in (("sku", "Item Code", 130), ("name", "Item Name", 390), ("unit", "Unit", 75), ("cost", "Average Cost", 120)):
            tree.heading(key, text=label); tree.column(key, width=width, minwidth=65, stretch=key == "name", anchor="e" if key == "cost" else "w")
        def fill(*_a):
            tree.delete(*tree.get_children()); text = search.get().casefold()
            for i in products:
                if i["active"] and (not text or text in f'{i["sku"]} {i["name"]} {i.get("category") or ""}'.casefold()): tree.insert("", "end",
                        values=(i["sku"], i["name"], i["unit"], f'{i["average_cost"]:,.4f}'))
        def choose(_e=None):
            if tree.selection(): self.purchase_item_changed(iid, "item_code", tree.item(tree.selection()[0], "values")[0]); self.purchase_form["items_sheet"].refresh(iid); window.destroy()
        search.trace_add("write", fill); tree.bind("<Double-1>", choose); tree.bind("<Return>", choose); fill(); search_arrows(entry, tree, choose, search)  # 2.9.78

    def filter_found_purchases(self):
        from desktop import row_matches_search
        f = self.purchase_form; typed = f["find"].get().strip(); choices = list(f.get("find_map", {}))
        f["find_box"]["values"] = [c for c in choices if row_matches_search((c,),typed)]

    def purchase_doc_changed(self):
        doc = self.purchase_form["doc"].get()
        notes = {"Return": "RETURN: goods go back to the supplier (stock out); the supplier owes the amount. Add the returned items below.",
                 "Credit Note": "CREDIT NOTE: a discount from the supplier, no stock movement.",
                 "Debit Note": "DEBIT NOTE: an extra charge from the supplier, no stock movement."}
        self.purchase_form["pdf_label"].config(text=notes.get(doc, "No PDF"), fg=RED if doc in notes else MUTED)

    def return_open_purchase(self):
        """Purchases screen: send goods of the open purchase invoice back to the supplier (2.9.49)."""
        invoice_id = getattr(self, "purchase_form", {}).get("id")
        if not invoice_id: return messagebox.showwarning("Return", "Open the posted purchase invoice first (Find), then press Return.")
        return self.return_selected_invoice(invoice_id)

    def purchase_found(self):
        f = self.purchase_form; invoice_id = f.get("find_map", {}).get(f["find"].get())
        if not invoice_id:
            matches=list(f["find_box"]["values"])
            if len(matches)==1: f["find"].set(matches[0]); invoice_id=f.get("find_map",{}).get(matches[0])
        if not invoice_id: return
        f["selected_id"] = str(invoice_id)
        self.edit_purchase(); self.purchase_selected()

    def import_purchases_excel(self):
        from importer import read_invoice_lines
        path = filedialog.askopenfilename(filetypes=[("Excel", "*.xlsx *.xlsm")])
        if not path: return
        try: invoices = read_invoice_lines(path, "purchases")
        except Exception as exc: return messagebox.showerror("Import Purchases", f"The Excel file could not be read: {exc}")
        if not messagebox.askyesno("Import Purchases", f"Import {len(invoices)} purchase invoice(s)? Items that do not exist are created automatically."): return
        done = 0; created = 0; errors = []
        for invoice in invoices:
            try:
                lines = []
                for line in invoice["lines"]:
                    before = len(self.__dict__.get("inventory_rows", []))
                    item = resolve_item(self, line["description"], line.get("unit") or "unit", line.get("item_code") or None)
                    if not self.item_by_code(item["sku"]): created += 1
                    cost = line["unit_price"] * (1 - (line.get("discount_percent") or 0) / 100)
                    lines.append({"item_code": item["sku"], "description": item["name"], "quantity": line["quantity"], "unit": line.get("unit") or item.get("unit"), "unit_price": round(cost, 4),
                                  "vat_rate": line.get("vat_rate", vat_rate(self)), "discount_percent": line.get("discount_percent") or 0, "warehouse": invoice.get("warehouse") or "MAIN"})
                self.client.create_manual_invoice({"invoice_number": invoice["invoice_number"], "invoice_date": invoice["invoice_date"], "party_name": invoice["party_name"], "kind": "purchases",
                                                   "currency": invoice["currency"], "status": "posted", "source_file": Path(path).name}, lines); done += 1
                self.load_inventory()
            except Exception as exc: errors.append(f"{invoice['invoice_number']}: {exc}")
        notify_new_items(self, "Import Purchases")  # 2.9.86: which items were new
        (messagebox.showwarning if errors else messagebox.showinfo)("Import Purchases",
                f"{done} purchase(s) imported and received into stock; {created} new item(s) created." + ("\n" + "\n".join(errors[:12]) if errors else ""))
        self.load_purchases(); PurchasesMixin._refresh_loaded_invoice_reports(self)

    def filter_suppliers(self):
        f = self.purchase_form; typed = f["vars"]["supplier"].get().strip().casefold(); names = list(f.get("supplier_map", {}))
        f["supplier_box"]["values"] = [n for n in names if typed in n.casefold()] if typed else names

    def purchase_supplier_chosen(self):
        f = self.purchase_form; party = f.get("supplier_map", {}).get(f["vars"]["supplier"].get())
        if party and party.get("currency"): f["vars"]["currency"].set(party["currency"])
        if party and not f.get("id"):  # 2.9.120: posted like this supplier's last invoice
            note = PurchasesMixin.apply_purchase_rule(self, party["name"], party.get("mof_number") or party.get("tax_number"))
            if note: f["pdf_label"].config(text=note, fg=NAVY)

    def apply_purchase_rule(self, name, number=None, text="", lines=()):
        """2.9.120: fill the posting the program learned for this supplier (or the account of similar lines). Returns what was done."""
        from desktop_common import account_label
        f = self.purchase_form; v = f["vars"]
        try: found = self.client.posting_suggestion("purchase", name, number, text, lines)
        except (RuntimeError, OSError, ValueError, AttributeError): return ""
        if not isinstance(found, dict): return ""  # an old data service
        rule = found.get("rule"); account = found.get("account")
        if rule:
            data = rule["data"]
            v["type"].set("Assets" if data.get("entry_type") == "assets" else "Purchases")
            if data.get("expense_account"): v["account"].set(account_label(self, data["expense_account"]))
            if data.get("vat_account"): v["vat_account"].set(account_label(self, data["vat_account"]))
            use = next((label for label, key in PURCHASE_USES.items() if key == data.get("vat_use")), None)
            if use: f["use"].set(use)
            f["reverse"].set(data.get("vat_treatment") == "reverse_charge")
            for key, variable, choices in (("department", f["department"], self.department_choices), ("project", f["project"], self.project_choices)):
                code = data.get(key) or ""
                match = next((c for c in choices() if self.dimension_code(c) == code), None) if code else None
                if match: variable.set(match)
            method = data.get("payment_method") or ""
            if method in PAID_BY and "paid_by" in f:
                f["paid_by"].set(method); f["paid_account"].set(account_label(self, data.get("payment_account") or "") if method != PAID_BY[0] else "")
            if "not_deductible" in f: f["not_deductible"].set(bool(data.get("not_deductible")))
            return (f"Posted like {rule.get('last_reference') or 'the last invoice'} of {rule['label']} "
                    f"(learned from {rule['times']} invoice(s)) - check before Save")
        if account and account.get("code") and float(account.get("confidence") or 0) >= 0.6 and v["account"].get().split(" - ", 1)[0].strip() in ("", "601100000"):
            code = account["code"]
            if account.get("parent"):  # a keyword category: its 9-digit account, opened under the chart account when missing
                try:
                    known = {str(a.get("code")) for a in self.client.accounts()}
                    if code not in known: self.client.save_account({"code": code, "name_en": account.get("name") or f"Expense {code}", "type": "expense",
                                                                     "parent_code": account["parent"] if account["parent"] in known else ""})
                except (RuntimeError, OSError, ValueError): code = account["parent"]
            v["account"].set(account_label(self, code))
            return f"Account {code} suggested ({account['source']}) - check before Save"
        return ""

    def purchase_amounts_changed(self, key):
        f = self.purchase_form; v = f["vars"]
        if key == "vat": f["vat_typed"] = True
        if key in ("taxable", "rate", "discount") and not f.get("pdf_vat_review"): f["vat_typed"] = False
        taxable = _decimal(_num(v["taxable"].get()) or 0); exempt = _decimal(_num(v["exempt"].get()) or 0); rate = _decimal(_num(v["rate"].get()) or 0)
        try: discount=self.purchase_discount(taxable if f.get("legacy_discount") else taxable + exempt)
        except ValueError as exc:
            f["discount_summary"].config(text=str(exc))
            f["discount_summary"].pack(side="bottom", anchor="w")
            for key in ("discount_value", "ht_summary", "vat_summary", "total", "paid_balance"):
                if key in f: f[key].config(text="—")
            return
        net_taxable, _ = _discounted_bases(taxable, exempt, discount, f.get("legacy_discount"))
        if not f["vat_typed"] and not f.get("pdf_vat_review"): v["vat"].set(f"{_cent(net_taxable * rate / 100):.2f}" if taxable else "")
        vat = _decimal(_num(v["vat"].get()) or 0)
        rows=[r for r in f["items_sheet"].ordered() if (r.get("item_code") or r.get("name"))] if "items_sheet" in f else []
        line_discount=sum(_cent(_decimal(r.get('quantity'))*_decimal(r.get('unit_cost')))-_cent(_decimal(r.get('total'))) for r in rows)
        f["gross_summary"].config(text=f"{taxable+exempt+line_discount:,.2f}")
        f["discount_summary"].pack_forget()
        f["discount_value"].config(text=f"{discount+line_discount:,.2f}")
        f["ht_summary"].config(text=f"{taxable+exempt-discount:,.2f}")
        f["vat_summary"].config(text=f"{vat:,.2f}")
        f["total"].config(text=f"{taxable+exempt-discount+vat:,.2f} {v['currency'].get()}")
        f["total_value"] = _cent(taxable+exempt-discount+vat)
        PurchasesMixin.purchase_paid_changed(self)

    def purchase_paid_changed(self, typed=False):
        """Amount Paid and Balance Due beside the total. Paid by cash, bank, cheque or card: the full total is filled in and
        follows the total until another amount is typed. On account, or a credit note / return: nothing is paid."""
        f = self.purchase_form
        if "paid_balance" not in f or f.get("paid_busy"): return
        f["paid_busy"] = True
        try:
            total = f.get("total_value", Decimal(0)); shown = f["paid_amount"].get().strip()
            follows = shown.lower() in ("", "full") or shown == f.get("paid_filled")
            account = f["paid_account"].get().split(" - ", 1)[0].strip(); method = f["paid_by"].get()
            if method == PAID_BY[0] or f["doc"].get() in ("Return", "Credit Note"):
                f["paid_amount"].set("0.00"); f["paid_filled"] = "0.00"; paid = Decimal(0)
                if account and account == f.get("paid_account_filled"): f["paid_account"].set("")
                f["paid_account_filled"] = None; f["paid_amount_entry"].config(state="disabled")
            else:
                f["paid_amount_entry"].config(state="normal")
                if not account or account == f.get("paid_account_filled"):  # the account the payment will be taken from
                    f["paid_account_filled"] = default_account_code(self, "cash") if method == "Cash" else "512"
                    f["paid_account"].set(account_label(self, f["paid_account_filled"]))
                if follows and not typed:
                    f["paid_filled"] = f"{total:,.2f}"; f["paid_amount"].set(f["paid_filled"]); shown = f["paid_filled"]
                try: paid = total if shown.lower() in ("", "full") else _cent(shown.replace(",", ""))
                except (InvalidOperation, ValueError): paid = None
            valid = paid is not None and paid.is_finite() and 0 <= paid <= total
            f["paid_balance"].config(text=f"{total - paid:,.2f}" if valid else "Check amount", fg=NAVY if valid else RED)
        finally: f["paid_busy"] = False

    def new_purchase(self):
        f = self.purchase_form; v = f["vars"]; f["id"] = None; f["pdf"] = None; f["pdf_pending_invoice_id"] = None
        f["org"].set("Yes")
        if "not_deductible" in f: f["not_deductible"].set(False)
        f["vat_typed"] = False; f["pdf_vat_review"] = False; f["pdf_suggested_type"] = ""; f["pdf_review_warnings"] = []
        for key in ("supplier", "number", "due", "taxable", "exempt", "vat"): v[key].set("")
        v["date"].set(self.fiscal_today()); v["rate"].set("11"); v["type"].set("Purchases"); v["account"].set("601100000"); f["department"].set("(none)"); f["project"].set("(none)")
        f["use"].set("Mixed (partial deduction)"); f["reverse"].set(False)
        f["legacy_discount"] = False
        f["select_discount"]("percent"); f["discount_mode"]="percent"; f["discount_percent"].set("0"); f["discount_amount"].set("0")
        if "doc" in f: f["doc"].set("Invoice")
        if "paid_by" in f: f["paid_amount"].set(""); f["paid_account"].set(""); f["paid_by"].set(PAID_BY[0])
        f["pdf_label"].config(text="No PDF", fg=MUTED); f["selected_id"] = None; f["pdf_mof"] = None; f["utilities_answer"] = None
        from desktop_document_pane import nothing_beside
        nothing_beside(self, f.get("find_box"))
        if "status_label" in f: f["status_label"].config(text="DRAFT")
        f["items_sheet"].clear(); f["find"].set("")
        self.purchase_amounts_changed("none")

    def choose_purchase_pdf(self):
        path = filedialog.askopenfilename(filetypes=[("PDF invoice", "*.pdf"), ("Images", "*.png *.jpg *.jpeg")])
        if not path: return
        f = self.purchase_form
        try:
            size = Path(path).stat().st_size
            if not size or size > 15 * 1024 * 1024:
                raise ValueError("Choose a non-empty file smaller than 15 MB")
        except (OSError, ValueError) as exc:
            return messagebox.showerror("Purchase PDF", f"Could not select this file: {exc}")
        if f.get("id"):
            try:
                self.client.upload_attachment(f["id"], Path(path).name, mimetypes.guess_type(path)[0] or "application/pdf", Path(path).read_bytes())
            except Exception as exc:
                return messagebox.showerror("Purchase PDF", f"Could not confirm the PDF attached to purchase {f['id']}: {exc}\nCheck Attachments before trying again.")
            f["pdf"] = None
            f["pdf_label"].config(text=f"{Path(path).name} attached to purchase {f['id']}", fg=NAVY)
            from desktop_document_pane import show_file_beside
            show_file_beside(self, f.get("find_box"), "Attached", path)
            self.load_purchases()
            return
        if path.lower().endswith((".pdf", ".png", ".jpg", ".jpeg")):  # 2.9.85: read off the screen; 2.9.118: photos are read too
            prepare_pdf_reading(self)
            return run_with_progress(self, "Purchase PDF", lambda _progress, _cancel: read_invoice_pdf(path, cancel=_cancel),
                                     lambda data: PurchasesMixin._apply_purchase_pdf(self, path, data))
        PurchasesMixin._apply_purchase_pdf(self, path, None)

    def _apply_purchase_pdf(self, path, data):
        from desktop_stage3_common import review_handwriting
        if data is not None:
            data = review_handwriting(self, path, data, force=True, direct=not self.purchase_form.get("id"))  # 2.9.157: no window when the reading is sure
            if data is None: return
        f = self.purchase_form; v = f["vars"]
        if data and data.get("intake_reviewed") and "doc" in f:
            f["doc"].set({"credit_note":"Credit Note","debit_note":"Debit Note"}.get(data.get("document_type"),"Invoice"))
        f["pdf"] = path; f["pdf_suggested_type"] = ""
        from desktop_document_pane import show_file_beside
        show_file_beside(self, f.get("find_box"), (data or {}).get("read_note") or "To save", path)
        f["pdf_review_warnings"] = list((data or {}).get("review_warnings") or [])
        if data is not None:
            f["pdf_suggested_type"] = data.get("suggested_type") or ""
            if not f["id"]:
                f["pdf_vat_review"] = True
                f["vat_typed"] = True
                v["vat"].set(f'{data["vat"]:.2f}' if data.get("vat") is not None else "")
                if data.get("invoice_number") and not v["number"].get(): v["number"].set(data["invoice_number"])
                elif not v["number"].get():
                    typed = simpledialog.askstring(
                        "Purchase invoice number",
                        "The PDF number could not be read. Enter the invoice number as printed, or leave it for later.",
                        parent=self,
                    )
                    if str(typed or "").strip(): v["number"].set(typed.strip())
                if data.get("invoice_date"): v["date"].set(data["invoice_date"])
                elif v["date"].get() == self.fiscal_today(): v["date"].set("")
                v["currency"].set(data.get("currency") or "")
                subtotal=data.get("subtotal")
                if data.get("taxable_subtotal") is not None and "exempt" in v and not v["taxable"].get():  # 2.9.85: rows with and without VAT
                    v["taxable"].set(f'{data["taxable_subtotal"]:.2f}'); v["exempt"].set(f'{data["exempt_subtotal"]:.2f}')
                elif subtotal is not None and not v["taxable"].get(): v["taxable"].set(f'{subtotal:.2f}')
                chosen = bool(v["supplier"].get())
                if data.get("party_name") and not chosen: v["supplier"].set(data["party_name"])
                supplier_note = PurchasesMixin.supplier_from_pdf(self, data, chosen)
                item_note = self.add_purchase_pdf_items(data)
                self.purchase_amounts_changed("none")
                import posting_rules  # 2.9.120: how this supplier's invoices were posted before
                party = f.get("supplier_map", {}).get(v["supplier"].get())
                rule_note = PurchasesMixin.apply_purchase_rule(self, v["supplier"].get(), (party or {}).get("mof_number") or posting_rules.numbers_in(data.get("text") or ""),
                                                     data.get("text") or "", [i.get("description") for i in data.get("items") or []])
                if rule_note: item_note = f"{item_note}; {rule_note}"
                if supplier_note: item_note = f"{supplier_note}; {item_note}"
                from desktop_stage3_common import utilities_use
                utilities_note = utilities_use(f, data)
                if utilities_note: item_note = f"{utilities_note}; {item_note}"
            suggestion=f["pdf_suggested_type"]
            label_text=(f"{Path(path).name}: {data.get('notes', '')}" +
                        (f"; Suggested Type: {suggestion} (review before Save)" if suggestion else
                         "; Type unclear; review Purchases vs Assets before Save") +
                        f"; {item_note}; PDF attaches when you press Save")
            # Line coverage by account suggestions (from b04e29c): a review hint only, it never posts or allows posting.
            notification = (data or {}).get("notification_90") or {}
            if notification.get("notify"):
                f["pdf_label"].config(text=notification["message"] + " | " + label_text,
                                      fg="#146b37" if notification.get("type") == "success" else RED)
            else:
                f["pdf_label"].config(text=label_text, fg=NAVY)
        else:
            item_note = self.add_purchase_pdf_items({"items": [], "subtotal": None})
            f["pdf_label"].config(text=f"{Path(path).name}: {item_note}; attachment saves with purchase on Save", fg=NAVY)

    def supplier_from_pdf(self, data, chosen):
        """2.9.156: the supplier of the PDF among the suppliers of the company, by MOF number then by name. A new one is created by Save
        with its MOF number, so a cancelled reading leaves nothing behind. Returns what is said to the user."""
        from invoice_amounts import tax_digits
        f = self.purchase_form; v = f["vars"]; number = str(data.get("party_tax_number") or "").strip(); known = f.get("supplier_map", {})
        f["pdf_mof"] = (v["supplier"].get(), number)
        party = known.get(v["supplier"].get())
        if not chosen and party is None:
            same = [label for label, p in known.items() if number and tax_digits(number) in (tax_digits(p.get("mof_number")), tax_digits(p.get("tax_number")))]
            name = " ".join(re.findall(r"\w+", v["supplier"].get().casefold()))
            same = same or [label for label, p in known.items() if name and " ".join(re.findall(r"\w+", str(p.get("name") or "").casefold())) == name]
            if len(same) == 1: party = known[same[0]]; v["supplier"].set(same[0]); f["pdf_mof"] = (same[0], number)
        shown = f" (MOF {number})" if number else " (MOF number not read)"
        if party is None: return f"NEW supplier {v['supplier'].get()}{shown}: created by Save" if v["supplier"].get() else ""
        kept = party.get("mof_number") or party.get("tax_number")
        if number and kept and tax_digits(kept) != tax_digits(number): return f"CHECK: MOF {number} on the PDF, {kept} on the supplier {party['name']}"
        return f"Supplier {party['name']}" + (f": MOF {number} added by Save" if number and not kept else "")

    def add_purchase_pdf_items(self, data):
        """Create inventory records at upload time; only reviewed lines enter the invoice on Save."""
        f = self.purchase_form
        if f["items_sheet"].ordered():
            return "existing item lines kept; review them before Save"
        items = data.get("items") or []
        subtotal = data.get("subtotal")
        line_total = lambda i: float(i.get("total") if i.get("total") not in (None, "") else float(i.get("quantity") or 0) * float(i.get("unit_price") or 0))
        if items and subtotal and abs(sum(line_total(i) for i in items) - float(subtotal)) > max(0.05, float(subtotal) * 0.01):
            # 2.9.90: the lines read do not make the invoice (a page missing from the file): the invoice amounts are kept
            return (f"item lines not added: the {len(items)} line(s) read total {sum(line_total(i) for i in items):,.2f} but the invoice says "
                    f"{float(subtotal):,.2f} before VAT (a page may be missing from the PDF) - add the lines by hand or use Auto Calculate")
        if not items:
            name = simpledialog.askstring(
                "Purchase PDF item",
                "No readable item row was found. Enter the item name to create it in Inventory now, or Cancel to enter it manually later.",
                parent=self,
            )
            if not str(name or "").strip():
                return "no item created; enter an item name and upload again"
            items = [{"description": name.strip(), "quantity": 1, "unit_price": data.get("subtotal") or 0, "unit": "unit"}]
        party = f.get("supplier_map", {}).get(f["vars"]["supplier"].get())
        created = 0
        for row in items:
            try:
                item = resolve_item(self, row["description"], row.get("unit") or "unit", None, party["id"] if party else None)
            except Exception as exc:
                messagebox.showerror("Purchase PDF item", f"{created} item(s) added; could not create {row['description']}: {exc}")
                break
            self.purchase_item_line({
                "item_code": item["sku"], "name": item["name"], "quantity": row["quantity"],
                "unit": item["unit"], "unit_cost": row["unit_price"], "discount_percent": 0,
                "vat_flag": "No" if row.get("vat") == 0 else "Yes",  # 2.9.87: the VAT column of the PDF row
            })
            created += 1
        if created:
            self.load_inventory()
        new = notify_new_items(self, "Purchase PDF")  # 2.9.86
        return f"{created} item(s) created or matched in Inventory ({len(new)} new); review quantity and price before Save"

    def ai_read_purchase_pdf(self, path=None, reader=None):
        """Free PDF Read; 2.9.120: also 'Read with Azure' (path chosen, reader(done) reads it with Azure)."""
        path=path or filedialog.askopenfilename(filetypes=[("PDF invoice","*.pdf")])
        if not path: return
        try:
            size = Path(path).stat().st_size
            if not size or size > 15 * 1024 * 1024:
                raise ValueError("Choose a non-empty PDF smaller than 15 MB")
        except (OSError, ValueError) as exc:
            return messagebox.showerror("Purchase PDF", f"Could not select this file: {exc}")
        from ai_service import read_invoice_pdf as read_ai_pdf
        def show(data):
            from desktop_stage3_common import review_handwriting
            data=review_handwriting(self,path,data,force=True)
            if data is None: return
            f=self.purchase_form; v=f["vars"]; f["pdf"]=path
            if data.get("intake_reviewed") and "doc" in f:
                f["doc"].set({"credit_note":"Credit Note","debit_note":"Debit Note"}.get(data.get("document_type"),"Invoice"))
            f["pdf_review_warnings"] = list(data.get("review_warnings") or [])
            f["pdf_vat_review"] = True; f["vat_typed"] = True
            v["vat"].set(f'{data["vat"]:.2f}' if data.get("vat") is not None else "")
            for key,source in (("number","invoice_number"),("date","invoice_date"),("currency","currency"),("supplier","party_name")):
                if data.get(source): v[key].set(data[source])
            if data.get("subtotal") is not None: v["taxable"].set(f'{(data.get("deductible") if data.get("deductible") is not None else data["subtotal"] - (data.get("non_deductible") or 0)):.2f}')
            if data.get("non_deductible") is not None: v["exempt"].set(f'{data["non_deductible"]:.2f}')
            if data.get("vat") is not None: v["vat"].set(f'{data["vat"]:.2f}'); f["vat_typed"]=True
            if data.get("items"):
                if f["items_sheet"].ordered() and not messagebox.askyesno("AI PDF preview", "Replace the current purchase item lines with the suggested lines?"):
                    return
                f["items_sheet"].clear()
            supplier_note = PurchasesMixin.supplier_from_pdf(self, data, False)
            item_note = self.add_purchase_pdf_items(data)
            if supplier_note: item_note = f"{supplier_note}; {item_note}"
            self.purchase_amounts_changed("none")
            import posting_rules  # 2.9.120: post it like this supplier's earlier invoices
            text = data.get("text") or ""
            rule_note = PurchasesMixin.apply_purchase_rule(self, v["supplier"].get(), data.get("party_tax_number") or posting_rules.numbers_in(text), text,
                                                 [i.get("description") or "" for i in data.get("items") or []])
            if rule_note: item_note = f"{item_note}; {rule_note}"
            if reader: item_note = f"{data.get('notes') or ''}; {item_note}"
            f["pdf_label"].config(text=f"{'Read' if reader else 'Local preview of page 1'}: {Path(path).name} — {item_note}; PDF attaches on Save",fg=NAVY)
        if reader: return reader(show)
        self.run_ai_task(lambda key:read_ai_pdf(path,key),show)

    def ai_read_sales_pdf(self):
        path=filedialog.askopenfilename(filetypes=[("PDF invoice","*.pdf")])
        if not path: return
        from ai_service import read_invoice_pdf as read_ai_pdf
        def show(data):
            from desktop_stage3_common import review_handwriting
            data=review_handwriting(self,path,data,force=True)
            if data is None: return
            self.new_sales_invoice(confirm=False)
            if data.get("invoice_date"): self.sales_date.set(data["invoice_date"])
            if data.get("invoice_number"): self.sales_no.set(str(data["invoice_number"]).strip())
            if data.get("party_name"): self.sales_party.set(data["party_name"])
            if data.get("currency"): self.sales_currency.set(data["currency"])
            extracted = [item for item in data.get("items", []) if item.get("quantity") and item.get("unit_price") is not None
                         and item.get("total") is not None and abs(item["quantity"] * item["unit_price"] - item["total"]) <= 0.02]
            if extracted:
                line = self.sales_items[0]
                for index, item in enumerate(extracted):
                    target = line if index == 0 else None
                    values = {"description": item["description"], "quantity": item["quantity"], "unit": "unit",
                              "unit_price": item["unit_price"], "discount_percent": 0,
                              "vat_rate": round(data["vat"] / data["subtotal"] * 100, 4) if data.get("subtotal") and data.get("vat") is not None else 0}
                    if target is None: self.add_sales_item(values)
                    else:
                        target.update(values); self.recalculate_sales_item(target)
                        self.sales_sheet.item(target["_iid"], values=self.sales_row_values(target))
            else:
                line=self.sales_items[0]
                line.update(description=f"As per {Path(path).name}",quantity=1,unit_price=data.get("subtotal") or data.get("total") or 0)
                if data.get("subtotal") and data.get("vat") is not None:
                    line["vat_rate"]=round(data["vat"] / data["subtotal"]*100,4)
                self.recalculate_sales_item(line)
                self.sales_sheet.item(line["_iid"],values=self.sales_row_values(line))
            self.update_sales_totals()
            messagebox.showinfo("PDF preview",f"Read page 1 of {Path(path).name}. Check the customer, VAT, amounts and invoice number before Save.")
        self.run_ai_task(lambda key:read_ai_pdf(path,key),show)

    def purchase_payload(self):
        f = self.purchase_form; v = f["vars"]
        if f.get("pdf_vat_review") and not v["vat"].get().strip():
            raise ValueError("Confirm VAT from the PDF before saving; type 0 if there is no VAT")
        asset_account = v["account"].get().split(" - ", 1)[0].strip()
        if v["type"].get() == "Assets" and not asset_account.startswith("2"):
            raise ValueError("Assets require a class 2 fixed-asset account in Cost / Asset A/C")
        if v["type"].get() == "Purchases" and asset_account and not asset_account.startswith("6"):
            raise ValueError("Purchases require a class 6 purchase cost account; choose Assets for a fixed-asset account")
        self.purchase_items_changed()
        if not v["supplier"].get().strip(): raise ValueError("Choose or type the supplier")
        if not v["currency"].get().strip(): raise ValueError("Choose the invoice currency; the reader did not identify it")
        taxable = _num(v["taxable"].get()); exempt = _num(v["exempt"].get()); vat = _num(v["vat"].get()); rate = _num(v["rate"].get())
        if None in (taxable, exempt, vat, rate) or min(taxable, exempt, vat) < 0: raise ValueError("Amounts must be positive numbers")
        taxable,exempt,vat,rate=map(_decimal,(taxable,exempt,vat,rate))
        if not taxable and not exempt: raise ValueError("Enter the taxable or exempt amount")
        discount = self.purchase_discount(taxable if f.get("legacy_discount") else taxable + exempt)
        net_taxable, net_exempt = _discounted_bases(taxable, exempt, discount, f.get("legacy_discount"))
        party = f.get("supplier_map", {}).get(v["supplier"].get())
        invoice = {"org": f["org"].get() if "org" in f else "Yes", "invoice_number": v["number"].get().strip(), "invoice_date": v["date"].get().strip(), "due_date": v["due"].get().strip(),
                "party_name": party["name"] if party else v["supplier"].get().strip(),
                   "kind": "assets" if v["type"].get() == "Assets" else "purchases", "currency": v["currency"].get(), "status": "posted", "source_file": "Purchase Invoice",
                   "expense_account": asset_account or "601100000", "vat_account": v["vat_account"].get().split(" - ", 1)[0].strip() or "442660000",
                   "department": self.dimension_code(f["department"].get()), "project": self.dimension_code(f["project"].get()),
                   "vat_use": PURCHASE_USES.get(f["use"].get(), "mixed"), "vat_treatment": "reverse_charge" if f["reverse"].get() else "standard",
                   "invoice_discount_percent": f["discount_percent"].get() if f.get("discount_mode", "percent") == "percent" else "0",
                   "invoice_discount_amount": str(discount), "gross_before_discount": str(taxable+exempt)}
        if party and party.get("account_number"): invoice["supplier_account"] = party["account_number"]
        read_name, read_mof = f.get("pdf_mof") or ("", "")
        if read_mof and f.get("pdf") and (party is None or v["supplier"].get() == read_name): invoice["party_mof"] = read_mof  # 2.9.156: not on another supplier chosen after
        if v["type"].get() == "Assets": invoice["expense_no_vat_account"] = asset_account
        doc = f["doc"].get() if "doc" in f else "Invoice"
        if doc in ("Return", "Credit Note"):  # the supplier owes us: Dr supplier / Cr purchases and VAT
            invoice.update(doc_subtype="credit_note", is_return=doc == "Return", supplier_side="D", vat_side="C", expense_side="C", expense_no_vat_side="C")
        elif doc == "Debit Note": invoice["doc_subtype"] = "debit_note"
        paid_by = f["paid_by"].get() if "paid_by" in f else PAID_BY[0]
        if doc in ("Invoice", "Debit Note") and paid_by != PAID_BY[0]:
            raw_paid=f["paid_amount"].get().strip()
            paid_amount="full" if raw_paid.lower() in ("", "full") or raw_paid == f.get("paid_filled") else _cent(raw_paid.replace(",", ""))
            if paid_amount != "full" and (not paid_amount.is_finite() or paid_amount < 0 or paid_amount > net_taxable + net_exempt + vat):
                raise ValueError("Amount paid must be between zero and the invoice total")
            invoice.update(payment_method=paid_by, amount_paid=str(paid_amount),
                           cash_account=f["paid_account"].get().split(" - ", 1)[0].strip())
        else: invoice.update(payment_method=PAID_BY[0], amount_paid="0")
        stock = [r for r in f["items_sheet"].ordered() if (r.get("item_code") or r.get("name")) and _num(r.get("quantity"))]
        if not stock and not discount:
            return invoice, [{"description": "Supplier invoice " + invoice["invoice_number"], "quantity": 1,
                              "unit_price": str(taxable), "deductible_subtotal": str(taxable),
                              "non_deductible_subtotal": int(exempt) if exempt == int(exempt) else str(exempt),
                              "vat_rate": str(rate), "vat": str(vat)}]
        lines = []
        warehouse = (f["warehouse"].get() or "MAIN").split(" - ", 1)[0] if stock else ""
        items_by_code = ({item["sku"]: item for item in self.inventory_lookup_rows()}
                         if stock and v["type"].get() != "Assets" else {})
        for row in stock:
            code = row.get("item_code")
            if not code:
                code = resolve_item(self, row["name"], row.get("unit") or "unit", None,
                                    party["id"] if party else None)["sku"]
            quantity, price = _decimal(row["quantity"]), _decimal(row["unit_cost"])
            percent = _decimal(row.get("discount_percent"))
            gross = quantity * price
            lines.append({"item_code": code, "description": row.get("name") or code,
                          "unit": row.get("unit") or "", "quantity": quantity, "gross_amount": str(gross),
                          "discount_percent": percent, "discount_amount": _cent(gross) - _cent(gross * (1 - percent/100)),
                          "warehouse": warehouse, "expense_account": (items_by_code.get(code) or {}).get("cost_account"),
                          "_unit_net": price * (1 - percent/100),
                          "_taxable": row.get("vat_flag") != "No", "_base": _cent(gross * (1 - percent/100))})
        for is_taxable, gross_base, net_base in ((True, taxable, net_taxable), (False, exempt, net_exempt)):
            group = [line for line in lines if line["_taxable"] == is_taxable]
            remaining = gross_base - sum(line["_base"] for line in group)
            if remaining < 0:
                raise ValueError("Item totals do not match the purchase amount")
            if remaining:
                extra = {"description": "Supplier invoice " + invoice["invoice_number"] if is_taxable else "Exempt part",
                         "quantity": Decimal(1), "gross_amount": str(remaining),
                         "_taxable": is_taxable, "_base": remaining}
                group.append(extra)
                lines.append(extra)
            weights = [line["_base"] for line in group]
            bases = list(_allocate_purchase_amount(net_base, weights))
            if is_taxable and vat and not group:
                raise ValueError("Check the taxable amount and VAT")
            taxes = _allocate_purchase_amount(vat if is_taxable else Decimal(0), bases)
            for line, base, tax in zip(group, bases, taxes):
                unit_cost = line.get("_unit_net", line["_base"]) * net_base / gross_base if gross_base else Decimal(0)
                line.update(unit_price=unit_cost, vat_rate=rate if is_taxable else 0,
                            deductible_subtotal=base if is_taxable else 0,
                            non_deductible_subtotal=0 if is_taxable else base, vat=tax)
        return invoice, [{key: str(value) if isinstance(value, Decimal) else value
                          for key, value in line.items() if not key.startswith("_") and value is not None
                          and not (key == "gross_amount" and f.get("legacy_discount"))} for line in lines]

    # ------------------------------------------------------------ 2.9.50: upload = saved, posted and in stock
    def auto_upload_var(self):
        if getattr(self, "_auto_upload", None) is None:
            self._auto_upload = tk.BooleanVar(master=self, value=False)
        return self._auto_upload

    def remember_auto_upload(self):
        """Compatibility method for old UI bindings; automatic OCR posting is disabled."""
        self.auto_upload_var().set(False)

    def purchase_upload_missing(self):
        f = self.purchase_form; v = f["vars"]; missing = []
        if not v["supplier"].get().strip(): missing.append("supplier")
        if not v["number"].get().strip(): missing.append("invoice number")
        if not v["date"].get().strip(): missing.append("date")
        if not (_num(v["taxable"].get()) or _num(v["exempt"].get())): missing.append("amount")
        if v["vat"].get().strip() == "": missing.append("VAT (type 0 if none)")
        suggestion = f.get("pdf_suggested_type")
        if suggestion and suggestion != v["type"].get(): missing.append(f"type check (the PDF looks like {suggestion})")
        return missing

    def auto_save_purchase_upload(self):
        """Compatibility callback: keep OCR output in review until the user presses Save Purchase."""
        f = self.purchase_form
        if f.get("pdf_label"):
            warnings=f.get("pdf_review_warnings") or []
            detail=(" Checks: " + "; ".join(str(item) for item in warnings)) if warnings else ""
            f["pdf_label"].config(text="OCR is a suggestion. Review the original, then press Save Purchase to post."+detail, fg=RED)

    def save_purchase(self, auto=False):
        if auto:
            return messagebox.showwarning("Purchase OCR", "Automatic saving is disabled. Review the invoice and press Save Purchase.")
        f = self.purchase_form
        pending_id = f.get("pdf_pending_invoice_id")
        if pending_id and f.get("id") == pending_id and f.get("pdf"):
            try:
                content = Path(f["pdf"]).read_bytes()
                attachments = self.client.attachments(pending_id)
                matching = (a for a in attachments if a["file_name"] == Path(f["pdf"]).name and a["size"] == len(content))
                if not any(self.client.download_attachment(a["id"])["content"] == content for a in matching):
                    self.client.upload_attachment(pending_id, Path(f["pdf"]).name,
                                                  mimetypes.guess_type(f["pdf"])[0] or "application/pdf", content)
            except Exception as exc:
                return messagebox.showwarning("Purchases",
                    f"Purchase {pending_id} is already SAVED; PDF is not confirmed attached: {exc}\n"
                    "Press Save to retry ONLY the PDF, or check Attachments. Do not create the invoice again.")
            self.new_purchase(); self.load_purchases(); PurchasesMixin._refresh_loaded_invoice_reports(self)
            return messagebox.showinfo("Purchases", f"PDF attached to the already saved purchase {pending_id}; invoice was not posted again.")
        if pending_id:
            f["pdf_pending_invoice_id"] = None
        try:
            pdf_content = Path(f["pdf"]).read_bytes() if f.get("pdf") else None
            if pdf_content is not None and (not pdf_content or len(pdf_content) > 15 * 1024 * 1024):
                raise ValueError("PDF must be non-empty and smaller than 15 MB")
        except (OSError, ValueError) as exc:
            return messagebox.showerror("Purchases", f"PDF cannot be read; purchase not saved: {exc}")
        if isinstance(self, tk.Misc):  # 2.9.157
            from desktop_stage3_common import ask_utilities_use
            if not ask_utilities_use(self, f, f["vars"]["account"].get(), _num(f["vars"]["vat"].get()), f["vars"]["date"].get()): return
        try: invoice, lines = self.purchase_payload()
        except ValueError as exc: return messagebox.showwarning("Purchases", str(exc))
        suggestion=f.get("pdf_suggested_type")
        if suggestion and suggestion != f["vars"]["type"].get():
            if not messagebox.askyesno("Review PDF type",
                    f"This PDF suggests {suggestion}, but the form is set to {f['vars']['type'].get()}.\n"
                    "A paid Expense belongs in Expenses; an unpaid supplier bill belongs in Purchases. "
                    "Confirm the type and accounts before posting.\n\nSave with the selected type anyway?"):
                return
        if not f["id"]:
            try: found = self.client.invoice_duplicates([{**invoice, "kind": invoice.get("kind")}])[0]
            except Exception: found = []
            if isinstance(found, list) and found:
                old = found[0]; text = f"Invoice {invoice['invoice_number']} of {invoice['party_name']} is already saved (ID {old['id']}, {old['invoice_date']}, total {float(old['total'] or 0):,.2f} {old['currency']})."
                if auto:
                    f["pdf_label"].config(text=text + " Not saved again.", fg=RED); return
                if not messagebox.askyesno("Already saved", text + "\n\nSave it again anyway?"): return
        asked = asked_item_details(self)
        try: items_before = {i["id"] for i in self.client.inventory_items()} if asked else set()
        except Exception: items_before = set(); asked = []
        try:
            invoice_id = self.client.replace_invoice(f["id"], invoice, lines) if f["id"] else self.client.create_manual_invoice({**invoice, "duplicate_ok": True}, lines)["invoice_id"]
        except Exception as exc:
            return messagebox.showerror("Purchases", f"{exc}\nIf the result is uncertain, check the purchase list before retrying.")
        if "not_deductible" in f: save_tax_flag(self.client, "invoice", invoice_id, f["not_deductible"])
        if pdf_content is not None:
            try:
                self.client.upload_attachment(invoice_id, Path(f["pdf"]).name,
                                              mimetypes.guess_type(f["pdf"])[0] or "application/pdf", pdf_content)
            except Exception as exc:
                f["id"] = invoice_id
                f["pdf_pending_invoice_id"] = invoice_id
                f["pdf_label"].config(text=f"Purchase {invoice_id} SAVED, PDF not attached; press Save to retry PDF only", fg=RED)
                self.load_purchases(); PurchasesMixin._refresh_loaded_invoice_reports(self)
                return messagebox.showwarning("Purchases",
                    f"Purchase {invoice_id} is SAVED, but the PDF attachment failed: {exc}\n"
                    "Press Save again to retry ONLY the PDF; the purchase and its items will not be posted twice.")
        if asked:  # 2.9.101: the items this purchase created get their category / brand in a table
            try: created = [i for i in self.client.inventory_items() if i["id"] not in items_before]
            except Exception: created = []
            if created: ask_new_item_details(self, created, "Purchase", asked); self.load_inventory()
        if auto:
            messagebox.showinfo("Purchases", f"Uploaded invoice {invoice['invoice_number']} saved automatically: journal entry INV-{invoice_id} posted"
                                + (", items received in stock" if len(lines) > 1 or lines[0].get("item_code") else "") + (" and PDF attached." if f["pdf"] else "."))
        else:
            known = {p["name"] for p in f.get("supplier_map", {}).values()}; name = invoice.get("party_name"); number = invoice.get("party_mof")
            made = "" if not name or name in known else f"\nNew supplier created: {name}" + (f" - MOF {number}" if number else "")  # 2.9.156
            messagebox.showinfo("Purchases", "Purchase invoice saved" + (" with its PDF" if f["pdf"] else "") + made)
        self.new_purchase(); self.load_purchases(); PurchasesMixin._refresh_loaded_invoice_reports(self)

    def _refresh_loaded_invoice_reports(self):
        """Keep opened reports current without constructing unopened pages.

        Their page builders fetch current data when the user opens them.
        Inspect __dict__ to avoid SaberApp's eager missing-widget fallback.
        """
        loaded = self.__dict__
        if "main_notebook" in loaded:
            reports_changed(self, invoices=True); return
        for attribute, method in (("invoice_tree", "load_invoices"),
                                  ("journal_tree", "load_journal"),
                                  ("trial_state", "load_trial")):
            if attribute in loaded:
                getattr(self, method)()

    def purchase_rows_list(self):
        try: rows = self.client.invoices(kind="purchase")
        except Exception: return []
        return [r for r in rows if r.get("entry_type") in ("purchases", "assets") and r.get("status") != "cancelled"]

    def load_purchases(self):
        f = getattr(self, "purchase_form", None)
        if not f or not f["find_box"].winfo_exists(): return
        try: parties = self.client.parties()
        except Exception: parties = []
        f["supplier_map"] = {f'{p["name"]} | {p.get("account_number") or ""}': p for p in parties if p["kind"] in ("supplier", "both")}
        f["supplier_box"]["values"] = list(f["supplier_map"])
        f["lc_party_map"] = {f'{p["name"]} | {p.get("account_number") or ""}': p for p in parties
                             if (p.get("account_category") in ("supplier", "asset_supplier", "other_payable")) or p["kind"] in ("supplier", "both")}
        if f.get("lc_party_box"): f["lc_party_box"]["values"] = list(f["lc_party_map"])
        f["rows"] = {str(r["id"]): r for r in self.purchase_rows_list()
                     if not (r.get("description") or "").startswith("Landed cost of")}
        if f["org_filter"].get() != "All":
            f["rows"] = {key: row for key, row in f["rows"].items() if row["org"] == f["org_filter"].get()}
        if f.get("selected_id") not in f["rows"]:
            f["selected_id"] = None
        f["find_map"] = {f'{r["invoice_number"]} | {_dd(r["invoice_date"])} | {r.get("party_name") or ""} | {float(r.get("total") or 0):,.2f} {r["currency"]}': r["id"] for r in f["rows"].values()}
        f["find_box"]["values"] = list(f["find_map"])
        try: f["warehouse_box"]["values"] = [f'{w["code"]} - {w["name"]}' for w in self.client.warehouses() if w["active"]]
        except Exception: logging.getLogger("saber.ignored").debug("Ignored error", exc_info=True)
        if not f["warehouse"].get() and f["warehouse_box"]["values"]: f["warehouse"].set(f["warehouse_box"]["values"][0])

    def selected_purchase(self):
        form = self.purchase_form
        return form.get("rows", {}).get(form.get("selected_id"))

    def edit_purchase_accounts(self):
        """The same invoice editor, directly from the open purchase (including uploads)."""
        invoice_id = self.purchase_form.get("id")
        if not invoice_id:
            return messagebox.showwarning("Purchases", "Open a saved purchase first using Find purchase.")
        return self.edit_selected_invoice(invoice_id=invoice_id)

    def purchase_selected(self):
        row = self.selected_purchase(); f = self.purchase_form
        if not row: f["lc_label"].config(text=""); return
        try: costs = self.client.landed_costs(row["id"])
        except Exception: costs = []
        totals = {}
        for cost in costs: totals[cost["currency"]] = totals.get(cost["currency"], 0) + cost["total"]
        amounts = " / ".join(f"{total:,.2f} {currency}" for currency, total in sorted(totals.items()))
        f["lc_label"].config(text=f"{row['invoice_number']}: {len(costs)} cost line(s), {amounts}" if costs else f"{row['invoice_number']}: no cost on purchase yet")

    def edit_purchase(self):
        row = self.selected_purchase(); f = self.purchase_form; v = f["vars"]
        if not row: return
        if row.get("status") in ("deleted","cancelled"):
            return messagebox.showwarning("Purchases","Deleted or cancelled purchases cannot be edited")
        f["org"].set(row["org"])
        f["id"] = row["id"]; f["pdf"] = None; f["vat_typed"] = True
        if "status_label" in f:
            f["status_label"].config(text={"posted":"POSTED","review":"DRAFT","void":"VOID","cancelled":"REVERSED"}.get(row.get("status"),str(row.get("status") or "").upper()))
        if "not_deductible" in f: load_tax_flag(self.client, "invoice", row["id"], f["not_deductible"])
        discount=_num(row.get("invoice_discount_amount")) or 0
        net_taxable=float(row.get("deductible_subtotal") or 0)
        gross_taxable=round(net_taxable+discount,2)
        f["discount_mode"]="amount"; f["discount_amount"].set(f"{discount:.2f}")
        f["discount_percent"].set(str(row.get("invoice_discount_percent") or "0"))
        f["items_sheet"].clear()
        try: saved_items=self.client.invoice_detail(row["id"]).get("items",[])
        except Exception: saved_items=[]
        has_gross = bool(saved_items) and all(item.get("gross_amount") not in (None, "") for item in saved_items)
        f["legacy_discount"] = bool(discount and not has_gross)
        gross_exempt = _decimal(row.get("non_deductible_subtotal"))
        if has_gross:
            gross_taxable = gross_exempt = Decimal(0)
            for item in saved_items:
                base = _cent(_decimal(item["gross_amount"]) * (1 - _decimal(item.get("discount_percent")) / 100))
                if _decimal(item.get("vat_rate")) or _decimal(item.get("deductible_subtotal")):
                    gross_taxable += base
                else:
                    gross_exempt += base
        if has_gross and _decimal(f["discount_percent"].get()):
            f["discount_mode"] = "percent"
        f["select_discount"](f["discount_mode"])
        factor = net_taxable / float(gross_taxable) if gross_taxable else 1
        for item in saved_items:
            if not item.get("item_code"): continue
            line_percent = _decimal(item.get("discount_percent"))
            quantity = _decimal(item.get("quantity") or 1)
            taxed = bool(_decimal(item.get("vat_rate")) or _decimal(item.get("deductible_subtotal")))
            unit_cost = (_decimal(item["gross_amount"]) / quantity if has_gross else
                         _decimal(item.get("unit_price")) / max((1-line_percent/100)*_decimal(factor if taxed else 1), Decimal("0.000001")))
            self.purchase_item_line({"item_code":item["item_code"],"name":item.get("description") or "", "quantity":quantity,
                                     "unit":item.get("unit") or "", "unit_cost":unit_cost, "discount_percent":line_percent,
                                     "vat_flag":"Yes" if taxed else "No"})
        label = next((n for n, p in f.get("supplier_map", {}).items() if p["name"] == row.get("party_name")), row.get("party_name") or "")
        for key, value in (("supplier", label), ("number", row["invoice_number"]), ("date", _dd(row["invoice_date"])), ("due", _dd(row.get("due_date")) if row.get("due_date") else ""),
                           ("currency", row["currency"]), ("type", "Assets" if row.get("entry_type") == "assets" else "Purchases"), ("taxable", f'{gross_taxable:.2f}'),
                           ("exempt", f'{gross_exempt:.2f}'), ("vat", f'{float(row.get("vat") or 0):.2f}'), ("account", row.get("expense_account") or ""),
                           ("vat_account", row.get("vat_account") or "")):
            v[key].set(value)
        taxable_rate = next((_decimal(item["vat_rate"]) for item in saved_items if _decimal(item.get("vat_rate"))), None)
        if taxable_rate is None:
            taxable_rate = _decimal(row.get("vat")) * 100 / _decimal(net_taxable) if net_taxable else _decimal(vat_rate(self))
        v["rate"].set(str(taxable_rate))
        lists = self.dimension_lists()
        f["department"].set(next((f'{d["code"]} - {d["name"]}' for d in lists["departments"] if d["id"] == row.get("department_id")), "(none)"))
        f["project"].set(next((f'{p["code"]} - {p["name"]}' for p in lists["projects"] if p["id"] == row.get("project_id")), "(none)"))
        f["use"].set(next((k for k, val in PURCHASE_USES.items() if val == (row.get("vat_use") or "mixed")),
                "Mixed (partial deduction)")); f["reverse"].set(row.get("vat_treatment") == "reverse_charge")
        if "paid_by" in f:
            paid = float(row.get("amount_paid") or 0); method = row.get("payment_method") or ""
            f["paid_filled"] = f["paid_account_filled"] = None; f["paid_amount"].set(f"{paid:,.2f}" if paid else "")
            usual = default_account_code(self, "cash") if method == "Cash" else "512"
            if str(row.get("payment_account") or "") == usual: f["paid_account_filled"] = usual  # follows Cash / Bank when changed
            f["paid_account"].set(row.get("payment_account") or "")
            f["paid_by"].set(method if paid and method in PAID_BY else PAID_BY[0])
            if paid and _cent(row.get("amount_paid")) == _cent(row.get("total")): f["paid_filled"] = f"{paid:,.2f}"  # paid in full: follows the total
        if "doc" in f: f["doc"].set("Return" if row.get("doc_subtype") == "credit_note" and row.get("is_return") else
                                    {"credit_note": "Credit Note", "debit_note": "Debit Note"}.get(row.get("doc_subtype") or "", "Invoice"))
        f["pdf_label"].config(text=f"Editing {row['invoice_number']} ({row.get('attachment_count') or 0} document(s) attached)", fg=NAVY); self.purchase_amounts_changed("none")
        from desktop_document_pane import documents_of_entry  # 2.9.155: the invoice beside its entry
        documents_of_entry(self, f.get("find_box"), row["invoice_number"], row.get("attachment_count"), lambda: self.client.attachments(row["id"]),
                           lambda item: self.client.download_attachment(item["id"])["content"])

    def delete_multiple_purchases(self):
        rows = [row for row in self.purchase_form["rows"].values()
                if row.get("status") not in ("deleted", "cancelled", "void")]
        if not rows:
            return messagebox.showinfo("Purchases", "No purchases available.", parent=self)
        window = tk.Toplevel(self)
        window.title("Delete / void purchases")
        window.transient(self)
        window.grab_set()
        tk.Label(window, text="Select purchases with Ctrl or Shift. Posted purchases will be voided.").pack()
        choices = tk.Listbox(window, selectmode="extended", width=80, height=16)
        choices.pack(fill="both", expand=True)
        for row in rows:
            choices.insert("end", f'{row["invoice_number"]} | {row["party_name"]} | {row["invoice_date"]} | {row["status"]}')

        def confirm():
            selected = [rows[index] for index in choices.curselection()]
            if not selected:
                return
            reason = None
            permanent = ask_permanent_delete(self, "Purchases", f"the {len(selected)} selected purchases", parent=window)
            if permanent is None:
                return
            if not permanent and any(row["status"] == "posted" for row in selected):
                reason = simpledialog.askstring("Void purchases", "Reason for voiding posted purchases:", parent=window)
                if not reason or not reason.strip():
                    return
            if not permanent and not messagebox.askyesno("Purchases", f"Delete or void the {len(selected)} selected purchases?", parent=window):
                return
            done = bulk_action("Purchases", [(row["id"], row["invoice_number"]) for row in selected],
                               lambda key: self.client.delete_permanently("invoice", key) if permanent
                               else self.client.delete_invoice(key, reason=reason), parent=window)
            window.destroy()
            if done:
                if self.purchase_form["id"] in done:
                    self.new_purchase()
                self.load_purchases()
                self.load_invoices()
                self.load_journal()
                self.load_trial()

        self.action_button(window, "Delete / void selected", confirm).pack()

    def delete_purchase(self):
        row = self.selected_purchase() if not self.purchase_form["id"] else self.purchase_form["rows"].get(str(self.purchase_form["id"]))
        if not row: return messagebox.showwarning("Purchases", "Select a purchase first")
        permanent = ask_permanent_delete(self, "Purchases", f"purchase {row['invoice_number']}")
        if permanent is None: return
        if permanent:
            try: self.client.delete_permanently("invoice", row["id"])
            except Exception as exc: return messagebox.showerror("Purchases", str(exc))
            self.new_purchase(); self.load_purchases(); PurchasesMixin._refresh_loaded_invoice_reports(self); return
        posted = row.get("status")=="posted"
        reason = simpledialog.askstring("Void Purchase", f"Reason for voiding {row['invoice_number']} (required):", parent=self) if posted else None
        if posted and reason is None: return
        action="Void" if posted else "Delete"
        if not messagebox.askyesno("Purchases", f"{action} purchase {row['invoice_number']}? Original entries and its number will remain when posted."): return
        try: self.client.delete_invoice(row["id"], reason=reason)
        except Exception as exc: return messagebox.showerror("Purchases", str(exc))
        self.new_purchase(); self.load_purchases(); PurchasesMixin._refresh_loaded_invoice_reports(self)

    def cancel_purchase(self):
        """2.9.97: a saved purchase that came out wrong is CANCELLED: a reversing journal entry is posted, the purchase stays in
        the list as Cancelled (its number and the reason are kept for the audit). Then enter it again correctly."""
        row = self.selected_purchase() if not self.purchase_form["id"] else self.purchase_form["rows"].get(str(self.purchase_form["id"]))
        if not row: return messagebox.showwarning("Cancel Purchase", "Select the purchase in the list first")
        if str(row.get("status") or "") in ("cancelled", "deleted"): return messagebox.showwarning("Cancel Purchase", f"Purchase {row['invoice_number']} is already {row['status']}")
        window = tk.Toplevel(self); window.title("Cancel Purchase"); window.configure(bg=LIGHT); window.transient(self); window.grab_set()
        tk.Label(window, text=f"Cancel purchase {row['invoice_number']} ({row.get('party_name') or ''}, {row.get('currency') or ''} {row.get('total') or ''})",
                 bg=LIGHT, fg=NAVY, font=("Segoe UI", 10, "bold")).grid(row=0, column=0, columnspan=2, padx=14, pady=(14, 4), sticky="w")
        tk.Label(window, text="A reversing entry is posted; the purchase stays in the list as Cancelled. Then enter it again correctly.",
                 bg=LIGHT, fg=MUTED).grid(row=1, column=0, columnspan=2, padx=14, sticky="w")
        reason = tk.StringVar(value="Wrong total")
        tk.Label(window, text="Reason", bg=LIGHT).grid(row=2, column=0, padx=14, pady=12, sticky="w")
        entry = tk.Entry(window, textvariable=reason, width=45); entry.grid(row=2, column=1, padx=14, pady=12); entry.focus_set(); entry.select_range(0, "end")
        def confirm():
            if not reason.get().strip(): return messagebox.showwarning("Cancel Purchase", "Enter the reason", parent=window)
            try: self.client.cancel_invoice(row["id"], reason.get().strip())
            except Exception as exc: return messagebox.showerror("Cancel Purchase", str(exc), parent=window)
            window.destroy(); self.new_purchase(); self.load_purchases(); PurchasesMixin._refresh_loaded_invoice_reports(self)
            messagebox.showinfo("Cancel Purchase", f"Purchase {row['invoice_number']} cancelled: the reversing entry was posted.")
        buttons = tk.Frame(window, bg=LIGHT); buttons.grid(row=3, column=0, columnspan=2, pady=(0, 12))
        tk.Button(buttons, text="Confirm Cancellation", command=confirm, bg=RED, fg="white", border=0, padx=18, pady=7, font=("Segoe UI", 9, "bold")).pack(side="left", padx=4)
        tk.Button(buttons, text="Keep the purchase", command=window.destroy, bg=NAVY, fg="white", border=0, padx=18, pady=7).pack(side="left", padx=4)

    def purchase_attachments(self):
        f = self.purchase_form
        if f.get("pdf") and Path(f["pdf"]).is_file():  # chosen, not saved yet
            from desktop_document_pane import show_file_beside
            return show_file_beside(self, f.get("find_box"), "To save", f["pdf"])
        row = self.selected_purchase()
        if not row: return messagebox.showwarning("Purchases", "Open a saved purchase with Find purchase, or use Upload PDF")
        self.invoice_rows = {**getattr(self, "invoice_rows", {}), str(row["id"]): row}
        self.invoice_tree.selection_set(()) if hasattr(self, "invoice_tree") else None
        self.show_attachments_for(row["id"], row["invoice_number"])

    def show_attachments_for(self, invoice_id, number):
        try: items = self.client.attachments(invoice_id)
        except Exception as exc: return messagebox.showerror("Attachments", str(exc))
        if not items: return messagebox.showinfo("Attachments", f"No documents attached to {number}.\nTo add one: open it with Find purchase, then Upload PDF.", parent=self)
        from desktop_document_pane import show_beside  # 2.9.155: beside the entry
        show_beside(self, self.purchase_form.get("find_box"), number, items, lambda record: self.client.download_attachment(record["id"])["content"], wanted=True)

    def landed_cost_payload(self):
        f = self.purchase_form
        item = {k: v.get().strip() for k, v in f["lc"].items() if k in ("party_name", "customs_declaration_no")}
        item["currency"] = f["lc_currency"].get()
        item["usd_lbp_rate"] = f["lc_rate"].get().strip()
        item["payment_method"] = f["lc_payment_method"].get()
        item["cash_account"] = f["lc_cash_account"].get().split(" - ", 1)[0].strip()
        item["currency_amounts"] = {key: {"USD": f["lc_usd"][key].get().strip(), "LBP": f["lc_lbp"][key].get().strip()} for key in f["lc_usd"]}
        from landed_costs import normalize
        normalize(item, item["currency"])
        party = f.get("lc_party_map", {}).get(f["lc"]["party_name"].get().strip())
        if party: item["party_id"] = party["id"]; item["party_name"] = party["name"]
        item["cost_accounts"] = {key: var.get().split(" - ", 1)[0].strip() for key, var in f["lc_accounts"].items()}
        return item

    def preview_landed_cost(self):
        from decimal import Decimal
        from landed_costs import normalize, COMPONENTS
        f = self.purchase_form
        if "lc_preview" not in f: return
        try:
            normalized, _sources = normalize(self.landed_cost_payload(), f["lc_currency"].get())
            cost = sum((Decimal(normalized[key]) for key, _ in COMPONENTS if key != "import_vat"), Decimal("0"))
            vat = Decimal(normalized["import_vat"])
            text = f"Item cost: {cost:,.2f}   |   Import VAT: {vat:,.2f}   |   Total payable: {cost + vat:,.2f} {normalized['currency']}"
        except ValueError as exc:
            text = str(exc)
        f["lc_preview"].config(text=text)

    def landed_cost_report(self, format_name):
        from landed_costs import COMPONENTS
        row = self.selected_purchase()
        if not row: return messagebox.showwarning("Cost on Purchase", "Select the purchase invoice first")
        try: costs = self.client.landed_costs(row["id"])
        except Exception as exc: return messagebox.showerror("Cost on Purchase", str(exc))
        labels = dict(COMPONENTS)
        from decimal import Decimal
        summary = [[c["invoice_number"], _dd(c["invoice_date"]), c["currency"], c["subtotal"], c["vat"], c["total"]] for c in costs]
        def factor(value):
            rate = Decimal(value)
            return "1 / " + format(1 / rate, ".8g") if rate < 1 else format(rate, ".8g")
        detail = [[c["invoice_number"], labels.get(s["component"], s["component"]), s["currency"], Decimal(s["amount"]),
                   factor(s["conversion_rate"]), c["currency"], Decimal(s["converted_amount"])]
                  for c in costs for s in c.get("source_amounts", [])]
        sections = [{"heading": "Posted purchase costs", "headers": ["Document", "Date", "Currency", "Item cost", "Import VAT", "Payable"], "rows": summary},
                    {"heading": "Original amounts and conversion (before component rounding)", "headers": ["Document", "Component", "Source currency", "Original amount",
                        "Conversion factor (display rounded)", "Posting currency", "Converted amount"], "rows": detail}]
        meta = [f"Purchase: {row['invoice_number']}", "Import VAT is excluded from item cost. Amounts in different currencies are not added together."]
        if any(not c.get("source_amounts") for c in costs): meta.append("Original currency breakdown was not recorded for older costs.")
        self.output_sections("Cost on Purchase", meta, sections, "Purchase_Cost_Breakdown", format_name)

    def edit_landed_cost_accounts(self):
        import chart_extra
        window = tk.Toplevel(self); window.title("Cost on Purchase Accounts"); window.configure(bg=LIGHT); window.transient(self); window.grab_set()
        tk.Label(window, text="Default accounts are filled in. Edit an account when this purchase needs a different posting.", bg=LIGHT, fg=NAVY).pack(anchor="w", padx=12, pady=10)
        for key, var in self.purchase_form["lc_accounts"].items():
            row = tk.Frame(window, bg=LIGHT); row.pack(fill="x", padx=12, pady=3)
            tk.Label(row, text=key.replace("_", " ").title(), width=18, anchor="w", bg=LIGHT).pack(side="left")
            self.account_search_box(row, var, 24, name_only=True).pack(side="left")
        self.action_button(window, "Restore defaults", lambda: [var.set(chart_extra.LANDED_COST_ACCOUNTS[key]) for key,
                var in self.purchase_form["lc_accounts"].items()]).pack(side="left", padx=12, pady=12)
        self.action_button(window, "Done", window.destroy).pack(side="right", padx=12, pady=12)

    def save_landed_cost(self):
        row = self.selected_purchase()
        if not row: return messagebox.showwarning("Cost on Purchase", "Select the purchase invoice in the list first")
        try:
            item = self.landed_cost_payload()
            if not item["party_name"]: raise ValueError("Enter the customs broker / payee name")
            self.client.add_landed_cost(row["id"], item)
        except Exception as exc: return messagebox.showerror("Cost on Purchase", str(exc))
        for var in [*self.purchase_form["lc"].values(), *self.purchase_form["lc_usd"].values(), *self.purchase_form["lc_lbp"].values()]: var.set("")
        self.purchase_form["lc"]["party_name"].set("")
        self.purchase_form["lc_payment_method"].set("On Account (Not Cash)"); self.purchase_form["lc_cash_account"].set("")
        messagebox.showinfo("Cost on Purchase", f"Cost on purchase added to {row['invoice_number']}. Import VAT goes to the VAT return as customs VAT.")
        self.load_purchases(); self.purchase_form["selected_id"] = str(row["id"]); self.purchase_selected()
        reports_changed(self, invoices=True)

    def import_customs_excel(self):
        path = filedialog.askopenfilename(filetypes=[("Excel files", "*.xlsx *.xlsm")])
        if not path: return
        try: costs = read_customs_costs(path)
        except Exception as exc: return messagebox.showerror("Cost on Purchase", f"The Excel file could not be read: {exc}")
        for key, value in costs.items():
            if value in (None, "", 0): continue
            target = self.purchase_form["lc_usd"] if self.purchase_form["lc_currency"].get() == "USD" else self.purchase_form["lc_lbp"]
            if key in target: target[key].set(str(value))
            elif key in self.purchase_form["lc"]: self.purchase_form["lc"][key].set(str(value))
        messagebox.showinfo("Cost on Purchase", "Amounts filled from the Excel file. Check them, select the purchase, then press 'Add Cost on Purchase'.")

    def attach_customs_pdf(self):
        row = self.selected_purchase()
        if not row: return messagebox.showwarning("Cost on Purchase", "Select the purchase invoice first")
        path = filedialog.askopenfilename(filetypes=[("PDF", "*.pdf"), ("Images", "*.png *.jpg *.jpeg")])
        if not path: return
        try:
            costs = self.client.landed_costs(row["id"]); target = costs[-1]["id"] if costs else row["id"]
            self.client.upload_attachment(target, Path(path).name, mimetypes.guess_type(path)[0] or "application/pdf", Path(path).read_bytes())
        except Exception as exc: return messagebox.showerror("Cost on Purchase", str(exc))
        messagebox.showinfo("Cost on Purchase", f"Customs document attached to {'the cost on purchase' if costs else row['invoice_number']}"); self.load_purchases()
