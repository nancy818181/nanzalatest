"""Shared imports, colours and small helpers used by every Saber desktop screen."""
from __future__ import annotations

import os
import logging
import ctypes
import tkinter as tk
import sys
import threading
import traceback
import mimetypes
import time
import json
import uuid
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

from client import ApiClient
from i18n import tr
from report_export import export_excel, export_invoice_pdf, export_pdf, print_rows
from party_similarity import similar_parties
from multi_select import MultiSelect, chosen_values  # 2.9.50: pick any combination in filters

NAVY, GOLD, LIGHT = "#0A1931", "#D4A017", "#F4F7FA"
TAXABLE_LABEL="Taxable (standard rate)"  # 2.9.72: the rate is the company's (Settings > General)
SALE_TREATMENTS={TAXABLE_LABEL:"standard","Zero-rated (export)":"zero_rated","Exempt (Art. 16-17)":"exempt","Out of scope":"out_of_scope"}
PURCHASE_USES={"Mixed (partial deduction)":"mixed","Taxable sales only (100%)":"taxable","Exempt sales only (0%)":"exempt"}

def resource_path(relative_path):
    import nanza_paths  # 2.9.117: the program folder (Assets/), not this module's folder
    base = nanza_paths.ROOT
    path = base / relative_path
    if not path.exists() and relative_path.startswith("assets/"):
        alternative = base / "Assets" / relative_path[len("assets/"):]
        if alternative.exists(): return alternative
    return path

def row_matches_search(values, query):
    """Return True when every search term appears somewhere in the row.

    Amounts match with or without thousands separators (1250 finds 1,250.00) and dates match
    with or without dashes (31122024 finds 31-12-2024)."""
    terms = str(query or "").casefold().split()
    if not terms:
        return True
    searchable = " ".join("" if value is None else str(value) for value in values).casefold()
    searchable = f"{searchable} {searchable.replace(',', '')} {searchable.replace('-', '').replace('/', '')}"
    return all(term in searchable or term.replace(",", "") in searchable for term in terms)

def account_number(code):
    """2.9.159: 6512.5 is an account of the Lebanese chart as 6512 is; the lists of accounts left every number with a point out."""
    return str(code or "").replace(".", "").isdigit()


def account_suggestions(accounts, query):
    query = str(query or "").strip()
    if not query:
        return []
    matches = []
    for account in accounts:
        code = str(account.get("code") or "")
        if not account_number(code) or (len(code) < 9 and "." not in code):
            continue
        names = (account.get("name_en"), account.get("name_ar"), account.get("name_fr"))
        matched = code.startswith(query) if account_number(query) else row_matches_search(names, query)
        if matched:
            matches.append((code, " / ".join(dict.fromkeys(name for name in names if name))))
    return sorted(matches)


def bind_account_suggestions(editor, accounts, apply_account, caption=None, undecided=None):
    """undecided: called by Enter when several accounts match and none is chosen (2.9.166); without it the box only beeps."""
    # The popup never takes keyboard focus, so additional input still goes to the entry.
    popup = None
    listing = None
    matches = []

    def close(_event=None):
        nonlocal popup
        if popup is not None:
            popup.destroy()
            popup = None

    def select(event=None):
        if popup is None:
            return
        selected = listing.curselection()
        if not selected and len(matches) == 1:
            selected = (0,)
        if not selected:
            if undecided:
                close()
                return undecided()
            editor.bell()
            return "break"
        code = matches[selected[0]][0]
        close()
        apply_account(code)
        return "break"

    def move(step):
        if popup is None:
            return
        selected = listing.curselection()
        index = max(0, min(len(matches)-1, selected[0]+step)) if selected else (0 if step > 0 else len(matches)-1)
        listing.selection_clear(0, "end")
        listing.selection_set(index)
        listing.see(index)
        return "break"

    def search(event):
        nonlocal popup, listing, matches
        if not event.char or event.keysym in {"Return", "Tab", "Escape"}:
            return
        matches = account_suggestions(accounts(), editor.get())
        close()
        if not matches:
            return
        popup = tk.Toplevel(editor)
        popup.overrideredirect(True)
        popup.transient(editor.winfo_toplevel())
        listing = tk.Listbox(popup, height=min(7, len(matches)), exportselection=False, takefocus=False)
        listing.pack(fill="both", expand=True)
        for code, name in matches:
            listing.insert("end", caption(code) if caption else f"{code} - {name}")
        x, y = editor.winfo_rootx(), editor.winfo_rooty() + editor.winfo_height()
        width = min(max(420, editor.winfo_width()), editor.winfo_screenwidth())
        popup.geometry(f"{width}x{listing.winfo_reqheight()}+{min(x, editor.winfo_screenwidth()-width)}+{y}")
        def click_result(event):
            listing.selection_clear(0, "end")
            listing.selection_set(listing.nearest(event.y))
            return select()
        listing.bind("<Button-1>", click_result)

    editor.bind("<KeyRelease>", search, add="+")
    editor.bind("<Up>", lambda _e: move(-1), add="+")
    editor.bind("<Down>", lambda _e: move(1), add="+")
    editor.bind("<Destroy>", close, add="+")
    return select, close


def auto_dash_date(text):
    """Turn typed digits into DD-MM-YYYY as the user types: 3112 -> 31-12, 31122024 -> 31-12-2024."""
    digits = "".join(ch for ch in str(text or "") if ch.isdigit())[:8]
    if len(digits) <= 2: return digits
    if len(digits) <= 4: return f"{digits[:2]}-{digits[2:]}"
    return f"{digits[:2]}-{digits[2:4]}-{digits[4:]}"

def sortable_date(value):
    return _sortable_date(str(value or "").strip())


import functools as _functools


@_functools.lru_cache(maxsize=65536)
def _sortable_date(text):  # 2.9.91: tables sort thousands of rows by date; each date text is read once
    for pattern in ("%d-%m-%Y","%Y-%m-%d"):
        try: return datetime.strptime(text,pattern)
        except ValueError: pass
    return datetime.min

def initial_window_size(screen_width, screen_height, dpi_scale=1.0):
    """Keep the initial window and its minimum size inside compact displays."""
    available_width=max(1,screen_width-32)
    available_height=max(1,screen_height-72)
    width=min(round(1180*dpi_scale),available_width)
    height=min(round(720*dpi_scale),available_height)
    return width,height,min(round(760*dpi_scale),width),min(round(480*dpi_scale),height)

def parse_user_date(value):
    text=str(value or "").strip()
    for pattern in ("%d-%m-%Y","%d%m%Y","%Y-%m-%d","%Y%m%d"):
        try: return datetime.strptime(text,pattern)
        except ValueError: pass
    raise ValueError("Date must contain 8 digits: DDMMYYYY")

def formatted_user_date(value):
    return parse_user_date(value).strftime("%d-%m-%Y")

def safe_display_date(value):
    """Show a saved date as DD-MM-YYYY; keep the original text if it is in another format."""
    if value is None or str(value).strip().lower() in ("", "none", "null", "nan"): return ""
    try: return formatted_user_date(value)
    except (ValueError, TypeError): return str(value)

def natural_sort_value(value):
    text=str(value or "").strip()
    try: return (0,float(text.replace(",","")))
    except ValueError: return (1,text.casefold())

def _enable_windows_dpi_awareness():
    """Let Windows report real monitor dimensions before Tk chooses the initial window size."""
    if sys.platform!="win32": return
    try:
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)): return
    except (AttributeError,OSError):
        pass
    try: ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError,OSError): pass


# ---------------------------------------------------------------- 2.9.59: tidier screens
import re as _re

_AMOUNT_WORDS = ("debit", "credit", "balance", "total", "amount", "subtotal", "deductible", "vat", "paid", "outstanding",
                 "inflow", "outflow", "net", "value", "price", "cost", "salary", "eq.", "qty", "quantity", "rate", "variance",
                 "current", "prior", "opening", "closing", "budget", "actual", "lbp", "usd", "eur")
_NOT_AMOUNT = ("account", "name", "date", "status", "method", "type", "description", "currency", "number", "no.", "party", "vat status",
               "deductible?", "category", "code", "kind")


def is_amount_column(key, label=""):
    """True for a column that holds amounts (shown on the right, like a spreadsheet)."""
    text = f"{key} {label}".strip().casefold()
    if str(label).casefold() in ("cash in", "cash out"): return True
    if any(word in text for word in ("vat_status", "vat deductible", "vat treatment", "currency", "date", "rate date")): return False
    words = str(key).casefold().replace("_", " ").split() + str(label).casefold().split()
    if any(w in _NOT_AMOUNT for w in words) and not any(w in ("debit", "credit", "balance", "total", "amount") for w in words): return False
    return any(word in text for word in _AMOUNT_WORDS)


_ISO_DAY = _re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


def display_cells(values):
    """Dates are shown DD-MM-YYYY everywhere: a cell holding a YYYY-MM-DD date is turned around (data is unchanged)."""
    if isinstance(values, str) or not isinstance(values, (list, tuple)): return values
    shown = []
    for value in values:
        if value is None or value == "None": value = ""  # 2.9.101: an empty cell, not the word None
        if isinstance(value, str):
            match = _ISO_DAY.match(value.strip())
            if match: value = f"{match.group(3)}-{match.group(2)}-{match.group(1)}"
        shown.append(value)
    return type(values)(shown) if isinstance(values, tuple) else shown


def _iso_to_shown(value):
    if isinstance(value, str):
        match = _ISO_DAY.match(value.strip())
        if match: return f"{match.group(3)}-{match.group(2)}-{match.group(1)}"
    return None


def _install_date_display():
    """Tables SHOW dates as DD-MM-YYYY, but the program still READS the original YYYY-MM-DD back from the table
    (item(..., "values"), set(...)), so editing, saving and exporting keep working with the real data."""
    if getattr(ttk.Treeview, "_saber_dates", False): return
    real_insert, real_item, real_set, real_delete = ttk.Treeview.insert, ttk.Treeview.item, ttk.Treeview.set, ttk.Treeview.delete

    def remember(tree, iid, values):
        store = tree.__dict__.setdefault("_saber_iso", {}); kept = {}; shown = list(values)
        for index, value in enumerate(values):
            text = _iso_to_shown(value)
            if text is not None: kept[index] = (text, value); shown[index] = text
        if kept: store[str(iid)] = kept
        else: store.pop(str(iid), None)
        return tuple(shown) if isinstance(values, tuple) else shown

    def original(tree, iid, values):
        kept = tree.__dict__.get("_saber_iso", {}).get(str(iid))
        if not kept or not isinstance(values, (list, tuple)): return values
        values = list(values)
        for index, (text, raw) in kept.items():
            if index < len(values) and str(values[index]) == text: values[index] = raw
        return tuple(values)

    def insert(self, parent, index, iid=None, **kw):
        values = kw.get("values")
        if not isinstance(values, (list, tuple)): return real_insert(self, parent, index, iid, **kw)
        kw["values"] = shown = display_cells(values)
        new_iid = real_insert(self, parent, index, iid, **kw)
        remember(self, new_iid, values); return new_iid

    def item(self, item_id, option=None, **kw):
        if isinstance(kw.get("values"), (list, tuple)): kw["values"] = remember(self, item_id, kw["values"])
        result = real_item(self, item_id, option, **kw)
        if kw: return result
        if option == "values": return original(self, item_id, result)
        if option is None and isinstance(result, dict) and "values" in result: result["values"] = original(self, item_id, result["values"])
        return result

    def set_(self, item_id, column=None, value=None):
        if column is None:
            result = real_set(self, item_id)
            kept = self.__dict__.get("_saber_iso", {}).get(str(item_id))
            if kept and isinstance(result, dict):
                names = list(self["columns"])
                for index, (text, raw) in kept.items():
                    if index < len(names) and str(result.get(names[index])) == text: result[names[index]] = raw
            return result
        names = list(self["columns"])
        try: index = names.index(column) if not isinstance(column, int) and not str(column).startswith("#") else (int(str(column).lstrip("#")) - (1 if str(column).startswith("#") else 0))
        except (ValueError, TypeError): index = None
        store = self.__dict__.setdefault("_saber_iso", {})
        if value is None:
            current = real_set(self, item_id, column)
            kept = store.get(str(item_id), {})
            if index in kept and str(current) == kept[index][0]: return kept[index][1]
            return current
        text = _iso_to_shown(value)
        if index is not None:
            kept = store.setdefault(str(item_id), {})
            if text is not None: kept[index] = (text, value)
            else: kept.pop(index, None)
        return real_set(self, item_id, column, text if text is not None else value)

    def delete(self, *items):
        store = self.__dict__.get("_saber_iso")
        if store:
            for iid in items: store.pop(str(iid), None)
        return real_delete(self, *items)

    ttk.Treeview.insert, ttk.Treeview.item, ttk.Treeview.set, ttk.Treeview.delete = insert, item, set_, delete
    ttk.Treeview._saber_dates = True


_install_date_display()


def _install_column_fit():
    """2.9.101: every table shows its column titles and values in full, and fills its width.
    A column is never narrower than its title (and the values of the first rows, up to 320 pixels); when the table is wider
    than its columns, the extra space is shared between them. Hidden columns (width 0) stay hidden."""
    if getattr(ttk.Treeview, "_saber_fit", False): return
    real_heading, real_column, real_insert = ttk.Treeview.heading, ttk.Treeview.column, ttk.Treeview.insert

    def schedule(tree):
        if tree.__dict__.get("_fit_pending"): return
        tree.__dict__["_fit_pending"] = True
        try: tree.after_idle(lambda: fit(tree))
        except tk.TclError: pass

    def fonts(tree):
        cached = tree.__dict__.get("_fit_fonts")
        if cached: return cached
        style = ttk.Style(tree); name = str(tree.cget("style") or "Treeview")
        head = style.lookup(name + ".Heading", "font") or style.lookup("Treeview.Heading", "font") or "TkHeadingFont"
        body = style.lookup(name, "font") or style.lookup("Treeview", "font") or "TkDefaultFont"
        try: cached = (tkfont.Font(tree, font=head), tkfont.Font(tree, font=body))
        except tk.TclError: cached = (tkfont.nametofont("TkHeadingFont"), tkfont.nametofont("TkDefaultFont"))
        tree.__dict__["_fit_fonts"] = cached
        return cached

    def fit(tree):
        tree.__dict__["_fit_pending"] = False
        try:
            if not tree.winfo_ismapped():
                tree.__dict__["_fit_on_map"] = True
                return
            tree.__dict__.pop("_fit_on_map", None)
            columns = list(tree["columns"]); shown = list(tree["displaycolumns"])
            if not columns: return
            if not shown or shown[0] == "#all": shown = columns
            head_font, body_font = fonts(tree)
            own_widths = tree.__dict__.get("_saber_own_fit")
            if own_widths:  # the voucher sheet and the account reports measure every row themselves
                for column, width in own_widths(shown, head_font, body_font).items():
                    if int(real_column(tree, column, "width")) != width: real_column(tree, column, width=width, stretch=False)
                changed = tree.__dict__.get("_saber_fit_done")
                if changed: tree.after_idle(changed)
                return
            base = tree.__dict__.setdefault("_fit_base", {})
            rows = tree.get_children("")[:30]
            sample_values = [tree.item(row, "values") for row in rows]
            width_cache = {}
            def measure(font, value):
                label = str(value)
                key = (id(font), label)
                if key not in width_cache: width_cache[key] = font.measure(label)
                return width_cache[key]
            widths = {}
            for column in shown:
                wanted = base.get(column)
                if wanted is None: wanted = base[column] = int(real_column(tree, column, "width"))
                if wanted <= 0: continue  # hidden on purpose
                need = measure(head_font, str(real_heading(tree, column, "text") or "")) + 22
                index = columns.index(column)
                for values in sample_values:
                    if index < len(values): need = max(need, min(320, measure(body_font, values[index]) + 16))
                widths[column] = max(wanted, need)
            if not widths: return
            total = sum(widths.values()) + (int(real_column(tree, "#0", "width")) if "tree" in str(tree.cget("show")) else 0)
            space = tree.winfo_width() - 4
            for column, minimum in (tree.__dict__.get("_saber_flexible") or {}).items():  # the text columns give way to the figures
                give = min(max(0, total - space), max(0, widths.get(column, 0) - minimum))
                if give: widths[column] -= give; total -= give
            if space > total + 8:
                extra = space - total; share = sum(widths.values())
                for column in widths: widths[column] += int(extra * widths[column] / share)
            # 2.9.103: Tk squeezes stretchable columns back into the window (titles cut again): when the columns are wider
            # than the table and it can scroll sideways, they keep their width and the horizontal scrollbar shows the rest
            keep = total > space + 8 and bool(str(tree.cget("xscrollcommand") or ""))
            for column, width in widths.items():
                real_column(tree, column, width=width, stretch=not keep)
        except (tk.TclError, ValueError, ZeroDivisionError):
            return

    def on_resize(event):
        tree = event.widget
        if tree.__dict__.get("_fit_last") != event.width:
            tree.__dict__["_fit_last"] = event.width; schedule(tree)

    def on_map(event):
        if event.widget.__dict__.pop("_fit_on_map", False):
            schedule(event.widget)

    def watch(tree):
        if not tree.__dict__.get("_fit_bound"):
            tree.__dict__["_fit_bound"] = True
            try:
                tree.bind("<Configure>", on_resize, add="+")
                tree.bind("<Map>", on_map, add="+")
            except tk.TclError: pass
        schedule(tree)

    def heading(self, column, option=None, **kw):
        result = real_heading(self, column, option, **kw)
        if "text" in kw: watch(self)
        return result

    def column(self, column, option=None, **kw):
        if "width" in kw:
            try: self.__dict__.setdefault("_fit_base", {})[column] = int(kw["width"])
            except (TypeError, ValueError): pass
        result = real_column(self, column, option, **kw)
        if kw: watch(self)
        return result

    def insert(self, parent, index, iid=None, **kw):
        new_iid = real_insert(self, parent, index, iid, **kw)
        if self.__dict__.get("_fit_bound"):
            # 2.9.120: the rows are counted once and then followed (asking Tk for every row at each insert made a table of
            # 80,000 lines take minutes); the columns still fit the first 30 rows as before
            count = self.__dict__.get("_fit_rows")
            if count is None: count = len(self.get_children(""))
            elif not parent: count += 1
            self.__dict__["_fit_rows"] = count
            if count <= 30 or self.__dict__.get("_saber_own_fit"): schedule(self)
        return new_iid

    real_delete = ttk.Treeview.delete

    def delete(self, *items):
        self.__dict__["_fit_rows"] = None  # counted again at the next insert
        return real_delete(self, *items)

    ttk.Treeview.heading, ttk.Treeview.column, ttk.Treeview.insert, ttk.Treeview.delete = heading, column, insert, delete
    ttk.Treeview._saber_fit = True


_install_column_fit()


def refit_columns(tree):
    """Measure a table with its own widths again (a cell changed, a report was refilled)."""
    try: tree.column("#0", stretch=False)  # any column call schedules one fit; #0 is not shown in these tables
    except tk.TclError: pass


def share_width(available, fixed, flexible):
    """Widths of a table: 'fixed' columns ({key: width}) always show their whole figure; the space left goes to the
    text columns ({key: (minimum, wanted)}), which never shrink below their minimum - then the table scrolls sideways."""
    widths = dict(fixed); left = available - sum(fixed.values())
    minimum = sum(low for low, _wanted in flexible.values())
    extra = max(0, left - minimum); missing = {k: max(0, wanted - low) for k, (low, wanted) in flexible.items()}
    lacking = sum(missing.values())
    for key, (low, _wanted) in flexible.items():
        if not lacking or extra >= lacking: grow = missing[key] + (extra - lacking) // len(flexible)
        else: grow = extra * missing[key] // lacking
        widths[key] = low + grow
    return widths


def digits_width(font, text):
    """Pixel width of a figure, as if every digit were the widest one."""
    return font.measure("".join("8" if ch.isdigit() else ch for ch in str(text)))


def invoice_discount_editor(parent, percent, amount, changed, caption=True):
    """One invoice discount input with an explicit unit and one active value."""
    frame = tk.Frame(parent, bg="white")
    if caption: tk.Label(frame, text="Discount", bg="white").pack(side="left")
    mode = tk.StringVar(frame, value="percent")
    entry = tk.Entry(frame, textvariable=percent, width=8, justify="right")
    entry.pack(side="left", padx=3)
    values = {"percent": percent, "amount": amount}

    def select(unit):
        mode.set(unit)
        entry.configure(textvariable=values[unit])

    def switch():
        unit = mode.get()
        if str(entry.cget("textvariable")) == str(values[unit]):
            return
        previous = amount if unit == "percent" else percent
        value = previous.get()
        previous.set("0")
        select(unit)
        values[unit].set(value)
        changed(unit)

    for unit, label in (("percent", "%"), ("amount", "Amount")):
        tk.Radiobutton(frame, text=label, variable=mode, value=unit, command=switch,
                       bg="white", padx=1).pack(side="left")
    entry.bind("<KeyRelease>", lambda _event: changed(mode.get()))
    for event in ("<<Paste>>", "<<Cut>>"):
        entry.bind(event, lambda _event: entry.after_idle(lambda: changed(mode.get())))
    return frame, select


def flow_toolbar(frame, gap=4):
    """A row of buttons that wraps onto a second line when the window is narrow, instead of being cut off on the
    right. Works on a frame already filled with pack(side=left / right): the same widgets, same order.
    Can be called again after the frame's contents were rebuilt (the new packed widgets join the flow)."""
    slaves = frame.pack_slaves()
    if not slaves: return frame
    def padding(info, key):
        value = info.get(key, 0)
        parts = [int(float(p)) for p in str(value).split()] if not isinstance(value, (list, tuple)) else [int(p) for p in value]
        return (parts[0], parts[-1]) if parts else (0, 0)
    entries = []
    for widget in slaves:
        info = widget.pack_info(); entries.append((widget, info.get("side", "top"), padding(info, "padx"), padding(info, "pady")))
        widget.pack_forget()
    order = [e for e in entries if e[1] != "right"] + list(reversed([e for e in entries if e[1] == "right"]))
    first_time = not getattr(frame, "_saber_flow", False)
    frame._flow_order = [e for e in getattr(frame, "_flow_order", []) if e[0].winfo_exists()] + order
    pending=getattr(frame,"_flow_after",None)
    if pending:
        try: frame.after_cancel(pending)
        except tk.TclError: logging.getLogger("saber.ui").debug("Flow callback already removed",exc_info=True)
    frame._flow_after=None
    frame._saber_flow = True; frame._flow_pending = False
    try:
        import arabic_ui
        if arabic_ui.active(): frame._flow_rtl = True
    except ImportError: pass
    mirrored = getattr(frame, "_flow_rtl", False)

    def inner_offsets():
        """2.9.97: a titled box (LabelFrame) or a padded frame. Tk already places the rows inside the border and below the
        title and the padding (2.9.152: it was added a second time, and the buttons touched the lower edge) - but the box HEIGHT must count the title, border and padding (it did
        not, and the box was cut in half: Cash Budget / Budget 'from a year + %'). Returns (left, top, extra_height)."""
        def pixels(option):
            try: return int(round(frame.winfo_fpixels(str(frame.cget(option)) or "0")))
            except (tk.TclError, ValueError): return 0
        border = pixels("borderwidth") + pixels("highlightthickness")
        padx, pady = pixels("padx"), pixels("pady")
        title = 0
        if isinstance(frame, tk.LabelFrame) and str(frame.cget("text") or ""):
            try:
                import tkinter.font as tkfont
                title = tkfont.Font(root=frame, font=frame.cget("font")).metrics("linespace")
            except tk.TclError: title = 16
        return 0, 0, 2 * border + title + 2 * pady, 2 * padx

    def layout():
        frame._flow_after=None
        frame._flow_pending = False
        if not frame.winfo_exists(): return
        left0, top0, extra_height, extra_width = inner_offsets()
        width = frame.winfo_width() - extra_width
        if width <= 1: width = max(frame.winfo_reqwidth(), 600)
        x = y = 0; row = 0; line = []
        def place_line():  # 2.9.151: labels, boxes and buttons of a line share one middle (they hung from its top edge)
            for widget, place_x, h, top, bottom in line: widget.place(x=place_x, y=top0 + y + top + (row - top - h - bottom) // 2)
            line.clear()
        shown = [one for one in frame._flow_order if one[0].winfo_exists() and not getattr(one[0], "_flow_hidden", False)]
        for index, (widget, _side, (left, right), (top, bottom)) in enumerate(shown):
            w, h = widget.winfo_reqwidth(), widget.winfo_reqheight(); room = left + w + right
            if index + 1 < len(shown) and widget.winfo_class() in ("Label", "TLabel") and shown[index + 1][0].winfo_class() in ("Entry", "TEntry", "TCombobox"):
                both = room + sum(shown[index + 1][2]) + shown[index + 1][0].winfo_reqwidth()  # 2.9.167: a name stays beside its box
                if both <= width: room = both
            if x > 0 and x + room > width: place_line(); x = 0; y += row + gap; row = 0
            line.append((widget, left0 + width - x - left - w if mirrored else left0 + x + left, h, top, bottom))  # 2.9.118: Arabic, from the right
            x += left + w + right; row = max(row, top + h + bottom)
        place_line()
        height = max(1, y + row + extra_height)
        if int(frame.cget("height") or 0) != height: frame.configure(height=height)

    def schedule(_event=None):
        if not getattr(frame, "_flow_pending", False) and frame.winfo_exists():
            frame._flow_pending = True
            frame._flow_after=frame.after_idle(layout)

    frame._flow_schedule = schedule
    if first_time:
        try: frame.pack_propagate(False)
        except tk.TclError: pass
        try:
            if frame.winfo_manager() == "pack": frame.pack_configure(fill="x")
        except tk.TclError: pass
        frame.bind("<Configure>", schedule, add="+")
        def cancel_flow(event):
            if event.widget is not frame: return
            pending=getattr(frame,"_flow_after",None)
            if pending:
                try: frame.after_cancel(pending)
                except tk.TclError: logging.getLogger("saber.ui").debug("Flow callback already removed",exc_info=True)
            frame._flow_after=None
        frame.bind("<Destroy>",cancel_flow,add="+")
    widest = max((w.winfo_reqwidth() + l + r for w, _s, (l, r), _p in frame._flow_order if w.winfo_exists()), default=100)
    if frame.winfo_manager() == "grid" and not {"e", "w"} <= set(str(frame.grid_info().get("sticky") or "")):
        # 2.9.162: a row that does not follow its page keeps its own width, up to a laptop screen: it became as narrow as its widest button,
        # and every button had a line of its own (Payroll Reports on a screen with large text)
        widest = max(widest, min(1060, sum(w.winfo_reqwidth() + l + r for w, _s, (l, r), _p in frame._flow_order if w.winfo_exists())))
    frame.configure(width=widest)
    for widget, *_rest in order: widget.bind("<Configure>", lambda _e=None, f=frame: f._flow_schedule(), add="+")
    schedule()
    return frame


def fill_tree(tree, rows, first=500, step=2000):
    """2.9.120: insert [(args, kwargs)] rows - the first ones now and the others in steps right after, so a screen with tens
    of thousands of lines opens at once instead of waiting for all of them. Filling again (a refresh) stops the previous one."""
    token = object(); tree.__dict__["_fill_token"] = token
    def insert(start, stop):
        for args, kwargs in rows[start:stop]: tree.insert(*args, **kwargs)
    def done():  # the zebra stripes are drawn once, at the end (not again after each step)
        if tree.__dict__.get("_stripe_after") == "filling": tree.__dict__["_stripe_after"] = None
        try:
            from desktop_theme import restripe
            restripe(tree)
        except (ImportError, tk.TclError): pass
    if len(rows) > first and "_stripe_after" in tree.__dict__:
        pending = tree.__dict__["_stripe_after"]
        if pending not in (None, "filling"):
            try: tree.after_cancel(pending)
            except tk.TclError: pass
        tree.__dict__["_stripe_after"] = "filling"
    insert(0, first)
    def more(start, everything=False):
        try:
            if tree.__dict__.get("_fill_token") is not token or not tree.winfo_exists(): return
            stop = len(rows) if everything else start + step
            tree.__dict__["_fill_rest"] = (lambda: more(stop, True)) if stop < len(rows) else None
            insert(start, stop)
            if everything: tree.__dict__["_fill_token"] = None; done(); return
            if start + step < len(rows): tree.after(1, lambda: more(start + step))
            else: done()
        except tk.TclError: return  # the table was closed
    tree.__dict__["_fill_rest"] = (lambda: more(first, True)) if len(rows) > first else None
    if len(rows) > first: tree.after(1, lambda: more(first))
    return tree


def finish_fill(tree):
    """2.9.150: put the lines that are still to come now (before all are selected or one of them is looked for)."""
    rest = tree.__dict__.pop("_fill_rest", None)
    if rest: rest()


def flow_toolbars(*frames):
    for frame in frames:
        try: flow_toolbar(frame)
        except Exception: logging.getLogger("saber.ignored").debug("Toolbar left as it was", exc_info=True)


def flow_pairs(frame, pairs, per_row, row=0):
    """2.9.166: (label, box) pairs in columns that become fewer when the window is narrow; the last column was cut off. The pairs are
    already children of the frame; their grid options stay."""
    options = [[{key: value for key, value in widget.grid_info().items() if key in ("padx", "pady", "sticky")} for widget in pair] for pair in pairs]
    state = {"count": 0}
    if row == 0:  # 2.9.167: the frame follows its page; its three columns kept the page wide and the page never became narrow
        frame.grid_propagate(False)
        frame.configure(width=max(sum(widget.winfo_reqwidth() for widget in pair) for pair in pairs) + 40)

    def height(count):
        lines = [0] * -(-len(pairs) // count)
        for index, pair in enumerate(pairs):
            for side, widget in enumerate(pair): lines[index // count] = max(lines[index // count], widget.winfo_reqheight() + sides(options[index][side].get("pady")))
        return sum(lines)

    def sides(value):
        parts = [int(float(str(part))) for part in (value if isinstance(value, (tuple, list)) else str(value or 0).split())]
        return parts[0] + parts[-1]

    def width(count):
        columns = [0] * (count * 2)
        for index, pair in enumerate(pairs):
            for side, widget in enumerate(pair):
                column = index % count * 2 + side; columns[column] = max(columns[column], widget.winfo_reqwidth() + sides(options[index][side].get("padx")))
        return sum(columns)

    def arrange(_event=None):
        if not frame.winfo_exists(): return
        room = frame.winfo_width()
        count = next((n for n in range(per_row, 0, -1) if width(n) <= room), 1) if room > 1 else per_row
        if row == 0 and int(frame.cget("height") or 0) != height(count) + 8: frame.configure(height=height(count) + 8)
        if count == state["count"]: return
        state["count"] = count
        for index, pair in enumerate(pairs):
            for side, widget in enumerate(pair): widget.grid(row=row + index // count, column=index % count * 2 + side, columnspan=1, **options[index][side])
    frame.bind("<Configure>", arrange, add="+"); arrange()


def flow_cut_rows(root, edge=None):
    """2.9.166: a row of buttons and boxes that does not fit any more in a narrow window continues on a second line.
    2.9.167: also when the page became wider than the window (it is then moved with the bar below): `edge` is the last pixel that is seen."""
    changed = 0
    if root.winfo_class() == "Canvas" and getattr(root, "_saber_scroll_page", False): edge = root.winfo_rootx() + root.winfo_width()
    for frame in root.winfo_children():
        if frame.winfo_class() == "Toplevel" or not frame.winfo_ismapped(): continue
        if isinstance(frame, (tk.Frame, tk.LabelFrame, ttk.Frame, ttk.LabelFrame)) and not getattr(frame, "_saber_flow", False) and frame.pack_propagate() \
                and not getattr(root, "_saber_flow", False):  # 2.9.167: buttons inside a row that already continues keep their own width
            packed = frame.pack_slaves(); info = [widget.pack_info() for widget in packed]
            if len(packed) > 1 and all(i["side"] in ("left", "right") and not int(i["expand"]) and i["fill"] == "none" for i in info) \
                    and any(widget.winfo_width() < widget.winfo_reqwidth() - 2 or not widget.winfo_ismapped()
                            or edge is not None and widget.winfo_rootx() + widget.winfo_width() > edge + 2 for widget in packed):
                flow_toolbars(frame); changed += 1; continue
        changed += flow_cut_rows(frame, edge)
    return changed


# ---------------------------------------------------------------- 2.9.66: select several rows, see their totals
def enable_drag_select(tree):
    """Ctrl+click and Shift+click already select several rows; this adds: press the mouse on a row and drag over the
    rows below (or above) to select them all."""
    state = {"anchor": None}
    def press(event):
        state["anchor"] = None
        if event.state & 0x0005: return  # Shift / Ctrl: the Treeview's own multi-selection
        if tree.identify_region(event.x, event.y) in ("cell", "tree"): state["anchor"] = tree.identify_row(event.y) or None
    def drag(event):
        anchor = state["anchor"]
        if not anchor or not tree.exists(anchor): return
        row = tree.identify_row(event.y)
        if not row:  # dragged above / below the visible rows: scroll and take the edge row
            rows = tree.get_children("")
            if not rows: return
            if event.y < 0: tree.yview_scroll(-1, "units")
            elif event.y > tree.winfo_height(): tree.yview_scroll(1, "units")
            return
        rows = list(tree.get_children("")); a, b = rows.index(anchor), rows.index(row)
        tree.selection_set(rows[min(a, b):max(a, b) + 1]); tree.focus(row)
    tree.bind("<ButtonPress-1>", press, add="+"); tree.bind("<B1-Motion>", drag, add="+")
    return tree


def exact(value):
    """A number as it is saved, for a box or a cell that is edited (2.9.163). f"{x:g}" keeps 6 digits: 154,321.98 opened as 154322 and
    LBP 1,234,567 as 1.23457e+06, and Save wrote that."""
    text = format(Decimal(str(value or 0)), "f")
    if "." in text: text = text.rstrip("0").rstrip(".")
    return text if text not in ("", "-0") else "0"


def _amount(value):
    text = str(value if value is not None else "").replace(",", "").strip()
    if text.startswith("(") and text.endswith(")"): text = "-" + text[1:-1]
    try: return float(text)
    except ValueError: return None


def selection_totals(tree, columns, label, hint=None):
    """With 2 or more rows selected, the label shows how many and the total of every amount column (Debit, Credit,
    Total, VAT...): an automatic sum like the status bar of Excel."""
    amount_columns = [(index, key, title) for index, (key, title, *_rest) in enumerate(columns) if is_amount_column(key, title)]
    def update(_event=None):
        skip = getattr(tree, "_totals_skip", ())  # e.g. a running balance, whose sum means nothing
        try: selected = tree.selection()
        except tk.TclError: return
        if len(selected) < 2 or not amount_columns:
            label.config(text="")
            if hint is not None and not hint.winfo_manager(): hint.pack(side="right")
            return
        if hint is not None and hint.winfo_manager(): hint.pack_forget()  # room for the totals
        sums = {}
        for iid in selected:
            values = tree.item(iid, "values")
            for index, key, title in amount_columns:
                if key in skip: continue
                number = _amount(values[index]) if index < len(values) else None
                if number is not None: sums[title] = sums.get(title, 0.0) + number
        label.config(text=f"{len(selected)} selected   " + "   ".join(f"{title}: {total:,.2f}" for title, total in sums.items()))
    tree.bind("<<TreeviewSelect>>", update, add="+")
    return update


def company_settings(app):
    """2.9.71: the settings of the open company, read once per company / year (main currencies, VAT rate ...)."""
    client = getattr(app, "client", None)
    key = (getattr(client, "company_id", None), getattr(client, "fiscal_year", None))
    cache = getattr(app, "_main_currency_cache", None)
    if not cache or cache[0] != key or not isinstance(cache[1], dict):
        try: values = client.settings() if client is not None else {}
        except Exception: values = {}
        cache = (key, values if isinstance(values, dict) else {})
        try: app._main_currency_cache = cache
        except Exception: logging.getLogger("saber").debug("ignored error", exc_info=True)  # 2.9.105
    return cache[1]


def main_currency(app, which=1):
    """2.9.71: the company's two main currencies (chosen when the company was created, changed in Settings > General):
    1 = the first (base) currency, 2 = the second one. New vouchers, invoices, payments, imports and reports start with them."""
    values = company_settings(app)
    return str(values.get("base_currency" if int(which) == 1 else "second_currency") or ("USD" if int(which) == 1 else "LBP")).upper()


def vat_rate(app):
    """2.9.72: the company's standard VAT rate in % as a number (11 in Lebanon, 5 in the Emirates ...)."""
    try: return float(str(company_settings(app).get("vat_rate") or "11").replace("%", "").strip())
    except (TypeError, ValueError): return 11.0


def vat_rate_text(app):
    """'11%', '5%', '7.5%'"""
    return f"{vat_rate(app):g}%"


def account_names(app):
    """2.9.79: {account number: name} of the open company, read once (Chart of Accounts changes clear it)."""
    names = getattr(app, "_all_accounts", None)
    if not isinstance(names, dict) or not names:
        try: names = {str(a["code"]): a.get("name_en") or "" for a in app.client.accounts()}
        except Exception: names = {}
        if names:
            try: app._all_accounts = names
            except Exception: logging.getLogger("saber").debug("ignored error", exc_info=True)  # 2.9.105
    return names or {}


def account_name_box(app, parent, variable, accounts, width=22):
    """2.9.150: an account field that shows the account NAME only (Sales and Purchases). `variable` still holds
    'number - name' or the number, exactly as the other account fields do, so saving and posting are not changed.
    Two accounts with the same name: the list adds the number to tell them apart; the field shows the name."""
    names = {str(row["code"]): str(row.get("name_en") or "").strip() for row in accounts}
    count = {}
    for name in names.values(): count[name.casefold()] = count.get(name.casefold(), 0) + 1

    def name_of(value):
        text = str(value or "").strip()
        code, _dash, written = text.partition(" - ")
        code = code.strip()
        if not code.isdigit(): return text
        return written.strip() or names.get(code) or account_names(app).get(code) or names.get(code.ljust(9, "0")) or code

    def caption(code):
        name = names.get(str(code)) or str(code)
        return f"{name}  ({code})" if count.get(name.casefold(), 0) > 1 else name
    captions = {caption(code): code for code in names}
    shown = tk.StringVar(parent, value=name_of(variable.get()))
    box = ttk.Combobox(parent, textvariable=shown, values=list(captions), width=width)
    state = {"busy": False, "previous": variable.get()}

    def put(value):
        """Set the account (number, 'number - name' or empty) and show its name."""
        state["busy"] = True
        try:
            text = str(value or "").strip()
            if names.get(text): text = f"{text} - {names[text]}"
            variable.set(text); shown.set(name_of(text)); state["previous"] = text
        finally: state["busy"] = False

    def found(typed):
        return [row for row in accounts if row_matches_search((row["code"], row["name_en"], row.get("name_ar"), row.get("name_fr")), typed)]

    def typed_text(*_args):  # typed in the field: a half-typed name is never taken for the old account
        if state["busy"]: return
        state["busy"] = True
        try: variable.set(shown.get().strip())
        finally: state["busy"] = False

    def filled_in(*_args):  # filled in by the program
        if state["busy"]: return
        try:
            if box.winfo_exists(): put(variable.get())
        except tk.TclError: logging.getLogger("saber.ui").debug("account field already closed", exc_info=True)
    shown.trace_add("write", typed_text)
    trace = variable.trace_add("write", filled_in)

    def apply_account(code):
        put(code); box.tk_focusNext().focus_set()
    select, close = bind_account_suggestions(box, lambda: accounts, apply_account, caption)

    def commit(event=None):
        if event is not None and event.keysym == "Return" and select(event) == "break": return "break"
        close()
        text = shown.get().strip()
        known = state["previous"].split(" - ", 1)[0].strip().isdigit()  # else a name was filled in: find its account
        if not text or (known and text == name_of(state["previous"])): put(state["previous"] if text else "")
        elif text in captions: put(captions[text])
        elif text.split(" - ", 1)[0].strip() in names: put(text.split(" - ", 1)[0].strip())
        else:
            rows = found(text)
            exact = [row for row in rows if any(text.casefold() == str(row.get(key) or "").casefold() for key in ("name_en", "name_ar", "name_fr"))]
            rows = exact or rows
            put(str(rows[0]["code"]) if len(rows) == 1 and not text.isdigit() else state["previous"])
        if event is not None and event.keysym == "Return":
            box.tk_focusNext().focus_set(); return "break"

    def focus(_event):
        state["previous"] = variable.get(); app.active_account_variable = variable
        box.select_range(0, "end"); box.icursor("end")

    def cancel(_event):
        close(); put(state["previous"]); box.select_range(0, "end"); return "break"

    def choices():
        text = shown.get().strip()
        rows = accounts if not text or text == name_of(state["previous"]) else found(text)
        box["values"] = [caption(str(row["code"])) for row in rows]

    def closed(event):
        if event.widget is box:
            try: variable.trace_remove("write", trace)
            except tk.TclError: logging.getLogger("saber.ui").debug("trace already removed", exc_info=True)
    box.bind("<<ComboboxSelected>>", lambda _event: (close(), put(captions.get(shown.get(), state["previous"]))))
    box.bind("<FocusOut>", commit); box.bind("<Return>", commit); box.bind("<Tab>", commit)
    box.bind("<Escape>", cancel); box.bind("<FocusIn>", focus); box.bind("<Destroy>", closed, add="+")
    box.configure(postcommand=choices)
    box._f2 = lambda: app.open_account_lookup(variable, include_groups=True)
    box.bind("<F2>", lambda _event: (box._f2(), "break")[1])
    box._account_var = variable; box._shown_name = shown
    put(variable.get())
    return box


def account_label(app, value):
    """2.9.79: an account is always shown as 'number - name' (lists, sheets, forms). Text already labelled is kept."""
    text = str(value or "").strip()
    if not text or " - " in text: return text
    name = account_names(app).get(text)
    return f"{text} - {name}" if name else text


def accounting_setup(app, refresh=False):
    """2.9.81: the Accounting Settings of the open company for this user (hidden modules / reports, default accounts)."""
    client = getattr(app, "client", None)
    key = (getattr(client, "company_id", None), getattr(client, "fiscal_year", None))
    cache = getattr(app, "_accounting_setup_cache", None)
    if refresh or not cache or cache[0] != key:
        try: values = client.accounting_setup() if client is not None else {}
        except Exception: values = {}
        cache = (key, values if isinstance(values, dict) else {})
        try: app._accounting_setup_cache = cache
        except Exception: logging.getLogger("saber").debug("ignored error", exc_info=True)  # 2.9.105
    return cache[1]


def default_account_code(app, key):
    """2.9.81: a default posting account of Accounting Settings (the program default when it cannot be read)."""
    import accounting_setup as rules
    for row in accounting_setup(app).get("defaults") or []:
        if row.get("key") == key and row.get("account"): return str(row["account"])
    return rules.DEFAULT_ACCOUNTS[key][1]


def hidden_view(app):
    """2.9.81: what is hidden for this user in this company: the company's choice plus his own."""
    values = accounting_setup(app)
    return set(values.get("hidden") or []) | set(values.get("user_hidden") or [])


def account_code(value):
    """The account number of 'number - name' (or of a bare number)."""
    return str(value or "").split(" - ", 1)[0].strip()


def vat_currency(app, which=1):
    """2.9.72: the currencies of the VAT return: 1 = LBP in Lebanon (AED, EUR ... elsewhere), 2 = the one shown next to it (USD)."""
    values = company_settings(app)
    return str(values.get("vat_currency" if int(which) == 1 else "vat_second_currency") or ("LBP" if int(which) == 1 else "USD")).upper()


def search_arrows(entry, tree, choose, variable=None):
    """2.9.78: in a search box over a list, Up / Down (and Page Up / Down) move the highlighted row while you keep typing,
    Enter takes the highlighted row (the first one when none is), and the first match is highlighted after every key."""
    def first():
        try:
            rows = tree.get_children()
            if rows and not tree.selection(): tree.selection_set(rows[0]); tree.focus(rows[0]); tree.see(rows[0])
        except Exception: logging.getLogger("saber").debug("ignored error", exc_info=True)  # 2.9.105
    def move(step):
        rows = list(tree.get_children())
        if not rows: return "break"
        current = tree.selection()
        index = rows.index(current[0]) if current and current[0] in rows else -1
        index = max(0, min(len(rows) - 1, index + step))
        tree.selection_set(rows[index]); tree.focus(rows[index]); tree.see(rows[index])
        return "break"
    def enter(_event=None):
        rows = tree.get_children()
        if not rows: return "break"
        if not tree.selection(): tree.selection_set(rows[0]); tree.focus(rows[0])
        choose(); return "break"
    entry.bind("<Down>", lambda _e: move(1)); entry.bind("<Up>", lambda _e: move(-1))
    entry.bind("<Next>", lambda _e: move(10)); entry.bind("<Prior>", lambda _e: move(-10)); entry.bind("<Return>", enter)
    if variable is not None: variable.trace_add("write", lambda *_a: entry.after_idle(first))
    entry.after_idle(first)


def add_search_bar(tree, keep_tags=("section", "header", "group", "total")):
    """2.9.78: the same Search box as Uploaded Data, for a table built on its own (asset register, depreciation, DOE,
    warehouses, recipes, bank reconciliation, reports): every column is searched as you type, Clear shows everything
    again, and rows tagged as titles / totals of a report stay visible. Call it once the table is placed."""
    if getattr(tree, "_search_bar", None) is not None: return tree._search_bar
    holder = tree if tree.winfo_manager() == "pack" else tree.master
    if holder.winfo_manager() != "pack": return None
    bar = tk.Frame(holder.master, bg=LIGHT); bar.pack(fill="x", padx=4, pady=(4, 0), before=holder)
    variable = tk.StringVar()
    tk.Label(bar, text="Search:", bg=LIGHT, font=("Segoe UI", 9, "bold")).pack(side="left")
    entry = tk.Entry(bar, textvariable=variable, width=30); entry._is_search_entry = True; entry.pack(side="left", padx=6)
    tk.Button(bar, text="Clear", command=lambda: variable.set(""), bg=NAVY, fg="white", border=0, padx=10, pady=2).pack(side="left")
    real_insert, real_delete = tree.insert, tree.delete
    tree._search_rows = []; counter = {"n": 0}
    def kept(kwargs):
        tags = kwargs.get("tags") or ()
        tags = (tags,) if isinstance(tags, str) else tags
        return any(tag in keep_tags for tag in tags) or row_matches_search(kwargs.get("values", ()), variable.get())
    def tracked_insert(parent_id, index, *args, **kwargs):
        counter["n"] += 1; kwargs.setdefault("iid", f"find-{id(tree)}-{counter['n']}")
        tree._search_rows.append((parent_id, index, args, kwargs))
        if parent_id == "" and not kept(kwargs): return kwargs["iid"]
        return real_insert(parent_id, index, *args, **kwargs)
    def tracked_delete(*item_ids):
        requested = {str(i) for i in item_ids}
        if requested >= {str(i) for i in tree.get_children("")}: tree._search_rows.clear()
        else: tree._search_rows = [r for r in tree._search_rows if str(r[3].get("iid")) not in requested]
        present = [i for i in item_ids if tree.exists(i)]
        if present: real_delete(*present)
    def apply(*_a):
        visible = tree.get_children("")
        if visible: real_delete(*visible)
        for parent_id, index, args, kwargs in tree._search_rows:
            if parent_id == "" and kept(kwargs): real_insert(parent_id, "end", *args, **kwargs)
    pending = {"id": None}
    def schedule(*_a):
        if pending["id"] is not None:
            try: tree.after_cancel(pending["id"])
            except Exception: logging.getLogger("saber").debug("ignored error", exc_info=True)  # 2.9.105
        pending["id"] = tree.after(180, apply)
    variable.trace_add("write", schedule)
    tree.insert = tracked_insert; tree.delete = tracked_delete; tree.search_var = variable; tree._search_bar = bar
    return bar


def refresh_when_shown(app, method, page_name, built):
    """Reload a list now when its screen is in view; otherwise the moment it is opened. Saving a document no longer waits
    for lists nobody is looking at, and an opened list is always current. A screen not made yet loads itself when made."""
    loaded = app.__dict__
    page = loaded.get(page_name)
    if "main_notebook" not in loaded or page is None:
        if hasattr(app, method): getattr(app, method)()
        return
    if built not in loaded: return
    if page.winfo_viewable():
        getattr(app, method)(); return
    waiting = loaded.setdefault("_lists_to_refresh", set()); waiting.add((method, str(page)))

    def shown(_event=None):
        def run(tries=20):
            try:
                if not page.winfo_exists() or (method, str(page)) not in waiting: return
                if page.winfo_viewable(): waiting.discard((method, str(page))); getattr(app, method)()
                elif tries: page.after(50, lambda: run(tries - 1))  # 2.9.159: Windows can say 'shown' a moment before the page is in view
            except tk.TclError: pass  # the window was closed
        page.after_idle(run)
    bound = page.__dict__.setdefault("_refresh_when_shown", set())
    if method not in bound:
        bound.add(method)
        for widget in {page, app.main_tab_container(page)}: widget.bind("<Map>", shown, add="+")


def reports_changed(app, invoices=False):
    """After a save, an edit or a delete: the General Journal, the Trial Balance and the Statement on screen."""
    if invoices: refresh_when_shown(app, "load_invoices", "invoices_tab", "invoice_tree")
    refresh_when_shown(app, "load_journal", "journal_tab", "journal_tree")
    refresh_when_shown(app, "load_trial", "trial_tab", "trial_state")
    refresh_when_shown(app, "load_statement", "statement_tab", "statement_state")
    if "main_notebook" not in app.__dict__: return
    # 2.9.150: these kept the figures of before the save until Apply or Refresh was pressed
    refresh_when_shown(app, "load_dashboard", "dashboard_tab", "dashboard_cards")
    refresh_when_shown(app, "load_profit_loss", "pnl_tab", "pnl_tree")
    refresh_when_shown(app, "load_financial_reports", "reports_tab", "ledger_tree")
    if app.__dict__.get("cfo"): refresh_when_shown(app, "refresh_cfo_reports", "reports_tab", "cfo")  # 2.9.151
    if app.__dict__.get("_ageing_loaded"): refresh_when_shown(app, "load_ageing_report", "aging_page", "aging_tree")
    refresh_when_shown(app, "load_inventory", "inventory_tab", "items_tree")


DELETABLE = ("journal_voucher", "invoice", "payment")  # the entries a list can delete with their document


def status_word(status):
    """2.9.164 (owner): a document is saved or it is not saved - the words posted, review and draft are not shown."""
    import arabic_ui
    word = {"posted": "Saved", "review": "Not saved", "draft": "Not saved"}.get(str(status or ""), str(status or "").title())
    return arabic_ui.translate(word) if arabic_ui.active() else word


def ask_delete(app, title, shown, parent=None):
    """The one question before a delete (owner decision 28-12-2026: delete is real for everybody, nothing stays void)."""
    return messagebox.askyesno(title, f"Delete {shown}?\n\nIt goes from the company with its journal entries: no report shows it any more. "
                                      "Its number stays free. A copy is kept only in the audit log.", parent=parent or app)


def delete_document(app, kind, record_id):
    """Delete an invoice / purchase / credit note ("invoice") or a receipt / payment ("payment"). The server refuses a posted one to anybody but the administrator."""
    if (getattr(app, "current_user", None) or {}).get("role") == "admin": return app.client.delete_permanently(kind, record_id)
    return app.client.delete_invoice(record_id) if kind == "invoice" else app.client.delete_payment(record_id)


def delete_entry(app, row):
    """Delete the document of a journal row (voucher, invoice, receipt / payment)."""
    kind = row["source_type"]
    return app.client.delete_permanently(kind, row["entry_id"] if kind == "journal_voucher" else row["source_id"])


def delete_voucher(app, entry_id):
    """A manual voucher after its one question: the administrator removes a posted one too, others only a draft."""
    admin = (getattr(app, "current_user", None) or {}).get("role") == "admin"
    return app.client.delete_permanently("journal_voucher", entry_id) if admin else app.client.delete_journal_voucher(entry_id)


def bulk_action(title, labels, action, parent=None):
    """2.9.69: run `action(key)` for every selected record; one question before, one summary after.
    labels = [(key, text shown)]. Returns the keys that were done."""
    if not labels: return []
    done, failed = [], []
    for key, text in labels:
        try: action(key); done.append(key)
        except Exception as exc: failed.append(f"{text}: {exc}")
    message = f"{len(done)} done" + (f", {len(failed)} not done:\n\n" + "\n".join(failed[:15]) + (f"\n... and {len(failed) - 15} more" if len(failed) > 15 else "") if failed else ".")
    (messagebox.showwarning if failed else messagebox.showinfo)(title, message, **({"parent": parent} if parent else {}))
    return done


def column_toggles(tree, keys, store_key):
    """2.9.69: tick boxes next to the Search box that show / hide some columns of a table (kept on this computer)."""
    import desktop_layout
    bar = getattr(tree, "_search_bar", None)
    if bar is None: return {}
    titles = getattr(tree, "_column_titles", {})
    hidden = set(desktop_layout.layout_settings().get("hidden_columns", {}).get(store_key, []))
    variables = {}
    def apply():
        shown = [key for key in tree["columns"] if key not in keys or variables[key].get()]
        tree.configure(displaycolumns=shown)
        saved = dict(desktop_layout.layout_settings().get("hidden_columns", {}))
        saved[store_key] = [key for key in keys if not variables[key].get()]
        desktop_layout.save_layout_settings(hidden_columns=saved)
    box = tk.Frame(bar, bg=LIGHT); totals = getattr(tree, "_selection_totals", None)
    box.pack(side="left", padx=(14, 0), **({"before": totals} if totals is not None else {}))
    tk.Label(box, text="Show:", bg=LIGHT, font=("Segoe UI", 9, "bold")).pack(side="left")
    for key in keys:
        variables[key] = tk.BooleanVar(master=tree, value=key not in hidden)
        tk.Checkbutton(box, text=titles.get(key, key), variable=variables[key], command=apply, bg=LIGHT).pack(side="left")
    if hidden: tree.configure(displaycolumns=[key for key in tree["columns"] if key not in hidden])
    tree._column_toggles = variables
    return variables
