"""Journal, profit & loss, fiscal year and financial reports screens. (moved out of desktop.py in 2.9.41, unchanged)."""
from __future__ import annotations
import logging
from decimal import Decimal

from desktop_common import status_word  # 2.9.164
from desktop_common import (  # 2.9.102: the names this module uses (no more 'import *')
    reports_changed,
    bulk_action, chosen_values, company_settings, datetime, delete_voucher, delete_entry, DELETABLE, export_excel, export_pdf, filedialog, flow_toolbars, GOLD, json, LIGHT,
    main_currency, messagebox, MultiSelect, natural_sort_value, NAVY, parse_user_date, print_rows, row_matches_search,
    safe_display_date, sortable_date, tk, ttk
)
from desktop_document_pane import CLIP, without_clip  # 2.9.155
from i18n import tr


MUTED = "#5f6b76"
FIN_FILTERS = {"branch": ("Branch", "branch_name"), "project": ("Project", "project_code"), "department": ("Department", "department_code"),
               "party": ("Customer / Supplier", "party_name"), "section": ("Section", "journal_category")}


JOURNAL_SHOWN = 5000



def _currency_scope(app):
    """"" (each report as it is), "all" (converted) or "only" (the entries of that currency) - only while one currency is shown."""
    scope=getattr(app,"currency_scope",None)
    return scope.get() if scope is not None and app.view_currency.get()!="All Currencies" else ""


def _convert_to(app, currency):
    """The cash pages: everything converted, as before, unless "only the entries in ..." was chosen."""
    return bool(currency) and _currency_scope(app)!="only"


def _currency_caption(app):
    code=app.view_currency.get(); scope=_currency_scope(app)
    return code if not scope else f"{code} - all currencies converted" if scope=="all" else f"{code} - only the entries in {code}"


def _financial_filter_sets(app):
    return [(FIN_FILTERS[key][1], {value.casefold() for value in chosen_values(app.fin_filters[key].get())}) for key in app.shown_financial_filters()]

class ReportsMixin:
    def build_journal(self):
        self._journal_loaded_year = None
        self.journal_rows = []
        filters=tk.Frame(self.journal_tab,bg=LIGHT); filters.pack(fill="x",padx=10,pady=(10,0))
        tk.Label(filters,text="View Year:",bg=LIGHT,font=("Segoe UI",9,"bold")).pack(side="left")
        years=[str(item["year"]) for item in getattr(self,"current_company",{}).get("years",[])]
        if not self.journal_view_year.get(): self.journal_view_year.set(str(getattr(self,"current_fiscal_year",datetime.now().year)))
        year_box = ttk.Combobox(filters, textvariable=self.journal_view_year, values=years, state="readonly", width=7)
        year_box.pack(side="left", padx=(4, 10))
        year_box.bind("<<ComboboxSelected>>", self.switch_journal_view_year)
        tk.Label(filters,text="From Date:",bg=LIGHT,font=("Segoe UI",9,"bold")).pack(side="left")
        self.date_entry(filters,self.journal_from_date,13).pack(side="left",padx=(5,14))
        tk.Label(filters,text="To Date:",bg=LIGHT,font=("Segoe UI",9,"bold")).pack(side="left")
        self.date_entry(filters,self.journal_to_date,13).pack(side="left",padx=(5,10))
        tk.Label(filters,text="DD-MM-YYYY",bg=LIGHT,fg="#5f6b76").pack(side="left",padx=(0,10))
        tk.Label(filters,text="Sort By:",bg=LIGHT,font=("Segoe UI",9,"bold")).pack(side="left")
        ttk.Combobox(filters,textvariable=self.journal_sort_by,state="readonly",width=16,
            values=["Date","Voucher Number","Account Number","Account Name","Customer / Supplier","Debit","Credit","Currency"]).pack(side="left",padx=4)
        ttk.Combobox(filters,textvariable=self.journal_sort_order,state="readonly",width=10,
            values=["Ascending","Descending"]).pack(side="left",padx=(0,8))
        ttk.Combobox(filters,textvariable=self.journal_section,state="readonly",width=17,
            values=["All Sections","Payroll","Expenses","Purchases","Sales","Journal Vouchers","Opening / Closing"]).pack(side="left",padx=(0,8))
        tk.Button(filters,text="Apply",command=self.load_journal,bg=GOLD,fg=NAVY,
                  font=("Segoe UI",9,"bold"),border=0,padx=16,pady=6).pack(side="left")
        finder=tk.Frame(self.journal_tab,bg=LIGHT); finder.pack(fill="x",padx=10,pady=(6,0)); self.journal_find=tk.StringVar(); self.journal_find_details=tk.StringVar()
        tk.Label(finder,text="Find voucher No.",bg=LIGHT,font=("Segoe UI",9,"bold")).pack(side="left")
        number_entry=tk.Entry(finder,textvariable=self.journal_find,width=16); number_entry.pack(side="left",padx=(4,10)); number_entry.bind("<Return>",lambda _event:self.load_journal())
        tk.Label(finder,text="Find in details",bg=LIGHT,font=("Segoe UI",9,"bold")).pack(side="left")
        details_entry=tk.Entry(finder,textvariable=self.journal_find_details,width=28); details_entry.pack(side="left",padx=(4,10)); details_entry.bind("<Return>",lambda _event:self.load_journal())
        tk.Button(finder,text="Find",command=self.load_journal,bg=GOLD,fg=NAVY,border=0,padx=12,pady=5).pack(side="left",padx=2)
        tk.Button(finder,text="Clear",command=lambda:(self.journal_find.set(""),self.journal_find_details.set(""),self.load_journal()),bg=NAVY,fg="white",
                border=0,padx=10,pady=5).pack(side="left",padx=2)
        actions=tk.Frame(self.journal_tab,bg=LIGHT); actions.pack(anchor="w",padx=10,pady=(6,4))
        # 2.9.150: one set of print / export buttons (there were two for the same lines); Find and Apply load the lines again
        self.journal_check_button = self.action_button(actions, "Check Balance", self.check_unbalanced_entries)
        self.journal_check_button.pack(side="left", padx=4)
        self.journal_open_button = tk.Button(actions, text="Edit Selected Entry", command=self.edit_journal_selection,
                                             bg=GOLD, fg=NAVY, border=0, padx=14, pady=7, font=("Segoe UI", 9, "bold"))
        self.journal_open_button.pack(side="left", padx=4)
        self.journal_delete_button = tk.Button(actions, text="Delete Selected", command=self.delete_selected_journal_voucher,
                                               bg="#6B1010", fg="white", border=0, padx=14, pady=7)
        self.journal_delete_button.pack(side="left", padx=4)
        self.action_button(actions,"Attachments",self.show_journal_documents).pack(side="left",padx=4)  # 2.9.155
        self.action_button(actions,"Export Excel",lambda:self.journal_report("xlsx")).pack(side="left",padx=(14,2))
        for text,mode in (("PDF","pdf"),("Print","print"),("Print Preview","preview")):
            self.action_button(actions,text,lambda m=mode:self.journal_document(m)).pack(side="left",padx=2)
        self.journal_totals=tk.Label(actions,text="Debit: 0.00   Credit: 0.00",bg=LIGHT,font=("Segoe UI",10,"bold"))
        self.journal_totals.pack(side="left",padx=15)
        self.journal_tree=self.table(self.journal_tab,[
            ("entry","Entry No.",95),("date","Date",95),("description","Description",190),
            ("source","Source",75),("reference","Reference",75),("currency","Currency",70),
            ("account","Account",85),("account_name","Account Name",190),("party","Customer / Supplier",165),
            ("debit","Debit",105),("credit","Credit",105),("balance","Balance",110),("status","Status",85)])
        self.journal_tree.bind("<Double-1>",self.edit_journal_selection)  # double-click a line: edit its entry
        self.journal_tree._totals_skip={"balance"}
        self.journal_tree.bind("<Delete>",lambda _event:self.delete_selected_journal_voucher())  # running balance: not added up for the selected lines
        flow_toolbars(filters,finder,actions)  # 2.9.59: wrap instead of being cut off on 1366-px screens
        self.load_journal()

    def show_journal_documents(self):
        """The documents of the selected entry beside the journal (voucher, or the invoice / expense that made it)."""
        selected=self.journal_tree.selection()
        if not selected: return messagebox.showwarning("Attachments","Select a line first")
        number=without_clip(self.journal_tree.item(selected[0],"values")[0])
        row=next((row for row in self.journal_rows if str(row["entry_number"])==number),None)
        if row is None or int(self.journal_view_year.get())!=int(self.current_fiscal_year):
            return messagebox.showinfo("Attachments","Open the company in that year to see its documents")
        try: items=self.client.entry_documents(row["entry_id"])
        except (RuntimeError,OSError,ValueError,KeyError) as exc: return messagebox.showerror("Attachments",str(exc))
        if not items: return messagebox.showinfo("Attachments",f"No documents attached to {number}")
        from desktop_document_pane import show_beside
        show_beside(self,self.journal_tree,number,items,self.client.download_entry_document,wanted=True)

    def check_unbalanced_entries(self):
        """Since 2.9.43 no entry can be saved with Debit different from Credit. This lists entries saved
        before that (by older versions or imports) so they can be corrected with a journal voucher."""
        try: rows=self.client.unbalanced_entries()
        except (RuntimeError,OSError,ValueError,KeyError,TypeError) as exc: return messagebox.showerror("Check Balance",str(exc))
        if not rows: return messagebox.showinfo("Check Balance","All journal entries are balanced (total Debit = total Credit).")
        lines="\n".join(f'{r["entry_number"]}  {safe_display_date(r["entry_date"])}  Debit {r["debit"]}  Credit {r["credit"]}  Difference {r["difference"]}' for r in rows[:30])
        more=f"\n... and {len(rows)-30} more" if len(rows)>30 else ""
        messagebox.showwarning("Check Balance",f"{len(rows)} entr{'y is' if len(rows)==1 else 'ies are'} not balanced (saved before 2.9.43):\n\n{lines}{more}\n\nCorrect them with a Journal Voucher.")

    def journal_date_range(self):
        values=[]
        for label,raw in (("From Date",self.journal_from_date.get()),("To Date",self.journal_to_date.get())):
            value=raw.strip()
            if not value:
                values.append(None); continue
            try: values.append(parse_user_date(value).strftime("%Y-%m-%d"))
            except ValueError:
                messagebox.showwarning("General Journal",f"{label} must use DD-MM-YYYY"); return None
        if values[0] and values[1] and values[0]>values[1]:
            messagebox.showwarning("General Journal","From Date cannot be after To Date"); return None
        return values

    def switch_journal_view_year(self, _event=None):
        year = self.journal_view_year.get()
        previous_dates = self.journal_from_date.get(), self.journal_to_date.get()
        self.journal_from_date.set(f"01-01-{year}")
        self.journal_to_date.set(f"31-12-{year}")
        if not self.load_journal():
            self.journal_from_date.set(previous_dates[0])
            self.journal_to_date.set(previous_dates[1])

    def load_journal(self):
        if not hasattr(self,"journal_tree"): return
        dates=self.journal_date_range()
        if dates is None: return
        currency=None if self.view_currency.get()=="All Currencies" else self.view_currency.get()
        view_year=int(self.journal_view_year.get() or self.current_fiscal_year)
        historical = view_year != int(self.current_fiscal_year)
        try:
            rows = self.client.fiscal_year_journal(view_year, *dates, currency) if historical else self.client.journal(*dates, currency)
        except (RuntimeError, OSError, ValueError, KeyError, TypeError) as exc:
            self.journal_view_year.set(str(self._journal_loaded_year or self.current_fiscal_year))
            messagebox.showerror("General Journal", str(exc))
            return False
        self._journal_loaded_year = view_year
        self.journal_open_button.configure(text="View Selected Entry" if historical else "Edit Selected Entry")
        self.journal_delete_button.configure(state="disabled" if historical else "normal")
        self.journal_check_button.configure(state="disabled" if historical else "normal")
        if self.journal_section.get()!="All Sections": rows=[row for row in rows if row.get("journal_category")==self.journal_section.get()]
        number=self.journal_find.get().strip() if hasattr(self,"journal_find") else ""
        if number:
            if number.isdigit(): rows=[row for row in rows if str(row.get("entry_number") or "").rsplit("-",1)[-1].lstrip("0")==number.lstrip("0") or number in str(row.get("entry_number") or "")]
            else: rows=[row for row in rows if number.casefold() in str(row.get("entry_number") or "").casefold()]
        details=self.journal_find_details.get().strip() if hasattr(self,"journal_find_details") else ""
        if details: rows=[row for row in rows if row_matches_search((row.get("description"),row.get("line_description"),row.get("party_name"),row.get("reference"),row.get("invoice_number"),row.get("source_payment_number"),row.get("account_code"),row.get("entry_date"),row.get("account_name")),details)]
        sort_name=self.journal_sort_by.get()
        def journal_key(row):
            if sort_name=="Date": return sortable_date(row.get("entry_date"))
            if sort_name=="Voucher Number": return natural_sort_value(row.get("entry_number"))
            if sort_name=="Account Number": return natural_sort_value(row.get("account_code"))
            if sort_name=="Account Name": return str(row.get("account_name") or "").casefold()
            if sort_name=="Customer / Supplier": return str(row.get("party_name") or "").casefold()
            if sort_name=="Debit": return float(row.get("debit") or 0)
            if sort_name=="Credit": return float(row.get("credit") or 0)
            return str(row.get("currency") or "").casefold()
        rows.sort(key=journal_key,reverse=self.journal_sort_order.get()=="Descending")
        self.journal_rows=rows; self.journal_tree.delete(*self.journal_tree.get_children())
        shown_rows=rows[:JOURNAL_SHOWN]  # 2.9.91: a table of 25,000 lines took seconds to draw; totals and exports keep every line
        try: papers={} if historical else self.client.entries_with_documents()
        except (RuntimeError, OSError, ValueError, KeyError, TypeError): papers={}  # a separately hosted server of the previous version
        if not isinstance(papers,dict): papers={}
        for row in shown_rows:
            self.journal_tree.insert("","end",values=(f'{row["entry_number"]}{CLIP if str(row.get("entry_id")) in papers else ""}',row["entry_date"],row["description"],
                "DOE" if row.get("voucher_type")=="07" else row["source_type"],row["source_id"],row["currency"],row["account_code"],row["account_name"],
                row["party_name"],f'{row["debit"]:,.2f}',f'{row["credit"]:,.2f}',f'{row["balance"]:,.2f}',status_word(row.get("posting_status") or "posted")))
        totals={}  # 2.9.159: one total for each currency (USD and LBP were added together)
        for row in rows:
            total=totals.setdefault(str(row.get("currency") or ""),[Decimal("0"),Decimal("0")])
            total[0]+=Decimal(str(row["debit"] or 0)); total[1]+=Decimal(str(row["credit"] or 0))
        state="Balanced" if all(abs(debit-credit)<Decimal("0.005") for debit,credit in totals.values()) else "UNBALANCED"
        amounts="   ".join(f"{currency}  Debit: {debit:,.2f}  Credit: {credit:,.2f}" for currency,(debit,credit) in sorted(totals.items(),reverse=True)) or "Debit: 0.00  Credit: 0.00"
        mode="Current Year" if view_year==int(self.current_fiscal_year) else f"{view_year} Read-Only"
        more=f"   (showing the first {JOURNAL_SHOWN:,} of {len(rows):,} lines - narrow the dates or search; totals are for all lines)" if len(rows)>JOURNAL_SHOWN else ""
        self.journal_totals.config(text=f"{mode}   {amounts}   {state}{more}")
        return True

    def delete_selected_journal_voucher(self):
        if getattr(self, "_journal_loaded_year", None) != int(self.current_fiscal_year):
            return messagebox.showwarning("General Journal", "Previous-year transactions are read-only")
        selected=self.journal_tree.selection()
        if not selected: return messagebox.showwarning("General Journal","Select a Journal Voucher line first")
        numbers=list(dict.fromkeys(without_clip(self.journal_tree.item(iid,"values")[0]) for iid in selected))
        if len(numbers)>1:  # 2.9.69: several vouchers selected: delete them all (system entries are skipped)
            rows={str(item["entry_number"]):item for item in getattr(self,"journal_rows",[])}
            admin=(self.current_user or {}).get("role")=="admin"; kinds=DELETABLE if admin else ("journal_voucher",)
            vouchers=[(n,n) for n in numbers if n in rows and rows[n].get("source_type") in kinds]
            skipped=[n for n in numbers if not (n in rows and rows[n].get("source_type") in kinds)]
            if not vouchers: return messagebox.showwarning("General Journal","None of the selected entries is a Journal Voucher: system entries are changed from their own screen")
            text=f"Delete {len(vouchers)} entr(ies) with their documents and all their lines?"+(
                f"\n\n{len(skipped)} other entr(ies) are not vouchers and are kept: {', '.join(skipped[:8])}" if skipped else "")
            if not messagebox.askyesno("Delete Journal Vouchers",text+"\nThis is recorded in the audit log."): return
            bulk_action("Delete Journal Vouchers",vouchers,lambda number: delete_entry(self,rows[number]) if admin else delete_voucher(self,rows[number]["entry_id"]))
            reports_changed(self, invoices=True); return
        entry_number=numbers[0]
        row=next((item for item in getattr(self,"journal_rows",[]) if str(item["entry_number"])==entry_number),None)
        if not row: return messagebox.showwarning("General Journal","Selected entry was not found")
        if row.get("source_type")=="year_close":
            year=int(row.get("source_id") or str(row["entry_number"]).split("-")[1])
            if not messagebox.askyesno("Reopen Fiscal Year",f"This is a closing voucher. Reopen fiscal year {year} and delete its closing entries?"): return
            try: self.client.reopen_fiscal_year(year)
            except Exception as exc: return messagebox.showerror("Reopen Fiscal Year",str(exc))
            self.load_journal(); return messagebox.showinfo("Fiscal Year",f"Fiscal year {year} reopened successfully")
        if row.get("source_type")=="opening":
            if not messagebox.askyesno("Delete Opening Voucher",f'Delete opening voucher {entry_number}? You can recreate it with Refresh Next-Year Opening.'): return
            try: self.client.delete_opening_voucher(row["entry_id"])
            except Exception as exc: return messagebox.showerror("Delete Opening Voucher",str(exc))
            reports_changed(self); return messagebox.showinfo("Opening Voucher","Opening voucher deleted")
        if row.get("source_type") in ("invoice","payment") and (self.current_user or {}).get("role")=="admin":
            document='invoice' if row['source_type']=='invoice' else 'receipt / payment'
            if not messagebox.askyesno("General Journal",f"Delete {entry_number} with its {document}?\nA copy stays in the audit log."): return
            try: delete_entry(self,row)
            except Exception as exc: return messagebox.showerror("General Journal",str(exc))
            reports_changed(self, invoices=True); return
        if row.get("source_type")!="journal_voucher":
            return messagebox.showwarning("General Journal","This system entry must be deleted from its original screen")
        if not messagebox.askyesno("Delete Journal Voucher",f"Delete {entry_number} and all its debit/credit lines?\nThis action is recorded in the audit log."): return
        try: delete_voucher(self,row["entry_id"])
        except Exception as exc: return messagebox.showerror("Delete Journal Voucher",str(exc))
        reports_changed(self, invoices=True); messagebox.showinfo("General Journal","Journal Voucher deleted")

    def journal_report(self,format_name):
        rows=getattr(self,"journal_rows",[])
        if not rows: return messagebox.showwarning("General Journal","No journal data to export")
        title="Nanza Accounting - General Journal"
        headers=["Entry No.","Date","Description","Source","Reference","Currency","Account","Account Name","Customer / Supplier","Debit","Credit","Balance"]
        values=[[r["entry_number"],r["entry_date"],r["description"],r["source_type"],r["source_id"],r["currency"],
                 r["account_code"],r["account_name"],r["party_name"],r["debit"],r["credit"],r["balance"]] for r in rows]
        values.append(["","","","","","","","","TOTAL",sum(float(r["debit"] or 0) for r in rows),sum(float(r["credit"] or 0) for r in rows),""])
        try:
            if format_name=="print": print_rows(title,headers,values); return
            extension=".xlsx" if format_name=="xlsx" else ".pdf"
            path=filedialog.asksaveasfilename(defaultextension=extension,filetypes=[("Excel workbook","*.xlsx")] if format_name=="xlsx" else [("PDF document",
                    "*.pdf")],initialfile="Nanza_Accounting_General_Journal"+extension)
            if not path: return
            (export_excel if format_name=="xlsx" else export_pdf)(path,title,headers,values)
            messagebox.showinfo("General Journal",f"Saved successfully:\n{path}")
        except Exception as exc: messagebox.showerror("General Journal",str(exc))

    def build_profit_loss(self):
        year=getattr(self,"current_fiscal_year",datetime.now().year)
        self.pnl_from_date.set(f"01-01-{year}"); self.pnl_to_date.set(f"31-12-{year}"); self.close_year.set(str(year))
        controls=tk.Frame(self.pnl_tab,bg=LIGHT); controls.pack(fill="x",padx=10,pady=(10,4))
        tk.Label(controls,text=f"Fiscal Year {year}",bg=NAVY,fg="white",font=("Segoe UI",10,"bold"),padx=10,pady=4).pack(side="left",padx=(0,10))
        tk.Label(controls,text="From:",bg=LIGHT).pack(side="left")
        self.date_entry(controls,self.pnl_from_date,11).pack(side="left",padx=(4,10))
        tk.Label(controls,text="To:",bg=LIGHT).pack(side="left")
        self.date_entry(controls,self.pnl_to_date,11).pack(side="left",padx=(4,10))
        tk.Button(controls,text="Apply",command=self.load_profit_loss,bg=GOLD,fg=NAVY,border=0,padx=15,pady=6).pack(side="left")
        self.fiscal_status=tk.Label(controls,text="",bg=LIGHT,font=("Segoe UI",9,"bold")); self.fiscal_status.pack(side="left",padx=12)
        closing=tk.LabelFrame(self.pnl_tab,text=f"Year-end closing {year}",bg=LIGHT,padx=8,pady=5); closing.pack(fill="x",padx=10,pady=4); self.pnl_closing_box=closing
        self.action_button(closing,"Preview Closing 6&7",self.preview_closing).pack(side="left",padx=(0,4))
        tk.Button(closing,text=f"Close {year} & Open {year+1}",command=self.close_fiscal_year,bg="#8B1E1E",fg="white",border=0,padx=14,pady=7,font=("Segoe UI",9,"bold")).pack(side="left",padx=4)
        tk.Button(closing,text="Delete Closing & Reopen Year",command=self.reopen_fiscal_year,bg=NAVY,fg="white",border=0,padx=12,pady=7).pack(side="left",padx=4)
        tk.Button(closing,text=f"Refresh Opening of {year+1}",command=self.refresh_next_year_opening,bg=NAVY,fg="white",border=0,padx=12,pady=7).pack(side="left",padx=4)
        if (self.current_user or {}).get("role")=="admin":
            tk.Button(closing,text=f"Delete Year {year}",command=self.delete_fiscal_year,bg="#5a0f0f",fg="white",border=0,padx=10,pady=7).pack(side="left",padx=4)
        self.action_button(closing,"Year-End Check",self.show_year_end_check).pack(side="left",padx=4)  # 2.9.81
        self.action_button(closing,"Closing accounts...",self.closing_accounts_dialog).pack(side="left",padx=4)  # 2.9.151
        tk.Label(closing,text="Closing the year does everything in order: open VAT quarters, stock variation, 6 & 7 (one voucher per currency), opening of the new year.",
                 bg=LIGHT,fg="#5f6b76",wraplength=900,justify="left").pack(side="left",padx=6)
        actions=tk.Frame(self.pnl_tab,bg=LIGHT); actions.pack(side="bottom",pady=(0,8))
        self.pnl_stock_notice=tk.Label(self.pnl_tab,text="",bg="#F7EACB",fg=NAVY,anchor="w",justify="left",font=("Segoe UI",9,"bold"),padx=8,pady=4)
        self.pnl_stock_notice.bind("<Configure>",lambda event:self.pnl_stock_notice.configure(wraplength=max(200,event.width-20)))
        self.pnl_tree=self.table(self.pnl_tab,[("currency","Currency",85),("type","Type",90),("account","Account",100),
            ("name","Account Name",300),("debit","Debit",130),("credit","Credit",130),("amount","P&L Amount",140)])
        self.enable_drill_down(self.pnl_tree,2,lambda:(self.profit_loss_range() or (None,None)))  # 2.9.82: double-click = the entries
        self.action_button(actions,"Export Excel",lambda:self.profit_loss_report("xlsx")).pack(side="left",padx=4)
        self.action_button(actions,"Export PDF",lambda:self.profit_loss_report("pdf")).pack(side="left",padx=4)
        self.action_button(actions,"Print",lambda:self.profit_loss_report("print")).pack(side="left",padx=4)
        self.pnl_totals=tk.Label(actions,text="",bg=LIGHT,font=("Segoe UI",10,"bold")); self.pnl_totals.pack(side="left",padx=15)
        flow_toolbars(controls, closing, actions)
        self.load_profit_loss()

    def refresh_fiscal_status(self):
        if not hasattr(self,"fiscal_status"): return
        year=getattr(self,"current_fiscal_year",None)
        record=next((y for y in (getattr(self,"current_company",{}) or {}).get("years",[]) if int(y["year"])==int(year or 0)),{})
        closed=record.get("status")=="closed"
        self.fiscal_status.config(text="CLOSED (read-only) - the P&L is shown before the closing voucher" if closed else "Open",fg="#8B1E1E" if closed else NAVY)

    def delete_fiscal_year(self):
        from tkinter import simpledialog
        year=int(getattr(self,"current_fiscal_year",0))
        answer=simpledialog.askstring("Delete Fiscal Year",f"This deletes ALL the data of {year} for {self.current_company['name']}\n(a backup copy of the file is kept),\n"
            f"and reopens {year-1} so you can close it again.\n\nType DELETE {year} to confirm:",parent=self)
        if (answer or "").strip().upper()!=f"DELETE {year}": return messagebox.showinfo("Delete Fiscal Year","Nothing was deleted")
        try: result=self.client.delete_fiscal_year(year)
        except Exception as exc: return messagebox.showerror("Delete Fiscal Year",str(exc))
        self.current_company=result["company"]
        messagebox.showinfo("Delete Fiscal Year",
                f"{year} deleted. Backup: {result['backup']}\n{result['reopened_year']} is open again (closing removed).\n\nOpen {result['reopened_year']} and close it again to make a new opening.")
        self.company_selection_screen()

    def preview_closing(self):
        year=int(self.close_year.get())
        try: data=self.client.closing_preview(year)
        except Exception as exc: return messagebox.showerror("Closing 6&7",str(exc))
        if not data: return messagebox.showinfo("Closing 6&7",f"There are no expense or revenue balances to close in {year}")
        sections=[]
        for currency,info in data.items():
            rows=[[code,name,round(amount,2) if amount>0 else 0,round(-amount,2) if amount<0 else 0,round(abs(lbp),2)] for code,amount,lbp,_usd,name in info["lines"]]
            rows.append(["","TOTAL",round(sum(r[2] for r in rows),2),round(sum(r[3] for r in rows),2),""])
            sections.append({"heading":f"CLOSING 6&7 - {year} ({currency})   Net result: {info['net_result']:,.2f} {'profit' if info['net_result']>=0 else 'loss'}",
                "headers":["Account","Account Name",f"Debit ({currency})",f"Credit ({currency})","LBP"],"rows":rows,"total_rows":[len(rows)-1]})
        window=tk.Toplevel(self); window.title(f"Preview closing {year}"); self.fit_dialog(window,900,480); window.configure(bg=LIGHT); window.transient(self)
        viewer=self.report_viewer(window); self.show_sections(viewer,sections)
        self.action_button(window,"Close",window.destroy).pack(pady=6)

    def profit_loss_range(self):
        values=[]
        for label,raw in (("From Date",self.pnl_from_date.get()),("To Date",self.pnl_to_date.get())):
            try: values.append(parse_user_date(raw).strftime("%Y-%m-%d"))
            except ValueError: messagebox.showwarning("Profit & Loss",f"{label} must use DD-MM-YYYY"); return None
        if values[0]>values[1]: messagebox.showwarning("Profit & Loss","From Date cannot be after To Date"); return None
        year=str(getattr(self,"current_fiscal_year",values[0][:4]))
        if values[0][:4]!=year or values[1][:4]!=year:
            messagebox.showwarning("Profit & Loss",f"The dates must be inside the selected fiscal year {year}. Use 'Switch Company / Year' to see another year.")
            self.pnl_from_date.set(f"01-01-{year}"); self.pnl_to_date.set(f"31-12-{year}"); return [f"{year}-01-01",f"{year}-12-31"]
        return values

    # ------------------------------------------------------------ 2.9.170 (owner): one currency = only its entries, or every currency in it
    def currency_caption(self):
        return _currency_caption(self)

    def ask_currency_scope(self):
        """Asked when a currency is chosen on the financial reports or on Profit & Loss."""
        code=self.view_currency.get()
        if code=="All Currencies": self.currency_scope.set(""); return
        everything=messagebox.askyesno("Show currency",f"Show ALL currencies converted to {code}?\n\nYes = every entry (LBP, EUR ...) converted to {code} at the rate of its date"
                                                       f"\nNo = only the entries made in {code}")
        self.currency_scope.set("all" if everything else "only")

    def show_currency_scope(self):
        """The two choices above the reports, while one currency is shown."""
        row=self.__dict__.get("currency_scope_row")
        if row is None or not row.winfo_exists(): return
        code=self.view_currency.get()
        if code=="All Currencies": row.pack_forget(); return
        for button,text in zip(self.currency_scope_buttons,(f"All currencies converted to {code}",f"Only the entries in {code}")): button.config(text=text)
        if not row.winfo_manager(): row.pack(fill="x",pady=(3,0),before=self.financial_scope_label)

    def load_profit_loss(self):
        if not hasattr(self,"pnl_tree"): return
        dates=self.profit_loss_range()
        if dates is None: return
        currency=None if self.view_currency.get()=="All Currencies" else self.view_currency.get()
        try: rows=self.client.profit_loss(dates[0],dates[1],currency,**({"convert":True} if _currency_scope(self)=="all" else {}))
        except Exception as exc: return messagebox.showerror("Profit & Loss",str(exc))
        self.pnl_rows=rows; self.pnl_tree.delete(*self.pnl_tree.get_children())
        exact=lambda value: Decimal(str(value or 0))  # 2.9.137: a very large amount arrives as exact text (JSON), not a float
        for row in rows: self.pnl_tree.insert("","end",values=(row["currency"],row["type"],row["code"],row["name_en"],
            f'{exact(row["debit"]):,.2f}',f'{exact(row["credit"]):,.2f}',f'{exact(row["amount"]):,.2f}'))
        totals={}
        for row in rows:
            totals.setdefault(row["currency"],Decimal("0"))
            totals[row["currency"]]+=exact(row["amount"]) if row["type"]=="income" else -exact(row["amount"])
        self.pnl_totals.config(text="   ".join(f"{code} Net P&L: {amount:,.2f}" for code,amount in totals.items()) or "No activity")
        self.show_stock_not_booked(dates[1])
        self.refresh_fiscal_status()

    def show_stock_not_booked(self,date_to):
        """2.9.150: purchases are an expense until the Stock Variation is saved; the user is told when the stock on hand is not in the books."""
        text=""
        try: check=self.client.request("GET",f"/api/inventory/reconciliation?date={date_to}")
        except (RuntimeError,OSError,ValueError): check={}
        if abs(float(check.get("difference") or 0))>=0.01:
            text=(f"Stock on hand {float(check['valuation']):,.2f} {check['currency']}, in the books {float(check['ledger']):,.2f}. "
                  "Save the Stock Variation (Inventory > Warehouses & Settings) to see the real profit.")
        self.pnl_stock_notice.config(text=text)
        if text: self.pnl_stock_notice.pack(side="top",fill="x",padx=10,pady=(2,2),after=self.pnl_closing_box)
        else: self.pnl_stock_notice.pack_forget()

    def profit_loss_report(self,format_name):
        rows=getattr(self,"pnl_rows",[])
        if not rows: return messagebox.showwarning("Profit & Loss","No data to export")
        title=f"Nanza Accounting - Profit & Loss ({self.pnl_from_date.get()} to {self.pnl_to_date.get()})"
        headers=["Currency","Type","Account","Account Name","Debit","Credit","P&L Amount"]
        values=[[r["currency"],r["type"],r["code"],r["name_en"],r["debit"],r["credit"],r["amount"]] for r in rows]
        try:
            if format_name=="print": print_rows(title,headers,values); return
            extension=".xlsx" if format_name=="xlsx" else ".pdf"
            path=filedialog.asksaveasfilename(defaultextension=extension,initialfile="Profit_and_Loss"+extension,
                filetypes=[("Excel workbook","*.xlsx")] if format_name=="xlsx" else [("PDF document","*.pdf")])
            if not path: return
            (export_excel if format_name=="xlsx" else export_pdf)(path,title,headers,values)
            messagebox.showinfo("Profit & Loss",f"Saved successfully:\n{path}")
        except Exception as exc: messagebox.showerror("Profit & Loss",str(exc))

    def close_fiscal_year(self):
        year=int(getattr(self,"current_fiscal_year",self.close_year.get()))
        if not self.show_year_end_check(before_closing=True): return  # 2.9.81: the Year-End Check comes first
        warning=(f"Close fiscal year {year}?\n\n- Any earlier closing of {year} is deleted first.\n{self.vat_before_closing(year)}- The stock variation is booked when there is stock.\n"
                 f"- A 'CLOSING 6&7' Journal Voucher is made for each currency (result to the accounts chosen in Closing accounts).\n"
                 f"- {year} becomes read-only and {year+1} is opened with the balance-sheet balances.\n\nYou can undo this with 'Delete Closing & Reopen Year'.")
        if not messagebox.askyesno("Close Fiscal Year",warning): return
        try: result=self.client.close_fiscal_year(year)
        except Exception as exc: return messagebox.showerror("Close Fiscal Year",str(exc))
        self.client.select_company_year(self.current_company["id"],year+1)
        self.current_company=result.get("company",self.current_company); self.show_fiscal_year(year+1)
        vouchers=", ".join(result.get("opening_vouchers",[])) or "No opening balance required"
        closing_vouchers=", ".join(result.get("closing_vouchers",[])) or "no P&L balances"
        summary=" / ".join(f"{code}: {amount:,.2f}" for code,amount in result.get("net_results",{}).items()) or "No P&L activity"
        vat_line="".join(f"VAT Q{item['quarter']} closed: {item['voucher']}\n" for item in result.get("vat_closed") or [])
        self.main_screen()
        messagebox.showinfo("Fiscal Year",
                f"Year {year} closed.\n{vat_line}Closing 6&7 vouchers: {closing_vouchers}\n"
                f"Year {year+1} opened for {self.current_company['name']}.\nOpening vouchers: {vouchers}\nNet results: {summary}")
        self.show_carry_notes(result)

    def reopen_fiscal_year(self):
        year=int(getattr(self,"current_fiscal_year",self.close_year.get()))
        if not messagebox.askyesno("Delete Closing & Reopen",
                f"Delete ALL closing entries of {year} and open it again?\n\nThe opening vouchers of {year+1} are removed too, until you close {year} again."): return
        try: result=self.client.reopen_fiscal_year(year)
        except Exception as exc: return messagebox.showerror("Reopen Fiscal Year",str(exc))
        self.current_company=result.get("company",self.current_company); self.show_fiscal_year(year)
        self.client.select_company_year(self.current_company["id"],year); self.main_screen()
        messagebox.showinfo("Fiscal Year",
                f"Fiscal year {year} is open again.\nClosing entries deleted: {result.get('removed_closing_entries',
                    0)}\nOpening entries of {year+1} deleted: {result.get('removed_opening_entries',0)}")

    def show_carry_notes(self,result):
        """2.9.160: what needs a look in the new year: a customer, item or employee that has another number there, an asset not brought."""
        notes=result.get("notes") or []
        if notes: messagebox.showwarning("Fiscal Year","Please read:\n\n"+"\n\n".join(notes[:12])+(f"\n\n... and {len(notes)-12} more" if len(notes)>12 else ""))

    def refresh_next_year_opening(self):
        year=int(getattr(self,"current_fiscal_year",self.close_year.get()))
        if not messagebox.askyesno("Refresh Opening",f"Replace the opening vouchers in {year+1} using the latest balances from {year}?"): return
        try: result=self.client.refresh_opening(year)
        except Exception as exc: return messagebox.showerror("Refresh Opening",str(exc))
        status="Provisional because the source year is still open" if result.get("provisional") else "Final from a closed source year"
        messagebox.showinfo("Refresh Opening",f'Opening {year+1} refreshed successfully.\nVouchers: {", ".join(result.get("opening_vouchers",[])) or "No balances"}\n{status}')
        self.show_carry_notes(result)

    def build_financial_reports(self):
        # Keep the report controls visually separate from the dense report tabs. The two
        # filter groups wrap independently on narrow windows; all existing variables and
        # callbacks remain unchanged.
        controls=tk.Frame(self.reports_tab,bg=LIGHT); controls.pack(fill="x",padx=10,pady=(6,3))
        # 2.9.150: the page title already says "Financial Reports"; the saved layouts open with their button
        filter_card=tk.Frame(controls,bg="white",highlightbackground="#D7DEE8",highlightthickness=1,padx=9,pady=6)
        filter_card.pack(fill="x",pady=(3,0)); self.financial_filter_card=filter_card
        ranges_row=tk.Frame(filter_card,bg="white"); ranges_row.pack(fill="x")
        def range_field(label, make_widget):
            cell=tk.Frame(ranges_row,bg="white")
            tk.Label(cell,text=label,bg="white",fg=NAVY,font=("Segoe UI",8,"bold")).pack(anchor="w",pady=(0,2))
            widget=make_widget(cell)
            widget.pack(anchor="w",fill="x")
            cell.pack(side="left",padx=(0,10),pady=1)
            return cell
        range_field("From date",lambda parent:self.date_entry(parent,self.report_from_date,10))
        range_field("To date",lambda parent:self.date_entry(parent,self.report_to_date,10))
        range_field("Account from",lambda parent:self.account_search_box(parent,self.report_account_from,16))
        range_field("Account to",lambda parent:self.account_search_box(parent,self.report_account_to,16))
        actions=tk.Frame(ranges_row,bg="white")
        tk.Button(actions,text="Apply",command=self.load_financial_reports,bg=GOLD,fg=NAVY,border=0,
                  padx=18,pady=7,font=("Segoe UI",9,"bold"),cursor="hand2").pack(side="left",padx=(0,6))
        tk.Button(actions,text="More filters",command=self.choose_financial_filters,bg=NAVY,fg="white",border=0,
                  padx=12,pady=7,font=("Segoe UI",9),cursor="hand2").pack(side="left")
        def show_layouts():
            if preset_row.winfo_manager(): preset_row.pack_forget()
            else: preset_row.pack(fill="x",pady=(4,0))
        self.action_button(actions,"Saved layouts",show_layouts).pack(side="left",padx=(6,0))
        actions.pack(side="right",padx=(6,0),pady=(12,0))
        flow_toolbars(ranges_row)
        self.financial_scope_label=tk.Label(filter_card,text="Choose a period and account range, then open a report.",
                 bg="white",fg=MUTED,font=("Segoe UI",8),anchor="w",justify="left",wraplength=900)
        self.financial_scope_label.pack(fill="x",pady=(3,0))
        self.currency_scope_row=tk.Frame(filter_card,bg="white"); self.currency_scope_buttons=[]
        for value in ("all","only"):
            button=tk.Radiobutton(self.currency_scope_row,variable=self.currency_scope,value=value,bg="white",fg=NAVY,font=("Segoe UI",9),command=self.load_financial_reports)
            button.pack(side="left",padx=(0,14)); self.currency_scope_buttons.append(button)
        self.show_currency_scope()
        preset_row=tk.Frame(filter_card,bg="white")
        tk.Label(preset_row,text="Saved report layouts",bg="white",fg=NAVY,font=("Segoe UI",9,"bold")).pack(side="left",padx=(2,6))
        self.financial_preset_name=tk.StringVar()
        self.financial_preset_box=ttk.Combobox(preset_row,textvariable=self.financial_preset_name,state="readonly",width=24)
        self.financial_preset_box.pack(side="left",padx=(0,5))
        self.action_button(preset_row,"Save current",self.save_financial_preset).pack(side="left",padx=2)
        self.action_button(preset_row,"Use",self.apply_financial_preset).pack(side="left",padx=2)
        self.action_button(preset_row,"Delete",self.delete_financial_preset).pack(side="left",padx=2)
        self.action_button(preset_row,"Reset filters",self.reset_financial_preset).pack(side="left",padx=2)
        tk.Label(preset_row,text="Saved per company, year, and user",bg="white",fg=MUTED).pack(side="left",padx=8)
        flow_toolbars(preset_row)
        self._financial_default_range=(self.report_from_date.get(),self.report_to_date.get())
        self.refresh_financial_presets()
        # 2.9.49: optional filters - only the ones ticked in "Choose filters..." appear (kept on this computer).
        self.fin_filter_row=tk.Frame(self.reports_tab,bg=LIGHT); self.fin_filter_row.pack(fill="x",padx=10,pady=(0,4))
        self.fin_filters={key:tk.StringVar(value="All") for key in FIN_FILTERS}; self.fin_filter_boxes={}
        self.build_financial_filter_row()
        nested=ttk.Notebook(self.reports_tab); nested.pack(fill="both",expand=True,padx=10,pady=(0,10)); self.financial_notebook=nested
        gl=tk.Frame(nested,bg=LIGHT); bs=tk.Frame(nested,bg=LIGHT); vat=tk.Frame(nested,bg=LIGHT); cash=tk.Frame(nested,bg=LIGHT); cash_outlook=tk.Frame(nested,
            bg=LIGHT); cash_quarterly=tk.Frame(nested,bg=LIGHT); cash_13_week=tk.Frame(nested,bg=LIGHT)
        cash_forecast=tk.Frame(nested,bg=LIGHT); comparative=tk.Frame(nested,bg=LIGHT)
        nested.add(gl,text="General Ledger"); nested.add(bs,text="Balance Sheet"); nested.add(vat,text="Lebanese VAT Report"); nested.add(cash,
            text="Cash Flow"); nested.add(cash_outlook,text="Cash Flow Outlook"); nested.add(cash_quarterly,text="Quarterly Cash Flow"); \
                nested.add(cash_13_week,text="13-Week Cash Forecast"); nested.add(cash_forecast,text="5-Year Cash Forecast"); nested.add(comparative,
                text="Comparative P&L"); ctb_page=tk.Frame(nested,bg=LIGHT); nested.add(ctb_page,text="Comparative Trial Balance"); \
                    self.build_budget_page(nested); self.build_projection_page(nested); self.build_business_reports_page(nested)
        self.build_management_pack_page(nested)  # 2.9.82
        self.build_financial_statements_page(nested); self.build_cfo_pages(nested)  # 2.9.151
        self.build_quarterly_budget_page(nested)
        self.build_analytic_study_page(nested)
        self.build_ai_accountant_page(nested)
        self.ledger_tree=self.table(gl,[("date","Date",95),("entry","Entry",90),("account","Account",85),("currency","Currency",70),("name","Account Name",180),
                ("description","Description",200),("debit","Debit",105),("credit","Credit",105),("balance","Balance",110)])
        self.report_buttons(gl,"ledger"); self.ledger_tree._totals_skip={"balance"}
        self.balance_tree=self.table(bs,[("type","Type",90),("account","Account",90),("currency","Currency",80),("name","Account Name",280),("debit","Debit",
                120),("credit","Credit",120),("balance","Balance",130)])
        self.report_buttons(bs,"balance")
        self.vat_tree=self.table(vat,[("currency","Currency",85),("type","Type",100),("invoices","Count",75),("subtotal","Before VAT",130),("vat","VAT",110),("total","Total",130)])
        self.report_buttons(vat,"vat")
        self.vat_summary=tk.Label(vat,text="",bg=LIGHT,font=("Segoe UI",10,"bold")); self.vat_summary.pack(pady=(0,8))
        self.cash_tree=self.table(cash,[("currency","Currency",90),("category","Cash Flow Category",280),("inflow","Inflow",140),("outflow","Outflow",140),
                ("net","Net Cash Movement",160)]); self.report_buttons(cash,"cash")
        quarter_bar=tk.Frame(cash_quarterly,bg=LIGHT); quarter_bar.pack(fill="x",padx=10,pady=8)
        self.cash_quarter_start_year=tk.StringVar(value=str(min(int(self.current_fiscal_year),datetime.now().year)-1)); self.cash_quarter_threshold=tk.StringVar(value="0")
        tk.Label(quarter_bar,text="From year",bg=LIGHT,fg=NAVY).pack(side="left")
        tk.Entry(quarter_bar,textvariable=self.cash_quarter_start_year,width=6).pack(side="left",padx=(4,10))
        tk.Label(quarter_bar,text="Cash shortage threshold",bg=LIGHT,fg=NAVY).pack(side="left")
        tk.Entry(quarter_bar,textvariable=self.cash_quarter_threshold,width=12).pack(side="left",padx=(4,10))
        self.action_button(quarter_bar,"Load Quarterly Actuals",self.load_quarterly_cashflow).pack(side="left",padx=3)
        self.cash_quarter_tree=self.table(cash_quarterly,[("quarter","Quarter",110),("currency","Currency",85),("opening","Opening",125),
            ("cash_in","Cash In",125),("cash_out","Cash Out",125),("net","Net",125),("closing","Closing",125),("status","Status",130)])
        self.cash_quarter_tree.tag_configure("shortage",foreground="#a32020")
        tk.Label(cash_quarterly,text="Quarter totals aggregate monthly cash movements; opening cash is the class 51/53 balance before the selected range.",
                 bg=LIGHT,fg=NAVY,anchor="w").pack(fill="x",padx=12,pady=4)
        short_bar=tk.Frame(cash_13_week,bg=LIGHT); short_bar.pack(fill="x",padx=10,pady=8)
        self.action_button(short_bar,"Build 13-Week Forecast",self.load_13_week_cashflow).pack(side="left",padx=3)
        self.cash_13_week_info=tk.Label(cash_13_week,text="Uses unpaid invoices and bills, saved payroll due, and outstanding statutory liabilities.",
            bg=LIGHT,fg=NAVY,anchor="w",justify="left"); self.cash_13_week_info.pack(fill="x",padx=12)
        self.cash_13_week_info.bind("<Configure>",lambda event:event.widget.configure(wraplength=max(200,event.width-8)))
        self.cash_13_week_tree=self.table(cash_13_week,[("week","Week",60),("from","From",95),("to","To",95),("currency","Currency",80),
            ("opening","Opening",115),("cash_in","Cash In",115),("cash_out","Cash Out",115),("net","Net",115),("closing","Closing",115)])
        self.cash_13_week_tree.tag_configure("shortage",foreground="#a32020")
        forecast_bar=tk.Frame(cash_forecast,bg=LIGHT); forecast_bar.pack(fill="x",padx=10,pady=8)
        self.cash_forecast_start_year=tk.StringVar(value=str(int(self.current_fiscal_year)+1)); self.cash_forecast_growth=tk.StringVar(value="5")
        self.cash_forecast_threshold=tk.StringVar(value="0"); self.cash_forecast_scenario=tk.StringVar(value="Realistic")
        for label,var,width in (("Forecast start year",self.cash_forecast_start_year,6),("Scenario spread %",self.cash_forecast_growth,7),
                                ("Shortage threshold",self.cash_forecast_threshold,12)):
            tk.Label(forecast_bar,text=label,bg=LIGHT,fg=NAVY).pack(side="left")
            tk.Entry(forecast_bar,textvariable=var,width=width).pack(side="left",padx=(4,10))
        scenario_box=ttk.Combobox(forecast_bar,textvariable=self.cash_forecast_scenario,
                values=["Conservative","Realistic","Optimistic"],state="readonly",width=15)
        scenario_box.pack(side="left",padx=3); scenario_box.bind("<<ComboboxSelected>>",lambda _event:self.refresh_five_year_cashflow_tables())
        self.action_button(forecast_bar,"Build 5-Year Forecast",self.load_five_year_cashflow).pack(side="left",padx=3)
        self.cash_forecast_info=tk.Label(cash_forecast,text="Uses up to 24 complete monthly periods for trend and seasonality; keeps currency rows separate.",
                bg=LIGHT,fg=NAVY,anchor="w"); self.cash_forecast_info.pack(fill="x",padx=12)
        forecast_views=ttk.Notebook(cash_forecast); forecast_views.pack(fill="both",expand=True,padx=10,pady=6)
        forecast_month_page=tk.Frame(forecast_views,bg=LIGHT); forecast_quarter_page=tk.Frame(forecast_views,bg=LIGHT)
        forecast_views.add(forecast_month_page,text="Monthly"); forecast_views.add(forecast_quarter_page,text="Quarterly")
        self.cash_forecast_month_tree=self.table(forecast_month_page,[("month","Month",100),("currency","Currency",80),("scenario","Scenario",120),
            ("opening","Opening",125),("inflow","Cash In",125),("outflow","Cash Out",125),("net","Net",125),("closing","Closing",125),("status","Status",130)])
        self.cash_forecast_quarter_tree=self.table(forecast_quarter_page,[("quarter","Quarter",110),("currency","Currency",80),("scenario","Scenario",120),
            ("opening","Opening",125),("cash_in","Cash In",125),("cash_out","Cash Out",125),("net","Net",125),("closing","Closing",125),("status","Status",130)])
        self.cash_forecast_month_tree.tag_configure("shortage",foreground="#a32020")
        self.cash_forecast_quarter_tree.tag_configure("shortage",foreground="#a32020")
        outlook_bar=tk.Frame(cash_outlook,bg=LIGHT); outlook_bar.pack(fill="x",padx=10,pady=8)
        self.cash_outlook_year=tk.StringVar(value=str(self.current_fiscal_year))
        self.cash_outlook_horizon=tk.StringVar(value="Quarter (3 months)")
        tk.Label(outlook_bar,text="Report year",bg=LIGHT,fg=NAVY).pack(side="left")
        tk.Entry(outlook_bar,textvariable=self.cash_outlook_year,width=6).pack(side="left",padx=(4,10))
        tk.Label(outlook_bar,text="Project ahead",bg=LIGHT,fg=NAVY).pack(side="left")
        ttk.Combobox(outlook_bar,textvariable=self.cash_outlook_horizon,values=["Quarter (3 months)","6 Months","Yearly (12 months)"],state="readonly",width=21).pack(side="left",padx=(4,10))
        tk.Label(outlook_bar,text="Projected values use the last 3 complete months.",bg=LIGHT,fg=NAVY).pack(side="left")
        self.action_button(outlook_bar,"Refresh Projection",self.load_cashflow_outlook).pack(side="right")
        self.cash_projection_tree=self.table(cash_outlook,[("month","Period",180),("status","Status",95),("currency","Currency",85),
            ("inflow","Inflow",130),("outflow","Outflow",130),("net","Net cash movement",150)])
        self.report_buttons(cash_outlook,"cash_projection")
        long_cash_bar=tk.Frame(cash_outlook,bg=LIGHT); long_cash_bar.pack(fill="x",padx=10,pady=(0,8))
        self.cash_long_target=tk.StringVar(value=""); self.cash_long_growth=tk.StringVar(value="0"); self.cash_long_growth_by_year=tk.StringVar(value="")
        tk.Label(long_cash_bar,text="5-Year Projection to date (DD-MM-YYYY)",bg=LIGHT,fg=NAVY).pack(side="left")
        tk.Entry(long_cash_bar,textvariable=self.cash_long_target,width=12).pack(side="left",padx=(4,10))
        tk.Label(long_cash_bar,text="Growth % per year",bg=LIGHT,fg=NAVY).pack(side="left")
        tk.Entry(long_cash_bar,textvariable=self.cash_long_growth,width=7).pack(side="left",padx=(4,10))
        tk.Label(long_cash_bar,text="Per-year % (e.g. 2027=10, 2028=5)",bg=LIGHT,fg=NAVY).pack(side="left")
        tk.Entry(long_cash_bar,textvariable=self.cash_long_growth_by_year,width=22).pack(side="left",padx=(4,10))
        self.action_button(long_cash_bar,"5-Year Projection",self.cashflow_long_term_projection).pack(side="left",padx=3)
        tk.Label(long_cash_bar,text="Uses \"Report year\" above as the base year; compounds the growth % each year ahead.",bg=LIGHT,fg=NAVY).pack(side="left",padx=10)
        self.cash_long_tree=self.table(cash_outlook,[("year","Year",70),("up_to","Up to",100),("currency","Currency",85),("source","Source",85),
            ("inflow","Inflow",130),("outflow","Outflow",130),("net","Net cash movement",150)])
        # 2.9.79: cash budget month by month - choose the base year and the % of cash in / cash out
        cash_budget_page=tk.Frame(nested,bg=LIGHT); nested.insert(nested.index(cash_outlook)+1,cash_budget_page,text="Cash Budget")
        budget_bar=tk.LabelFrame(cash_budget_page,text="Cash Budget - from a year + %",bg=LIGHT,padx=8,pady=4); budget_bar.pack(fill="x",padx=10,pady=(8,4))
        fiscal=int(self.current_fiscal_year)
        self.cash_budget_base=tk.StringVar(value=str(fiscal-1)); self.cash_budget_year=tk.StringVar(value=str(fiscal))
        self.cash_budget_in=tk.StringVar(value="10"); self.cash_budget_out=tk.StringVar(value="5")
        years=[str(y) for y in range(fiscal-6,fiscal+6)]
        for label,var,values in (("Base year (actual)",self.cash_budget_base,years[:7]),("Cash budget year",self.cash_budget_year,years[1:])):
            tk.Label(budget_bar,text=label,bg=LIGHT,fg=NAVY).pack(side="left")
            ttk.Combobox(budget_bar,textvariable=var,values=values,width=6).pack(side="left",padx=(4,12))
        for label,var in (("Cash in %",self.cash_budget_in),("Cash out %",self.cash_budget_out)):
            tk.Label(budget_bar,text=label,bg=LIGHT,fg=NAVY).pack(side="left"); tk.Entry(budget_bar,textvariable=var,width=6).pack(side="left",padx=(4,12))
        tk.Button(budget_bar,text="Build Cash Budget",command=self.build_cash_budget,bg=GOLD,fg=NAVY,border=0,padx=14,pady=5,font=("Segoe UI",9,"bold")).pack(side="left",padx=3)
        for label,mode in (("Excel","xlsx"),("PDF","pdf")):
            self.action_button(budget_bar,label,lambda fmt=mode:self.export_cash_budget(fmt)).pack(side="left",padx=2)
        self.cash_budget_info=tk.Label(cash_budget_page,text="Each month of the base year x (1 + %) per year ahead; opening cash = class 5 at the end of the base year (+ the years in between).",
                                       bg=LIGHT,fg=NAVY,anchor="w"); self.cash_budget_info.pack(fill="x",padx=12)
        self.cash_budget_tree=self.table(cash_budget_page,[("month","Month",110),("currency","Currency",80),("opening","Opening cash",140),("inflow","Cash in",130),
            ("outflow","Cash out",130),("net","Net",130),("closing","Closing cash",140)])
        self.comparative_tree=self.table(comparative,[("currency","Currency",75),("type","Type",85),("account","Account",95),("name","Account Name",260),
                ("current","Current Period",130),("prior","Prior Year",130),("variance","Variance",130)]); self.report_buttons(comparative,"comparative")
        self.comparative_note=tk.Label(comparative,text="",bg=LIGHT,fg="#8a2c2c",anchor="w",justify="left")
        self.comparative_note.pack(fill="x",padx=12,pady=(6,0))
        self.enable_drill_down(self.comparative_tree,2,lambda:(self.financial_report_range() or (None,None)))  # 2.9.82
        # 2.9.126: comparative trial balance - this period against the same period one year earlier
        self.ctb_note=tk.Label(ctb_page,text="",bg=LIGHT,fg="#5f6b76",anchor="w",justify="left"); self.ctb_note.pack(fill="x",padx=12,pady=(6,0))
        self.ctb_tree=self.table(ctb_page,[("currency","Currency",75),("account","Account",95),("name","Account Name",240),("opening","Opening",120),
                ("movement","Movement",120),("closing","Closing",120),("prior","Prior Year Closing",130),("variance","Variance",120)]); self.report_buttons(ctb_page,"ctb")
        self.enable_drill_down(self.ctb_tree,1,lambda:(self.financial_report_range() or (None,None)))
        self.enable_drill_down(self.balance_tree,1,lambda:(None,(self.financial_report_range() or (None,None))[1]))
        # the figures stay in view on a laptop: the names and descriptions give way first
        self.ledger_tree._saber_flexible={"description":150,"name":150}; self.balance_tree._saber_flexible={"name":170}
        self.comparative_tree._saber_flexible={"name":170}; self.ctb_tree._saber_flexible={"name":170}
        # Keep the report chooser at the top of the screen; the normal notebook still owns
        # page selection and content, while its compact tab strip is moved above the filters.
        import desktop_design
        report_tab_bar=desktop_design.tab_bar(nested)
        if report_tab_bar is not None:
            report_tab_bar.bar.pack(before=controls,fill="x",padx=10,pady=(2,0))
            # 2.9.151: the reports by the question they answer; a page that is not in a group stays listed in every group
            names={nested.tab(tab,"text"):tab for tab in nested.tabs()}
            def pages(*texts): return [names[text] for text in texts if text in names]
            report_tab_bar.set_groups((
                ("Overview",pages("CFO Summary","Management Pack")),
                ("Financial Statements",pages("Financial Statements","Balance Sheet","Comparative P&L","Comparative Trial Balance","General Ledger","Lebanese VAT Report")),
                ("Budget & Projection",pages("Budget Performance","Budget","Quarterly Budget vs Actual","12-Month Forecast","Projection & Budget (3D)")),
                ("Cash Flow",pages("Cash Flow Statement","Cash Flow","13-Week Cash Forecast","Cash Flow Outlook","Cash Budget","Quarterly Cash Flow","5-Year Cash Forecast")),
                ("Clients & Suppliers",pages("Top Clients & Suppliers","Business Reports")),
                ("Analysis",[self.analytic_page,self.ai_accountant_page])))
        # The dates and accounts above the reports belong to these pages only; every other page has its own controls.
        dated={str(page) for page in (gl,bs,vat,cash,comparative,ctb_page)}
        stacked=set(pages("Budget","Projection & Budget (3D)","Cash Flow Outlook","CFO Summary")) if report_tab_bar is not None else set()  # several blocks one under the other
        def show_filters(_event=None):
            current=nested.select()
            for frame,wanted,options in ((controls,current in dated,{"padx":10,"pady":(6,3)}),(self.fin_filter_row,current==str(gl),{"padx":10,"pady":(0,4)})):
                if wanted and not frame.winfo_manager(): frame.pack(before=nested,fill="x",**options)
                elif not wanted and frame.winfo_manager(): frame.pack_forget()
            # a page takes the width and height of the window, so its totals and sideways scrollbar stay in view
            height=0 if current in stacked else 280
            if (str(nested.cget("width")),str(nested.cget("height")))!=("640",str(height)): nested.configure(width=640,height=height)
            self.reports_tab.after_idle(lambda: self.reports_tab.event_generate("<Configure>") if self.reports_tab.winfo_exists() else None)
        nested.bind("<<NotebookTabChanged>>",show_filters,add="+"); show_filters()
        outlook_opened = False
        self.cash_projection_rows = []

        # reports that need no choice are ready when opened
        waiting={str(cash_quarterly):self.load_quarterly_cashflow,str(cash_13_week):self.load_13_week_cashflow,
                 str(self.management_pack_page):self.build_management_pack,str(self.business_reports_page):self.run_business_report,str(self.financial_statements_page):self.show_financial_statements}
        def load_outlook_on_show(_event=None):
            nonlocal outlook_opened
            if nested.winfo_viewable(): self.cfo_page_shown(nested.select())
            first=waiting.pop(nested.select(),None)  # 2.9.150: these two need no choice, so they are ready when opened
            if first: self.reports_tab.after(60,lambda: first() if self.reports_tab.winfo_exists() else None)
            if not outlook_opened and nested.select() == str(cash_outlook):
                outlook_opened = True
                self.load_cashflow_outlook()

        nested.bind("<<NotebookTabChanged>>", load_outlook_on_show, add="+")
        nested.bind("<Map>", lambda event: self.cfo_page_shown(nested.select()) if event.widget is nested else None, add="+")
        first_page=[tab for tab in nested.tabs() if nested.tab(tab,"text")=="CFO Summary"]
        if first_page: nested.select(first_page[0])
        self.load_financial_reports()

    def build_ageing_report(self, aging):
        self._ageing_loaded = False; self.aging_page = aging
        self.aging_rows = []
        ageing_controls=tk.Frame(aging,bg=LIGHT); ageing_controls.pack(fill="x",padx=8,pady=4)
        self.ageing_kind=tk.StringVar(value="Customers & Suppliers")
        tk.Label(ageing_controls,text="Show",bg=LIGHT).pack(side="left")
        kind_box=ttk.Combobox(ageing_controls,textvariable=self.ageing_kind,values=["Customers & Suppliers","Customers","Suppliers"],state="readonly",width=24)
        kind_box.pack(side="left",padx=6); kind_box.bind("<<ComboboxSelected>>",lambda _e:self.refresh_ageing_tree())
        tk.Label(ageing_controls,text="As of",bg=LIGHT).pack(side="left",padx=(8,2)); self.date_entry(ageing_controls,self.ageing_as_of,12).pack(side="left",padx=3)
        range_row=tk.Frame(aging,bg=LIGHT); range_row.pack(fill="x",padx=8,pady=(0,4))
        choices=[f'{p.get("account_number") or ""} - {p["name"]}' for p in self.client.parties()]
        for label,var in (("Account / Name From",self.ageing_from),("To",self.ageing_to)):
            tk.Label(range_row,text=label,bg=LIGHT).pack(side="left",padx=(6,2))
            ttk.Combobox(range_row,textvariable=var,values=choices,width=27).pack(side="left",padx=(2,8))
        self.action_button(range_row,"Apply",self.load_ageing_report).pack(side="left",padx=4)
        tk.Label(range_row,text="Type a number or name, or choose from the list.",bg=LIGHT,fg="#5f6b76").pack(side="left",padx=8)
        tk.Label(aging,text="A past date shows what was open on that date (receipts / payments after it are not counted); a future date shows the expected lateness if no further payment is made.",
            bg=LIGHT,fg="#5f6b76",anchor="w").pack(fill="x",padx=12)
        self.aging_tree=self.table(aging,[("kind","Type",85),("party","Customer / Supplier",220),("invoice","Invoice",110),("due","Due Date",100),("currency",
                "Currency",75),("outstanding","Outstanding",120),("days","Days Overdue",110),("bucket","Aging Bucket",100)]); self.report_buttons(aging,"aging")

        def load_on_show(event):
            if event.widget is aging and not self._ageing_loaded:
                self.load_ageing_report()

        aging.bind("<Map>", load_on_show, add="+")

    # ------------------------------------------------------------ optional filters (2.9.49)
    def _financial_filter_file(self):
        import app_runtime, hashlib
        company=(getattr(self,"current_company",None) or {}).get("id") or getattr(getattr(self,"client",None),"company_id","") or "company"
        user=getattr(self,"current_user",None) or {}
        username=user.get("id") or user.get("username") or "user"
        year=getattr(self,"current_fiscal_year","") or getattr(getattr(self,"client",None),"fiscal_year","") or "year"
        scope="\0".join(str(value) for value in (company,year,username))
        return app_runtime.data_dir()/"report_preferences"/(hashlib.sha256(scope.encode("utf-8")).hexdigest()+".json")

    def _read_financial_preferences(self):
        try:
            path=self._financial_filter_file()
            value=json.loads(path.read_text(encoding="utf-8"))
            return value if isinstance(value,dict) else {}
        except FileNotFoundError:
            # Carry forward the old computer-wide visible-filter choice into this scoped preference file.
            try:
                import app_runtime
                legacy=json.loads((app_runtime.data_dir()/"report_filters.json").read_text(encoding="utf-8"))
                return {"shown_filters":legacy} if isinstance(legacy,list) else {}
            except (OSError,UnicodeError,ValueError,TypeError): return {}
        except (OSError,UnicodeError,ValueError,TypeError): return {}

    def _write_financial_preferences(self,value):
        path=self._financial_filter_file()
        path.parent.mkdir(parents=True,exist_ok=True)
        temporary=path.with_suffix(".tmp")
        temporary.write_text(json.dumps(value,ensure_ascii=False,sort_keys=True),encoding="utf-8")
        temporary.replace(path)

    def shown_financial_filters(self):
        chosen=self._read_financial_preferences().get("shown_filters") or ["branch","party"]
        if not isinstance(chosen,list): chosen=["branch","party"]
        return [key for key in FIN_FILTERS if key in chosen]

    def refresh_financial_presets(self):
        presets=self._read_financial_preferences().get("presets") or {}
        if not isinstance(presets,dict): presets={}
        names=sorted((str(name) for name in presets if str(name).strip()),key=str.casefold)
        if hasattr(self,"financial_preset_box") and self.financial_preset_box.winfo_exists():
            self.financial_preset_box.configure(values=names)
            if self.financial_preset_name.get() not in names: self.financial_preset_name.set(names[0] if names else "")
        return names

    def save_financial_preset(self):
        from tkinter import simpledialog
        name=simpledialog.askstring("Save report layout","Name this report layout:",parent=self)
        if name is None: return
        name=name.strip()[:60]
        if not name: return messagebox.showwarning("Report layout","Enter a name for this layout")
        preferences=self._read_financial_preferences(); presets=preferences.setdefault("presets",{})
        if not isinstance(presets,dict): presets={}; preferences["presets"]=presets
        if name in presets and not messagebox.askyesno("Report layout",f"Replace '{name}'?",parent=self): return
        presets[name]={"date_from":self.report_from_date.get(),"date_to":self.report_to_date.get(),
            "account_from":self.report_account_from.get(),"account_to":self.report_account_to.get(),
            "shown_filters":self.shown_financial_filters(),"filters":{key:var.get() for key,var in self.fin_filters.items()},
            "view_currency":self.view_currency.get(),
            "tab":self.financial_notebook.tab(self.financial_notebook.select(),"text") if self.financial_notebook.select() else ""}
        try: self._write_financial_preferences(preferences)
        except OSError as exc: return messagebox.showerror("Report layout",str(exc))
        self.financial_preset_name.set(name); self.refresh_financial_presets()

    def apply_financial_preset(self):
        name=self.financial_preset_name.get()
        preset=(self._read_financial_preferences().get("presets") or {}).get(name)
        if not isinstance(preset,dict): return messagebox.showwarning("Report layout","Choose a saved layout first")
        self.report_from_date.set(preset.get("date_from",self.report_from_date.get()))
        self.report_to_date.set(preset.get("date_to",self.report_to_date.get()))
        self.report_account_from.set(preset.get("account_from","")); self.report_account_to.set(preset.get("account_to",""))
        for key,var in self.fin_filters.items(): var.set((preset.get("filters") or {}).get(key,"All"))
        if preset.get("view_currency") in ["All Currencies"]+list(getattr(self,"currency_codes",[])): self.view_currency.set(preset["view_currency"])
        preferences=self._read_financial_preferences(); shown=preset.get("shown_filters",[])
        preferences["shown_filters"]=[key for key in shown if key in FIN_FILTERS] if isinstance(shown,list) else ["branch","party"]
        try: self._write_financial_preferences(preferences)
        except OSError as exc: return messagebox.showerror("Report layout",str(exc))
        self.build_financial_filter_row()
        tab=preset.get("tab")
        if tab:
            for child in self.financial_notebook.tabs():
                if self.financial_notebook.tab(child,"text")==tab: self.financial_notebook.select(child); break
        self.load_financial_reports()

    def delete_financial_preset(self):
        name=self.financial_preset_name.get()
        preferences=self._read_financial_preferences(); presets=preferences.get("presets") or {}
        if not isinstance(presets,dict): presets={}
        if name not in presets: return messagebox.showwarning("Report layout","Choose a saved layout first")
        if not messagebox.askyesno("Delete report layout",f"Delete '{name}'?",parent=self): return
        presets.pop(name,None); preferences["presets"]=presets
        try: self._write_financial_preferences(preferences)
        except OSError as exc: return messagebox.showerror("Report layout",str(exc))
        self.financial_preset_name.set(""); self.refresh_financial_presets()

    def reset_financial_preset(self):
        date_from,date_to=getattr(self,"_financial_default_range",("",""))
        self.report_from_date.set(date_from); self.report_to_date.set(date_to)
        self.report_account_from.set(""); self.report_account_to.set("")
        for var in self.fin_filters.values(): var.set("All")
        preferences=self._read_financial_preferences(); preferences["shown_filters"]=["branch","party"]
        try: self._write_financial_preferences(preferences)
        except OSError as exc: return messagebox.showerror("Report layout",str(exc))
        self.build_financial_filter_row(); self.load_financial_reports()

    def build_financial_filter_row(self):
        self._fill_financial_filter_row(); flow_toolbars(self.fin_filter_row)  # 2.9.59: wraps on small screens

    def _fill_financial_filter_row(self):
        for child in self.fin_filter_row.winfo_children(): child.destroy()
        shown=self.shown_financial_filters(); self.fin_filter_boxes={}
        if not shown:
            tk.Label(self.fin_filter_row,text="No filters chosen (Choose filters... to add Branch, Project, Department, Customer / Supplier, Section).",bg=LIGHT,fg=MUTED).pack(side="left"); return
        for key in shown:
            label,_field=FIN_FILTERS[key]
            tk.Label(self.fin_filter_row,text=label,bg=LIGHT).pack(side="left")
            box=MultiSelect(self.fin_filter_row,self.fin_filters[key],width=22 if key=="party" else 15,on_change=self.load_financial_reports,title=label,bg=LIGHT)
            box.pack(side="left",padx=(4,10)); self.fin_filter_boxes[key]=box
        tk.Label(self.fin_filter_row,text="Click a filter to tick one or several values. Filters apply to the General Ledger lines.",bg=LIGHT,fg=MUTED).pack(side="left",padx=6)

    def refresh_financial_filter_choices(self,rows):
        for key,box in getattr(self,"fin_filter_boxes",{}).items():
            field=FIN_FILTERS[key][1]
            values=sorted({str(row.get(field) or "") for row in rows if str(row.get(field) or "").strip()},key=str.casefold)
            if box.winfo_exists(): box["values"]=["All"]+values

    def financial_filter_sets(self):
        """2.9.120: [(field, values ticked)] read once per load (the filter file was read again for every ledger line)."""
        return _financial_filter_sets(self)

    def financial_filter_ok(self,row,filters=None):
        for field,wanted in (_financial_filter_sets(self) if filters is None else filters):
            if wanted and str(row.get(field) or "").strip().casefold() not in wanted: return False
        return True

    def choose_financial_filters(self):
        window=tk.Toplevel(self); window.title("Choose filters"); window.configure(bg=LIGHT); window.transient(self); window.grab_set()
        shown=set(self.shown_financial_filters()); flags={key:tk.BooleanVar(value=key in shown) for key in FIN_FILTERS}
        tk.Label(window,text="Tick the filters you want to see above the financial reports:",bg=LIGHT,fg=NAVY,font=("Segoe UI",10,"bold")).pack(anchor="w",padx=14,pady=(12,6))
        for key,(label,_field) in FIN_FILTERS.items(): tk.Checkbutton(window,text=label,variable=flags[key],bg=LIGHT).pack(anchor="w",padx=24)
        def save():
            chosen=[key for key,var in flags.items() if var.get()]
            preferences=self._read_financial_preferences(); preferences["shown_filters"]=chosen
            try: self._write_financial_preferences(preferences)
            except OSError as exc: return messagebox.showerror("Filters",str(exc),parent=window)
            for key in FIN_FILTERS:
                if key not in chosen: self.fin_filters[key].set("All")
            window.destroy(); self.build_financial_filter_row(); self.load_financial_reports()
        buttons=tk.Frame(window,bg=LIGHT); buttons.pack(pady=12)
        tk.Button(buttons,text="Save",command=save,bg=GOLD,fg=NAVY,border=0,padx=20,pady=6,font=("Segoe UI",9,"bold")).pack(side="left",padx=4)
        tk.Button(buttons,text="Cancel",command=window.destroy,bg=NAVY,fg="white",border=0,padx=14,pady=6).pack(side="left",padx=4)
        window.bind("<Escape>",lambda _e:window.destroy())

    def report_buttons(self,parent,report):
        frame=tk.Frame(parent,bg=LIGHT); frame.pack(pady=(0,8))
        self.action_button(frame,"Excel",lambda:self.financial_report_export(report,"xlsx")).pack(side="left",padx=4)
        self.action_button(frame,"PDF",lambda:self.financial_report_export(report,"pdf")).pack(side="left",padx=4)
        self.action_button(frame,"Print",lambda:self.financial_report_export(report,"print")).pack(side="left",padx=4)

    def financial_report_range(self):
        values=[]
        for raw in (self.report_from_date.get(),self.report_to_date.get()):
            try: values.append(parse_user_date(raw).strftime("%Y-%m-%d"))
            except ValueError: messagebox.showwarning("Financial Reports","Dates must use DD-MM-YYYY"); return None
        if values[0]>values[1]: messagebox.showwarning("Financial Reports","From Date cannot be after To Date"); return None
        return values

    def load_financial_reports(self):
        """2.9.126: the reports are fetched and calculated in a background thread; only the tables are filled on the
        screen thread. A newer request (filters changed quickly) wins: an older result never overwrites it."""
        if not hasattr(self,"ledger_tree"): return
        dates=self.financial_report_range()
        if dates is None: return
        currency=None if self.view_currency.get()=="All Currencies" else self.view_currency.get()
        client=self.client; one={"convert":True} if _currency_scope(self)=="all" else {}
        if "currency_scope_row" in self.__dict__: self.show_currency_scope()
        # 2.9.63: a user without the VAT right still gets the ledger, balance sheet and cash flow (the whole page failed)
        vat_hidden=None if self.can_use("vat") else {"items":[],"summary":[],"_hidden":True}
        self._financial_generation=getattr(self,"_financial_generation",0)+1; generation=self._financial_generation
        page_generation=self.__dict__.get("_page_generation")
        def current_request():
            return (generation==self.__dict__.get("_financial_generation") and
                    page_generation==self.__dict__.get("_page_generation"))
        self._financial_loading=True
        # 2.9.126: what these figures are for - exports print THIS, never the filters typed after the request
        requested={"dates":list(dates),"currency":_currency_caption(self)}

        def fetch():
            ledger=client.general_ledger(None,dates[0],dates[1],currency,**one)
            balance=client.balance_sheet(dates[1],currency,**one)
            vat=vat_hidden or client.vat_report(dates[0],dates[1],currency,**one)
            cash=client.cash_flow(dates[0],dates[1],currency,**one)
            try:
                comparative=client.comparative_reports(dates[0],dates[1],currency,**one)
            except (RuntimeError, OSError, ValueError, KeyError, TypeError) as exc:
                logging.getLogger("saber").warning("Comparative profit and loss unavailable", exc_info=True)
                comparative={"items":[],"prior_available":False,"warning":str(exc)}
            ctb={"items":[],"warning":""}
            if hasattr(client,"comparative_trial_balance"):
                try: ctb=client.comparative_trial_balance(dates[0],dates[1],currency,**one)
                except (RuntimeError, OSError, ValueError, KeyError, TypeError) as exc:  # one report never hides the others
                    logging.getLogger("saber").warning("Comparative trial balance failed", exc_info=True)
                    ctb={"items":[],"prior_available":False,"failed":True,"warning":f"Comparative Trial Balance unavailable: {exc}"}
            return ledger,balance,vat,cash,comparative,ctb

        def apply(result):
            if not current_request(): return  # filters or the company/year screen changed
            ledger,balance,vat,cash,comparative,ctb=result
            account_from=self.report_account_from.get().split(" - ",1)[0].strip(); account_to=self.report_account_to.get().split(" - ",1)[0].strip()
            low=int(''.join(c for c in account_from if c.isdigit()) or 0); high=int(''.join(c for c in account_to if c.isdigit()) or 999999999999)
            def in_account_range(code):
                digits=int(''.join(c for c in str(code) if c.isdigit()) or 0)
                return low<=digits<=high
            self.refresh_financial_filter_choices(ledger["items"]); filters=self.financial_filter_sets()
            self._financial_loading=False
            self.financial_snapshot={**requested,"account_from":self.report_account_from.get(),"account_to":self.report_account_to.get(),"filters":filters}
            if self.__dict__.get("financial_scope_label") is not None:
                from i18n import tr
                language=self.language.get()
                period=tr(language,"analytic_report_period").format(start=safe_display_date(dates[0]),end=safe_display_date(dates[1]))
                note=""
                if requested["currency"] in getattr(self,"currency_codes",()):  # 2.9.170: these reports list the entries made in that currency; they do not convert the others
                    note=(f" | فقط القيود المسجلة بعملة {requested['currency']}. لكل العملات محولة: القوائم المالية" if language=="ar" else
                          f" | Only the entries made in {requested['currency']}. For every currency converted: Financial Statements")
                self.financial_scope_label.configure(text=period+" | "+tr(language,"analytic_report_currency").format(currency=requested["currency"])+note)
            self.ledger_rows=[row for row in ledger["items"] if in_account_range(row["account_code"]) and self.financial_filter_ok(row,filters)]; self.balance_rows=[row \
                for row in balance if in_account_range(row["code"])]; self.vat_rows=vat["items"]; self.cash_rows=cash; self.comparative_rows=comparative["items"]
            self.ctb_rows=[row for row in ctb.get("items",[]) if in_account_range(row["code"])]; self.ctb_info=ctb
            self.comparative_info=comparative
            self.ledger_tree.delete(*self.ledger_tree.get_children()); self.balance_tree.delete(*self.balance_tree.get_children()); \
                self.vat_tree.delete(*self.vat_tree.get_children()); self.cash_tree.delete(*self.cash_tree.get_children()); \
                    self.comparative_tree.delete(*self.comparative_tree.get_children())
            from desktop_common import fill_tree  # 2.9.120: a long ledger shows its first lines at once, the rest follows
            fill_tree(self.ledger_tree,[(("","end"),{"values":(r["entry_date"],r["entry_number"],r["account_code"],r["currency"],r["account_name"],
                    r["description"],f'{r["debit"]:,.2f}',f'{r["credit"]:,.2f}',f'{r["balance"]:,.2f}')}) for r in self.ledger_rows])
            for r in self.balance_rows: self.balance_tree.insert("","end",values=(r["type"],r["code"],r["currency"],r["name_en"],f'{r["debit"]:,.2f}',f'{r["credit"]:,.2f}',f'{r["balance"]:,.2f}'))
            for r in self.vat_rows: self.vat_tree.insert("","end",values=(r["currency"],r["kind"],r["invoices"],f'{r["subtotal"] or 0:,.2f}',f'{r["vat"] or 0:,.2f}',f'{r["total"] or 0:,.2f}'))
            for r in self.cash_rows: self.cash_tree.insert("","end",values=(r["currency"],r["category"],f'{r["inflow"]:,.2f}',f'{r["outflow"]:,.2f}',f'{r["net"]:,.2f}'))
            for r in self.comparative_rows: self.comparative_tree.insert("","end",values=(r["currency"],r["type"],r["code"],r["name_en"],f'{r["current"]:,.2f}',
                    f'{r["prior"]:,.2f}' if r.get("prior") is not None else "",
                    f'{r["variance"]:,.2f}' if r.get("variance") is not None else ""))
            if hasattr(self,"comparative_note"):
                self.comparative_note.config(text=comparative.get("warning") or "")
            if hasattr(self,"ctb_tree"):
                self.ctb_tree.delete(*self.ctb_tree.get_children())
                prior=ctb.get("prior_available",True)
                money=lambda value,show=True:f'{value:,.2f}' if show else ""
                for r in self.ctb_rows: self.ctb_tree.insert("","end",values=(r["currency"],r["code"],r["name_en"],money(r["current_opening"]),
                        money(r["current_movement"]),money(r["current_closing"]),money(r["prior_closing"],prior),money(r["variance"],prior)))
                if hasattr(self,"ctb_note"):
                    self.ctb_note.config(text=ctb.get("warning") or (f'Prior period: {ctb.get("prior_from","")} to {ctb.get("prior_to","")} '
                                         f'({ctb.get("prior_source","")}). Balances: debit positive, credit negative.'))
            self.vat_summary.config(text="VAT figures need the VAT right (ask the administrator)." if vat.get("_hidden") else
                                    "   ".join(f'{r["currency"]} Document VAT difference: {r["vat_payable"]:,.2f}' for r in vat["summary"]) or "No VAT activity")
            if vat.get("warning") and not vat.get("_hidden"):
                caption="   ".join(f'{r["currency"]} Document VAT difference: {r["vat_payable"]:,.2f}' for r in vat["summary"])
                self.vat_summary.config(text=caption+" — "+vat["warning"])

        def failed(message):
            if not current_request(): return
            self._financial_loading=False
            messagebox.showerror("Financial Reports",message)

        if not (hasattr(self,"after") and hasattr(self,"winfo_exists")):  # no screen loop (tests, scripts): in line
            try: result=fetch()
            except (RuntimeError, OSError, ValueError, KeyError, TypeError) as exc: return failed(str(exc))
            return apply(result)
        import queue, threading
        events=queue.Queue()
        def run():
            try: events.put(("done",fetch()))
            except (RuntimeError, OSError, ValueError, KeyError, TypeError) as exc:  # the client's errors (server, network, data)
                logging.getLogger("saber").warning("Financial reports failed", exc_info=True)
                events.put(("error",str(exc)))
        def poll():
            if not current_request(): return
            try:
                if not self.winfo_exists(): return
            except tk.TclError: return  # the window was closed
            try: kind,value=events.get_nowait()
            except queue.Empty: return self.after(16,poll)
            if kind=="error": failed(value)
            else: apply(value)
        threading.Thread(target=run,daemon=True,name="NanzaFinancialReports").start()
        self.after(16,poll)

    def load_ageing_report(self):
        try: as_of=parse_user_date(self.ageing_as_of.get()).strftime("%Y-%m-%d")
        except ValueError: return messagebox.showwarning("Ageing Report","As of date must use DD-MM-YYYY")
        currency=None if self.view_currency.get()=="All Currencies" else self.view_currency.get()
        try: self.aging_rows=self.client.aging(as_of,None,currency)
        except (RuntimeError,OSError,ValueError,KeyError,TypeError) as exc: return messagebox.showerror("Ageing Report",str(exc))
        self._ageing_loaded = True
        self.refresh_ageing_tree()

    def visible_ageing_rows(self):
        choice = self.ageing_kind.get()
        rows=[r for r in getattr(self,"aging_rows",[]) if choice=="Customers & Suppliers" or (r["kind"]=="sale")== (choice=="Customers")]
        lower=self.ageing_from.get().strip(); upper=self.ageing_to.get().strip()
        if lower and not upper and " - " not in lower:
            needle=lower.casefold()
            return [row for row in rows if needle in str(row.get("account_number") or "").casefold() or needle in str(row.get("party_name") or "").casefold()]
        def bound(value):
            if not value: return None
            code=value.split(" - ",1)[0].strip()
            if code.isdigit(): return ("account",code)
            match=next((r for r in rows if (r.get("party_name") or "").casefold()==value.casefold()),None)
            if match: return ("account",match.get("account_number") or "") if match.get("account_number") else ("name",value.casefold())
            return ("name",value.casefold())
        start,end=bound(lower),bound(upper)
        if start and end and start[0]!=end[0]: return []
        for edge,is_lower in ((start,True),(end,False)):
            if not edge: continue
            key="account_number" if edge[0]=="account" else "party_name"
            rows=[r for r in rows if (str(r.get(key) or "").casefold()>=edge[1] if is_lower else str(r.get(key) or "").casefold()<=edge[1])]
        return rows

    def refresh_ageing_tree(self):
        self.aging_tree.delete(*self.aging_tree.get_children())
        for r in self.visible_ageing_rows():
            self.aging_tree.insert("","end",values=("Receivable" if r["kind"]=="sale" else "Payable",r["party_name"],r["invoice_number"],
                    r.get("due_date") or r["invoice_date"],r["currency"],f'{r["outstanding"]:,.2f}',r["days_overdue"],r["bucket"]))

    def load_cashflow_outlook(self):
        from financial_projection import HORIZONS, completed_months, future_months, month_range, trailing_average
        try:
            year=int(self.cash_outlook_year.get()); last=completed_months(year)
            future=future_months(year,last,HORIZONS[self.cash_outlook_horizon.get()])
        except (ValueError,KeyError) as exc: return messagebox.showwarning("Cash Flow Outlook",str(exc))
        currency=None if self.view_currency.get()=="All Currencies" else self.view_currency.get()
        history={}; currencies=set()
        try:
            for month in range(1,last+1):
                start,end=month_range(year,month)
                rows=self.client.cash_flow(start,end,currency,convert=_convert_to(self,currency))
                for row in rows:
                    key=row["currency"]; currencies.add(key)
                    values=history.setdefault((key,month),{"inflow":0.0,"outflow":0.0})
                    values["inflow"]+=float(row["inflow"]); values["outflow"]+=float(row["outflow"])
        except Exception as exc: return messagebox.showerror("Cash Flow Outlook",str(exc))
        self.cash_projection_rows=[]
        if not currencies: currencies={currency or "USD"}
        for code in sorted(currencies):
            actual_total={"inflow":0.0,"outflow":0.0}
            for month in range(1,last+1):
                values=history.get((code,month),{"inflow":0.0,"outflow":0.0})
                for key in actual_total: actual_total[key]+=values[key]
                self.cash_projection_rows.append({"month":f"{year}-{month:02d}","status":"Actual","currency":code,**values,
                    "net":values["inflow"]-values["outflow"]})
            self.cash_projection_rows.append({"month":f"{year} actual total (Jan–{last:02d})","status":"Actual total","currency":code,**actual_total,
                "net":actual_total["inflow"]-actual_total["outflow"]})
            monthly={month:history.get((code,month),{}) for month in range(1,last+1)}
            average={key:trailing_average(monthly,last,key) for key in ("inflow","outflow")}
            for projected_year,projected_month in future:
                self.cash_projection_rows.append({"month":f"{projected_year}-{projected_month:02d}","status":"Projected","currency":code,**average,
                    "net":average["inflow"]-average["outflow"]})
            totals={key:average[key]*len(future) for key in average}
            self.cash_projection_rows.append({"month":f"{future[0][0]}-{future[0][1]:02d} to {future[-1][0]}-{future[-1][1]:02d}",
                "status":"Forecast total","currency":code,**totals,"net":totals["inflow"]-totals["outflow"]})
        self.cash_projection_tree.delete(*self.cash_projection_tree.get_children())
        for row in self.cash_projection_rows:
            self.cash_projection_tree.insert("","end",values=(row["month"],row["status"],row["currency"],
                f'{row["inflow"]:,.2f}',f'{row["outflow"]:,.2f}',f'{row["net"]:,.2f}'))

    def load_quarterly_cashflow(self):
        from financial_projection import get_quarterly_cashflow
        try:
            start_year=int(self.cash_quarter_start_year.get()); threshold=float(self.cash_quarter_threshold.get().replace(",", ""))
            if start_year < 2000 or start_year > datetime.now().year: raise ValueError("Choose a year from 2000 through the current year")
            currency=None if self.view_currency.get()=="All Currencies" else self.view_currency.get()
            end=datetime.now().strftime("%Y-%m-%d"); start=f"{start_year}-01-01"
            first_year=False
            try: monthly=self.client.cash_flow_monthly(start,end,currency,convert=_convert_to(self,currency))
            except RuntimeError:  # no books for a year of the range (first year of a company, an older year open): the open year alone
                first_year=True; start_year=int(self.current_fiscal_year); start=f"{start_year}-01-01"; self.cash_quarter_start_year.set(str(start_year))
                end=min(end,f"{start_year}-12-31")
                monthly=self.client.cash_flow_monthly(start,end,currency,convert=_convert_to(self,currency))
            try:
                if first_year: opening_rows=self.client.balance_sheet(end,currency,convert=_convert_to(self,currency))
                else: opening_rows=self.client.fiscal_year_balance_sheet(start_year-1,f"{start_year-1}-12-31",currency,convert=_convert_to(self,currency))
            except Exception: opening_rows=self.client.balance_sheet(f"{start_year-1}-12-31",currency,convert=_convert_to(self,currency))
            opening={}
            for row in opening_rows:
                code=str(row.get("code") or "")
                if code.startswith(("51","53")):
                    key=row.get("currency") or currency or "USD"; opening[key]=opening.get(key,0.0)+float(row.get("balance") or 0)
            if first_year:  # the opening voucher is not a movement: opening = the balance of today less every movement
                for row in monthly: opening[row["currency"]]=opening.get(row["currency"],0.0)-float(row["inflow"] or 0)+float(row["outflow"] or 0)
            rows=get_quarterly_cashflow(monthly,opening,threshold,start,end)
        except Exception as exc: return messagebox.showerror("Quarterly Cash Flow",str(exc))
        self.cash_quarterly_rows=rows; self.cash_quarter_tree.delete(*self.cash_quarter_tree.get_children())
        for row in rows:
            values=(row["quarter"],row["currency"],f'{row["opening"]:,.2f}',f'{row["cash_in"]:,.2f}',f'{row["cash_out"]:,.2f}',
                    f'{row["net"]:,.2f}',f'{row["closing"]:,.2f}',row["status"])
            self.cash_quarter_tree.insert("","end",values=values,tags=("shortage",) if row["status"]=="Shortage risk" else ())

    def load_five_year_cashflow(self):
        from financial_projection import five_year_cashflow_forecast, month_range
        try:
            start_year=int(self.cash_forecast_start_year.get()); spread=float(self.cash_forecast_growth.get().replace(",", ""))/100
            threshold=float(self.cash_forecast_threshold.get().replace(",", ""))
            now=datetime.now(); actual_year=now.year; actual_month=now.month-1
            if actual_month < 1: actual_year-=1; actual_month=12
            end=month_range(actual_year,actual_month)[1]
            start_index=actual_year*12+actual_month-24
            history_year,history_month=divmod(start_index,12); history_month+=1
            start=month_range(history_year,history_month)[0]
            currency=None if self.view_currency.get()=="All Currencies" else self.view_currency.get()
            history=self.client.cash_flow_monthly(start,end,currency,convert=_convert_to(self,currency))
            try: opening_rows=self.client.fiscal_year_balance_sheet(actual_year,end,currency,convert=_convert_to(self,currency))
            except Exception: opening_rows=self.client.balance_sheet(end,currency,convert=_convert_to(self,currency))
            opening={}
            for row in opening_rows:
                code=str(row.get("code") or "")
                if code.startswith(("51","53")):
                    key=row.get("currency") or currency or "USD"; opening[key]=opening.get(key,0.0)+float(row.get("balance") or 0)
            self.cash_forecast_results=five_year_cashflow_forecast(history,start_year,5,opening,spread,threshold)
            self.cash_forecast_info.config(text=f"Forecast: Q1 {start_year} to Q4 {start_year+4}. Trend and seasonality use the latest 24 complete months; estimated bridge cash is included.")
            self.refresh_five_year_cashflow_tables()
        except Exception as exc: return messagebox.showerror("5-Year Cash Forecast",str(exc))

    def load_13_week_cashflow(self):
        try:
            forecast=self.client.cash_forecast_13_week()
        except Exception as exc:
            return messagebox.showerror("13-Week Cash Forecast", str(exc))
        self.cash_13_week_info.config(text="13 weeks, by currency. " + " ".join(forecast["assumptions"]))
        self.cash_13_week_tree.delete(*self.cash_13_week_tree.get_children())
        for row in forecast["rows"]:
            values=(row["week"],row["from"],row["to"],row["currency"],f'{row["opening"]:,.2f}',
                    f'{row["cash_in"]:,.2f}',f'{row["cash_out"]:,.2f}',f'{row["net"]:,.2f}',f'{row["closing"]:,.2f}')
            self.cash_13_week_tree.insert("","end",values=values,
                tags=("shortage",) if row["closing"] < 0 else ())

    def refresh_five_year_cashflow_tables(self):
        forecasts=getattr(self,"cash_forecast_results",None)
        if not forecasts: return
        scenario=self.cash_forecast_scenario.get(); result=forecasts.get(scenario)
        if not result: return
        for tree,rows,quarterly in ((self.cash_forecast_month_tree,result["months"],False),(self.cash_forecast_quarter_tree,result["quarters"],True)):
            tree.delete(*tree.get_children())
            for row in rows:
                if quarterly:
                    values=(row["quarter"],row["currency"],scenario,f'{row["opening"]:,.2f}',f'{row["cash_in"]:,.2f}',
                            f'{row["cash_out"]:,.2f}',f'{row["net"]:,.2f}',f'{row["closing"]:,.2f}',row["status"])
                else:
                    values=(row["month"],row["currency"],scenario,f'{row["opening"]:,.2f}',f'{row["inflow"]:,.2f}',
                            f'{row["outflow"]:,.2f}',f'{row["net"]:,.2f}',f'{row["closing"]:,.2f}',row["status"])
                tree.insert("","end",values=values,tags=("shortage",) if row["status"]=="Shortage risk" else ())

    def build_analytic_study_page(self, nested):
        language=self.language.get()
        page=tk.Frame(nested,bg=LIGHT); nested.add(page,text=tr(language,"analytic_study_title")); self.analytic_page=page
        controls=tk.Frame(page,bg=LIGHT); controls.pack(fill="x",padx=10,pady=8)
        year=int(self.current_fiscal_year); today=datetime.now()
        self.analytic_from=tk.StringVar(value=f"01-01-{year}")
        self.analytic_to=tk.StringVar(value=today.strftime("%d-%m-%Y"))
        self.analytic_currency=tk.StringVar(value="USD")
        for label,var in ((tr(language,"from_date"),self.analytic_from),(tr(language,"to_date"),self.analytic_to)):
            tk.Label(controls,text=label,bg=LIGHT,fg=NAVY).pack(side="left")
            self.date_entry(controls,var,12).pack(side="left",padx=(4,8))
        ttk.Combobox(controls,textvariable=self.analytic_currency,values=self.currency_codes,state="readonly",width=7).pack(side="left",padx=4)
        self.action_button(controls,tr(language,"build_study"),self.load_analytic_study).pack(side="left",padx=4)
        self.action_button(controls,tr(language,"charts"),self.open_analytic_charts).pack(side="left",padx=4)
        self.action_button(controls,tr(language,"export_pdf"),lambda:self.export_analytic_study("pdf")).pack(side="left",padx=4)
        self.action_button(controls,tr(language,"export_excel"),lambda:self.export_analytic_study("xlsx")).pack(side="left",padx=4)
        self.analytic_info=tk.Label(page,text=tr(language,"analytic_info"),
                                    bg=LIGHT,fg=NAVY,anchor="w"); self.analytic_info.pack(fill="x",padx=12)
        views=ttk.Notebook(page); views.pack(fill="both",expand=True,padx=8,pady=5)
        self.analytic_viewers={}
        for name,key in (("Overview","overview"),("Profitability","profitability"),("Expense","expense"),
                         ("Cashflow","cashflow"),("Custom Analytic","custom_analytic")):
            child=tk.Frame(views,bg=LIGHT); views.add(child,text=tr(language,key))
            self.analytic_viewers[name]=self.report_viewer(child)
        self.analytic_study_result=None; self.analytic_report_result=None

    def build_quarterly_budget_page(self,nested):
        page=tk.Frame(nested,bg=LIGHT); nested.add(page,text="Quarterly Budget vs Actual")
        bar=tk.Frame(page,bg=LIGHT); bar.pack(fill="x",padx=10,pady=8)
        year=int(self.current_fiscal_year); self.quarter_budget_year=tk.StringVar(value=str(year))
        self.quarter_budget_currency=tk.StringVar(value="USD")
        tk.Label(bar,text="Year",bg=LIGHT,fg=NAVY).pack(side="left")
        tk.Entry(bar,textvariable=self.quarter_budget_year,width=7).pack(side="left",padx=(4,10))
        ttk.Combobox(bar,textvariable=self.quarter_budget_currency,values=self.currency_codes,state="readonly",width=7).pack(side="left",padx=4)
        self.quarter_budget_departments = self.client.departments()
        self.quarter_budget_projects = self.client.projects()
        self.quarter_budget_department = tk.StringVar(value="All departments")
        self.quarter_budget_project = tk.StringVar(value="All projects")
        self.quarter_budget_department_ids = {
            f'{row["id"]} - {row.get("name") or row.get("name_en") or ""}': row["id"]
            for row in self.quarter_budget_departments
        }
        self.quarter_budget_project_ids = {
            f'{row["id"]} - {row.get("name") or row.get("name_en") or ""}': row["id"]
            for row in self.quarter_budget_projects
        }
        ttk.Combobox(bar, textvariable=self.quarter_budget_department,
            values=["All departments", *self.quarter_budget_department_ids], state="readonly", width=22).pack(side="left", padx=4)
        ttk.Combobox(bar, textvariable=self.quarter_budget_project,
            values=["All projects", *self.quarter_budget_project_ids], state="readonly", width=22).pack(side="left", padx=4)
        self.action_button(bar,"Build Quarterly Comparison",self.load_quarterly_budget).pack(side="left",padx=4)
        self.action_button(bar,"Export PDF",lambda:self.export_quarterly_budget("pdf")).pack(side="left",padx=3)
        self.action_button(bar,"Export Excel",lambda:self.export_quarterly_budget("xlsx")).pack(side="left",padx=3)
        self.quarter_budget_info=tk.Label(page,text="Quarter budgets sum saved monthly amounts; annual-only budgets are divided by four.",
                                          bg=LIGHT,fg=NAVY,anchor="w"); self.quarter_budget_info.pack(fill="x",padx=12)
        columns=("quarter","account","name","type","budget","actual","variance","variance_pct","status")
        self.quarter_budget_tree=ttk.Treeview(page,columns=columns,show="headings",selectmode="browse")
        labels=("Quarter","Account","Account Name","Type","Budget","Actual","Variance","Variance %","Status")
        widths=(100,95,220,85,115,115,115,100,125)
        for key,label,width in zip(columns,labels,widths):
            self.quarter_budget_tree.heading(key,text=label); self.quarter_budget_tree.column(key,width=width,anchor="w" if key in ("quarter","name","type","status") else "e")
        self.quarter_budget_tree.tag_configure("favorable",foreground="#287547")
        self.quarter_budget_tree.tag_configure("caution",foreground="#9a7000")
        self.quarter_budget_tree.tag_configure("adverse",foreground="#a32020")
        self.quarter_budget_tree.pack(fill="both",expand=True,padx=10,pady=(6,10))
        self.quarter_budget_tree.bind("<Double-1>",self.open_quarter_budget_drilldown)
        self.quarter_budget_items={}; self.quarter_budget_result=None

    def load_quarterly_budget(self):
        import calendar
        self.quarter_budget_tree.delete(*self.quarter_budget_tree.get_children())
        self.quarter_budget_items.clear()
        self.quarter_budget_result = None
        try:
            year=int(self.quarter_budget_year.get()); currency=self.quarter_budget_currency.get().upper()
            if not 2000 <= year <= 2100: raise ValueError("Choose a year from 2000 through 2100")
            department = self.quarter_budget_department_ids.get(self.quarter_budget_department.get())
            project = self.quarter_budget_project_ids.get(self.quarter_budget_project.get())
            saved=self.client.budgets(year,currency,department,project)
            budget_by_code={}
            for line in saved:
                months=[float(value or 0) for value in (line.get("months") or [0]*12)]
                if any(months): quarters=[sum(months[index:index+3]) for index in (0,3,6,9)]
                else: quarters=[float(line.get("annual") or 0)/4]*4
                budget_by_code[line["account_code"]]={"name":line.get("account_name") or "","type":line.get("account_type") or "",
                                                       "quarters":quarters}
            rows=[]; details={}; today=datetime.now().date()
            for quarter in range(1,5):
                first_month=(quarter-1)*3+1; last_month=first_month+2
                start=f"{year}-{first_month:02d}-01"
                end=f"{year}-{last_month:02d}-{calendar.monthrange(year,last_month)[1]:02d}"
                actual_rows=self.client.fiscal_year_profit_loss(
                    year, start, end, currency, convert=True,
                    department_id=department, project_id=project)
                actual_by_code={row["code"]:float(row.get("amount") or 0) for row in actual_rows
                                if row.get("type") in ("income","expense")}
                actual_meta={row["code"]:row for row in actual_rows if row.get("type") in ("income","expense")}
                for code in sorted(set(budget_by_code)|set(actual_by_code)):
                    actual_line=actual_meta.get(code,{})
                    budget_line=budget_by_code.get(code,{"name":actual_line.get("name_en") or "",
                        "type":actual_line.get("type") or ("income" if str(code).startswith("7") else "expense"),"quarters":[0.0]*4})
                    planned=budget_line["quarters"][quarter-1]; actual=actual_by_code.get(code,0.0); variance=actual-planned
                    account_type=budget_line["type"] or ("income" if str(code).startswith("7") else "expense")
                    adverse=(variance<0 if account_type=="income" else variance>0)
                    percent=variance/planned*100 if planned else (100.0 if actual else 0.0)
                    status=("No budget" if not planned and actual else
                            "Over budget" if adverse else ("Under budget" if abs(variance)>0.01 else "On budget"))
                    tag="adverse" if adverse and (planned or account_type!="income") else (
                        "caution" if planned and abs(percent)<=10 else "favorable")
                    iid=self.quarter_budget_tree.insert("","end",values=(f"Q{quarter} {year}",code,budget_line["name"],account_type.title(),
                        f"{planned:,.2f}",f"{actual:,.2f}",f"{variance:,.2f}",f"{percent:+.1f}%",status),tags=(tag,))
                    details[iid]={"from_date":start,"to_date":end,"account_code":code,"quarter":quarter,"currency":currency}
                    rows.append([f"Q{quarter} {year}",code,budget_line["name"],account_type.title(),round(planned,2),round(actual,2),
                                 round(variance,2),round(percent,1),status])
            self.quarter_budget_items=details
            headers = ["Quarter", "Account", "Account Name", "Type", "Budget", "Actual",
                       "Variance", "Variance %", "Status"]
            department_name = self.quarter_budget_department.get()
            project_name = self.quarter_budget_project.get()
            scope = f"Department: {department_name} | Project: {project_name}"
            self.quarter_budget_result={"title":f"Quarterly Budget vs Actual {year}","meta":[f"Currency: {currency}",f"Scope: {scope}",
                "Variance = actual less budget; expense overrun and revenue shortfall are adverse."],
                "sections":[{"heading":"Quarterly Budget vs Actual","headers":headers,"rows":rows,"total_rows":[]} ]}
            self.quarter_budget_info.config(text=f"{year} | {currency} | {scope} | {len(saved)} saved account budget(s). Double-click a row for source invoice and journal-entry details.")
        except Exception as exc: return messagebox.showerror("Quarterly Budget vs Actual",str(exc))

    def open_quarter_budget_drilldown(self,_event=None):
        selected=self.quarter_budget_tree.selection()
        if not selected: return
        detail=self.quarter_budget_items.get(selected[0])
        if not detail: return
        try:
            source=[row for row in self.client.journal(detail["from_date"],detail["to_date"])
                    if row.get("account_code")==detail["account_code"]]
        except Exception as exc: return messagebox.showerror("Budget Detail",str(exc))
        window=tk.Toplevel(self); window.title(f"Q{detail['quarter']} {detail['from_date'][:4]} - {detail['account_code']} source detail")
        window.geometry("900x420"); window.configure(bg=LIGHT)
        tree=ttk.Treeview(window,columns=("date","source","party","description","currency","debit","credit"),show="headings")
        for key,label,width in (("date","Date",95),("source","Invoice / Entry",145),("party","Vendor / Party",170),
                                ("description","Description",250),("currency","Currency",80),("debit","Debit",105),("credit","Credit",105)):
            tree.heading(key,text=label); tree.column(key,width=width,anchor="w" if key in ("date","source","party","description","currency") else "e")
        for row in source:
            tree.insert("","end",values=(row.get("entry_date"),row.get("invoice_number") or row.get("entry_number"),row.get("party_name"),
                row.get("line_description") or row.get("description"),row.get("currency"),f'{float(row.get("debit") or 0):,.2f}',f'{float(row.get("credit") or 0):,.2f}'))
        tree.pack(fill="both",expand=True,padx=8,pady=8)

    def export_quarterly_budget(self,format_name):
        if not self.quarter_budget_result:
            self.load_quarterly_budget()
        result=self.quarter_budget_result
        if result:
            self.output_sections(result["title"],result["meta"],result["sections"],"Quarterly_Budget_vs_Actual",format_name)

    def load_analytic_study(self, on_ready=None):
        from nanza.reports.analytic_report import build_report
        try:
            preferences = company_settings(self)
        except (AttributeError, KeyError, TypeError):
            preferences = {}
        requested_language = str(preferences.get("language") or self.language.get() or "en").casefold()
        language = requested_language if requested_language in ("en", "fr", "ar") else self.language.get()
        from_date = self.analytic_from.get()
        to_date = self.analytic_to.get()
        currency = self.analytic_currency.get()

        def build():
            study = self.client.analytic_study(from_date, to_date, currency, language)
            return study, build_report(study, {"currency": currency, "language": language})

        def render(result):
            study, report = result
            self.analytic_study_result = study
            self.analytic_report_result = report
            warning = report.get("warning")
            for name, headings in {
                "Overview": ["executive_summary", "budget_variances", "actionable_insights"],
                "Profitability": ["project_profitability", "vendor_spend"],
                "Expense": ["expense_categories", "vendor_spend"],
                "Cashflow": ["quarterly_cashflow"],
                "Custom Analytic": ["budget_variances", "actionable_insights", "expense_categories"],
            }.items():
                selected = [item for item in report["sections"] if item.get("key") in headings]
                if warning:
                    selected.insert(0, report["sections"][0])
                self.show_sections(self.analytic_viewers[name], selected)
            period = tr(report["filters"].get("language", "en"), "analytic_period").format(
                from_date=study.get("from_date"), to_date=study.get("to_date"), currency=study.get("currency"))
            status_messages = ([warning] if warning else []) + report.get("warnings", [])
            status = " | ".join(status_messages) + " | " if status_messages else ""
            self.analytic_info.config(text=status + period + f" | {len(study.get('insights') or [])} saved insight(s)")
            if on_ready:
                on_ready()
        try:
            self.analytic_info.config(text=tr(self.language.get(), "analytic_building"))
            self.run_ai_task(lambda _key: build(), render)
        except Exception as exc:
            messagebox.showerror(tr(self.language.get(), "analytic_study_title"), str(exc))

    def export_analytic_study(self, format_name="pdf"):
        if not self.analytic_report_result:
            self.load_analytic_study(lambda: self.export_analytic_study(format_name))
            return
        report=self.analytic_report_result
        if report:
            self.output_sections(report["title"],report["meta"],report["sections"],"Analytic_Study",format_name)

    def open_analytic_charts(self):
        if not self.analytic_report_result:
            self.load_analytic_study(self.open_analytic_charts)
            return
        report=self.analytic_report_result
        if not report: return
        from desktop_projection import show_3d_charts
        chart_names={"expense_trend":"Expense trend","expense_mix":"Expense categories","vendor_spend":"Vendor spend",
                     "project_profit":"Project profitability","cashflow_quarters":"Quarterly cashflow",
                     "budget_variance":"Budget variances"}
        charts=[(label,report["charts3d"][key]) for key,label in chart_names.items()
                if report["charts3d"].get(key,{}).get("categories")]
        if charts: show_3d_charts(self,charts,"Analytic Study Charts")
        else: messagebox.showinfo("Analytic Study","There are no chartable rows for this period.")

    # 2.9.150: what the owner asks every day; one click asks it
    AI_QUESTIONS=(("Net profit","net profit this year"),("Sales this month","sales this month"),("Expenses this month","expenses this month"),
                  ("Cash and banks","cash and bank balance"),("Overdue customers","overdue invoices"),("Overdue suppliers","overdue suppliers"),
                  ("Top customers","top customers"),("VAT this quarter","vat this quarter"),("Stock value","stock value"),
                  ("Why did profit change?","why did profit change"),("Duplicate invoices","duplicate invoices"))

    def build_ai_accountant_page(self, nested):
        language=self.language.get()
        page=tk.Frame(nested,bg=LIGHT); nested.add(page,text=tr(language,"ai_accountant_title")); self.ai_accountant_page=page
        controls=tk.Frame(page,bg="white",highlightthickness=1,highlightbackground="#D7DEE8",padx=10,pady=7); controls.pack(fill="x",padx=10,pady=(8,4))
        self.ai_accountant_question=tk.StringVar()
        entry=tk.Entry(controls,textvariable=self.ai_accountant_question,width=64,font=("Segoe UI",11)); entry.pack(side="left",fill="x",expand=True,padx=(0,8),ipady=3)
        entry.bind("<Return>",lambda _event:self.run_ai_accountant_query())
        tk.Button(controls,text=tr(language,"ai_run_analysis"),command=self.run_ai_accountant_query,bg=GOLD,fg=NAVY,border=0,padx=18,pady=6,
                  font=("Segoe UI",9,"bold"),cursor="hand2").pack(side="left")
        quick=tk.Frame(page,bg=LIGHT); quick.pack(fill="x",padx=8)
        for caption,question in self.AI_QUESTIONS:
            self.action_button(quick,caption,lambda text=question:self.ask_ai_accountant(text)).pack(side="left",padx=2,pady=2)
        flow_toolbars(quick)
        answer=tk.Frame(page,bg="white",highlightthickness=1,highlightbackground="#D7DEE8"); answer.pack(fill="x",padx=10,pady=(5,4))
        tk.Frame(answer,bg=GOLD,width=4).pack(side="left",fill="y")
        self.ai_accountant_info=tk.Label(answer,text=tr(language,"ai_accountant_prompt"),bg="white",fg=NAVY,anchor="w",justify="left",
                                         font=("Segoe UI",12,"bold"),padx=10); self.ai_accountant_info.pack(fill="x",pady=(6,0))
        self.ai_accountant_note=tk.Label(answer,text=tr(language,"ai_accountant_examples"),bg="white",fg="#506274",anchor="w",justify="left",
                                         font=("Segoe UI",9),padx=10); self.ai_accountant_note.pack(fill="x",pady=(1,6))
        for label in (self.ai_accountant_info,self.ai_accountant_note):
            label.bind("<Configure>",lambda event:event.widget.configure(wraplength=max(200,event.width-24)))
        self.ai_accountant_viewer=self.report_viewer(page); self.ai_accountant_report=None
        self.ai_accountant_viewer.bind("<Double-1>", self.open_ai_accountant_source, add="+")

    def ask_ai_accountant(self, question):
        self.ai_accountant_question.set(question); self.run_ai_accountant_query()

    def run_ai_accountant_query(self):
        language = self.language.get()
        question=self.ai_accountant_question.get().strip()
        if not question:
            return messagebox.showwarning("AI Accountant", "Enter a question first")
        def build():
            return self.client.ai_chat(question)

        def render(answer):
            if not self.ai_accountant_info.winfo_exists() or self.ai_accountant_question.get().strip()!=question: return  # another question was asked
            sources=answer.get("sources") or []
            self.ai_accountant_report={"answer":answer,"sources":sources}
            sections=list(answer.get("tables") or [])
            if sources:
                sections.append({"heading":"Entries (double-click opens the entry)",
                       "headers":["Journal Entry","Date","Account","Account Name","Description","Vendor","Project","Currency","Amount"],
                       "rows":[[item["entry_number"],item["date"],item["account_code"],item["account_name"],item["description"],
                                item["vendor"],item["project"],item["currency"],item["amount"]] for item in sources],"total_rows":[]})
            self.show_sections(self.ai_accountant_viewer,[section for section in sections if section["rows"]])
            self.ai_accountant_info.config(text=answer.get("headline") or answer.get("message","No answer"))
            lines=[answer.get("period") or ", ".join(answer.get("filters_applied") or []),*(answer.get("notes") or [])]
            if answer.get("where"): lines.append(self.ai_where_text(answer["where"]))
            self.ai_accountant_note.config(text="\n".join(line for line in lines if line))

        self.ai_accountant_info.config(text=tr(language, "analytic_building")); self.ai_accountant_note.config(text="")
        self.run_ai_task(lambda _key: build(), render)

    def ai_where_text(self, screen):
        from arabic_ui import translate
        arabic=self.language.get()=="ar"
        return ("نفس الأرقام في: " if arabic else "Same figures in: ")+(translate(screen) if arabic else screen)

    def open_ai_accountant_source(self, _event=None):
        selected=self.ai_accountant_viewer.selection()
        if not selected: return
        values=self.ai_accountant_viewer.item(selected[0],"values")
        if not values: return
        sources=(getattr(self,"ai_accountant_report",None) or {}).get("sources",[])
        entry_number=str(values[0])
        if not any(str(row["entry_number"])==entry_number for row in sources): return
        if hasattr(self,"journal_find"): self.journal_find.set(entry_number)
        self.go_to_main_tab(self.journal_tab)
        self.load_journal()

    def build_cash_budget(self):
        """2.9.79: monthly cash budget of the chosen year from the base year's cash flow and the % typed."""
        from financial_projection import cash_budget, month_range
        try:
            base=int(self.cash_budget_base.get()); target=int(self.cash_budget_year.get())
            cash_budget({},0,base,target,self.cash_budget_in.get(),self.cash_budget_out.get())  # checks the years and the %
        except ValueError as exc: return messagebox.showwarning("Cash Budget",str(exc))
        # 2.9.80: one cash budget with every currency converted (All Currencies = the company's main currency 1);
        # opening balances and year closings are not cash movements
        currency=main_currency(self,1) if self.view_currency.get()=="All Currencies" else self.view_currency.get()
        flows={}; opening={}
        try:
            for month in range(1,13):
                start,end=month_range(base,month)
                try: rows=self.client.fiscal_year_cash_flow(base,start,end,currency,convert=_convert_to(self,currency))
                except Exception: rows=self.client.cash_flow(start,end,currency,convert=_convert_to(self,currency))
                for row in rows:
                    values=flows.setdefault(row["currency"],{}).setdefault(month,{"inflow":0.0,"outflow":0.0})
                    values["inflow"]+=float(row["inflow"] or 0); values["outflow"]+=float(row["outflow"] or 0)
            try: balance=self.client.fiscal_year_balance_sheet(base,f"{base}-12-31",currency,convert=_convert_to(self,currency))
            except Exception: balance=self.client.balance_sheet(f"{base}-12-31",currency,convert=_convert_to(self,currency))
            for row in balance:
                if str(row.get("code") or "").startswith("5"):
                    code=row.get("currency") or currency or "USD"; opening[code]=opening.get(code,0.0)+float(row.get("balance") or 0)
        except Exception as exc: return messagebox.showerror("Cash Budget",str(exc))
        if not flows: return messagebox.showwarning("Cash Budget",f"No cash movement in {base} to build the cash budget from")
        self.cash_budget_rows=[]; notes=[]
        for code in sorted(flows):
            result=cash_budget(flows[code],opening.get(code,0.0),base,target,self.cash_budget_in.get(),self.cash_budget_out.get())
            self.cash_budget_rows+= [{**row,"currency":code} for row in result["rows"]]
            self.cash_budget_rows.append({"month":f"{target} total","currency":code,"opening":result["opening"],**result["totals"],"closing":result["closing"]})
            notes.append(f"{code}: lowest cash {result['lowest']['closing']:,.2f} in {result['lowest']['month']}"+("  - NEGATIVE, plan financing" if result["lowest"]["closing"]<0 else ""))
        self.cash_budget_tree.delete(*self.cash_budget_tree.get_children())
        for row in self.cash_budget_rows:
            self.cash_budget_tree.insert("","end",values=(row["month"],row["currency"],f'{row["opening"]:,.2f}',f'{row["inflow"]:,.2f}',
                    f'{row["outflow"]:,.2f}',f'{row["net"]:,.2f}',f'{row["closing"]:,.2f}'))
        self.cash_budget_info.config(text=f"Cash budget {target} from {base} actuals: cash in {self.cash_budget_in.get()}%, cash out {self.cash_budget_out.get()}% per year.   "+"   |   ".join(notes),
                                     fg="#8B1E1E" if any("NEGATIVE" in n for n in notes) else NAVY)

    def export_cash_budget(self,format_name):
        rows=getattr(self,"cash_budget_rows",None)
        if not rows: return messagebox.showwarning("Cash Budget","Build the cash budget first")
        sections=[{"heading":"Cash budget by month","headers":["Month","Currency","Opening cash","Cash in","Cash out","Net","Closing cash"],
                   "rows":[[r["month"],r["currency"],r["opening"],r["inflow"],r["outflow"],r["net"],r["closing"]] for r in rows],
                   "total_rows":[i for i,r in enumerate(rows) if str(r["month"]).endswith("total")]}]
        meta=[f"Base year: {self.cash_budget_base.get()} actual cash flow",f"Cash in: {self.cash_budget_in.get()}% per year   Cash out: {self.cash_budget_out.get()}% per year",
              "Opening cash = class 5 accounts at the end of the base year (+ the projected years in between). A budget is an estimate."]
        self.save_sections(f"Cash Budget {self.cash_budget_year.get()}",meta,sections,f"Cash_Budget_{self.cash_budget_year.get()}",format_name)

    def _parse_growth_by_year(self,text):
        """Parse 'YYYY=rate%' pairs (comma/semicolon separated) into {year: decimal_rate}. Empty -> {}."""
        result={}
        for part in str(text or "").replace(";",",").split(","):
            part=part.strip()
            if not part: continue
            for sep in ("=",":"):
                if sep in part: key,_,value=part.partition(sep); break
            else: raise ValueError(f"Use YYYY=rate for per-year growth, not '{part}'")
            try: year=int(key.strip()); rate=float(value.strip().rstrip("%"))/100
            except ValueError: raise ValueError(f"Invalid per-year growth entry '{part}'")
            result[year]=rate
        return result

    def cashflow_long_term_projection(self):
        from financial_projection import long_term_projection
        try: base_year=int(self.cash_outlook_year.get())
        except ValueError: return messagebox.showwarning("5-Year Projection","Enter the base year in \"Report year\", for example 2026")
        try: target_date=datetime.strptime(self.cash_long_target.get().strip(),"%d-%m-%Y").strftime("%Y-%m-%d")
        except ValueError: return messagebox.showwarning("5-Year Projection","Enter the target date as DD-MM-YYYY, for example 31-12-2030")
        try: growth_rate=float(self.cash_long_growth.get() or 0)/100
        except ValueError: growth_rate=0
        try: growth_by_year=self._parse_growth_by_year(self.cash_long_growth_by_year.get())
        except ValueError as exc: return messagebox.showwarning("5-Year Projection",str(exc))
        currency=None if self.view_currency.get()=="All Currencies" else self.view_currency.get()
        try: actual_rows=self.client.cash_flow(f"01-01-{base_year}",f"31-12-{base_year}",currency,convert=_convert_to(self,currency))
        except Exception as exc: return messagebox.showerror("5-Year Projection",str(exc))
        base_by_currency={}
        for row in actual_rows:
            values=base_by_currency.setdefault(row["currency"],{"inflow":0.0,"outflow":0.0})
            values["inflow"]+=float(row["inflow"]); values["outflow"]+=float(row["outflow"])
        if not base_by_currency: return messagebox.showwarning("5-Year Projection",f"No cash flow actuals in {base_year} to project from")
        rows=[]
        for code,base_values in sorted(base_by_currency.items()):
            try: projection=long_term_projection(base_values,base_year,target_date,growth_rate,growth_by_year=growth_by_year)
            except ValueError as exc: return messagebox.showwarning("5-Year Projection",str(exc))
            for entry in projection:
                inflow=entry["values"]["inflow"]; outflow=entry["values"]["outflow"]
                rows.append({"year":entry["year"],"up_to":entry["date_to"],"currency":code,"source":entry["source"].title(),
                    "inflow":inflow,"outflow":outflow,"net":inflow-outflow})
        self.cash_long_tree.delete(*self.cash_long_tree.get_children())
        for row in rows:
            self.cash_long_tree.insert("","end",values=(row["year"],row["up_to"],row["currency"],row["source"],
                f'{row["inflow"]:,.2f}',f'{row["outflow"]:,.2f}',f'{row["net"]:,.2f}'))
        if not rows: messagebox.showinfo("5-Year Projection","No rows to project (check the base year and target date)")

    def financial_report_export(self,report,format_name):
        if report=="ledger": title="General Ledger"; headers=["Date","Entry","Account","Currency","Name","Description","Debit","Credit",
                "Balance"]; rows=[[r["entry_date"],r["entry_number"],r["account_code"],r["currency"],r["account_name"],r["description"],r["debit"],r["credit"],
                r["balance"]] for r in getattr(self,"ledger_rows",[])]
        elif report=="balance": title="Balance Sheet"; headers=["Type","Account","Currency","Name","Debit","Credit","Balance"]; rows=[[r["type"],r["code"],
                r["currency"],r["name_en"],r["debit"],r["credit"],r["balance"]] for r in getattr(self,"balance_rows",[])]
        elif report=="vat": title="Lebanese VAT Report"; headers=["Currency","Type","Count","Before VAT","VAT","Total"]; rows=[[r["currency"],r["kind"],
                r["invoices"],r["subtotal"],r["vat"],r["total"]] for r in getattr(self,"vat_rows",[])]
        elif report=="cash": title="Cash Flow"; headers=["Currency","Category","Inflow","Outflow","Net"]; rows=[[r["currency"],r["category"],r["inflow"],
                r["outflow"],r["net"]] for r in getattr(self,"cash_rows",[])]
        elif report=="cash_projection": title="Cash Flow Actual and Projection"; headers=["Month","Status","Currency","Inflow","Outflow",
                "Net"]; rows=[[r["month"],r["status"],r["currency"],r["inflow"],r["outflow"],r["net"]] for r in getattr(self,"cash_projection_rows",[])]
        elif report=="aging": title=f"Customer and Supplier Ageing as of {self.ageing_as_of.get()}"; headers=["Type","Party","Invoice","Due Date","Currency",
                "Outstanding","Days Overdue","Bucket"]; rows=[["Receivable" if r["kind"]=="sale" else "Payable",r["party_name"],r["invoice_number"],
                r.get("due_date") or r["invoice_date"],r["currency"],r["outstanding"],r["days_overdue"],r["bucket"]] for r in self.visible_ageing_rows()]
        elif report=="ctb":
            title="Comparative Trial Balance"; info=getattr(self,"ctb_info",{}) or {}; prior=info.get("prior_available",True)
            headers=["Currency","Account","Name","Opening","Movement","Closing",f'Prior Year Closing ({info.get("prior_to","")})',"Variance"]
            rows=[[r["currency"],r["code"],r["name_en"],r["current_opening"],r["current_movement"],r["current_closing"],
                   r["prior_closing"] if prior else "",r["variance"] if prior else ""] for r in getattr(self,"ctb_rows",[])]
        else: title="Comparative Profit and Loss"; headers=["Currency","Type","Account","Name","Current Period","Prior Year","Variance"]; rows=[[r["currency"],
                r["type"],r["code"],r["name_en"],r["current"],r.get("prior") if r.get("prior") is not None else "",
                r.get("variance") if r.get("variance") is not None else ""] for r in getattr(self,"comparative_rows",[])]
        loaded=report in ("ledger","balance","vat","cash","comparative","ctb")
        snapshot=getattr(self,"financial_snapshot",None) if loaded else None
        if loaded and getattr(self,"_financial_loading",False):
            return messagebox.showwarning(title,"The reports are still loading: export when they are shown")
        if not rows: return messagebox.showwarning(title,"No data to export")
        try:
            meta=[self.client.settings().get("company_name") or ""]
            if report=="comparative" and getattr(self,"comparative_info",{}).get("warning"):
                meta.append(self.comparative_info["warning"])
            currency_label=_currency_caption(self)
            account_from=self.report_account_from.get() if loaded else ""; account_to=self.report_account_to.get() if loaded else ""
            if report=="aging":meta.append(f"As of: {self.ageing_as_of.get()}")
            else:
                dates=self.financial_report_range()
                if dates is None:return
                if snapshot:
                    # 2.9.126: the figures on screen belong to the last loaded request; changed filters must be loaded first
                    if (list(dates),currency_label,account_from,account_to)!=(snapshot["dates"],snapshot["currency"],snapshot["account_from"],snapshot["account_to"]):
                        return messagebox.showwarning(title,"The dates, currency or account range changed since these figures were loaded. "
                                                            "Refresh the reports, then export.")
                meta.append(f"As at: {dates[1]}" if report=="balance" else f"Period: {dates[0]} to {dates[1]}")
            meta.append(f"Currency: {currency_label}")
            if report in ("ledger","balance","ctb"):
                meta.append(f"Account range: {account_from or 'All'} to {account_to or 'All'}")
            if report=="ctb":
                info=getattr(self,"ctb_info",{}) or {}
                meta.append(info.get("warning") or f'Prior period: {info.get("prior_from","")} to {info.get("prior_to","")}')
            if report=="ledger":
                filters=snapshot["filters"] if snapshot else self.financial_filter_sets()
                pairs=filters.items() if isinstance(filters,dict) else filters  # [(field, values)] from financial_filter_sets
                active=[f"{key}: {', '.join(sorted(values))}" for key,values in pairs if values]
                if active:meta.append("Ledger filters: "+"; ".join(active))
            weights={"ledger":[8,10,9,6,16,22,10,10,11],"balance":[9,10,8,30,14,14,15],
                     "vat":[9,12,8,16,16,18],"cash":[10,35,18,18,19],"ctb":[8,9,25,12,12,12,13,12]}
            section={"heading":title,"headers":headers,"rows":rows,"total_rows":[]}
            if report in weights:section['column_weights']=weights[report]
            sections=[section]
            self.output_sections(title,meta,sections,title.replace(" ","_"),format_name)
        except Exception as exc: messagebox.showerror(title,str(exc))
