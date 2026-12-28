"""2.9.157: Nanza Payroll - the second program: employees, salaries, income tax and NSSF, nothing of the accounting.

It is started by run_payroll.py (NanzaPayroll.exe). It has its own name, its own data folder (NanzaPayroll) and its own users, companies and
licence; it never opens the data of Nanza Accounting. The calculations and the official forms are the same code as the Payroll page of Nanza
Accounting (one law, one place to correct), and that page stays there exactly as it was. Only the screens differ: the pages of the accounting are
not made, and the account numbers a salary needs behind the scene are not shown."""
from __future__ import annotations

import re
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk

import app_runtime
from desktop import SaberApp
from desktop_common import GOLD, LIGHT, NAVY

NAME = "Nanza Payroll"
FOLDER = "NanzaPayroll"
DATABASE = "nanza_payroll.db"
MENU = (("Payroll", ("payroll_tab",)), ("Settings", ("settings_tab",)))
PAGES = {"payroll_tab", "settings_tab"}
SETTINGS_PAGES = {"Users & Permissions", "Backup & Restore", "My Backups", "Exchange Rates", "Branches", "General Settings", "Audit Trail"}
ACCOUNT_LABELS = {"Salary Expense Account", "Salary Payable Account", "Payroll Tax Account", "NSSF Payable Account", "Payable Account"}
GENERAL_LABELS = {"Registered in VAT", "VAT Registration Date", "VAT Rate %", "VAT Return Currency 1 / 2", 'Show the tick "Not deductible for income tax"',
                  "Sales: income not subject to income tax (already taxed / exempt by law, with the legal reason)", "Screen layout (this computer)",
                  "Menu on the left, in groups (untick for the buttons above the pages)"}
PAID_FROM = ("512 - Bank", "531 - Cash")
# the sentences of the Payroll page that speak of the accounting -> what they say here (the longest first)
WORDS = (
    ("Save the payroll to accounting before recording its payment", "Approve the payroll before recording its payment"),
    ("Save Selected to Accounting", "Approve Selected"), ("Save this payroll to the General Journal?", "Approve this payroll?"), (" posted successfully", " approved"),
    (" and its journal entry", ""), (" and their journal entries", ""),
    ("Accountant = enter and post", "Accountant = enter and approve"), ("Payroll and VAT access can be removed per user.", "Payroll access can be removed per user."),
        ("MOF / VAT Number", "MOF Number"),
    ("already saved in the accounts", "already approved"), ("saved in the accounts", "approved"), ("saved to accounting", "approved"), ("to accounting", ""),
    ("Paid from (cash / bank account)", "Paid from"), ("Posting accounts are kept. ", ""), ("your accountant", "your adviser"),
    ("Posted ", "Approved "), ("posted payroll", "approved payroll"), ("NanzaAccountingSetup.exe", "NanzaPayrollSetup.exe"), ("Nanza Accounting", NAME),
    ("PROFESSIONAL ACCOUNTING", "PAYROLL, INCOME TAX & NSSF"),
)
EOS_TEXT = ("End of service: last salary x years of service, less the end-of-service contributions paid (approved payroll + contributions paid before, on the "
            "employee). Annual leave: 15 days a year unless set on the employee; the value is the balance x monthly salary / 30.")


def say(text):
    """A sentence of the program as Nanza Payroll says it."""
    if not isinstance(text, str) or not text: return text
    if text.startswith("End of service: last salary x years"): return EOS_TEXT
    text = re.sub(r"(Salary month \d\d/\d{4}): JV\S+", r"\1: payment recorded", text)
    text = re.sub(r"Payment voucher (\S+) saved: Dr NSSF payable / Cr cash", r"Payment \1 saved:", text)
    for old, new in WORDS: text = text.replace(old, new)
    return text


def _translated(text):
    from arabic_ui import active, translate
    return translate(text) if active() else text


def walk(widget):
    yield widget
    for child in widget.winfo_children(): yield from walk(child)


def _text(widget):
    try: return str(widget.cget("text"))
    except tk.TclError: return ""


def reword(root):
    """The labels and buttons under `root` in the words of this program (in Arabic too)."""
    known = {_translated(old): _translated(new) for old, new in WORDS}
    for widget in walk(root):
        text = _text(widget)
        if not text: continue
        new = known.get(text) or say(text)
        if new != text: widget.configure(text=new)


def hide_rows(root, labels, close_gap=False):
    """Hide a label of a form with the field on its right."""
    wanted = {_translated(label) for label in labels}
    for widget in list(walk(root)):
        if _text(widget) not in wanted or widget.winfo_manager() != "grid": continue
        place = widget.grid_info(); row, column = int(place["row"]), int(place["column"]) + int(place["columnspan"])
        for other in widget.master.grid_slaves(row=row, column=column): other.grid_remove()
        widget.grid_remove()
        if not close_gap: continue
        for other in widget.master.grid_slaves():  # the fields under it move up
            info = other.grid_info()
            if int(info["row"]) > row and int(info["column"]) in (int(place["column"]), column) and int(info["columnspan"]) == 1: other.grid_configure(row=int(info["row"]) - 1)


class PayrollApp(SaberApp):
    OFF_PAGES = {"dashboard_tab", "invoices_tab", "sales_tab", "manual_tab", "import_tab", "parties_tab", "transactions_tab", "purchases_tab", "inventory_tab", "vat_tab",
                 "journal_tab", "account_reports_tab", "pnl_tab", "reports_tab"}
    PRODUCT_NAME = NAME

    def __init__(self):
        super().__init__(); self.title(f"{NAME} {app_runtime.APP_VERSION}"); self.bind_class("Toplevel", "<Map>", self._dialog_shown, add="+")

    # ------------------------------------------------------------ sign in and company
    def login_screen(self): super().login_screen(); reword(self); self.title(f"{NAME} {app_runtime.APP_VERSION}")

    def create_company_dialog(self):
        """Only what a payroll needs: the company as it is written on the forms, and the first year."""
        window = tk.Toplevel(self); window.title("New Company"); window.configure(bg=LIGHT); window.transient(self); window.grab_set(); fields = {}
        for row, (key, label) in enumerate((("name", "Company Name *"), ("address", "Address"), ("phone", "Phone"), ("mof_number", "Tax (MOF) Number"), ("cr_number", "Commercial Register No."),
                                            ("cr_place", "Commercial Register Place"), ("email", "Email"), ("year", "First Year"))):
            fields[key] = tk.StringVar(value=str(datetime.now().year) if key == "year" else "")
            tk.Label(window, text=label, bg=LIGHT, anchor="w").grid(row=row, column=0, sticky="w", padx=(18, 10), pady=6)
            tk.Entry(window, textvariable=fields[key], width=10 if key == "year" else 40).grid(row=row, column=1, sticky="w", padx=(0, 18), pady=6)

        def create():
            if not fields["name"].get().strip(): return messagebox.showwarning("New Company", "Enter the company name", parent=window)
            payload = {key: value.get().strip() for key, value in fields.items()}
            payload.update(website="", main_currency_1="USD", main_currency_2="LBP", vat_rate="11", vat_currency_1="LBP", vat_currency_2="USD", chart_template="lebanon")
            try: self.client.create_company(payload)
            except (RuntimeError, ValueError, OSError) as exc: return messagebox.showerror("New Company", str(exc), parent=window)
            window.destroy(); self.company_selection_screen()
        tk.Label(window, text="The NSSF employer number and the Arabic names are entered in Settings > General Settings.", bg=LIGHT, fg="#6B7A89").grid(row=8, column=0,
            columnspan=2, padx=18, sticky="w")
        tk.Button(window, text="Create Company", command=create, bg=GOLD, fg=NAVY, border=0, padx=18, pady=7, font=("Segoe UI", 9, "bold")).grid(row=9, column=0, columnspan=2, pady=14)
        window._payroll_fields = fields; window._create = create
        return window

    # ------------------------------------------------------------ the window
    def main_screen(self):
        self.show_department = self.__dict__.get("show_department") or tk.BooleanVar(value=False); self.show_project = self.__dict__.get("show_project") or tk.BooleanVar(value=False)
        super().main_screen()
        for name in ("<Control-b>", "<Control-B>"): self.unbind(name)
        for button in ("board_nav_button", "alerts_button"):
            if button in self.__dict__: self.__dict__[button].pack_forget()
        for widget in walk(self):
            text = _text(widget)
            if text == "11% VAT": widget.pack_forget()
            if text == _translated("Show currency"):
                for item in (widget, *[w for w in widget.master.winfo_children() if isinstance(w, ttk.Combobox)]): item.pack_forget()
        reword(self); self._payroll_menu()
        if "payroll_tab" in self.__dict__: self.go_to_main_tab(self.payroll_tab)  # a user without the payroll permission sees the settings only

    def _payroll_menu(self):
        """Every payroll page is one click in the menu on the left."""
        body, _header = getattr(self, "side_menu_groups", {}).get("Payroll", (None, None))
        if body is None or "payroll_notebook" not in self.__dict__: return
        from desktop_layout import MENU_BG, MENU_TEXT, hover_menu_button
        for child in body.winfo_children(): child.pack_forget()
        self.payroll_menu_buttons = {}  # the buttons of the company opened before are gone

        def show(tab): self.go_to_main_tab(self.payroll_tab); self.payroll_notebook.select(tab)
        for tab in self.payroll_notebook.tabs():
            button = tk.Button(body, text=self.payroll_notebook.tab(tab, "text"), command=lambda t=tab: show(t), bg=MENU_BG, fg=MENU_TEXT, anchor="w", activebackground=GOLD, activeforeground=NAVY,
                               border=0, relief="flat", font=("Segoe UI", 10), padx=20, pady=6, cursor="hand2", highlightthickness=0, wraplength=190, justify="left")
            button.pack(fill="x"); hover_menu_button(button); button._side_item = True; self.payroll_menu_buttons[tab] = button
        self.payroll_notebook.bind("<<NotebookTabChanged>>", self._mark_menu, add="+"); self._mark_menu()

    def _mark_menu(self, _event=None):
        from desktop_layout import colour_menu_button
        here = self.__dict__.get("_open_page_attribute") == "payroll_tab" and self.payroll_notebook.select()
        for tab, button in self.payroll_menu_buttons.items(): colour_menu_button(button, tab == here)

    def highlight_main_tab(self):
        super().highlight_main_tab()
        if self.__dict__.get("payroll_menu_buttons") and "payroll_notebook" in self.__dict__: self._mark_menu()

    def load_payroll(self):
        super().load_payroll()
        for item in self.payroll_tree.get_children() if "payroll_tree" in self.__dict__ else ():
            if self.payroll_tree.set(item, "status") == "posted": self.payroll_tree.set(item, "status", _translated("approved"))

    def open_rule_updates(self, topic="payroll"):
        """Law Update: the salary tax and the NSSF only."""
        window = super().open_rule_updates("payroll")
        for widget in list(walk(window)):
            if not widget.winfo_exists(): continue
            text = _text(widget)
            if text.startswith(("VAT •", "Other accounting rules", "القواعد المحاسبية الأخرى")): widget.master.destroy()
            elif text.startswith(("Law Update -", "تحديث القوانين -")):
                widget.configure(text="Law Update - NSSF and salary tax" if self.language.get() != "ar" else "تحديث القوانين - الضمان وضريبة الرواتب")
        return window

    def show_document_alerts(self, startup=False): return None
    def open_board_dashboard(self): return None

    def _dialog_shown(self, event):
        window = event.widget
        if not isinstance(window, tk.Toplevel) or getattr(window, "_payroll_words", False): return
        window._payroll_words = True; hide_rows(window, ACCOUNT_LABELS); reword(window)
        for widget in list(walk(window)):  # Additional payments: the account of each benefit
            if _text(widget) == _translated("Expense account") and widget.winfo_manager() == "grid":
                for other in widget.master.grid_slaves(column=int(widget.grid_info()["column"])): other.grid_remove()

    # ------------------------------------------------------------ the pages
    def account_search_box(self, parent, variable, width=22, replace_on_focus=False, *, account_prefixes=(), name_only=False):
        """Where the money came from: bank or cash. The other account fields of the page are not shown."""
        if variable.get() in ("531", ""): variable.set(PAID_FROM[1] if variable.get() else PAID_FROM[0])
        return ttk.Combobox(parent, textvariable=variable, values=PAID_FROM, width=width)

    def build_payroll(self):
        super().build_payroll(); page = self.payroll_tab
        hide_rows(page, ACCOUNT_LABELS, close_gap=True)
        for widget in list(walk(page)):
            text = _text(widget)
            if text == _translated("Standard Posting Accounts"): widget.grid_remove()
            elif text == _translated("Save Provision"): widget.destroy()
        reword(page)

    def build_settings(self):
        super().build_settings(); nested = self.settings_notebook; allowed = SETTINGS_PAGES | {_translated(name) for name in SETTINGS_PAGES}
        for tab in nested.tabs():
            if nested.tab(tab, "text") not in allowed: nested.hide(tab)
        hide_rows(self.settings_tab, GENERAL_LABELS)
        for widget in list(walk(self.settings_tab)):
            if _text(widget) == _translated("Close the books (period lock)"): widget.pack_forget()
            if _text(widget) == _translated("VAT access"): widget.destroy()
        users = self.__dict__.get("users_tree")
        if users is not None: users.configure(displaycolumns=[column for column in users["columns"] if column != "vat"])
        shown = [tab for tab in nested.tabs() if str(nested.tab(tab, "state")) != "hidden"]
        if shown: nested.select(shown[0])
        reword(self.settings_tab)


_BEFORE = {}


def use():
    """Make this process Nanza Payroll (run_payroll.py, before the window and the data service start)."""
    import desktop_help
    import desktop_layout
    if _BEFORE: return
    _BEFORE.update(name=app_runtime.PRODUCT_NAME, folder=app_runtime.PRODUCT_FOLDER, database=app_runtime.NEW_MAIN_DATABASE_NAME, menu=desktop_layout.MENU_GROUPS,
                   topics=(desktop_help.TOPICS, desktop_help._INDEX), boxes={})
    app_runtime.PRODUCT_NAME, app_runtime.PRODUCT_FOLDER, app_runtime.NEW_MAIN_DATABASE_NAME = NAME, FOLDER, DATABASE
    desktop_layout.MENU_GROUPS = MENU
    kept = [index for index, topic in enumerate(desktop_help.TOPICS)
            if topic[2] in PAGES and not re.search(r"(?i)vat|account code|chart of accounts|close|department|numbering", topic[0])]
    desktop_help.TOPICS, desktop_help._INDEX = tuple(desktop_help.TOPICS[i] for i in kept), [desktop_help._INDEX[i] for i in kept]
    for name in ("showinfo", "showwarning", "showerror", "askyesno", "askokcancel", "askquestion", "askyesnocancel", "askretrycancel"):
        original = _BEFORE["boxes"][name] = getattr(messagebox, name)
        setattr(messagebox, name, lambda title=None, message=None, _call=original, **options: _call(say(title), say(message), **options))


def undo():
    """The tests run both programs in one process."""
    import desktop_help
    import desktop_layout
    if not _BEFORE: return
    app_runtime.PRODUCT_NAME, app_runtime.PRODUCT_FOLDER, app_runtime.NEW_MAIN_DATABASE_NAME = _BEFORE["name"], _BEFORE["folder"], _BEFORE["database"]
    desktop_layout.MENU_GROUPS = _BEFORE["menu"]; desktop_help.TOPICS, desktop_help._INDEX = _BEFORE["topics"]
    for name, original in _BEFORE["boxes"].items(): setattr(messagebox, name, original)
    _BEFORE.clear()


def main():
    app = PayrollApp()
    if app_runtime.INSTANCE: app.after(500, lambda: app_runtime.INSTANCE.remember_window(app))
    app.mainloop()
