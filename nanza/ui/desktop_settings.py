"""Chart of accounts and settings screens. (moved out of desktop.py in 2.9.41, unchanged)."""
from __future__ import annotations

from desktop_common import (  # 2.9.102: the names this module uses (no more 'import *')
    datetime, filedialog, flow_toolbars, GOLD, LIGHT, messagebox, NAVY, os, Path, reports_changed, tk, tr, ttk
)


class SettingsMixin:
    def open_rule_updates(self, module=None):
        """A review centre, never an unsourced automatic change of statutory rates."""
        import webbrowser
        language = self.language.get()
        def text(en, ar): return ar if language == "ar" else en
        window = tk.Toplevel(self)
        window.title(text("Law Update", "تحديث القوانين"))
        window.configure(bg=LIGHT); window.transient(self)
        self.fit_dialog(window, 1000, 680, 660, 460)
        heading = tk.Frame(window, bg=NAVY, padx=20, pady=14); heading.pack(fill="x")
        tk.Label(heading, text=text("Law Update - NSSF, salary tax and VAT", "تحديث القوانين - الضمان وضريبة الرواتب والضريبة على القيمة المضافة"), bg=NAVY, fg="white",
                 font=("Segoe UI", 16, "bold")).pack(anchor="w")
        tk.Label(heading, text=text("Review the source. Check the effective date. Approve before applying.",
                 "راجع المصدر، ثم تاريخ السريان، واعتمد التغيير قبل تطبيقه."), bg=NAVY, fg="#DCE4EF",
                 font=("Segoe UI", 10)).pack(anchor="w", pady=(3, 0))
        footer = tk.Frame(window, bg="white", padx=14, pady=8); footer.pack(side="bottom", fill="x")
        tk.Button(footer, text=text("Close", "إغلاق"), command=window.destroy, bg=NAVY, fg="white",
                  border=0, padx=24, pady=7).pack(side="right")
        tk.Label(footer, text=text("Nothing changes by itself: you choose what to apply",
                 "لا شيء يتغيّر وحده: أنت تختار ما يُطبّق"), bg="white", fg="#5f6b76").pack(side="left")
        outer, body = self.scrollable_page(window); outer.pack(fill="both", expand=True, padx=14, pady=10)
        intro = tk.Label(body, text=text("Official publications may require professional interpretation. This page reads your current rules; it does not replace historical periods or recalculate saved documents.",
            "قد تحتاج المنشورات الرسمية إلى تفسير المحاسب. هذه الصفحة تعرض القواعد الحالية ولا تستبدل الفترات التاريخية أو تعيد احتساب المستندات المحفوظة."),
            bg=LIGHT, fg=NAVY, justify="left", anchor="w", wraplength=880)
        intro.pack(fill="x", pady=(0, 10))
        user = self.current_user or {}; permissions = user.get("permissions") or {}
        admin = user.get("role") == "admin"
        self._law_list(window, body, language, admin, admin or bool(permissions.get("payroll")))
        editable = user.get("role") != "viewer"
        def navigate(attribute, caption):
            window.destroy()
            if attribute not in self._page_attributes: return
            self.select_main_tab(self.main_tab_pages[self._page_attributes.index(attribute)])
            notebook = getattr(self, "payroll_notebook" if attribute == "payroll_tab" else "settings_notebook", None)
            if notebook:
                for tab in notebook.tabs():
                    if notebook.tab(tab, "text") == caption: notebook.select(tab); break
        def card(title, detail, actions):
            box = tk.Frame(body, bg="white", highlightbackground="#D7DEE8", highlightthickness=1, padx=16, pady=12)
            box.pack(fill="x", pady=(0, 10))
            tk.Label(box, text=title, bg="white", fg=NAVY, font=("Segoe UI", 12, "bold")).pack(anchor="w")
            tk.Label(box, text=detail, bg="white", fg="#506477", wraplength=850, justify="left", anchor="w").pack(fill="x", pady=(4, 8))
            row = tk.Frame(box, bg="white"); row.pack(fill="x")
            for caption, command, allowed in actions:
                tk.Button(row, text=caption, command=command, state="normal" if allowed else "disabled", bg=GOLD,
                          fg=NAVY, border=0, padx=14, pady=7, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 8), pady=2)
            flow_toolbars(row)
        current = text("Open the dated settings to review the applicable period.", "افتح الإعدادات المؤرخة لمراجعة الفترة المطبّقة.")
        if admin or permissions.get("payroll"):
            try:
                rule = self.client.payroll_settings(self.fiscal_today())
                current = text("Current period from: ", "الفترة الحالية من: ") + str(rule.get("date_from") or "—")
            except Exception as exc: current = str(exc)
            card(text("Payroll • Tax & NSSF", "الرواتب • الضريبة والضمان"), current + "\n" + text(
                "Add a reviewed effective period in Tax & NSSF Settings. Saved payroll retains its existing figures.",
                "أضف فترة سريان مراجَعة من إعدادات الضريبة والضمان. تبقى أرقام الرواتب المحفوظة كما هي."), [
                (text("Review / update periods", "مراجعة / تحديث الفترات"), lambda:navigate("payroll_tab", "Tax & NSSF Settings"), editable),
                (text("Official NSSF source", "مصدر الضمان الرسمي"), lambda:webbrowser.open("https://www.cnss.gov.lb/"), True)])
        if admin or permissions.get("vat"):
            card(text("VAT • Rate & declaration", "VAT • المعدل والتصريح"), text(
                "Review the approved rate, deduction method and declaration mapping. A legal change needs a source and effective date; a saved quarter must follow its reopening controls.",
                "راجع المعدل المعتمد وطريقة الحسم وربط خانات التصريح. يحتاج التغيير القانوني إلى مصدر وتاريخ سريان، ويتبع الفصل المحفوظ صلاحيات إعادة الفتح."), [
                (text("Review VAT settings", "مراجعة إعدادات VAT"), lambda:navigate("settings_tab", "General Settings"), admin),
                (text("Ministry of Finance", "وزارة المالية"), lambda:webbrowser.open("https://www.finance.gov.lb/ar-lb/Taxation/Na/VAT"), True)])
        card(text("Other accounting rules", "القواعد المحاسبية الأخرى"), text(
            "Accounts, exchange differences, depreciation and company policies remain in Accounting Settings. A web publication alone is not an approved rule package.",
            "تبقى الحسابات وفروق الصرف والاستهلاك وسياسات الشركة ضمن إعدادات المحاسبة. المنشور على الويب وحده ليس حزمة قواعد معتمدة."), [
            (text("Accounting Settings", "إعدادات المحاسبة"), lambda:navigate("settings_tab", "Accounting Settings"), admin)])
        def resize(_event=None):
            width=max(300, window.winfo_width()-90)
            intro.configure(wraplength=width)
            for box in body.winfo_children():
                for child in box.winfo_children():
                    if isinstance(child, tk.Label): child.configure(wraplength=width-32)
        window.bind("<Configure>", resize, add="+"); window.bind("<Escape>", lambda _e:window.destroy())
        return window

    LAW_AREAS = ("NSSF", "Payroll", "Salary tax", "VAT", "Tax")  # Nanza Payroll shows its own areas only

    def start_law_check(self):
        """2.9.165: once a day the installed program reads the list of laws in the background, then tells what is new or missing."""
        import app_runtime, law_updates, sys, threading
        if not getattr(sys, "frozen", False) or os.environ.get("SABER_NO_UPDATE_CHECK"): return
        thread = threading.Thread(target=lambda: law_updates.check_daily(app_runtime.data_dir()), name="law-check", daemon=True); thread.start()
        button = self.law_button
        def poll():
            if not button.winfo_exists(): return  # another company or language was opened
            if thread.is_alive(): self.after(1000, poll)
            else: self.show_law_alert()
        self.after(1500, poll)

    def _law_alerts(self):
        import app_runtime, law_updates
        user = self.current_user or {}; periods = None
        if user.get("role") == "admin" or (user.get("permissions") or {}).get("payroll"):
            try: periods = self.client.payroll_settings_list() if self.client.employees() else None  # no employee: the payroll laws do not wait
            except (RuntimeError, OSError): periods = None
        company = (getattr(self, "current_company", None) or {}).get("id", "")
        return company, law_updates.alerts(app_runtime.data_dir(), company, periods, self.LAW_AREAS)

    def show_law_button(self, found=None):
        """2.9.169 (owner): the button is there only when a law came down (red, with the number, until Law Update is opened or the figures are
        in the settings), or when the transport of a month waits. The list itself is always in Settings > Law Update."""
        found = found or self._law_alerts()[1]; laws = len(found["missing"]) + len(found["unread"]); count = laws + bool(found["transport"])
        caption = "تحديث القوانين" if self.language.get() == "ar" else "Law Update"
        button = self.__dict__.get("law_button")
        if button is not None and button.winfo_exists():
            if not laws and found["transport"]: caption = ("بدل نقل " if self.language.get() == "ar" else "Transport ") + found["transport"]
            button.config(text=f"{caption} ({laws})" if laws else caption, bg="#B42318" if laws else "#B45309" if count else "#287547")
            if not count: button.pack_forget()
            elif not button.winfo_manager():
                beside = {"after": self.alerts_button} if self.alerts_button.winfo_manager() == "pack" else {}
                button.pack(side="right", padx=5, **beside); button.update_idletasks()
        return count

    def show_law_alert(self):
        """One message for each new law. The administrator can put the figures in the settings with Yes; saved payrolls never change."""
        import app_runtime, law_updates
        from database_common import display_date
        company, found = self._law_alerts(); self.show_law_button(found)
        if not found["tell"]: return law_updates.mark_seen(app_runtime.data_dir(), company, found)
        law_updates.mark_seen(app_runtime.data_dir(), company, found)
        arabic = self.language.get() == "ar"; text = lambda en, ar: ar if arabic else en
        title = text("Law Update", "تحديث القوانين"); name = lambda item: "- " + (display_date(item["date"]) + "  " if item["date"] else "") + item["title_ar" if arabic else "title"]
        parts = []
        if found["missing"]: parts.append(text("In force, NOT in your payroll settings:", "نافذ وغير موجود في إعدادات الرواتب:") + "\n" + "\n".join(map(name, found["missing"])))
        if found["new"]: parts.append(text("New:", "جديد:") + "\n" + "\n".join(map(name, found["new"])))
        if found["transport"]: parts.append(text(f"Transport of {found['transport']}: enter the average price of gasoline (Law Update > Transport of the month).",
                                                 f"بدل نقل {found['transport']}: أدخل متوسط سعر البنزين (تحديث القوانين > بدل نقل الشهر)."))
        if found["missing"] and (self.current_user or {}).get("role") == "admin":
            question = text("Put these figures in the payroll settings now? Payrolls already saved do not change.", "إضافة هذه الأرقام إلى إعدادات الرواتب الآن؟ الرواتب المحفوظة لا تتغيّر.")
            if messagebox.askyesno(title, "\n\n".join([*parts, question])): self.apply_missing_laws(found["missing"])
        elif messagebox.askyesno(title, "\n\n".join([*parts, text("Open Law Update?", "فتح تحديث القوانين؟")])): self.open_rule_updates()

    def apply_missing_laws(self, items):
        import law_updates
        try:
            for item in items:  # from the oldest, each one on the periods the law before it left
                for period in law_updates.periods_with(item, self.client.payroll_settings_list()): self.client.save_payroll_settings(period)
        except (ValueError, RuntimeError, OSError) as exc: messagebox.showerror("Law Update", str(exc))
        self.law_applied()

    def law_applied(self):
        """The payroll page uses the new figures at once (the daily transport was kept until the program was closed)."""
        self.__dict__.pop("_transport_rate_cache", None); self.show_law_button()
        if "payroll_setting_vars" in self.__dict__: self.load_payroll_settings()

    LAW_STATES = {"announced": ("Announced - not in force", "مُعلن - غير نافذ"), "info": ("In force - nothing to set", "نافذ - لا شيء للضبط"),
                  "applied": ("In force - in your settings", "نافذ - موجود في إعداداتك"), "missing": ("In force - NOT in your settings", "نافذ - غير موجود في إعداداتك")}

    def _law_list(self, window, body, language, admin, payroll):
        """2.9.153: the laws with their dates, compared with the Tax & NSSF periods of the company; refreshed online on demand."""
        import app_runtime, law_updates, webbrowser
        from database_common import display_date
        arabic = language == "ar"; text = lambda en, ar: ar if arabic else en
        box = tk.Frame(body, bg="white", highlightbackground="#D7DEE8", highlightthickness=1, padx=12, pady=10); box.pack(fill="x", pady=(0, 10))
        bar = tk.Frame(box, bg="white"); bar.pack(fill="x")
        shown = tk.Label(box, bg="white", fg="#506477", anchor="w"); shown.pack(fill="x", pady=(4, 4))
        tree = ttk.Treeview(box, columns=("date", "area", "title", "state"), show="headings", height=10, selectmode="browse")
        for key, label, width in (("date", text("From", "من تاريخ"), 100), ("area", text("Subject", "الموضوع"), 100), ("title", text("Law", "القانون"), 430),
                                  ("state", text("Status", "الحالة"), 230)):
            tree.heading(key, text=label, anchor="w"); tree.column(key, width=width, anchor="w", stretch=key == "title")
        tree.tag_configure("announced", foreground="#8a6300"); tree.tag_configure("missing", foreground="#a32020"); tree.tag_configure("applied", foreground="#287547")
        due = tk.Label(box, bg="white", fg="#B42318", anchor="w", font=("Segoe UI", 10, "bold"), wraplength=850, justify="left")  # 2.9.166: why the button is red
        tree.pack(fill="x")
        detail = tk.Label(box, bg="white", fg=NAVY, justify="left", anchor="w", wraplength=850, font=("Segoe UI", 10)); detail.pack(fill="x", pady=(8, 0))
        data = {"items": [], "periods": [], "new": []}
        def chosen(): return next((item for item in data["items"] if item["id"] == (tree.selection() or ("",))[0]), None)
        def explain(_event=None):
            item = chosen()
            if not item: return
            detail.config(text=item["text_ar" if arabic else "text"] + "\n" + text("Source: ", "المصدر: ") + item["source"])
            apply_button.config(state="normal" if admin and law_updates.state(item, data["periods"]) == "missing" else "disabled")
        def fill(items, checked, new=()):
            if payroll:
                try: data["periods"] = self.client.payroll_settings_list()
                except (RuntimeError, OSError): data["periods"] = []
            data["items"] = sorted((item for item in items if item["area"] in self.LAW_AREAS), key=lambda item: item["date"] or "9999", reverse=True); tree.delete(*tree.get_children())
            for item in data["items"]:
                state = law_updates.state(item, data["periods"]) if payroll or not item["values"] else "info"
                name = (text("NEW - ", "جديد - ") if item["id"] in new else "") + item["title_ar" if arabic else "title"]
                tree.insert("", "end", iid=item["id"], tags=(state,), values=(display_date(item["date"]) if item["date"] else text("No date", "بلا تاريخ"),
                            text(item["area"], {"NSSF": "الضمان", "Salary tax": "ضريبة الرواتب", "VAT": "TVA", "Tax": "ضرائب", "Payroll": "الرواتب"}[item["area"]]), name,
                                self.LAW_STATES[state][1 if arabic else 0]))
            shown.config(text=text("List checked on ", "تاريخ مراجعة اللائحة: ") + display_date(checked))
            month = law_updates.transport_due(data["items"], data["periods"], datetime.now().strftime("%Y-%m-%d")) if payroll else ""
            due.config(text=text(f"The daily transport of {month} is not entered: press Transport of the month and type the average price of gasoline.",
                                 f"بدل النقل اليومي لشهر {month} غير مُدخل: اضغط بدل نقل الشهر واكتب متوسط سعر البنزين.") if month else "")
            if month: due.pack(fill="x", pady=(0, 4), before=tree)
            else: due.pack_forget()
            if data["items"]: tree.selection_set(data["items"][0]["id"]); explain()
        def online():
            check.config(state="disabled"); shown.config(text=text("Checking...", "جارٍ البحث...")); answer = {}
            import threading
            def work():
                try: answer["result"] = law_updates.refresh(app_runtime.data_dir())
                except (OSError, ValueError) as exc: answer["error"] = str(exc)
            thread = threading.Thread(target=work, name="law-update", daemon=True); thread.start()
            def poll():
                if not window.winfo_exists(): return
                if thread.is_alive(): window.after(100, poll); return
                check.config(state="normal")
                if "error" in answer:
                    shown.config(text=text("The list online could not be read. The list of the program is shown.", "تعذّرت قراءة اللائحة عبر الإنترنت. تظهر لائحة البرنامج.")); return
                fill(*answer["result"]); count = len(answer["result"][2])
                shown.config(text=shown.cget("text") + "   |   " + (text(f"{count} new", f"{count} جديد") if count else text("Nothing new", "لا جديد")))
            window.after(100, poll)
        def transport():
            """2.9.154, Decree 4021: the price of the tin of a month gives its daily transport."""
            from tkinter import simpledialog
            title = text("Transport of the month", "بدل نقل الشهر")
            month = simpledialog.askstring(title, text("Month (MM-YYYY)", "الشهر (MM-YYYY)"), parent=window)
            price = month and simpledialog.askstring(title, text("Average price of the 20-litre tin of gasoline 95 in LBP (Ministry of Energy)",
                                                                 "متوسط سعر صفيحة البنزين 95 (20 ليتراً) بالليرة (وزارة الطاقة)"), parent=window)
            if not price: return
            try: item = law_updates.transport_of_month(month, price)
            except ValueError as exc: return messagebox.showerror(title, str(exc), parent=window)
            apply(item)
        def apply(item=None):
            item = item or chosen()
            if not item: return
            lines = "\n".join(f"{key.replace('_', ' ')}: {float(value):,.4g}" if key.endswith("_rate") else f"{key.replace('_', ' ')}: {float(value):,.0f}" for key, value in item["values"].items())
            if not messagebox.askyesno(text("Law Update", "تحديث القوانين"), text(f"Add a Tax & NSSF period from {display_date(item['date'])}?\n\n{lines}\n\nPayrolls already saved do not change.",
                    f"إضافة فترة ضريبة وضمان من {display_date(item['date'])}؟\n\n{lines}\n\nالرواتب المحفوظة لا تتغيّر."), parent=window): return
            try:
                for period in law_updates.periods_with(item, data["periods"]): self.client.save_payroll_settings(period)
            except (ValueError, RuntimeError, OSError) as exc: messagebox.showerror(text("Law Update", "تحديث القوانين"), str(exc), parent=window); return
            self.law_applied(); fill(data["items"], law_updates.current(app_runtime.data_dir())[1])
        def source():
            item = chosen()
            if item: webbrowser.open(item["url"])
        check = tk.Button(bar, text=text("Check for new laws", "البحث عن قوانين جديدة"), command=online)
        apply_button = tk.Button(bar, text=text("Add to my payroll settings", "إضافة إلى إعدادات الرواتب"), command=apply, state="disabled")
        monthly = tk.Button(bar, text=text("Transport of the month...", "بدل نقل الشهر..."), command=transport, state="normal" if admin else "disabled")
        for button in (check, apply_button, monthly, tk.Button(bar, text=text("Open the source", "فتح المصدر"), command=source)):
            button.config(bg=GOLD if button is check else NAVY, fg=NAVY if button is check else "white", border=0, padx=14, pady=7, font=("Segoe UI", 9, "bold"))
            button.pack(side="left", padx=(0, 8))
        flow_toolbars(bar); tree.bind("<<TreeviewSelect>>", explain); fill(*law_updates.current(app_runtime.data_dir()))
        law_updates.mark_opened(app_runtime.data_dir(), (getattr(self, "current_company", None) or {}).get("id", ""))  # 2.9.169: read
        if hasattr(self, "law_button"): self.show_law_button()
        window._law = {"tree": tree, "fill": fill, "apply": apply, "apply_button": apply_button, "detail": detail, "online": online, "shown": shown}

    def build_accounts(self):
        # Separate browsing from account creation; existing save, lookup and maintenance callbacks are retained.
        nested=ttk.Notebook(self.accounts_tab); nested.pack(fill="both",expand=True,padx=8,pady=6)
        self.accounts_notebook=nested
        listing=tk.Frame(nested,bg=LIGHT); create=tk.Frame(nested,bg=LIGHT); used=tk.Frame(nested,bg=LIGHT)
        nested.add(listing,text="Chart of Accounts"); nested.add(create,text="Create Account")
        nested.add(used,text=tr(self.language.get(),"Accounts used by company"))
        self.accounts_list_page=listing
        self.account_search=tk.StringVar()
        controls=tk.Frame(listing,bg=LIGHT); controls.pack(fill="x",padx=10,pady=(8,4))
        tk.Label(controls,text="Search accounts",bg=LIGHT,fg=NAVY).pack(side="left",padx=(0,4))
        search_box=tk.Entry(controls,textvariable=self.account_search,width=26)
        search_box.pack(side="left",padx=(0,8)); search_box.bind("<KeyRelease>",lambda _e:self.filter_accounts())
        tk.Button(controls,text="Edit Selected Account",command=self.edit_selected_account,bg=GOLD,fg=NAVY,border=0,padx=12,pady=6,font=("Segoe UI",9,"bold")).pack(side="left",padx=3)
        self.account_tool_buttons(controls)
        if (self.current_user or {}).get("role")=="admin": self.action_button(controls,"Import from Excel",self.import_chart_from_excel).pack(side="left",padx=3)
        self.action_button(controls,tr(self.language.get(),"refresh"),self.load_accounts).pack(side="right")
        flow_toolbars(controls)
        self.accounts_tree=self.table(listing,[
            ("code","Account",110),("parent","Parent",90),("english","English",270),
            ("french","French",240),("arabic","Arabic",240),("type","Type",100)])
        self.accounts_tree.bind("<Double-1>",lambda _event:self.edit_selected_account())
        self.accounts_tree.bind("<Return>",lambda _event:self.edit_selected_account())
        self.accounts_tree.bind("<Delete>",lambda _event:self.delete_selected_accounts())

        used_controls=tk.Frame(used,bg=LIGHT); used_controls.pack(fill="x",padx=10,pady=(8,4))
        self.action_button(used_controls,tr(self.language.get(),"refresh"),self.load_used_accounts).pack(side="right")
        self.account_usage_tree=self.table(used,[
            ("code","Account",110),("name","Name",280),("type","Type",100),
            ("lines",tr(self.language.get(),"Journal lines"),105),("references",tr(self.language.get(),"References"),260),
            ("party","Customer / Supplier",220)])
        flow_toolbars(used_controls)

        self.new_account_code=tk.StringVar(); self.new_account_name=tk.StringVar(); self.new_account_parent=tk.StringVar(); self.new_account_type=tk.StringVar(value="expense")
        form=tk.LabelFrame(create,text="New account",bg=LIGHT,padx=12,pady=10); form.pack(fill="x",padx=12,pady=10)
        form.grid_columnconfigure(1,weight=1)
        self.new_account_code_entry=tk.Entry(form,textvariable=self.new_account_code,width=18)
        self.new_account_code_entry.bind("<FocusOut>",self.preview_new_account_number); self.new_account_code_entry.bind("<Return>",self.preview_new_account_number)
        tk.Label(form,text="9-digit Account Code (enter a 4-digit prefix to auto-generate)",bg=LIGHT,font=("Segoe UI",9,"bold"),fg=NAVY).grid(row=0,column=0,sticky="w",padx=5,pady=5)
        self.new_account_code_entry.grid(row=0,column=1,sticky="w",padx=5,pady=5)
        tk.Label(form,text="Account name",bg=LIGHT).grid(row=1,column=0,sticky="w",padx=5,pady=5)
        tk.Entry(form,textvariable=self.new_account_name,width=42).grid(row=1,column=1,sticky="ew",padx=5,pady=5)
        tk.Label(form,text="Parent account",bg=LIGHT).grid(row=2,column=0,sticky="w",padx=5,pady=5)
        tk.Entry(form,textvariable=self.new_account_parent,width=18).grid(row=2,column=1,sticky="w",padx=5,pady=5)
        tk.Label(form,text="Account type",bg=LIGHT).grid(row=3,column=0,sticky="w",padx=5,pady=5)
        ttk.Combobox(form,textvariable=self.new_account_type,values=["asset","liability","equity","income","expense"],state="readonly",width=14).grid(row=3,column=1,sticky="w",padx=5,pady=5)
        self.action_button(form,"Create Account",self.save_new_account).grid(row=4,column=1,sticky="w",padx=5,pady=(8,3))
        self.load_accounts()
        nested.bind("<<NotebookTabChanged>>",lambda _e:self.load_used_accounts() if nested.select()==str(used) else None,add="+")
        import desktop_design
        desktop_design.tab_bar(nested,min_tabs=3)

    def import_chart_from_excel(self):
        """2.9.116: add accounts (and their Arabic / French names) from an Excel file with the columns of this table."""
        from tkinter import filedialog
        import chart_templates
        path=filedialog.askopenfilename(title="Chart of accounts from Excel",filetypes=[("Excel","*.xlsx *.xlsm"),("All files","*.*")])
        if not path: return
        try: items=chart_templates.read_excel(path)
        except (ValueError,OSError,KeyError) as exc: return messagebox.showerror("Import Chart of Accounts",str(exc))
        if not messagebox.askyesno("Import Chart of Accounts",f"{len(items)} account(s) found. New accounts are added and the names of existing ones "
                                   "are filled in; nothing is deleted. Continue?"): return
        try: result=self.client.import_accounts(items)
        except (RuntimeError,ValueError,OSError) as exc: return messagebox.showerror("Import Chart of Accounts",str(exc))
        self._account_cache=None; self.load_accounts()
        text=f"{result['added']} added, {result['updated']} updated."
        if result["skipped"]: text+=f"\n\n{len(result['skipped'])} not imported:\n"+"\n".join(result["skipped"][:15])
        messagebox.showinfo("Import Chart of Accounts",text)

    def save_new_account(self):
        try: account=self.client.save_account({"code":self.new_account_code.get(),"name_en":self.new_account_name.get(),"parent_code":self.new_account_parent.get(),"type":self.new_account_type.get()})
        except Exception as exc: return messagebox.showerror("Chart of Accounts",str(exc))
        self._account_cache=None
        if hasattr(self,"_all_accounts"): self._all_accounts[account["code"]]=account["name_en"]
        self.new_account_code.set(""); self.new_account_name.set(""); self.new_account_parent.set("")
        self.account_search.set(""); self.load_accounts()
        self.accounts_notebook.select(self.accounts_list_page)
        for iid in self.accounts_tree.get_children():
            if str(self.accounts_tree.item(iid,"values")[0])==str(account["code"]):
                self.accounts_tree.selection_set(iid); self.accounts_tree.see(iid); break
        messagebox.showinfo("Chart of Accounts",f'Account {account["code"]} created successfully')

    def preview_new_account_number(self,_event=None):
        prefix=self.new_account_code.get().strip()
        if len(prefix)!=4 or not prefix.isdigit(): return
        try: number=self.client.next_account_number(prefix)
        except Exception as exc: return messagebox.showwarning("Chart of Accounts",str(exc))
        self.new_account_parent.set(prefix); self.new_account_code.set(number)

    def load_selected_account_name(self):
        selected=self.accounts_tree.selection()
        if not selected: return
        values=self.accounts_tree.item(selected[0],"values"); self.new_account_code.set(values[0]); self.new_account_name.set(values[2])

    def edit_selected_account(self):
        """Edit the selected account in its own window: names (English / French / Arabic) and type, then Save."""
        selected=self.accounts_tree.selection()
        if not selected: return messagebox.showwarning("Chart of Accounts","Select an account first (click it), then Edit")
        values=self.accounts_tree.item(selected[0],"values"); code=str(values[0])
        window=tk.Toplevel(self); window.title(f"Edit account {code}"); window.configure(bg=LIGHT); window.transient(self); window.grab_set()
        fields={"name_en":tk.StringVar(value=values[2]),"name_fr":tk.StringVar(value=values[3]),"name_ar":tk.StringVar(value=values[4]),"type":tk.StringVar(value=values[5])}
        tk.Label(window,text=f"Account {code}"+(f"   (parent {values[1]})" if values[1] else ""),bg=LIGHT,fg=NAVY,font=("Segoe UI",11,"bold")).grid(row=0,
                column=0,columnspan=2,padx=14,pady=(12,6),sticky="w")
        for row,(key,label) in enumerate((("name_en","English name"),("name_fr","French name"),("name_ar","Arabic name | الاسم بالعربية")),1):
            tk.Label(window,text=label,bg=LIGHT).grid(row=row,column=0,padx=14,pady=5,sticky="w")
            entry=tk.Entry(window,textvariable=fields[key],width=44,justify="right" if key=="name_ar" else "left"); entry.grid(row=row,column=1,padx=14,pady=5)
            if key=="name_en": entry.focus_set(); entry.select_range(0,"end")
        tk.Label(window,text="Type",bg=LIGHT).grid(row=4,column=0,padx=14,pady=5,sticky="w")
        ttk.Combobox(window,textvariable=fields["type"],values=["asset","liability","equity","income","expense"],state="readonly",width=14).grid(row=4,column=1,padx=14,pady=5,sticky="w")
        def save(_event=None):
            try: self.client.update_account(code,{key:var.get().strip() for key,var in fields.items()})
            except Exception as exc: return messagebox.showerror("Chart of Accounts",str(exc),parent=window)
            window.destroy(); self._account_cache=None; self.load_accounts()
            reports_changed(self)  # 2.9.154: a new type moves the account between the Profit & Loss and the balance sheet
            for iid in self.accounts_tree.get_children():
                if str(self.accounts_tree.item(iid,"values")[0])==code: self.accounts_tree.selection_set(iid); self.accounts_tree.see(iid); break
            messagebox.showinfo("Chart of Accounts",f"Account {code} saved")
        buttons=tk.Frame(window,bg=LIGHT); buttons.grid(row=5,column=0,columnspan=2,pady=12)
        tk.Button(buttons,text="Save",command=save,bg=GOLD,fg=NAVY,border=0,padx=24,pady=7,font=("Segoe UI",10,"bold")).pack(side="left",padx=5)
        tk.Button(buttons,text="Cancel",command=window.destroy,bg=NAVY,fg="white",border=0,padx=18,pady=7).pack(side="left",padx=5)
        window.bind("<Return>",save); window.bind("<Escape>",lambda _e: window.destroy())
        return window

    def rename_selected_account(self):
        selected=self.accounts_tree.selection()
        if not selected: return messagebox.showwarning("Chart of Accounts","Select an account first")
        code=str(self.accounts_tree.item(selected[0],"values")[0]); name=self.new_account_name.get().strip()
        try: self.client.rename_account(code,name)
        except Exception as exc: return messagebox.showerror("Chart of Accounts",str(exc))
        self.load_accounts(); reports_changed(self); messagebox.showinfo("Chart of Accounts",f"Account {code} name updated")

    def load_accounts(self):
        try:
            rows=self.client.accounts()
        except Exception as exc:
            return messagebox.showerror("Error",str(exc))
        self._account_rows=rows
        self._all_accounts={str(row["code"]):row["name_en"] for row in rows}
        self.filter_accounts()

    def load_used_accounts(self):
        """Show accounts with actual ledger lines or references in this company's records."""
        try: rows=self.client.account_usage()
        except Exception as exc: return messagebox.showerror("Chart of Accounts",str(exc))
        self._used_account_rows=[row for row in rows if row.get("lines") or row.get("references") or row.get("party")]
        self.populate_used_accounts()

    def populate_used_accounts(self):
        """Render the current account-usage snapshot; the shared table search filters all columns."""
        rows=getattr(self,"_used_account_rows",())
        self.account_usage_tree.delete(*self.account_usage_tree.get_children())
        for row in rows:
            references=", ".join(row.get("references") or ())
            values=(row.get("code",""),row.get("name",""),row.get("type",""),row.get("lines",0),references,row.get("party") or "")
            self.account_usage_tree.insert("","end",values=values)

    def filter_accounts(self):
        """Filter the loaded chart locally; typing in search does not issue another API request."""
        rows=getattr(self,"_account_rows",())
        query=getattr(self,"account_search",None)
        query=query.get().strip().casefold() if query is not None else ""
        self.accounts_tree.delete(*self.accounts_tree.get_children())
        for row in rows:
            values=(row["code"],row.get("parent_code") or "",row["name_en"],row.get("name_fr") or "",row.get("name_ar") or "",row["type"])
            if query and not any(query in str(value).casefold() for value in values): continue
            self.accounts_tree.insert("","end",values=values)

    def build_settings(self):
        rules_bar=tk.Frame(self.settings_tab,bg=LIGHT); rules_bar.pack(fill="x",padx=10,pady=(6,0))
        self.action_button(rules_bar,"Law Update",self.open_rule_updates).pack(side="left")
        nested=ttk.Notebook(self.settings_tab); self.settings_notebook=nested; nested.pack(fill="both",expand=True,padx=10,pady=10)
        users=tk.Frame(nested,bg=LIGHT); backups=tk.Frame(nested,bg=LIGHT); rates=tk.Frame(nested,bg=LIGHT); branches=tk.Frame(nested,bg=LIGHT); general=tk.Frame(nested,bg=LIGHT)
        self.settings_rates_page=rates
        is_admin=(self.current_user or {}).get("role")=="admin"
        if is_admin: nested.add(users,text="Users & Permissions")
        is_viewer=(self.current_user or {}).get("role")=="viewer"
        if not is_viewer: nested.add(backups,text="Backup & Restore" if is_admin else "My Backups")
        nested.add(rates,text="Exchange Rates"); nested.add(branches,text="Branches"); nested.add(general,text="General Settings"); self.build_dimensions_pages(nested)
        setup_page=tk.Frame(nested,bg=LIGHT); nested.add(setup_page,text="Accounting Settings"); self.build_accounting_setup_page(setup_page)  # 2.9.81
        if is_admin:  # 2.9.84: who added, changed, posted or deleted what, and when
            audit_page=tk.Frame(nested,bg=LIGHT); nested.add(audit_page,text="Audit Trail"); self.build_audit_trail_page(audit_page)
            renumber_page=tk.Frame(nested,bg=LIGHT); self.numbering_settings_page=renumber_page; nested.insert(0,renumber_page,text="Numbering"); self.build_renumber_page(renumber_page)  # 2.9.115
        if is_admin: self.build_users_page(users)
        if not is_viewer:
            backup_controls=tk.Frame(backups,bg=LIGHT); backup_controls.pack(fill="x",padx=10,pady=10)
            self.backup_scope=tk.Label(backups,text="",bg=LIGHT,fg=NAVY,font=("Segoe UI",10,"bold"),anchor="w"); self.backup_scope.pack(fill="x",padx=14,before=backup_controls)
            tk.Button(backup_controls,text="Create Backup Now",command=self.create_backup,bg=GOLD,fg=NAVY,border=0,padx=15,pady=7,font=("Segoe UI",9,"bold")).pack(side="left",padx=4)
            self.action_button(backup_controls,"Save Backup As... (USB / Drive)",self.save_backup_as).pack(side="left",padx=4)
            self.action_button(backup_controls,"Open Backup Folder",self.open_backup_folder).pack(side="left",padx=4)
            self.action_button(backup_controls,"Open Log Folder",self.open_log_folder).pack(side="left",padx=4)
            self.action_button(backup_controls,"Network Check",self.network_check).pack(side="left",padx=4)  # 2.9.98
            if is_admin: tk.Button(backup_controls,text="Restore Selected",command=self.restore_selected_backup,bg="#8B1E1E",fg="white",border=0,padx=15,pady=7).pack(side="left",padx=4)
            flow_toolbars(backup_controls)
            if is_admin:
                lock_bar=tk.LabelFrame(backups,text="Close the books (period lock)",bg=LIGHT,padx=8,pady=6); lock_bar.pack(fill="x",padx=10,pady=(0,6))
                self.books_lock_date=tk.StringVar()
                tk.Label(lock_bar,text="Lock up to (DD-MM-YYYY)",bg=LIGHT).pack(side="left",padx=(2,4))
                self.date_entry(lock_bar,self.books_lock_date,12).pack(side="left",padx=4)
                tk.Button(lock_bar,text="Lock",command=self.lock_books,bg=GOLD,fg=NAVY,border=0,padx=14,pady=5,font=("Segoe UI",9,"bold")).pack(side="left",padx=4)
                self.action_button(lock_bar,"Unlock",self.unlock_books).pack(side="left",padx=4)
                self.books_lock_label=tk.Label(lock_bar,text="",bg=LIGHT,fg=NAVY,font=("Segoe UI",9,"bold")); self.books_lock_label.pack(side="left",padx=12)
                flow_toolbars(lock_bar)
            if is_admin: self.build_second_copy_box(backups)
            tk.Label(backups,text=(
                "An automatic backup of this company and year is made every day when you open it (the newest 30 automatic copies are "
                "kept; manual and safety copies are never deleted). Keep a copy outside the computer too: Save Backup As... (USB / "
                "Drive)."
            ),
                    bg=LIGHT,fg="#5f6b76",wraplength=1050,justify="left").pack(fill="x",padx=14)
            self.backups_tree=self.table(backups,[("name","Backup File",400),("kind","Type",100),("checked","Checked",90),("size","Size",100),("modified","Created",170)])
        rate_controls=tk.Frame(rates,bg=LIGHT); rate_controls.pack(fill="x",padx=10,pady=10)
        self.rate_date=tk.StringVar(value=datetime.now().strftime("%d-%m-%Y")); self.rate_date_to=tk.StringVar(value=datetime.now().strftime("%d-%m-%Y")); \
            self.rate_from=tk.StringVar(value="USD"); self.rate_to=tk.StringVar(value="LBP"); self.rate_value=tk.StringVar(value="1")
        tk.Label(rate_controls,text="Date From",bg=LIGHT).pack(side="left"); self.date_entry(rate_controls,self.rate_date,12).pack(side="left",padx=4)
        tk.Label(rate_controls,text="Date To",bg=LIGHT).pack(side="left"); self.date_entry(rate_controls,self.rate_date_to,12).pack(side="left",padx=4)
        self.rate_from_box=ttk.Combobox(rate_controls,textvariable=self.rate_from,values=self.currency_codes,state="readonly",width=7); self.rate_from_box.pack(side="left",padx=4)
        tk.Label(rate_controls,text="to",bg=LIGHT).pack(side="left")
        self.rate_to_box=ttk.Combobox(rate_controls,textvariable=self.rate_to,values=self.currency_codes,state="readonly",width=7); self.rate_to_box.pack(side="left",padx=4)
        tk.Entry(rate_controls,textvariable=self.rate_value,width=14).pack(side="left",padx=4)
        self.action_button(rate_controls,"Add Daily Rate",self.save_exchange_rate).pack(side="left",padx=5)
        self.action_button(rate_controls,tr(self.language.get(),'refresh'),lambda:self._load_settings_rates(force=True)).pack(side='left',padx=5)
        self.action_button(rate_controls,"Remove Typed Rate",self.delete_manual_rates).pack(side="left",padx=5)  # 2.9.170: the online rate is used again
        self.action_button(rate_controls,"Restore EUR Rates 2024-Today",self.restore_euro_rates).pack(side="left",padx=5)
        self.action_button(rate_controls,"Restore ALL Currencies 2024-Today",self.restore_all_rates).pack(side="left",padx=5)
        flow_toolbars(rate_controls)
        currency_controls=tk.Frame(rates,bg=LIGHT); currency_controls.pack(fill="x",padx=12,pady=(0,6))
        self.new_currency_code=tk.StringVar(); self.new_currency_name=tk.StringVar()
        tk.Label(currency_controls,text="Create currency",bg=LIGHT,font=("Segoe UI",9,"bold")).pack(side="left",padx=(0,6))
        tk.Entry(currency_controls,textvariable=self.new_currency_code,width=7).pack(side="left")
        tk.Label(currency_controls,text="Code (3 letters)",bg=LIGHT).pack(side="left",padx=(3,12))
        tk.Entry(currency_controls,textvariable=self.new_currency_name,width=22).pack(side="left")
        tk.Label(currency_controls,text="Name",bg=LIGHT).pack(side="left",padx=(3,8))
        self.action_button(currency_controls,"Add Currency",self.create_currency).pack(side="left",padx=4)
        tk.Label(currency_controls,text="Set a rate before using it in another currency's report.",bg=LIGHT,fg="#5f6b76").pack(side="left",padx=8)
        flow_toolbars(currency_controls)
        self.rates_tree=self.table(rates,[("date","Date",110),("from","From",80),("to","To",80),("rate","Rate Used",120),
            ("online","Online (system)",120),("manual","Typed by Hand",120),("created","Saved",170)])
        self.rates_tree.bind("<Double-1>",lambda _event:self.edit_selected_exchange_rate())
        nested.bind('<<NotebookTabChanged>>',lambda _e:self._load_settings_rates(),add='+')
        branch_controls=tk.Frame(branches,bg=LIGHT); branch_controls.pack(fill="x",padx=10,pady=10)
        self.new_branch_name=tk.StringVar(); tk.Label(branch_controls,text="New Branch Name",bg=LIGHT).pack(side="left"); tk.Entry(branch_controls,
                textvariable=self.new_branch_name,width=32).pack(side="left",padx=6)
        self.action_button(branch_controls,"Save Branch",self.save_branch).pack(side="left",padx=4)
        flow_toolbars(branch_controls)
        self.branches_tree=self.table(branches,[("id","ID",80),("name","Branch Name",320),("active","Active",90)])
        self.base_currency=tk.StringVar(value="USD"); self.second_currency=tk.StringVar(value="LBP"); self.backup_hours=tk.StringVar(value="24")
        self.company_fields={key:tk.StringVar() for key in ("company_name","company_address","company_phone","company_mof","company_nssf","company_email","company_website","company_logo",
                                                            "company_name_ar","company_address_ar","company_trade_name","company_cr_number","company_cr_place")}
        tk.Label(general,text="Main Currency 1 (base)",bg=LIGHT).grid(row=0,column=0,padx=14,pady=(14,4),sticky="w")
        self.base_currency_box=ttk.Combobox(general,textvariable=self.base_currency,values=self.currency_codes,state="readonly",
                width=15); self.base_currency_box.grid(row=0,column=1,padx=14,pady=(14,4),sticky="w")
        # 2.9.71: the second main currency (USD + LBP, EUR + USD, AED + USD ...): the default of new documents and of the report columns
        tk.Label(general,text="Main Currency 2",bg=LIGHT).grid(row=1,column=0,padx=14,pady=4,sticky="w")
        self.second_currency_box=ttk.Combobox(general,textvariable=self.second_currency,values=self.currency_codes,state="readonly",
                width=15); self.second_currency_box.grid(row=1,column=1,padx=14,pady=4,sticky="w")

        for row,(key,label) in enumerate((("company_name","Company Name"),("company_address","Address"),("company_phone","Phone"),("company_mof",
                "MOF / VAT Number"),("company_nssf","NSSF Employer Number"),("company_email","Email"),("company_website","Website"),("company_logo",
                "Logo File Path")),2):
            tk.Label(general,text=label,bg=LIGHT).grid(row=row,column=0,padx=14,pady=7,sticky="w")
            tk.Entry(general,textvariable=self.company_fields[key],width=42).grid(row=row,column=1,padx=14,pady=7,sticky="w")
        # 2.9.108: Arabic name / address and the commercial register, written on the NSSF and MOF forms
        for row,(key,label) in enumerate((("company_name_ar","إسم الشركة (عربي)"),("company_address_ar","العنوان (عربي)"),
                ("company_trade_name","الشهرة التجارية"),("company_cr_number","رقم السجل التجاري"),("company_cr_place","مكان السجل التجاري")),2):
            tk.Label(general,text=label,bg=LIGHT).grid(row=row,column=2,padx=(24,6),pady=7,sticky="w")
            tk.Entry(general,textvariable=self.company_fields[key],width=34,justify="right").grid(row=row,column=3,padx=6,pady=7,sticky="w")
        self.company_vat_registered=tk.StringVar(value="Yes"); self.company_vat_date=tk.StringVar()
        tk.Label(general,text="Registered in VAT",bg=LIGHT).grid(row=10,column=0,padx=14,pady=7,sticky="w")
        ttk.Combobox(general,textvariable=self.company_vat_registered,values=["Yes","No"],state="readonly",width=15).grid(row=10,column=1,padx=14,pady=7,sticky="w")
        tk.Label(general,text="VAT Registration Date",bg=LIGHT).grid(row=11,column=0,padx=14,pady=7,sticky="w")
        self.date_entry(general,self.company_vat_date,42).grid(row=11,column=1,padx=14,pady=7,sticky="w")
        # 2.9.72: the VAT of this company - standard rate and the two currencies of its VAT return
        self.company_vat_rate=tk.StringVar(value="11"); self.company_vat_currency=tk.StringVar(value="LBP"); self.company_vat_second=tk.StringVar(value="USD")
        tk.Label(general,text="VAT Rate %",bg=LIGHT).grid(row=10,column=2,padx=(24,6),pady=7,sticky="w")
        tk.Entry(general,textvariable=self.company_vat_rate,width=8).grid(row=10,column=3,padx=6,pady=7,sticky="w")
        tk.Label(general,text="VAT Return Currency 1 / 2",bg=LIGHT).grid(row=11,column=2,padx=(24,6),pady=7,sticky="w")
        vat_boxes=tk.Frame(general,bg=LIGHT); vat_boxes.grid(row=11,column=3,padx=6,pady=7,sticky="w")
        self.vat_currency_box=ttk.Combobox(vat_boxes,textvariable=self.company_vat_currency,values=self.currency_codes,state="readonly",width=7); self.vat_currency_box.pack(side="left")
        self.vat_second_box=ttk.Combobox(vat_boxes,textvariable=self.company_vat_second,values=self.currency_codes,state="readonly",width=7); self.vat_second_box.pack(side="left",padx=(6,0))
        self.show_tax_tick=tk.BooleanVar(master=self,value=True)  # 2.9.113
        tk.Checkbutton(general,text="Show the tick \"Not deductible for income tax\"",variable=self.show_tax_tick,
                       bg=LIGHT).grid(row=12,column=2,columnspan=2,padx=14,pady=7,sticky="w")
        self.enable_exempt_income=tk.BooleanVar(master=self,value=False)  # 2.9.113
        tk.Checkbutton(general,text="Sales: income not subject to income tax (already taxed / exempt by law, with the legal reason)",
                       variable=self.enable_exempt_income,bg=LIGHT).grid(row=14,column=1,columnspan=3,padx=14,pady=7,sticky="w")
        self.action_button(general,"Save Settings",self.save_general_settings).grid(row=12,column=0,columnspan=2,pady=14)
        import desktop_layout  # 2.9.60: menu style, kept on this computer
        tk.Label(general,text="Screen layout (this computer)",bg=LIGHT,font=("Segoe UI",9,"bold")).grid(row=13,column=0,padx=14,pady=7,sticky="w")
        self.layout_side_menu=tk.BooleanVar(master=self,value=desktop_layout.side_menu_on())
        tk.Checkbutton(general,text="Menu on the left, in groups (untick for the buttons above the pages)",variable=self.layout_side_menu,
                       command=self.change_menu_layout,bg=LIGHT).grid(row=13,column=1,padx=14,pady=7,sticky="w")
        self.load_settings_pages()

    def load_settings_pages(self):
        if not hasattr(self,"rates_tree"): return
        try:
            # Navigation reads saved rates; an online refresh remains an explicit action.
            settings=self.client.settings()
            self.refresh_books_lock()
            self.base_currency.set(settings.get("base_currency","USD")); self.second_currency.set(settings.get("second_currency",
                    "LBP")); self.backup_hours.set(settings.get("backup_interval_hours","24"))
            for box in (getattr(self,"base_currency_box",None),getattr(self,"second_currency_box",None)):
                if box is not None: box.configure(values=self.currency_codes)
            for key,var in self.company_fields.items(): var.set(settings.get(key,"Saber for Audit" if key=="company_name" else ""))
            if hasattr(self,"show_tax_tick"):  # 2.9.113
                import desktop_tax_flag; shown=str(settings.get("show_tax_tick","1") or "1")!="0"
                self.show_tax_tick.set(shown); desktop_tax_flag.set_visible(shown)
                self.exempt_income_enabled=str(settings.get("enable_exempt_income","0") or "0")=="1"
                self.enable_exempt_income.set(self.exempt_income_enabled)
                if hasattr(self,"sales_exempt_visibility"): self.sales_exempt_visibility()
            self.company_vat_registered.set(settings.get("company_vat_registered","Yes") or "Yes"); self.company_vat_date.set(settings.get("company_vat_date","") or "")
            if hasattr(self,"company_vat_rate"):
                self.company_vat_rate.set(settings.get("vat_rate") or "11"); self.company_vat_currency.set(settings.get("vat_currency") or "LBP"); \
                    self.company_vat_second.set(settings.get("vat_second_currency") or "USD")
                for box in (self.vat_currency_box,self.vat_second_box): box.configure(values=self.currency_codes)
        except Exception as exc: return messagebox.showerror("Settings",str(exc))
        self._load_settings_rates()
        try: branch_rows=self.client.branches()
        except Exception: branch_rows=[]
        self.branches_tree.delete(*self.branches_tree.get_children())
        for row in branch_rows: self.branches_tree.insert("","end",values=(row["id"],row["name"],"Yes" if row["active"] else "No"))
        backups=[]
        if hasattr(self,"backups_tree"):
            try: backups=self.client.backups()
            except Exception: backups=[]
            self.backups_tree.delete(*self.backups_tree.get_children())
        if (self.current_user or {}).get("role")=="admin":
            try: users=self.client.users()
            except Exception: users=[]
            self.users_tree.delete(*self.users_tree.get_children()); self.fill_users_tree(users)
        if hasattr(self,"backups_tree"):
            for row in backups: self.backups_tree.insert("","end",iid=row["name"],values=(row["name"],row.get("kind","backup"),row.get("checked","not checked"),
                    f'{row["size"]/1024/1024:,.2f} MB',row["modified"][:19].replace("T"," ")))
        if hasattr(self,"backup_scope"): self.backup_scope.config(text=f'Backups of {getattr(self,"current_company",{}).get("name","")} - fiscal year {getattr(self,"current_fiscal_year","")}')

    def _load_settings_rates(self, force=False):
        if not hasattr(self,'rates_tree'): return
        if not force and self.settings_notebook.select()!=str(self.settings_rates_page): return
        if force: self.client.clear_cache()
        key=(self.client.company_id,self.client.fiscal_year,getattr(self.client,'_cache_generation',None))
        if not force and getattr(self,'_settings_rates_key',None)==key: return
        try: rates=self.client.exchange_rates(cached=True)
        except Exception as exc: return messagebox.showerror('Exchange Rates',str(exc))
        self.rates_tree.delete(*self.rates_tree.get_children())
        for row in rates:
            self.rates_tree.insert('','end',values=(row['rate_date'],row['from_currency'],row['to_currency'],row['rate'],
                *('' if row.get(key) is None else row[key] for key in ('online','manual')),row['created_at'][:19]))
        self._settings_rates_key=key

    def save_branch(self):
        try: branch=self.client.save_branch(self.new_branch_name.get().strip())
        except Exception as exc: return messagebox.showerror("Branches",str(exc))
        self.new_branch_name.set(""); self.load_settings_pages(); messagebox.showinfo("Branches",f'Branch {branch["name"]} saved successfully')

    def change_menu_layout(self):
        import desktop_layout
        desktop_layout.save_layout_settings(side_menu=bool(self.layout_side_menu.get()))
        if messagebox.askyesno("Screen layout","Saved. Re-open the screens now to see the new menu?\n(Unsaved work on other screens would be lost.)"):
            self.after(50,self.main_screen)

    def create_backup(self):
        try: result=self.client.create_backup()
        except Exception as exc: return messagebox.showerror("Backup",str(exc))
        self.load_settings_pages()
        import backup_copy
        config=backup_copy.settings(); extra=""
        if config["folder"]: extra=f"\n\nSecond copy: FAILED - {config['last_error']}" if config["last_error"] else f"\n\nSecond copy saved in {config['folder']}"
        if hasattr(self,"refresh_second_copy_status"): self.refresh_second_copy_status()
        messagebox.showinfo("Backup",f'Backup created:\n{result["path"]}{extra}')

    def save_backup_as(self):
        selected=self.backups_tree.selection()
        if not selected:
            if not messagebox.askyesno("Save Backup As","No backup is selected. Create a new backup now and save a copy?"): return
            try: name=Path(self.client.create_backup()["path"]).name
            except Exception as exc: return messagebox.showerror("Backup",str(exc))
            self.load_settings_pages()
        else: name=selected[0]
        path=filedialog.asksaveasfilename(initialfile=name,defaultextension=".db",filetypes=[("Nanza backup","*.db")])
        if not path: return
        try: Path(path).write_bytes(self.client.download_backup(name)["content"])
        except Exception as exc: return messagebox.showerror("Save Backup As",str(exc))
        messagebox.showinfo("Save Backup As",f"Backup copied to:\n{path}")

    def open_backup_folder(self):
        try: folder=self.client.backup_folder(); Path(folder).mkdir(parents=True,exist_ok=True)
        except Exception as exc: return messagebox.showerror("Backups",str(exc))
        try:
            if os.name=="nt": os.startfile(folder)
            else: raise RuntimeError
        except Exception: messagebox.showinfo("Backups",f"Backup folder:\n{folder}")

    # ------------------------------------------------------------ 2.9.52: second copy (OneDrive / USB / network)
    def build_second_copy_box(self,parent):
        import backup_copy
        box=tk.LabelFrame(parent,text="Second copy of every backup (OneDrive / USB / network folder)",bg=LIGHT,padx=8,pady=6); box.pack(fill="x",padx=10,pady=(0,6))
        config=backup_copy.settings()
        self.second_copy_folder=tk.StringVar(value=config["folder"]); self.second_copy_keep=tk.StringVar(value=str(config["keep"]))
        tk.Label(box,text="Folder",bg=LIGHT).pack(side="left"); tk.Entry(box,textvariable=self.second_copy_folder,width=48).pack(side="left",padx=4)
        self.action_button(box,"Browse...",self.choose_second_copy_folder).pack(side="left",padx=2)
        self.action_button(box,"Use OneDrive",self.use_onedrive_for_backups).pack(side="left",padx=2)
        tk.Label(box,text="Keep",bg=LIGHT).pack(side="left",padx=(8,2)); tk.Entry(box,textvariable=self.second_copy_keep,width=4).pack(side="left")
        tk.Button(box,text="Save",command=self.save_second_copy,bg=GOLD,fg=NAVY,border=0,padx=12,pady=4,font=("Segoe UI",9,"bold")).pack(side="left",padx=6)
        self.second_copy_status=tk.Label(parent,text="",bg=LIGHT,fg=NAVY,anchor="w"); self.second_copy_status.pack(fill="x",padx=14,after=box)
        self.refresh_second_copy_status()

    def refresh_second_copy_status(self):
        import backup_copy
        config=backup_copy.settings(); label=getattr(self,"second_copy_status",None)
        if label is None or not label.winfo_exists(): return
        if not config["folder"]: text,color="No second copy: backups stay only on this computer. Choose OneDrive or a USB / network folder.","#8a5a00"
        elif config["last_error"]: text,color=f"Last copy FAILED: {config['last_error']}","#8B1E1E"
        elif config["last_ok"]: text,color=f"Last copy: {config['last_ok']}",NAVY
        else: text,color=f"Every new backup will also be copied to {config['folder']}",NAVY
        label.config(text=text,fg=color)

    def choose_second_copy_folder(self):
        folder=filedialog.askdirectory(title="Folder for the second copy of the backups")
        if folder: self.second_copy_folder.set(folder)

    def use_onedrive_for_backups(self):
        import backup_copy
        folder=backup_copy.suggested_folder()
        if not folder: return messagebox.showinfo("Backups","OneDrive was not found on this computer. Choose a USB or network folder with Browse...")
        self.second_copy_folder.set(folder)

    def save_second_copy(self):
        import backup_copy
        try: backup_copy.save_settings(self.second_copy_folder.get(),self.second_copy_keep.get())
        except ValueError as exc: return messagebox.showwarning("Backups",str(exc))
        if self.second_copy_folder.get().strip() and messagebox.askyesno("Backups","Saved. Make a backup now to check the second copy?"):
            self.create_backup()
        self.refresh_second_copy_status()

    def network_check(self):
        """2.9.98: how this PC reaches the data service: address, encryption, office certificate and answer time (10 requests),
        with the steps for an office network of 2-3 PCs."""
        import time, statistics, app_runtime, office_tls
        url = self.client.base_url; local = bool(app_runtime.LOCAL_URL) and url == str(app_runtime.LOCAL_URL).rstrip("/")
        times = []; error = ""
        for _ in range(10):
            started = time.perf_counter()
            try: self.client.request("GET", "/api/companies")  # not kept on this PC: every request goes to the data service
            except Exception as exc: error = str(exc); break
            times.append((time.perf_counter() - started) * 1000)
        lines = [f"Data service: {url}" + (" (the private service of this PC)" if local else "")]
        if not local:
            lines.append("Encryption: " + ("HTTPS - passwords and data are encrypted on the network" if url.startswith("https") else
                                          "NONE (http) - use the office certificate: run_server.py --make-certificate"))
            trusted = office_tls.trusted_certificate()
            lines.append("Office certificate on this PC: " + (str(trusted) if trusted else "not found (copy server-cert.pem as office-server-cert.pem into the Nanza data folder)"))
        if times:
            average = statistics.mean(times)
            verdict = "excellent" if average < 30 else "good" if average < 120 else "slow - check the cable / Wi-Fi of this PC and of the server"
            lines.append(f"Answer time: {min(times):.0f} / {average:.0f} / {max(times):.0f} ms (fastest / average / slowest of 10) - {verdict}")
        if error: lines.append(f"Could not reach the data service: {error}")
        lines += ["", "Office network (2-3 PCs):", "1. On the server PC: python run_server.py --make-certificate SERVER-NAME,SERVER-IP",
                  "2. Start it: run_server.py --host 0.0.0.0 --tls-cert server-cert.pem --tls-key server-key.pem",
                  "3. Copy server-cert.pem (never the key) to each PC's Nanza data folder as office-server-cert.pem",
                  "4. On each PC sign in with https://SERVER-NAME:8765, then press Network Check here."]
        (messagebox.showwarning if error else messagebox.showinfo)("Network Check", "\n".join(lines))

    def open_log_folder(self):
        """Error log of this computer (logs/nanza.log - saber.log on older installations - in the Nanza data folder) - send it when reporting a problem."""
        import app_runtime
        folder=app_runtime.data_dir()/"logs"; folder.mkdir(parents=True,exist_ok=True)
        try:
            if os.name=="nt": os.startfile(folder)
            else: raise RuntimeError
        except Exception: messagebox.showinfo("Log",f"Log folder:\n{folder}")

    def restore_selected_backup(self):
        selected=self.backups_tree.selection()
        if not selected: return messagebox.showwarning("Restore","Select one backup")
        if not messagebox.askyesno("Restore Database","Restore this backup? A safety backup of current data will be created first."): return
        try: self.client.restore_backup(selected[0])
        except Exception as exc: return messagebox.showerror("Restore",str(exc))
        messagebox.showinfo("Restore","Database restored successfully. Refreshing all pages."); self.load_dashboard(); self.load_invoices(); self.load_journal(); \
            self.load_trial(); self.load_settings_pages(); self.load_payroll(); self.load_transactions(); self.load_vat_return()

    def save_exchange_rate(self):
        try: self.client.save_exchange_rate({"date_from":self.rate_date.get(),"date_to":self.rate_date_to.get(),"from_currency":self.rate_from.get(),
                "to_currency":self.rate_to.get(),"rate":self.rate_value.get()})
        except Exception as exc: return messagebox.showerror("Exchange Rates",str(exc))
        self.load_settings_pages(); messagebox.showinfo("Exchange Rates","Rate saved. The rate you typed is used for these days; the online rate stays beside it.")

    def delete_manual_rates(self):
        rows=[self.rates_tree.item(item,"values") for item in self.rates_tree.selection()]; rows=[row for row in rows if str(row[5])]
        if not rows: return messagebox.showwarning("Exchange Rates","Select one or more days that have a rate typed by hand")
        if not messagebox.askyesno("Exchange Rates",f"Remove the typed rate of {len(rows)} day(s)? The online rate of these days is used again."): return
        try:
            for row in rows: self.client.delete_manual_rate(row[0],row[1],row[2])
        except (RuntimeError,OSError) as exc: messagebox.showerror("Exchange Rates",str(exc))
        self._load_settings_rates(force=True)

    def create_currency(self):
        try: item=self.client.save_currency(self.new_currency_code.get(),self.new_currency_name.get())
        except Exception as exc: return messagebox.showerror("Currencies",str(exc))
        previous=set(self.currency_codes)
        self.currency_codes=[row["code"] for row in self.client.currencies()]
        def refresh(widget):
            if isinstance(widget,ttk.Combobox):
                choices=list(widget["values"])
                existing=set(choices)
                if existing==previous: widget["values"]=self.currency_codes
                elif existing==previous|{"All Currencies"}: widget["values"]=["All Currencies"]+self.currency_codes
                elif existing==previous|{"account"}: widget["values"]=["account"]+self.currency_codes
                elif existing==previous|{"account","none"}: widget["values"]=["account"]+self.currency_codes+["none"]
            for child in widget.winfo_children(): refresh(child)
        refresh(self)
        for state in (getattr(self,"trial_state",None),getattr(self,"statement_state",None)):
            if state and item["code"] not in state["currencies"]:
                var=tk.BooleanVar(value=True); state["currencies"][item["code"]]=var
                tk.Checkbutton(state["dimension_row"],text=item["code"],variable=var,bg=LIGHT).pack(side="left")
        self.new_currency_code.set(""); self.new_currency_name.set("")
        messagebox.showinfo("Currencies",f'{item["code"]} added. Set its exchange rate before using cross-currency reports.')

    def edit_selected_exchange_rate(self):
        selected=self.rates_tree.selection()
        if not selected: return
        values=self.rates_tree.item(selected[0],"values")
        self.rate_date.set(values[0]); self.rate_date_to.set(values[0]); self.rate_from.set(values[1]); self.rate_to.set(values[2]); self.rate_value.set(values[3])

    def restore_euro_rates(self):
        if not messagebox.askyesno("Exchange Rates","Restore daily EUR to USD and EUR to LBP rates from 01-01-2024 until today?"): return
        try: result=self.client.restore_euro_rates()
        except Exception as exc: return messagebox.showerror("Exchange Rates",str(exc))
        self.load_settings_pages(); messagebox.showinfo("Exchange Rates",f'Restored {result.get("days",0)} days from 01-01-2024 until today')

    def restore_all_rates(self):
        """2.9.71: the daily rates of every currency of Settings > Currencies, from 01-01-2024 until today."""
        if not messagebox.askyesno("Exchange Rates","Restore the daily rates of ALL the currencies of Settings, from 01-01-2024 until today?\n\n"
            "EUR, GBP, CHF, CAD ... come from the European Central Bank (internet needed); AED, SAR, QAR, BHD, OMR and JOD use their fixed "
            "US dollar rate; LBP stays at 89,500. Rates you typed yourself are kept."): return
        try: result=self.client.restore_all_rates()
        except Exception as exc: return messagebox.showerror("Exchange Rates",str(exc))
        self.load_settings_pages()
        text=f'Restored from 01-01-2024 until today: {", ".join(result.get("restored") or [])}'
        if result.get("skipped"): text+=f'\n\nNo automatic source (enter these by hand): {", ".join(result["skipped"])}'
        if result.get("offline_years"): text+=f'\n\nNo internet for: {", ".join(str(y) for y in result["offline_years"])} - try again later.'
        messagebox.showinfo("Exchange Rates",text)

    def refresh_books_lock(self):
        label=self.__dict__.get("books_lock_label")
        if label is None or not label.winfo_exists(): return
        try: lock=self.client.books_lock()
        except Exception: return
        label.config(text=f"Books are LOCKED up to {lock['display']}: nothing dated on or before it can be saved, changed or deleted." if lock.get("display")
                     else "Books are open: no period is locked.", fg="#8B1E1E" if lock.get("display") else NAVY)
        if lock.get("display"): self.books_lock_date.set(lock["display"])

    def show_lock_caption(self):
        """The Lock Period button of the top line says up to when the books are locked."""
        button=self.__dict__.get("lock_button")
        if button is None or not button.winfo_exists(): return
        from arabic_ui import translate, active
        try: shown=self.client.books_lock().get("display") or ""
        except (RuntimeError,OSError,ValueError): return
        words=(translate if active() else str)("Locked to" if shown else "Lock Period")
        button.config(text=f"🔒 {words} {shown}".strip() if shown else words,bg="#8B1E1E" if shown else NAVY)

    def open_period_lock(self):
        """2.9.164 (owner): Save, Edit and Delete - and a lock for the period, from the first line of the program."""
        import calendar
        try: lock=self.client.books_lock()
        except (RuntimeError,OSError,ValueError) as exc: return messagebox.showerror("Lock Period",str(exc))
        year=int(self.current_fiscal_year); months=[f"{calendar.monthrange(year,m)[1]:02d}-{m:02d}-{year}"+(f"   (quarter {m//3})" if m%3==0 else "") for m in range(1,13)]
        window=tk.Toplevel(self); window.title("Lock Period"); window.configure(bg=LIGHT); window.transient(self)
        tk.Label(window,text=f"Locked up to {lock['display']}" if lock.get("display") else "No period is locked",bg=LIGHT,
                 fg="#8B1E1E" if lock.get("display") else NAVY,font=("Segoe UI",12,"bold")).pack(padx=24,pady=(16,6))
        tk.Label(window,text="Nothing dated in a locked period can be saved, edited or deleted. Choose the last day to lock; "
                 "an earlier day opens the months after it.",bg=LIGHT,wraplength=420,justify="left").pack(padx=24)
        row=tk.Frame(window,bg=LIGHT); row.pack(pady=12)
        tk.Label(row,text="Lock up to",bg=LIGHT).pack(side="left",padx=6)
        chosen=tk.StringVar(value=next((m for m in months if m[:10]==lock.get("display")),months[0])); ttk.Combobox(row,textvariable=chosen,values=months,state="readonly",width=26).pack(side="left")
        def change(date):
            try: self.client.set_books_lock(date)
            except (RuntimeError,OSError,ValueError) as exc: return messagebox.showerror("Lock Period",str(exc),parent=window)
            window.destroy(); self.show_lock_caption(); self.refresh_books_lock()
        def unlock():
            if messagebox.askyesno("Lock Period","Open all periods? They can then be changed again. A safety backup is made first.",parent=window): change("")
        buttons=tk.Frame(window,bg=LIGHT); buttons.pack(pady=(0,16))
        tk.Button(buttons,text="Lock",command=lambda:change(chosen.get()[:10]),bg=GOLD,fg=NAVY,border=0,padx=22,pady=7,font=("Segoe UI",9,"bold")).pack(side="left",padx=4)
        if lock.get("display"): self.action_button(buttons,"Open all periods",unlock).pack(side="left",padx=4)
        self.action_button(buttons,"Close",window.destroy).pack(side="left",padx=4)
        window.update_idletasks(); wide,high=window.winfo_reqwidth(),window.winfo_reqheight()
        window.geometry(f"+{max(0,self.winfo_rootx()+(self.winfo_width()-wide)//2)}+{max(0,self.winfo_rooty()+(self.winfo_height()-high)//3)}")
        window.period_lock={"chosen":chosen,"lock":lambda:change(chosen.get()[:10]),"unlock":unlock}
        return window

    def lock_books(self):
        date=self.books_lock_date.get().strip()
        if not date: return messagebox.showwarning("Close the books","Enter the last date to lock (for example the last day of the month or quarter you filed)")
        if not messagebox.askyesno("Close the books",
                f"Lock the books up to {date}?\n\nNo invoice, expense, payment, payroll or journal entry dated on or before {date} can be added, changed or deleted until an administrator unlocks it. A safety backup is made first."): return
        try: self.client.set_books_lock(date)
        except Exception as exc: return messagebox.showerror("Close the books",str(exc))
        self.refresh_books_lock(); self.show_lock_caption(); self.load_settings_pages()

    def unlock_books(self):
        if not messagebox.askyesno("Close the books","Unlock all periods? Closed months can then be changed again. A safety backup is made first."): return
        try: self.client.set_books_lock("")
        except Exception as exc: return messagebox.showerror("Close the books",str(exc))
        self.books_lock_date.set(""); self.refresh_books_lock(); self.show_lock_caption(); self.load_settings_pages()

    def save_general_settings(self):
        if self.base_currency.get()==self.second_currency.get(): return messagebox.showwarning("Settings","The two main currencies must be different")
        payload={"base_currency":self.base_currency.get(),"second_currency":self.second_currency.get(),"backup_interval_hours":self.backup_hours.get()}
        payload.update({key:var.get().strip() for key,var in self.company_fields.items()})
        payload["company_vat_registered"]=self.company_vat_registered.get(); payload["company_vat_date"]=self.company_vat_date.get().strip()
        if hasattr(self,"show_tax_tick"): payload["show_tax_tick"]="1" if self.show_tax_tick.get() else "0"  # 2.9.113
        if hasattr(self,"enable_exempt_income"): payload["enable_exempt_income"]="1" if self.enable_exempt_income.get() else "0"
        if hasattr(self,"company_vat_rate"):  # 2.9.72
            if self.company_vat_currency.get()==self.company_vat_second.get(): return messagebox.showwarning("Settings","The two VAT return currencies must be different")
            payload.update(vat_rate=self.company_vat_rate.get().strip(),vat_currency=self.company_vat_currency.get(),vat_second_currency=self.company_vat_second.get())
        try: self.client.save_settings(payload)
        except Exception as exc: return messagebox.showerror("Settings",str(exc))
        self._main_currency_cache=None  # 2.9.71: new documents use the new main currencies at once
        if hasattr(self,"show_tax_tick"):
            import desktop_tax_flag; desktop_tax_flag.set_visible(self.show_tax_tick.get())  # 2.9.113: at once on every screen
            self.exempt_income_enabled=self.enable_exempt_income.get()
            if hasattr(self,"sales_exempt_visibility"): self.sales_exempt_visibility()
        messagebox.showinfo("Settings","Settings saved successfully")
