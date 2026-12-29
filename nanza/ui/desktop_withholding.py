"""2.9.165: the window "Withholding Tax" (VAT page): the tax on what is paid to non-residents, and on dividends. The rules are in withholding.py."""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from desktop_common import GOLD, LIGHT, NAVY, account_label, flow_toolbars, reports_changed

TITLE = "Withholding Tax"
KIND_NAMES = {"Services of a non-resident": "service", "Materials and equipment of a non-resident": "goods", "Dividends": "dividend"}


class WithholdingMixin:
    def open_withholding(self):
        import withholding as rules
        from database_common import display_date
        window = tk.Toplevel(self); window.title(TITLE); window.configure(bg=LIGHT); window.transient(self); self.fit_dialog(window, 1180, 720, 700, 480)
        tk.Label(window, text="Non-residents: 8.5% on services, 3.4% on materials and equipment, to pay within 15 days after the quarter. Dividends: 10%, within one month after the payment. "
                 "Write another rate when a tax treaty gives one. The ordinary import of goods is not in this tax. To confirm with your tax adviser.",
                 bg=LIGHT, fg="#5f6b76", wraplength=1120, justify="left", anchor="w").pack(fill="x", padx=12, pady=(10, 4))
        form = tk.LabelFrame(window, text="One payment", bg=LIGHT, padx=10, pady=6); form.pack(fill="x", padx=12)
        names = ("kind", "date", "party", "country", "currency", "amount", "rate", "debit_account", "tax_account", "note")
        fields = {name: tk.StringVar() for name in names}
        paid = tk.BooleanVar(value=False); state = {"id": None, "rows": [], "automatic": ""}
        try: parties = sorted({row["name"]: row for row in self.client.parties() if row.get("name")}.items())
        except (RuntimeError, OSError): parties = []
        parties = dict(parties)
        boxes = {"kind": lambda f: ttk.Combobox(f, textvariable=fields["kind"], values=list(KIND_NAMES), state="readonly", width=38), "date": lambda f: self.date_entry(f, fields["date"], 14),
                 "party": lambda f: ttk.Combobox(f, textvariable=fields["party"], values=list(parties), width=38), "country": lambda f: tk.Entry(f, textvariable=fields["country"], width=16),
                 "currency": lambda f: ttk.Combobox(f, textvariable=fields["currency"], values=self.currency_codes, state="readonly", width=8),
                 "amount": lambda f: tk.Entry(f, textvariable=fields["amount"], width=18, justify="right"), "rate": lambda f: tk.Entry(f, textvariable=fields["rate"], width=8, justify="right"),
                 "debit_account": lambda f: self.account_search_box(f, fields["debit_account"], 40), "tax_account": lambda f: self.account_search_box(f, fields["tax_account"], 40),
                 "note": lambda f: tk.Entry(f, textvariable=fields["note"], width=40)}
        for index, (name, caption) in enumerate((("kind", "Kind"), ("date", "Date of the payment"), ("party", "Name"), ("country", "Country"),
                                                 ("amount", "Amount before tax"), ("currency", "Currency"),
                                                 ("debit_account", "Taken from (supplier, dividends...)"), ("rate", "Rate %"), ("tax_account", "Tax to pay account"), ("note", "Note"))):
            row, column = divmod(index, 2); tk.Label(form, text=caption, bg=LIGHT).grid(row=row, column=column * 2, sticky="w", padx=(0 if not column else 18, 6), pady=3)
            boxes[name](form).grid(row=row, column=column * 2 + 1, sticky="w", pady=3)
        tk.Checkbutton(form, text="We pay the tax ourselves: the amount is what the other side receives", variable=paid, bg=LIGHT).grid(row=5, column=0, columnspan=4, sticky="w")
        shown = tk.Label(form, text="", bg=LIGHT, fg=NAVY, font=("Segoe UI", 10, "bold"), anchor="w"); shown.grid(row=6, column=0, columnspan=4, sticky="w", pady=(2, 0))

        def result():
            return rules.calculate(KIND_NAMES.get(fields["kind"].get(), ""), fields["date"].get(), fields["amount"].get(), fields["rate"].get(), paid.get())

        def refresh(*_args):
            try: found = result()
            except ValueError: return shown.config(text="")
            money = lambda value: f"{value:,.2f} {fields['currency'].get()}"
            shown.config(text=f"Before tax {money(found['amount'])}   |   Tax {money(found['tax'])}   |   The other side receives {money(found['net'])}")

        def kind_chosen(*_args):
            kind = KIND_NAMES.get(fields["kind"].get())
            if not kind: return
            try: rate = f"{rules.rate_of(kind, fields['date'].get()).normalize():f}"
            except ValueError: return
            if fields["rate"].get() in ("", state["automatic"]): fields["rate"].set(rate); state["automatic"] = rate  # a rate typed by the user stays
            if fields["tax_account"].get().split(" - ", 1)[0].strip() in ("", *rules.TAX_ACCOUNTS.values()): fields["tax_account"].set(account_label(self, rules.TAX_ACCOUNTS[kind]))

        def party_chosen(*_args):
            row = parties.get(fields["party"].get())
            if row and row.get("account_number") and not fields["debit_account"].get(): fields["debit_account"].set(account_label(self, row["account_number"]))
            if row and row.get("currency") in self.currency_codes and not fields["amount"].get(): fields["currency"].set(row["currency"])

        def clear():
            state.update(id=None, automatic="")
            for name in names: fields[name].set("")
            fields["currency"].set("USD"); paid.set(False); fields["date"].set(display_date(self.fiscal_today())); fields["kind"].set(next(iter(KIND_NAMES))); save_button.config(text="Save")

        def load():
            try: state["rows"] = self.client.withholding()["items"]
            except (RuntimeError, OSError) as exc: return messagebox.showerror(TITLE, str(exc), parent=window)
            tree.delete(*tree.get_children()); kinds = {value: key for key, value in KIND_NAMES.items()}
            for row in state["rows"]:
                tree.insert("", "end", iid=str(row["id"]), values=(display_date(row["date"]), row["entry_number"], kinds[row["kind"]], row["party"], row["currency"], f"{float(row['amount']):,.2f}",
                    f"{float(row['rate']):g}", f"{float(row['booked']):,.2f}", f"{float(row['tax_lbp']):,.2f}", display_date(row["due"])))

        def save():
            try: result(); saved = self.client.save_withholding({**{name: value.get() for name, value in fields.items()}, "kind": KIND_NAMES.get(fields["kind"].get(), ""),
                                                                 "paid_by_company": paid.get(), "id": state["id"]})
            except (ValueError, RuntimeError, OSError) as exc: return messagebox.showerror(TITLE, str(exc), parent=window)
            clear(); load(); reports_changed(self); messagebox.showinfo(TITLE, f"{saved['voucher']} saved", parent=window)

        def selected():
            row = next((row for row in state["rows"] if str(row["id"]) == (tree.selection() or ("",))[0]), None)
            if not row: messagebox.showwarning(TITLE, "Choose a line first", parent=window)
            return row

        def edit():
            row = selected()
            if not row: return
            clear(); state["id"] = row["id"]; fields["kind"].set(next(key for key, value in KIND_NAMES.items() if value == row["kind"])); fields["date"].set(display_date(row["date"]))
            for name in ("party", "country", "currency", "note"): fields[name].set(row[name] or "")
            fields["rate"].set(f"{float(row['rate']):g}"); paid.set(bool(row["paid_by_company"]))
            fields["amount"].set(f"{float(row['amount']) - (float(row['tax']) if row['paid_by_company'] else 0):.2f}")
            for name in ("debit_account", "tax_account"): fields[name].set(account_label(self, row[name]))
            save_button.config(text=f"Save {row['entry_number']}")

        def delete():
            row = selected()
            if not row or not messagebox.askyesno(TITLE, f"Delete {row['entry_number']} - {row['party']}?", parent=window): return
            try: self.client.delete_withholding(row["id"])
            except (RuntimeError, OSError) as exc: return messagebox.showerror(TITLE, str(exc), parent=window)
            clear(); load(); reports_changed(self)

        def export(format_name):
            try: sections = self.client.withholding()["sections"]
            except (RuntimeError, OSError) as exc: return messagebox.showerror(TITLE, str(exc), parent=window)
            if not sections: return messagebox.showwarning(TITLE, "Nothing is saved in this year", parent=window)
            self.save_sections(f"{TITLE} - {self.current_fiscal_year}", ["A working list from the books, not an official form."], sections, f"Withholding_Tax_{self.current_fiscal_year}", format_name)
        bar = tk.Frame(window, bg=LIGHT); bar.pack(fill="x", padx=12, pady=6)
        save_button = tk.Button(bar, text="Save", command=save, bg=GOLD, fg=NAVY, border=0, padx=18, pady=6, font=("Segoe UI", 9, "bold")); save_button.pack(side="left", padx=(0, 6))
        for caption, command in (("New", clear), ("Edit", edit), ("Delete", delete), ("Excel", lambda: export("xlsx")), ("PDF", lambda: export("pdf")), ("Close", window.destroy)):
            self.action_button(bar, caption, command).pack(side="left", padx=3)
        flow_toolbars(bar)
        listing = tk.Frame(window, bg=LIGHT); listing.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        tree = self.table(listing, [("date", "Date", 90), ("voucher", "Voucher", 125), ("kind", "Kind", 230), ("party", "Name", 190), ("currency", "Currency", 70),
                                    ("amount", "Amount before tax", 125),
                                    ("rate", "Rate %", 60), ("tax_amount", "Tax", 105), ("lbp", "Tax in LBP", 130), ("due", "To pay before", 100)])
        tree.bind("<Double-1>", lambda _event: edit())
        for name in ("kind", "date"): fields[name].trace_add("write", kind_chosen)
        fields["party"].trace_add("write", party_chosen)
        for value in (*(fields[name] for name in ("kind", "date", "amount", "rate", "currency")), paid): value.trace_add("write", refresh)
        clear(); load(); window._withholding = {"fields": fields, "paid": paid, "save": save, "edit": edit, "delete": delete, "tree": tree, "shown": shown, "state": state}
        return window
