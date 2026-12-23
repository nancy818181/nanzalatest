"""2.9.151: Help - write what you want, see where it is and how it is done, and go there."""
from __future__ import annotations

import difflib
import re
import tkinter as tk
import unicodedata
from tkinter import ttk

from help_search_topics import TOPICS

NAVY, GOLD, LIGHT, MUTED = "#0A1931", "#D4A017", "#F4F7FA", "#5f6b76"
_SKIP = {"the", "a", "an", "of", "to", "in", "is", "how", "do", "i", "where", "what", "for", "and", "my", "can", "wayn", "wen", "kif", "shu", "shou", "baddeh", "baddi",
    "bade", "w", "l", "el", "al", "b", "bl",
         "3a", "3al", "fi", "ma", "la", "ta", "a3mol", "e3mol", "shi", "كيف", "وين", "اين", "أين", "شو", "بدي", "في", "من", "على", "ال", "le", "les", "de", "du", "un", "une", "comment"}


def plain(text):
    text = "".join(c for c in unicodedata.normalize("NFKD", str(text).casefold()) if not unicodedata.combining(c))
    return text.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي").replace("ة", "ه")


def words_of(text):
    found = re.findall(r"[\w&]+", plain(text)); skip = {plain(w) for w in _SKIP}
    return [w[2:] if w.startswith("ال") and len(w) > 4 else w for w in found if w not in skip]


_INDEX = [({w for w in words_of(t[0] + " " + t[1])}, {w for w in words_of(t[4])}, {w for w in words_of(" ".join(t[3]) + " " + t[5] + " " + t[6])}) for t in TOPICS]


def search(text, page=None):
    """The topics that answer the text, best first. Part of a word is enough, and one wrong letter is forgiven.
    Without text: the topics of the open screen, then the others."""
    asked = words_of(text)
    if not asked: return sorted(TOPICS, key=lambda t: t[2] != page) if not str(text).strip() else []
    scored = []
    for order, (topic, groups) in enumerate(zip(TOPICS, _INDEX)):
        total = 0; missed = 0
        for word in asked:
            best = 0
            for weight, known in zip((6, 5, 1), groups):
                if word in known: best = max(best, weight + 1)
                elif len(word) >= 2 and any(k.startswith(word) for k in known): best = max(best, weight * .8)
                elif len(word) >= 5 and weight > 1 and difflib.get_close_matches(word, [k for k in known if len(k) >= 4], 1, .78): best = max(best, weight * .6)
            total += best; missed += not best
        if total and missed < len(asked): scored.append((-(total / len(asked)) + missed * 1.5, topic[2] != page, order, topic))
    return [row[3] for row in sorted(scored, key=lambda row: row[:3])][:20]


class HelpMixin:
    def open_help(self, _event=None):
        """The Help button and F1."""
        if not getattr(self, "main_tab_pages", None) or "main_notebook" not in self.__dict__: return self.open_page_help()
        window = self.__dict__.get("_help_window")
        if window is not None and window.winfo_exists(): window.deiconify(); window.lift(); window._entry.focus_set(); return window
        window = self._help_window = tk.Toplevel(self); window.title("Help"); window.configure(bg=LIGHT); window.transient(self); self.fit_dialog(window, 860, 560)
        arabic = str(self.language.get()).lower().startswith("ar"); page = getattr(self, "_open_page_attribute", "") or ""
        tk.Label(window, text="What do you want to do?", bg=LIGHT, fg=NAVY, font=("Segoe UI", 13, "bold"), anchor="w").pack(fill="x", padx=16, pady=(14, 4))
        text = tk.StringVar(); entry = tk.Entry(window, textvariable=text, font=("Segoe UI", 13)); entry._is_search_entry = True; window._entry = entry
        entry.pack(fill="x", padx=16, ipady=5)
        tk.Label(window, text="Write a word: bank, vat, budget, invoice, salary ... in English or Arabic, as you say it.", bg=LIGHT, fg=MUTED, anchor="w").pack(fill="x", padx=16, pady=(2, 6))
        body = tk.Frame(window, bg=LIGHT); body.pack(fill="both", expand=True, padx=16); body.grid_columnconfigure(0, weight=2, uniform="help")
        body.grid_columnconfigure(1, weight=3, uniform="help"); body.grid_rowconfigure(0, weight=1)
        left = tk.Frame(body, bg="white", highlightbackground="#D7DEE8", highlightthickness=1); left.grid(row=0, column=0, sticky="nsew")
        names = tk.Listbox(left, font=("Segoe UI", 10), activestyle="none", border=0, highlightthickness=0, bg="white", fg=NAVY, selectbackground=GOLD, selectforeground=NAVY, exportselection=False,
                           justify="right" if arabic else "left")
        scroll = ttk.Scrollbar(left, orient="vertical", command=names.yview); names.configure(yscrollcommand=scroll.set); scroll.pack(side="right", fill="y")
        names.pack(fill="both", expand=True, padx=6, pady=6)
        right = tk.Frame(body, bg="white", highlightbackground="#D7DEE8", highlightthickness=1); right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        side = "e" if arabic else "w"; justify = "right" if arabic else "left"
        title = tk.Label(right, bg="white", fg=NAVY, font=("Segoe UI", 12, "bold"), anchor=side, justify=justify); title.pack(fill="x", padx=14, pady=(12, 2))
        where = tk.Label(right, bg="white", fg="#8a6300", font=("Segoe UI", 10, "bold"), anchor=side, justify=justify); where.pack(fill="x", padx=14)
        steps = tk.Label(right, bg="white", fg=NAVY, font=("Segoe UI", 10), anchor="n" + side, justify=justify); steps.pack(fill="both", expand=True, padx=14, pady=10)
        for label in (title, where, steps): label.bind("<Configure>", lambda event: event.widget.configure(wraplength=max(200, event.width - 6)))
        buttons = tk.Frame(right, bg="white"); buttons.pack(fill="x", padx=14, pady=(0, 12))
        go = tk.Button(buttons, text="Take me there", bg=GOLD, fg=NAVY, border=0, padx=18, pady=7, font=("Segoe UI", 9, "bold")); go.pack(side="left")
        self.action_button(buttons, "Help with pictures", lambda: self.open_page_help(state["topic"][2] if state["topic"] else None)).pack(side="left", padx=8)
        state = {"found": [], "topic": None, "after": None}
        def show(_event=None):
            chosen = names.curselection(); topic = state["topic"] = state["found"][chosen[0]] if chosen else None
            go.config(state="normal" if topic else "disabled")
            if not topic:
                empty = not text.get().strip(); title.config(text="" if empty else "Nothing found"); where.config(text="")
                steps.config(text="" if empty else "Try another word, for example the name of the document."); return
            title.config(text=topic[1] if arabic else topic[0]); where.config(text=self.help_place(topic)); steps.config(text=re.sub(r" (?=\d\. )", "\n", topic[6] if arabic else topic[5]))
        def find(*_args):
            state["found"] = search(text.get(), page); names.delete(0, "end")
            for topic in state["found"]: names.insert("end", topic[1] if arabic else topic[0])
            if state["found"]: names.selection_set(0)
            show()
        def take(_event=None):
            topic = state["topic"]
            if topic: window.destroy(); self.go_to_help_topic(topic)
        def move(step):
            if not state["found"]: return "break"
            index = min(len(state["found"]) - 1, max(0, (names.curselection() or (0,))[0] + step)); names.selection_clear(0, "end"); names.selection_set(index)
            names.see(index); show(); return "break"
        go.config(command=take); names.bind("<<ListboxSelect>>", show); names.bind("<Double-1>", take); text.trace_add("write", find)
        entry.bind("<Return>", take); entry.bind("<Down>", lambda _e: move(1)); entry.bind("<Up>", lambda _e: move(-1)); window.bind("<Escape>", lambda _e: window.destroy())
        window._help = {"text": text, "names": names, "title": title, "where": where, "steps": steps, "take": take, "state": state}
        find(); entry.focus_set(); return window

    def help_place(self, topic):
        """Payment & Receipt  >  Bank Reconciliation, in the language of the screen."""
        import arabic_ui
        try: page = self.tab_names[self._page_attributes.index(topic[2])]
        except (ValueError, IndexError, AttributeError): page = ""
        parts = [page] + [arabic_ui.translate(tab) if arabic_ui.active() else tab for tab in topic[3]]
        return ("  ‹  " if arabic_ui.active() else "  ›  ").join(part for part in parts if part)

    def go_to_help_topic(self, topic):
        """Opens the screen, then the tab inside it."""
        import arabic_ui
        if topic[2] not in getattr(self, "_page_attributes", ()): return self.select_main_tab(None)
        page = self.main_tab_pages[self._page_attributes.index(topic[2])]; self.select_main_tab(page); self.update_idletasks()
        if topic[0].startswith("Quotation"): return self.open_commercial_documents(quotations_only=True)
        def notebooks(widget):
            for child in widget.winfo_children():
                if isinstance(child, ttk.Notebook): yield child
                yield from notebooks(child)
        for name in topic[3]:
            wanted = {name, arabic_ui.translate(name)}
            for notebook in notebooks(page):
                tab = next((t for t in notebook.tabs() if notebook.tab(t, "text").strip() in wanted), None)
                if tab is None: continue
                if notebook.tab(tab, "state") == "hidden": _say("This report is hidden for this company or for you (Settings > Accounting Settings).")
                else: notebook.select(tab)
                break


def _say(text):
    from tkinter import messagebox
    messagebox.showinfo("Help", text)
