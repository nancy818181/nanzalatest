"""2.9.151: the closings in one place. The accounts are chosen once (Closing accounts), then: the VAT of a quarter is saved and
closed with one button, closing a year closes its open VAT quarters first, and an opening that no longer agrees with the year
before is offered for an update (or updated without a question when that is ticked)."""
from __future__ import annotations

import logging
import threading
import tkinter as tk
from tkinter import messagebox

from desktop_common import account_code, account_label, reports_changed

NAVY, GOLD, LIGHT, MUTED = "#0A1931", "#D4A017", "#F4F7FA", "#5f6b76"
CLOSING_ACCOUNTS = (("VAT of the quarter", (("vat_payable", "VAT to pay (credit)"), ("vat_credit", "VAT to recover (debit)"), ("vat_non_deductible", "VAT not deductible (expense)"))),
                    ("Result of the year", (("result_profit", "Profit"), ("result_loss", "Loss"))))
log = logging.getLogger("saber")


class ClosingMixin:
    def closing_accounts_dialog(self, then=None):
        """The five accounts of the closings and what runs by itself. `then` runs after Save (the first VAT closing asks for them)."""
        if (getattr(self, "current_user", None) or {}).get("role") != "admin": return messagebox.showwarning("Closing accounts", "Only the administrator chooses the closing accounts.")
        try:
            defaults = {row["key"]: row["account"] for row in self.client.accounting_setup()["defaults"]}; vat = self.client.vat_ledgers(); settings = self.client.settings()
        except (RuntimeError, OSError, ValueError, KeyError, TypeError) as exc: return messagebox.showerror("Closing accounts", str(exc))
        window = tk.Toplevel(self); window.title("Closing accounts"); window.configure(bg=LIGHT); window.transient(self); self.fit_dialog(window, 680, 420)
        tk.Label(window, text="Choose the accounts once. Every closing after that uses them by itself.", bg=LIGHT, fg=NAVY, font=("Segoe UI", 11, "bold"),
            anchor="w").pack(fill="x", padx=14, pady=(12, 4))
        chosen = {}
        for title, fields in CLOSING_ACCOUNTS:
            box = tk.LabelFrame(window, text=title, bg=LIGHT, padx=8, pady=4); box.pack(fill="x", padx=14, pady=4)
            for row, (key, label) in enumerate(fields):
                chosen[key] = tk.StringVar(value=account_label(self, defaults.get(key, "")))
                tk.Label(box, text=label, bg=LIGHT, width=30, anchor="w").grid(row=row, column=0, sticky="w", pady=2)
                self.account_search_box(box, chosen[key], 44).grid(row=row, column=1, sticky="w", padx=6, pady=2)
        auto_vat = tk.BooleanVar(value=bool(vat.get("auto_close", True))); auto_opening = tk.BooleanVar(value=str(settings.get("auto_opening") or "0") == "1")
        tk.Checkbutton(window, text="Close the VAT by itself: when a quarterly return is saved, and before a year is closed", variable=auto_vat, bg=LIGHT, anchor="w").pack(fill="x", padx=14)
        tk.Checkbutton(window, text="Update the opening of the new year by itself when the year before changes (without asking)", variable=auto_opening, bg=LIGHT, anchor="w").pack(fill="x", padx=14)
        bar = tk.Frame(window, bg=LIGHT); bar.pack(fill="x", padx=14, pady=10)
        def save():
            try:
                self.client.save_accounting_setup({"defaults": {key: account_code(variable.get()) for key, variable in chosen.items()}})
                self.client.save_vat_ledgers({"auto_close": auto_vat.get()}); self.client.save_settings({"auto_opening": "1" if auto_opening.get() else "0"})
            except (RuntimeError, OSError, ValueError, KeyError, TypeError) as exc: return messagebox.showerror("Closing accounts", str(exc), parent=window)
            self.__dict__.pop("_main_currency_cache", None); self.__dict__.pop("_accounting_setup_cache", None); window.destroy()
            if then: then()
        tk.Button(bar, text="Save", command=save, bg=GOLD, fg=NAVY, border=0, padx=22, pady=6, font=("Segoe UI", 9, "bold")).pack(side="left")
        self.action_button(bar, "Cancel", window.destroy).pack(side="left", padx=6)
        window._closing_choices = {**chosen, "auto_vat": auto_vat, "auto_opening": auto_opening}; window._save = save
        return window

    def close_vat_quarter(self):
        """Save the return of the quarter and post its closing voucher: one question, one button."""
        try: year, quarter, _currency, credit = self.vat_parameters()
        except (RuntimeError, OSError, ValueError, KeyError, TypeError) as exc: return messagebox.showerror("Close VAT", str(exc))
        try: ready = self.client.vat_ledgers().get("chosen")
        except (RuntimeError, OSError, ValueError, KeyError, TypeError) as exc: return messagebox.showerror("Close VAT", str(exc))
        if not ready and (self.current_user or {}).get("role") == "admin": return self.closing_accounts_dialog(then=self.close_vat_quarter)  # the first time only
        if not messagebox.askyesno("Close VAT", f"Close the VAT of Q{quarter} {year}?\n\n- The return is saved and the quarter is locked.\n- The VAT accounts of the quarter are closed "
                                   "into VAT to pay or VAT to recover, with one voucher."): return
        try: result = self.client.close_vat_quarter(year, quarter, credit, getattr(self, "_vat_refund_value", None))
        except (RuntimeError, OSError, ValueError, KeyError, TypeError) as exc: return messagebox.showerror("Close VAT", str(exc))
        settlement, saved = result["settlement"], result["return"]; currency = settlement.get("currency") or "LBP"
        self.vat_currency.set("All Currencies"); reports_changed(self); self.load_vat_return()
        messagebox.showinfo("Close VAT", f"Q{quarter} {year} is closed. Voucher {settlement['voucher']}\n\nVAT to pay: {float(saved['payable_lbp']):,.2f} {currency}\n"
                                         f"VAT to recover: {float(saved['credit_carried_forward_lbp']):,.2f} {currency}")

    def vat_before_closing(self, year):
        """The line about the VAT in the question asked before a year is closed (empty = nothing left open)."""
        try: state = self.client.vat_open_quarters(year)
        except (RuntimeError, OSError, ValueError, KeyError, TypeError): log.warning("Open VAT quarters not readable", exc_info=True); return ""
        quarters = ", ".join(f"Q{q}" for q in state["quarters"])
        if not quarters: return ""
        if state["automatic"]: return f"- The VAT of {quarters} is saved and closed first.\n"
        return f"- WARNING: the VAT of {quarters} is not closed. Press No and use Quarterly VAT > Close VAT first, or tick it in Closing accounts.\n"

    def check_opening_current(self):
        """When a year is opened: its opening vouchers against the year before, read away from the screen."""
        if (getattr(self, "current_user", None) or {}).get("role") != "admin": return
        year = int(getattr(self, "current_fiscal_year", 0) or 0); company = (getattr(self, "current_company", None) or {}).get("id")
        years = [int(y["year"]) for y in (getattr(self, "current_company", None) or {}).get("years", [])]
        if year - 1 not in years or (company, year) in self.__dict__.setdefault("_openings_checked", set()): return
        self._openings_checked.add((company, year)); client = self.client; generation = self.__dict__.get("_page_generation"); answer = {}
        def read():
            try: answer.update(client.opening_check(year))
            except (RuntimeError, OSError, ValueError, KeyError, TypeError): log.warning("Opening not compared with the year before", exc_info=True)
        thread = threading.Thread(target=read, name="opening-check", daemon=True); thread.start()
        def poll():
            try:
                if not self.winfo_exists() or generation != self.__dict__.get("_page_generation"): return
                if thread.is_alive(): self.after(200, poll)
                elif answer.get("differences"): self._offer_opening_update(answer)
            except tk.TclError: pass  # the window was closed
        self.after(200, poll)

    def _offer_opening_update(self, answer):
        year, rows = answer["year"], answer["differences"]
        if not answer.get("automatic"):
            lines = "\n".join(f"{account_label(self, r['account'])}: opening {r['opening']:,.2f}, balance now {r['balance']:,.2f} {r['currency']}" for r in rows[:6])
            more = f"\n... and {len(rows) - 6} more" if len(rows) > 6 else ""
            if not messagebox.askyesno("Opening balances", f"{year - 1} changed after {year} was opened. The opening of {year} is not its closing balance any more:\n\n{lines}{more}\n\n"
                                       f"Update the opening of {year} now?"): return
        try: self.client.refresh_opening(year - 1)
        except (RuntimeError, OSError, ValueError, KeyError, TypeError) as exc: return messagebox.showerror("Opening balances", str(exc))
        reports_changed(self, invoices=True)
        if not answer.get("automatic"): messagebox.showinfo("Opening balances", f"The opening of {year} is updated from {year - 1}.")
