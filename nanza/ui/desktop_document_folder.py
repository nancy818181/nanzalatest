"""2.9.167 (owner): the documents folder. Drop invoices in a folder, choose the company they are for; the program reads them and prepares
one line each in Import, with the type (asset, expense, goods), the account and the reason. Review and Save stay with the user."""
from __future__ import annotations

import logging
import os
import sys
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from urllib.parse import quote_plus

import document_folder as store
from desktop_common import flow_toolbars

NAVY, GOLD, LIGHT, MUTED = "#0A1931", "#D4A017", "#F4F7FA", "#5f6b76"
WATCH_MS = 60000
NO_COMPANY = "(choose the company)"


class DocumentFolderMixin:
    def _documents_home(self):
        import app_runtime
        return app_runtime.data_dir()

    def _documents_company(self): return str((getattr(self, "current_company", None) or {}).get("name") or "")

    # ------------------------------------------------------------ the button on the first line
    def start_document_watch(self):
        """After a company is opened: tell once what is new in its folder, then keep the number on the button up to date."""
        button = self.documents_button

        def look(first):
            if not button.winfo_exists(): return  # another company or language was opened
            waiting = self.show_documents_button()
            button.after(WATCH_MS, look, False)
            if first and waiting and messagebox.askyesno("Documents Folder", f"{waiting} new document(s) in the folder of {self._documents_company()}. Read them now?"):
                self.read_new_documents()
        if getattr(sys, "frozen", False) and not os.environ.get("SABER_NO_UPDATE_CHECK"): button.after(4000, look, True)
        else: self.show_documents_button()

    def show_documents_button(self):
        home = self._documents_home(); company = self._documents_company()
        waiting = len(store.new_files(home, company)); loose = len(store.unassigned(home))
        button = self.__dict__.get("documents_button")
        if button is not None and button.winfo_exists():
            caption = "مجلد المستندات" if self.language.get() == "ar" else "Documents Folder"
            button.config(text=f"{caption} ({waiting + loose})" if waiting + loose else caption, bg="#B45309" if waiting + loose else NAVY)
        return waiting

    # ------------------------------------------------------------ the window
    def open_document_folder(self):
        home = self._documents_home(); company = self._documents_company()
        window = tk.Toplevel(self); window.title("Documents Folder"); window.configure(bg=LIGHT); self.fit_dialog(window, 980, 520); window.transient(self)
        tk.Label(window, text="Put invoices (PDF or photo) in the folder of the company, or in the main folder and choose the company here. The program reads "
                 "them and prepares the entries in Import: type, account and reason. You review and save. Files are never deleted and stay on this computer.",
                 bg=LIGHT, fg=MUTED, wraplength=930, justify="left").pack(anchor="w", padx=12, pady=(10, 4))
        place = tk.Label(window, bg=LIGHT, fg=NAVY, font=("Segoe UI", 9, "bold"), anchor="w"); place.pack(fill="x", padx=12)
        top = tk.Frame(window, bg=LIGHT); top.pack(fill="x", padx=12, pady=6)
        body = tk.Frame(window, bg=LIGHT); body.pack(fill="both", expand=True, padx=12)
        tree = ttk.Treeview(body, columns=("company", "file", "day"), show="headings", height=10, selectmode="extended")
        for key, title, width in (("company", "Company", 260), ("file", "Document", 480), ("day", "File date", 120)):
            tree.heading(key, text=title); tree.column(key, width=width, anchor="w")
        bar = ttk.Scrollbar(body, command=tree.yview); tree.configure(yscrollcommand=bar.set); bar.pack(side="right", fill="y"); tree.pack(side="left", fill="both", expand=True)
        try: names = sorted({str(c["name"]) for c in self.client.companies() if c.get("name")}, key=str.casefold)
        except (RuntimeError, OSError): names = [company] if company else []
        files = {}

        def show():
            tree.delete(*tree.get_children()); files.clear(); main = store.load(home)["folder"]
            place.config(text=f"Main folder: {main}" if main else "No main folder yet: press Choose Main Folder.")
            for name, path in [(NO_COMPANY, p) for p in store.unassigned(home)] + [(n, p) for n in names for p in store.new_files(home, n)]:
                import datetime
                day = datetime.datetime.fromtimestamp(path.stat().st_mtime).strftime("%d-%m-%Y")
                files[tree.insert("", "end", values=(name, path.name, day))] = (name, path)
            self.show_documents_button()

        def choose():
            found = filedialog.askdirectory(parent=window, title="Main folder of the documents")
            if not found: return
            try:
                store.set_folder(home, found)
                for name in names: store.company_folder(home, name)
            except OSError as exc: messagebox.showerror("Documents Folder", str(exc), parent=window)
            show()

        def open_it():
            path = store.company_folder(home, company)
            if path is None: return messagebox.showinfo("Documents Folder", "Choose the main folder first.", parent=window)
            if hasattr(os, "startfile"): os.startfile(path)  # Windows Explorer

        def picked():
            chosen = [files[i] for i in tree.selection() if i in files]
            if not chosen: messagebox.showinfo("Documents Folder", "Select the document(s) in the list.", parent=window)
            return chosen

        def give():
            chosen = picked()
            if not chosen: return
            if target.get() not in names: return messagebox.showinfo("Documents Folder", "Choose the company.", parent=window)
            try:
                for _name, path in chosen: store.give_to(home, path, target.get())
            except (OSError, ValueError) as exc: messagebox.showerror("Documents Folder", str(exc), parent=window)
            show()

        def not_needed():
            chosen = [one for one in picked() if one[0] != NO_COMPANY]
            if not chosen: return
            if not messagebox.askyesno("Documents Folder", f"{len(chosen)} document(s) will not be proposed again. The files stay in the folder. Continue?", parent=window): return
            for name, path in chosen: store.mark_done(home, name, [path], "not needed")
            show()

        def read():
            if not store.new_files(home, company):
                return messagebox.showinfo("Documents Folder", f"No new document for {company}, the company open now.", parent=window)
            window.destroy(); self.read_new_documents()
        tk.Button(top, text="Choose Main Folder", command=choose, bg=NAVY, fg="white", border=0, padx=12, pady=6).pack(side="left", padx=3)
        tk.Button(top, text="Open Folder", command=open_it, bg=NAVY, fg="white", border=0, padx=12, pady=6).pack(side="left", padx=3)
        tk.Label(top, text="Company", bg=LIGHT).pack(side="left", padx=(14, 4))
        target = tk.StringVar(value=company)
        ttk.Combobox(top, textvariable=target, values=names, state="readonly", width=30).pack(side="left", padx=3)
        tk.Button(top, text="Put in this Company", command=give, bg=NAVY, fg="white", border=0, padx=12, pady=6).pack(side="left", padx=3)
        bottom = tk.Frame(window, bg=LIGHT); bottom.pack(fill="x", padx=12, pady=8)
        tk.Button(bottom, text="Read New Documents", command=read, bg=GOLD, fg=NAVY, border=0, padx=18, pady=7, font=("Segoe UI", 9, "bold")).pack(side="left", padx=3)
        tk.Button(bottom, text="Not Needed", command=not_needed, bg=NAVY, fg="white", border=0, padx=12, pady=7).pack(side="left", padx=3)
        tk.Button(bottom, text="Refresh", command=show, bg=NAVY, fg="white", border=0, padx=12, pady=7).pack(side="left", padx=3)
        flow_toolbars(top, bottom); show()
        return window

    # ------------------------------------------------------------ into Import
    def read_new_documents(self):
        """The new documents of the open company, read into the preview of Import."""
        paths = [str(path) for path in store.new_files(self._documents_home(), self._documents_company())]
        if not paths: return
        self.select_main_tab(self.import_tab)
        if self.import_sheet.rows and not messagebox.askyesno("Documents Folder",
                f"{len(self.import_sheet.rows)} row(s) in the preview of Import are not saved yet. Replace them with the documents of the folder?"): return
        self.import_type.set("Purchases"); self.read_import_pdfs(paths)

    def documents_entered(self, rows, remaining):
        """After Save: a document with no line left in the preview is not proposed again."""
        home, company = self._documents_home(), self._documents_company(); folder = store.company_folder(home, company, create=False)
        if folder is None: return
        left = {str(row.get("_path")) for row in remaining}
        paths = {str(row["_path"]) for row in rows if row.get("_path")} - left
        inside = [path for path in paths if Path(path).parent.resolve() == folder.resolve()]
        try:
            if inside: store.mark_done(home, company, inside)
        except OSError: logging.getLogger("saber").warning("The documents entered could not be noted", exc_info=True)
        self.show_documents_button()

    # ------------------------------------------------------------ an example on the internet
    def search_web_for_import_row(self):
        """Open the browser with the item's words. Only those words leave the computer, and only when this button is pressed."""
        from document_type import web_question
        selected = self.import_tree.selection(); row = self.import_sheet.rows.get(selected[0]) if selected else None
        if not row: return messagebox.showinfo("Import", "Select a row first.")
        question = web_question((row.get("_reading") or {}).get("text") or "", row.get("_items") or ())
        if not question: return messagebox.showinfo("Import", "The item of this document was not read: nothing to search for.")
        if messagebox.askyesno("Search the internet", f"The browser will search for:\n\n{question}\n\nNothing else is sent: no name, number or amount. Continue?"):
            webbrowser.open("https://www.google.com/search?q=" + quote_plus(question))
