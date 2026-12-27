"""2.9.155: the invoice beside its entry.

One pane on the right of every screen. Each screen gives it the documents of the entry that is open; the pane shows the one of the
screen in front and hides when that entry has none. Pages are drawn on this computer (pypdfium2), one at a time."""
from __future__ import annotations

import io
import logging
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import desktop_layout
from pdf_lock import PDFIUM
from desktop_attachments import IMAGE_TYPES, LIGHT, NAVY, open_externally, save_copy

log = logging.getLogger("saber.attachments")
CLIP = "  \U0001F4CE"
GREY = "#5A6772"


def _page_of(widget):
    """The tab page a field belongs to: a field on it may be folded away while its page is in front."""
    while widget is not None and not isinstance(widget.master, ttk.Notebook): widget = widget.master
    return widget


def without_clip(text): return str(text or "").split(CLIP)[0]


class Pages:
    """The pages of a PDF or an image, drawn at the width asked."""
    def __init__(self, file_name, content):
        self.pdf = self.image = None
        if content[:5] == b"%PDF-" or Path(str(file_name)).suffix.lower() == ".pdf":
            import pypdfium2
            with PDFIUM: self.pdf = pypdfium2.PdfDocument(content); self.count = len(self.pdf)
        elif Path(str(file_name)).suffix.lower() in IMAGE_TYPES:
            from PIL import Image, ImageOps
            image = Image.open(io.BytesIO(content)); image.load(); self.image = ImageOps.exif_transpose(image).convert("RGB"); self.count = 1
        else: raise ValueError("This kind of file cannot be shown here. Use Open or Download.")

    def picture(self, index, width):
        if self.pdf is None: return self.image.resize((width, max(1, round(self.image.height * width / self.image.width))))
        with PDFIUM:  # the reader may be drawing the same file in its own thread
            page = self.pdf[index]; bitmap = page.render(scale=width / max(1, page.get_width())); picture = bitmap.to_pil().copy(); bitmap.close(); page.close()
        return picture

    def close(self):
        if self.pdf is not None:
            with PDFIUM: self.pdf.close()
            self.pdf = None


class DocumentPane:
    def __init__(self, app, beside=None):
        """beside: the packed widget the pane stands next to; None = the screens of the main window."""
        self.in_window = beside is not None; self.app = app; self.notebook = app.main_notebook if beside is None else beside; self.host = self.notebook.master
        self.owners = []  # [widget of the screen, title, documents, index]: the last one given comes first
        self.pages = None; self.shown = None; self.page = 0; self.zoom = 1.0; self.photo = None; self.wanted = True; self._later = None
        self.frame = tk.Frame(self.host, bg=LIGHT); self.frame.pack_propagate(False)
        kept = desktop_layout.layout_settings().get("document_pane") or {}  # the size and side of last time, on this computer
        self.width = kept.get("width") if isinstance(kept.get("width"), int) else None; self.side = "left" if kept.get("side") == "left" else "right"
        self.grip = grip = tk.Frame(self.frame, bg="#c5ced8", width=10, cursor="sb_h_double_arrow")
        tk.Label(grip, text="\u22EE", bg="#c5ced8", fg=NAVY, font=("Segoe UI", 12, "bold"), cursor="sb_h_double_arrow").place(relx=0.5, rely=0.5, anchor="center")
        for part in (grip, *grip.winfo_children()):
            part.bind("<B1-Motion>", self._drag); part.bind("<ButtonRelease-1>", lambda _e: self._keep())
        # 2.9.156: closed is not lost - a narrow strip at the edge brings the document back
        self.strip = tk.Button(self.host, text="\U0001F4CE\n\nP\nD\nF", command=self.reopen, bg=NAVY, fg="white", border=0, width=3, font=("Segoe UI", 10, "bold"), cursor="hand2")
        self.head = head = tk.Frame(self.frame, bg=NAVY); head.pack(fill="x")
        self.title = tk.Label(head, text="", bg=NAVY, fg="white", anchor="w", font=("Segoe UI", 9, "bold"))
        tk.Button(head, text="✕", command=self.close, bg=NAVY, fg="white", border=0, padx=10, cursor="hand2").pack(side="right")
        tk.Button(head, text="\u21C4", command=self.swap, bg=NAVY, fg="white", border=0, padx=10, cursor="hand2").pack(side="right")
        self.title.pack(side="left", fill="x", expand=True, padx=8, pady=5)
        self.choice = ttk.Combobox(self.frame, state="readonly"); self.choice.bind("<<ComboboxSelected>>", lambda _e: self._choose(self.choice.current()))
        bar = tk.Frame(self.frame, bg=LIGHT); bar.pack(fill="x", padx=4, pady=4); self.bar = bar
        def button(text, command): return tk.Button(bar, text=text, command=command, bg=NAVY, fg="white", border=0, padx=8, pady=3, font=("Segoe UI", 9, "bold"), cursor="hand2")
        for text, command in (("◀", lambda: self.go(-1)), ("▶", lambda: self.go(1)), ("−", lambda: self.scale(0.8)), ("+", lambda: self.scale(1.25)), ("Fit", lambda: self.scale(None))):
            button(text, command).pack(side="left", padx=1)
        self.label = tk.Label(bar, text="", bg=LIGHT, fg=NAVY, font=("Segoe UI", 9)); self.label.pack(side="left", padx=6)
        for text, command in (("Download", lambda: self._file(save_copy)), ("Open", lambda: self._file(lambda _p, name, data: open_externally(name, data)))):
            button(text, command).pack(side="right", padx=1)
        body = tk.Frame(self.frame, bg=GREY); body.pack(fill="both", expand=True); body.grid_rowconfigure(0, weight=1); body.grid_columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(body, bg=GREY, highlightthickness=0); self.canvas.grid(row=0, column=0, sticky="nsew")
        down = ttk.Scrollbar(body, orient="vertical", command=self.canvas.yview); down.grid(row=0, column=1, sticky="ns")
        across = ttk.Scrollbar(body, orient="horizontal", command=self.canvas.xview); across.grid(row=1, column=0, sticky="ew")
        self.canvas.configure(yscrollcommand=down.set, xscrollcommand=across.set)
        self.canvas.bind("<Configure>", lambda _e: self.draw_later()); self.canvas.bind("<ButtonPress-1>", lambda e: self.canvas.scan_mark(e.x, e.y))
        self.canvas.bind("<B1-Motion>", lambda e: self.canvas.scan_dragto(e.x, e.y, gain=1))
        self.canvas.bind("<MouseWheel>", lambda e: (self.canvas.yview_scroll(-1 if e.delta > 0 else 1, "units"), "break")[1])
        self.canvas.bind("<Button-4>", lambda _e: self.canvas.yview_scroll(-1, "units")); self.canvas.bind("<Button-5>", lambda _e: self.canvas.yview_scroll(1, "units"))
        self.canvas.bind("<Destroy>", lambda _e: self.pages and self.pages.close())
        if beside is None: app.bind_all("<<NotebookTabChanged>>", lambda _e: self.refresh_later(), add="+")

    # ---- what each screen gives
    def give(self, owner, title, documents, wanted=None):
        """documents: [(file name, function returning its bytes)]"""
        if wanted: self.wanted = True
        self.owners = [item for item in self.owners if item[0] is not owner]
        if documents: self.owners.insert(0, [owner, title, list(documents), 0])
        self.shown = None; self.refresh()
        if documents: self.refresh_later()  # its screen may be opening just now

    def refresh_later(self):
        try:
            for wait in (60, 500): self.frame.after(wait, self.refresh)  # again a little later: a slow computer draws the screen after the first one
        except tk.TclError: pass

    def _front(self):
        if self.in_window: return self.owners[0] if self.owners else None  # one entry, one window: shown even before the window is drawn
        for item in self.owners:
            try:
                page = _page_of(item[0]) or item[0]
                if page.winfo_exists() and page.winfo_viewable(): return item
            except tk.TclError: continue
        return None

    def refresh(self):
        try:
            if not self.frame.winfo_exists(): return
        except tk.TclError: return
        item = self._front()
        if item is None or not self.wanted:
            if self.frame.winfo_manager(): self.frame.pack_forget()
            if item is None: self.strip.pack_forget()
            elif not self.strip.winfo_manager(): self.strip.pack(side=self.side, fill="y", padx=(0, 8) if self.side == "right" else (8, 0), pady=(6, 8), before=self.notebook)
            return
        self.strip.pack_forget()
        if not self.frame.winfo_manager():
            room = self.host.winfo_width(); wide = self.width or int(room * (0.42 if room >= 1400 else 0.36))
            self.frame.configure(width=max(300, min(wide, int(room * 0.7)))); self._place()
        if self.shown is item: return
        self.shown = item; names = [name for name, _load in item[2]]
        self.title.configure(text=f"{item[1]}   {names[item[3]]}")
        if len(names) > 1:
            self.choice.configure(values=[f"{number}. {name}" for number, name in enumerate(names, 1)]); self.choice.current(item[3])
            self.choice.pack(fill="x", padx=4, pady=(4, 0), before=self.bar)
        else: self.choice.pack_forget()
        self._load(item)

    def _place(self):
        self.grip.pack_forget(); self.frame.pack_forget()
        self.grip.pack(side="left" if self.side == "right" else "right", fill="y", before=self.head)
        self.frame.pack(side=self.side, fill="y", padx=8, pady=(6, 8), before=self.notebook)

    def swap(self): self.side = "left" if self.side == "right" else "right"; self._place(); self._keep()

    def _keep(self): desktop_layout.save_layout_settings(document_pane={"side": self.side, "width": self.width})

    def _load(self, item):
        if self.pages: self.pages.close()
        self.pages = None; self.page = 0; self.zoom = 1.0; name, load = item[2][item[3]]
        try: self.content = load(); self.pages = Pages(name, self.content); self.problem = ""
        except Exception as exc:  # a damaged file or one of another kind: said in the pane, the entry stays usable
            log.warning("Document not shown (%s): %s", name, exc); self.problem = str(exc) or "This document cannot be shown"
        self.draw_later()

    def _choose(self, index):
        if self.shown and index >= 0: self.shown[3] = index; item = self.shown; self.shown = None; self.refresh() if item else None

    def close(self): self.wanted = False; self.refresh()

    def reopen(self): self.wanted = True; self.refresh()

    # ---- drawing
    def draw_later(self):
        if self._later is None: self._later = self.canvas.after(60, self.draw)

    def draw(self):
        self._later = None
        try: room = self.canvas.winfo_width()
        except tk.TclError: return
        self.canvas.delete("all")
        if self.pages is None:
            self.canvas.create_text(12, 20, text=getattr(self, "problem", ""), anchor="nw", fill="white", width=max(80, room - 24)); self.label.configure(text=""); return
        from PIL import ImageTk
        width = max(120, min(4000, int((room - 16) * self.zoom)))
        picture = self.pages.picture(self.page, width); self.photo = ImageTk.PhotoImage(picture, master=self.canvas)
        self.canvas.create_image(max(8, (room - picture.width) // 2), 8, image=self.photo, anchor="nw")
        self.canvas.configure(scrollregion=(0, 0, max(room, picture.width + 16), picture.height + 16))
        self.label.configure(text=f"{self.page + 1} / {self.pages.count}")

    def go(self, step):
        if self.pages: self.page = max(0, min(self.pages.count - 1, self.page + step)); self.canvas.yview_moveto(0); self.draw()

    def scale(self, factor): self.zoom = max(0.5, min(5.0, self.zoom * factor)) if factor else 1.0; self.draw()

    def _drag(self, event):
        left = self.host.winfo_rootx(); on_the_left = self.frame.winfo_rootx() < self.notebook.winfo_rootx()  # Arabic: the screen is mirrored, or moved with \u21C4
        wide = event.x_root - left if on_the_left else left + self.host.winfo_width() - event.x_root
        self.width = max(300, min(int(self.host.winfo_width() * 0.7), wide - 8)); self.frame.configure(width=self.width)

    def _file(self, action):
        if not self.shown or getattr(self, "content", None) is None: return
        try: action(self.app, self.shown[2][self.shown[3]][0], self.content)
        except OSError as exc: messagebox.showerror("Attachment", f"Could not open it: {exc}", parent=self.app)


def pane_of(app, create=True):
    pane = getattr(app, "_document_pane", None); notebook = getattr(app, "main_notebook", None)
    if pane is not None and pane.notebook is notebook: return pane
    if not create or notebook is None: return None
    app._document_pane = DocumentPane(app); return app._document_pane


def show_beside(app, owner, title, items, download, wanted=None):
    """The documents saved with an entry. `download(item)` returns the bytes of one."""
    pane = pane_of(app)
    if pane is not None: pane.give(owner, title, [(item["file_name"], lambda record=item: download(record)) for item in items], wanted)


def documents_in_window(app, window, beside, title, items, download):
    """The same pane inside an edit window (a window in front of the screen would cover the other one)."""
    window._document_pane = DocumentPane(app, beside); window.update_idletasks()
    window._document_pane.give(beside, title, [(item["file_name"], lambda record=item: download(record)) for item in items])


def show_file_beside(app, owner, title, path):
    """A document just chosen on this computer, before Save."""
    pane = pane_of(app)
    if pane is not None: pane.give(owner, title, [(Path(path).name, Path(path).read_bytes)], wanted=True)  # just chosen: shown even if the last one was closed


def nothing_beside(app, owner):
    pane = pane_of(app, create=False)
    if pane is not None: pane.give(owner, "", [])


def documents_of_entry(app, owner, title, count, fetch, download):
    """After an entry is opened: its documents beside it. Never stops the entry from opening."""
    if not count: return nothing_beside(app, owner)
    try: show_beside(app, owner, title, fetch(), download)
    except (RuntimeError, OSError, ValueError, KeyError) as exc: log.warning("Documents of %s not shown: %s", title, exc)
