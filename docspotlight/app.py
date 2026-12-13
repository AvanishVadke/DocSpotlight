"""The window. One big search box; results appear as you type."""
from __future__ import annotations
import importlib.util
import json
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
import tkinter.font as tkfont
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

from . import __version__, db, paths
from .engine import Engine, HL_END, HL_START, Result

IS_WIN = sys.platform == "win32"
BG, FG, MUTED, FAINT = "#ffffff", "#1f2328", "#59636e", "#8b949e"
ACCENT, SEL_BG, HL_BG, BORDER = "#1a56db", "#eaf1ff", "#fff1a8", "#c9ced6"

BADGES = {
    ".pdf": ("PDF", "#d93025"), ".doc": ("WORD", "#1a56db"), ".docx": ("WORD", "#1a56db"), ".odt": ("WORD", "#1a56db"),
    ".rtf": ("WORD", "#1a56db"), ".xls": ("EXCEL", "#188038"), ".xlsx": ("EXCEL", "#188038"), ".xlsm": ("EXCEL", "#188038"),
    ".ods": ("EXCEL", "#188038"), ".csv": ("CSV", "#188038"), ".ppt": ("SLIDES", "#c2570c"), ".pptx": ("SLIDES", "#c2570c"),
    ".odp": ("SLIDES", "#c2570c"), ".txt": ("TEXT", "#59636e"), ".md": ("TEXT", "#59636e"),
    ".jpg": ("IMAGE", "#8e24aa"), ".jpeg": ("IMAGE", "#8e24aa"), ".png": ("IMAGE", "#8e24aa"),
    ".tif": ("IMAGE", "#8e24aa"), ".tiff": ("IMAGE", "#8e24aa"),
}

WELCOME = [
    ("Type in the box above to find a document.", "big"),
    ("", None),
    ("Part of the file name", "bold"), ("property agreement", "ex"),
    ("Words inside the document", "bold"), ("payment before registration", "ex"),
    ("Something you remember", "bold"), ("the letter where the builder refused possession", "ex"),
    ("A date", "bold"), ("insurance last year", "ex"),
    ("An exact phrase", "bold"), ("\u201creceived prior to registration\u201d", "ex"),
]


def open_path(path: str):
    if IS_WIN:
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def show_in_folder(path: str):
    if IS_WIN:
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    else:
        open_path(os.path.dirname(path))


class Config:
    def __init__(self, data_dir):
        self.file = os.path.join(data_dir, "config.json")
        self.roots = paths.default_roots()
        self.ocr_images = False
        try:
            with open(self.file, encoding="utf-8") as f:
                d = json.load(f)
            self.roots = d.get("roots") or self.roots
            self.ocr_images = bool(d.get("ocr_images", False))
        except (OSError, ValueError):
            pass

    def save(self):
        with open(self.file, "w", encoding="utf-8") as f:
            json.dump({"roots": self.roots, "ocr_images": self.ocr_images}, f)


class App(tk.Tk):
    def __init__(self, data_dir: str | None = None):
        super().__init__()
        self.engine = Engine(data_dir)
        self.cfg = Config(self.engine.data_dir)
        self.title("Document Spotlight")
        self.geometry("980x760")
        self.minsize(640, 480)
        self.configure(bg=BG)

        base = tkfont.nametofont("TkDefaultFont").actual()["family"]
        fam = "Segoe UI" if IS_WIN else base
        self.f_entry = tkfont.Font(family=fam, size=20)
        self.f_title = tkfont.Font(family=fam, size=13, weight="bold")
        self.f_body = tkfont.Font(family=fam, size=11)
        self.f_small = tkfont.Font(family=fam, size=10)
        self.f_badge = tkfont.Font(family=fam, size=8, weight="bold")
        self.f_hl = tkfont.Font(family=fam, size=11, weight="bold")

        self.results: list[Result] = []
        self.blocks: list[tuple[str, str]] = []
        self.sel = -1
        self.seq = 0
        self.q: queue.Queue = queue.Queue()
        self._after = None
        self._was_running = False
        self._last_query = ""
        self.ftype = tk.StringVar(value="All")

        self._set_icon()
        self._build()
        self._check_libs()
        self._show_welcome()
        self.after(40, self._poll)
        self.after(300, self._update_status)
        self.after(500, self._start_index)
        self.after(45 * 60 * 1000, self._periodic)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.entry.focus_set()

    def _set_icon(self):
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        try:
            if IS_WIN:
                self.iconbitmap(os.path.join(base, "assets", "icon.ico"))
            self._icon64 = tk.PhotoImage(file=os.path.join(base, "assets", "icon_64.png"))
            self.iconphoto(True, self._icon64)
            self._logo36 = tk.PhotoImage(file=os.path.join(base, "assets", "icon_36.png"))
        except Exception:
            self._logo36 = None

    def _check_libs(self):
        if getattr(sys, "frozen", False):
            return
        missing = [m for m in ("pymupdf", "openpyxl") if importlib.util.find_spec(m) is None]
        if missing:
            tk.Label(self, text="Some parts are not installed (" + ", ".join(missing) + "), so PDF or Excel files can't be read.\n"
                     "Close this window, connect to the internet and run run.bat again.",
                     bg="#fde8e8", fg="#9b1c1c", font=self.f_small, justify="left", anchor="w", padx=14, pady=8
                     ).pack(fill="x", padx=28, pady=(10, 0), before=self.mid)

    # ------------------------------------------------------------------ layout
    def _build(self):
        style = ttk.Style(self)
        try:
            style.theme_use("vista" if IS_WIN else "clam")
        except tk.TclError:
            pass
        style.configure("TProgressbar", thickness=6)

        top = tk.Frame(self, bg=BG)
        top.pack(fill="x", padx=28, pady=(24, 0))
        head = tk.Frame(top, bg=BG)
        head.pack(fill="x")
        if getattr(self, "_logo36", None):
            tk.Label(head, image=self._logo36, bg=BG).pack(side="left", padx=(0, 10))
        tk.Label(head, text="Document Spotlight", font=self.f_title, fg=FG, bg=BG).pack(side="left")
        tk.Label(head, text="Find a document", font=self.f_small, fg=MUTED, bg=BG).pack(side="left", padx=14, pady=(3, 0))

        box = tk.Frame(top, bg=BG, highlightthickness=2, highlightbackground=BORDER, highlightcolor=ACCENT)
        box.pack(fill="x", pady=(6, 0))
        self.var = tk.StringVar()
        self.entry = tk.Entry(box, textvariable=self.var, font=self.f_entry, bd=0, relief="flat",
                              bg=BG, fg=FG, insertbackground=FG, highlightthickness=0)
        self.entry.pack(fill="x", padx=14, pady=10)
        self.var.trace_add("write", lambda *_: self._on_type())
        self.entry.bind("<Down>", lambda e: self._move(1))
        self.entry.bind("<Up>", lambda e: self._move(-1))
        self.entry.bind("<Next>", lambda e: self._move(5))
        self.entry.bind("<Prior>", lambda e: self._move(-5))
        self.entry.bind("<Return>", lambda e: self._open_selected())
        self.entry.bind("<Escape>", lambda e: self.var.set(""))
        self.bind("<Control-f>", lambda e: (self.entry.focus_set(), self.entry.select_range(0, "end")))
        self.bind("<Control-l>", lambda e: (self.entry.focus_set(), self.entry.select_range(0, "end")))

        chips = tk.Frame(top, bg=BG)
        chips.pack(fill="x", pady=(12, 0))
        self.chip_labels = {}
        for name in paths.TYPE_FILTERS:
            lab = tk.Label(chips, text=name, font=self.f_small, padx=14, pady=5, cursor="hand2")
            lab.pack(side="left", padx=(0, 6))
            lab.bind("<Button-1>", lambda e, n=name: self._pick_type(n))
            self.chip_labels[name] = lab
        self._paint_chips()

        bottom = tk.Frame(self, bg="#f6f8fa", highlightthickness=1, highlightbackground="#e1e4e8")
        bottom.pack(side="bottom", fill="x")
        self.status = tk.Label(bottom, text="Starting…", font=self.f_small, fg=MUTED, bg="#f6f8fa", anchor="w")
        self.status.pack(side="left", padx=28, pady=8)
        tk.Button(bottom, text="Settings", font=self.f_small, relief="flat", bg="#f6f8fa", fg=ACCENT,
                  activeforeground=ACCENT, cursor="hand2", command=self._settings).pack(side="right", padx=20)
        self.progress = ttk.Progressbar(bottom, length=160, mode="determinate")
        self.progress.pack(side="right", padx=8)

        self.mid = mid = tk.Frame(self, bg=BG)
        mid.pack(fill="both", expand=True, padx=(28, 12), pady=(14, 0))
        self.text = tk.Text(mid, wrap="word", bd=0, highlightthickness=0, bg=BG, fg=FG, font=self.f_body,
                            cursor="arrow", padx=2, pady=4, spacing1=0, spacing3=0, takefocus=0, tabs=("66",))
        sb = ttk.Scrollbar(mid, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        t = self.text
        t.tag_configure("chosen", background=SEL_BG)
        t.tag_configure("title", font=self.f_title, foreground=ACCENT, lmargin2=66)
        t.tag_configure("meta", font=self.f_small, foreground=MUTED, spacing1=2, lmargin1=66, lmargin2=66)
        t.tag_configure("snip", font=self.f_body, foreground="#33383f", lmargin1=66, lmargin2=66, spacing1=4)
        t.tag_configure("hl", font=self.f_hl, foreground="#b45309", underline=True)
        t.tag_configure("note", font=self.f_small, foreground=FAINT, lmargin1=66, lmargin2=66, spacing1=2)
        t.tag_configure("link", font=self.f_small, foreground=ACCENT)
        t.tag_configure("head", font=self.f_small, foreground=MUTED, spacing3=6)
        t.tag_configure("big", font=self.f_title, foreground=FG, spacing3=6)
        t.tag_configure("wbold", font=self.f_title, foreground=FG, spacing1=10)
        t.tag_configure("wex", font=self.f_body, foreground=ACCENT, lmargin1=24, lmargin2=24)
        t.tag_configure("gap", font=tkfont.Font(size=5))
        t.tag_configure("pad", lmargin1=8, lmargin2=8)
        t.tag_lower("chosen")
        t.tag_raise("hl")
        t.tag_bind("title", "<Enter>", lambda e: t.config(cursor="hand2"))
        t.tag_bind("title", "<Leave>", lambda e: t.config(cursor="arrow"))
        t.tag_bind("link", "<Enter>", lambda e: t.config(cursor="hand2"))
        t.tag_bind("link", "<Leave>", lambda e: t.config(cursor="arrow"))
        t.bind("<Button-1>", lambda e: self.after(1, self.entry.focus_set))

    # ------------------------------------------------------------------ searching
    def _on_type(self):
        if self._after:
            self.after_cancel(self._after)
        self._after = self.after(180, self._search_now)

    def _pick_type(self, name: str):
        self.ftype.set(name)
        self._paint_chips()
        self._search_now()
        self.entry.focus_set()

    def _paint_chips(self):
        for n, lab in self.chip_labels.items():
            on = n == self.ftype.get()
            lab.config(bg=ACCENT if on else "#eef0f3", fg="#ffffff" if on else "#33383f")

    def _search_now(self):
        self._after = None
        text = self.var.get().strip()
        self._last_query = text
        self.seq += 1
        if not text:
            self._show_welcome()
            return
        seq, ftype = self.seq, self.ftype.get()

        def work():
            try:
                resp = self.engine.search(text, ftype)
            except Exception as e:  # show, don't crash
                self.q.put((seq, text, e))
                return
            self.q.put((seq, text, resp))
        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        try:
            while True:
                seq, text, resp = self.q.get_nowait()
                if seq != self.seq:
                    continue
                if isinstance(resp, Exception):
                    self._show_message("Something went wrong while searching.", str(resp))
                else:
                    self._render(text, resp)
        except queue.Empty:
            pass
        self.after(40, self._poll)

    # ------------------------------------------------------------------ drawing
    def _reset(self):
        self.text.config(state="normal")
        self.text.delete("1.0", "end")
        self.text.tag_remove("chosen", "1.0", "end")
        self.results, self.blocks, self.sel = [], [], -1

    def _show_welcome(self):
        self._reset()
        t = self.text
        t.insert("end", "\n")
        for line, kind in WELCOME:
            if kind == "big":
                t.insert("end", line + "\n", ("big", "pad"))
            elif kind == "bold":
                t.insert("end", line + "\n", ("wbold", "pad"))
            elif kind == "ex":
                t.insert("end", line + "\n", ("wex", "pad"))
            else:
                t.insert("end", "\n")
        t.config(state="disabled")

    def _show_message(self, big: str, small: str = ""):
        self._reset()
        self.text.insert("end", "\n" + big + "\n", ("big", "pad"))
        if small:
            self.text.insert("end", small + "\n", ("head", "pad"))
        self.text.config(state="disabled")

    def _render(self, query_text: str, resp):
        t = self.text
        s = self.engine.stats()
        if not resp.results:
            tips = "Try fewer or simpler words, or check the spelling."
            if s["running"] and s["waiting"]:
                tips += "\nI'm still reading your documents, so more may appear in a minute."
            if self.ftype.get() != "All":
                tips += f"\nYou're only looking at “{self.ftype.get()}” files. Choose All to search everything."
            self._show_message(f"No documents found for “{query_text}”", tips)
            return
        self._reset()
        self.results = resp.results
        head = f"{len(resp.results)} result{'s' if len(resp.results) != 1 else ''}"
        if resp.date_label:
            head += f" · changed {resp.date_label}"
        if resp.corrected:
            head = f"Showing results for “{resp.corrected}” · " + head
        t.insert("end", head + "\n", ("head", "pad"))
        for i, r in enumerate(resp.results):
            start = t.index("end-1c")
            label, color = BADGES.get(r.ext, (r.ext.strip(".").upper(), MUTED))
            btag = f"badge{label}"
            t.tag_configure(btag, font=self.f_badge, foreground=color)
            t.insert("end", label + "\t", ("pad", btag))
            t.insert("end", r.name, ("title", f"open{i}", "pad"))
            t.insert("end", "\n")
            bits = []
            if r.page:
                bits.append(f"Page {r.page}")
            bits.append(datetime.fromtimestamp(r.mtime).strftime("%d %b %Y"))
            folder = r.folder if len(r.folder) <= 64 else "…" + r.folder[-62:]
            bits.append(folder)
            t.insert("end", "  ·  ".join(bits) + "   ", "meta")
            t.insert("end", "Show in folder", ("link", f"folder{i}"))
            t.insert("end", "\n")
            if r.snippet:
                self._insert_snippet(r.snippet)
                if r.ocr:
                    t.insert("end", "Read from a scan \u2013 check the original for exact names and numbers\n", "note")
                if r.partial:
                    t.insert("end", "Matches only some of your words\n", "note")
            t.insert("end", "\n", "gap")
            self.blocks.append((start, t.index("end-1c")))
            t.tag_bind(f"open{i}", "<Button-1>", lambda e, i=i: self._open(i))
            t.tag_bind(f"folder{i}", "<Button-1>", lambda e, i=i: self._folder(i))
        t.config(state="disabled")
        t.yview_moveto(0)
        self._select(0, scroll=False)

    def _insert_snippet(self, snip: str):
        t = self.text
        snip = " ".join(snip.split())
        buf, on = "", False
        for ch in snip:
            if ch == HL_START:
                if buf: t.insert("end", buf, "snip")
                buf, on = "", True
            elif ch == HL_END:
                if buf: t.insert("end", buf, ("snip", "hl"))
                buf, on = "", False
            else:
                buf += ch
        if buf:
            t.insert("end", buf, ("snip", "hl") if on else "snip")
        t.insert("end", "\n", "snip")

    # ------------------------------------------------------------------ selection / opening
    def _select(self, i: int, scroll=True):
        if not self.results:
            return
        i = max(0, min(len(self.results) - 1, i))
        self.text.tag_remove("chosen", "1.0", "end")
        a, b = self.blocks[i]
        self.text.tag_add("chosen", a, b)
        self.sel = i
        if scroll:
            self.text.see(b)
            self.text.see(a)

    def _move(self, d: int):
        if self.results:
            self._select(self.sel + d if self.sel >= 0 else 0)
        return "break"

    def _open_selected(self):
        if self.results:
            self._open(max(self.sel, 0))

    def _open(self, i: int):
        r = self.results[i]
        self._select(i, scroll=False)
        if not os.path.exists(r.path):
            messagebox.showinfo("Document Spotlight", "That file has been moved or deleted.\nIt will disappear from the list next time I refresh.")
            return
        try:
            open_path(r.path)
        except OSError as e:
            messagebox.showerror("Document Spotlight", f"Could not open the file.\n\n{e}")

    def _folder(self, i: int):
        r = self.results[i]
        if os.path.exists(r.path):
            show_in_folder(r.path)

    # ------------------------------------------------------------------ background work + status
    def _start_index(self):
        self.engine.start_indexing(self.cfg.roots, self.cfg.ocr_images)

    def _periodic(self):
        if not self.engine.running:
            self._start_index()
        self.after(45 * 60 * 1000, self._periodic)

    def _update_status(self):
        s = self.engine.stats()
        readable = s["searchable"] + s["no_text"] + s["failed"]
        content_total = readable + s["waiting"]
        if s["running"] and s["phase"] == "looking" and content_total == 0:
            self.status.config(text=f"Looking through your computer… {s['found']:,} files so far")
            self._bar(None)
        elif s["running"] and s["phase"] == "ocr" and s["ocr_waiting"] > 0:
            done, todo = s["ocr_done"], s["ocr_waiting"]
            self.status.config(text=f"Reading scanned documents\u2026 {todo:,} to go  (you can search already)")
            self._bar(done / max(1, done + todo) * 100)
        elif s["running"] and s["waiting"] > 0:
            self.status.config(text=f"Getting your documents ready… {readable:,} of {content_total:,}  (you can search already)")
            self._bar(readable / max(1, content_total) * 100)
        else:
            msg = f"Ready · {s['searchable']:,} document{'s' if s['searchable'] != 1 else ''} searchable"
            if s["scanned_pdfs"]:
                n = s["scanned_pdfs"]
                msg += f" · {n:,} scanned PDF{'s' if n != 1 else ''} can only be found by name"
            self.status.config(text=msg)
            self._bar(False)
        if self._was_running and not s["running"] and self._last_query:
            self._search_now()
        self._was_running = s["running"]
        self.after(900, self._update_status)

    def _bar(self, value):
        if value is False:
            self.progress.stop(); self.progress.pack_forget(); return
        if not self.progress.winfo_ismapped():
            self.progress.pack(side="right", padx=8)
        if value is None:
            self.progress.config(mode="indeterminate"); self.progress.start(15)
        else:
            self.progress.stop(); self.progress.config(mode="determinate", value=value)

    # ------------------------------------------------------------------ settings
    def _settings(self):
        win = tk.Toplevel(self)
        win.title("Settings")
        win.configure(bg=BG)
        win.geometry("620x560")
        win.transient(self)
        tk.Label(win, text="Folders I look in", font=self.f_title, bg=BG, fg=FG).pack(anchor="w", padx=20, pady=(18, 2))
        tk.Label(win, text="Everything inside these folders is searched. System folders (Windows, Program Files) are skipped.",
                 font=self.f_small, bg=BG, fg=MUTED, wraplength=570, justify="left").pack(anchor="w", padx=20)
        lb = tk.Listbox(win, font=self.f_body, height=6, activestyle="none", bd=1, relief="solid")
        lb.pack(fill="x", padx=20, pady=10)
        for r in self.cfg.roots:
            lb.insert("end", r)
        row = tk.Frame(win, bg=BG); row.pack(fill="x", padx=20)

        def add():
            d = filedialog.askdirectory(parent=win, title="Choose a folder to search")
            if d:
                d = os.path.normpath(d)
                if d not in lb.get(0, "end"):
                    lb.insert("end", d)

        def remove():
            for i in reversed(lb.curselection()):
                lb.delete(i)
        ttk.Button(row, text="Add a folder…", command=add).pack(side="left")
        ttk.Button(row, text="Remove", command=remove).pack(side="left", padx=8)

        s = self.engine.stats()
        img_var = tk.BooleanVar(value=self.cfg.ocr_images)
        cb = tk.Checkbutton(win, text="Also read text inside pictures (JPG/PNG) in Documents, Desktop and Downloads \u2013 slower",
                            variable=img_var, bg=BG, font=self.f_small, anchor="w", justify="left", wraplength=570,
                            state="normal" if s["ocr_available"] else "disabled")
        cb.pack(anchor="w", padx=16, pady=(12, 0))
        if not s["ocr_available"]:
            tk.Label(win, text="Reading scanned documents is not installed on this PC (run run.bat again with internet).",
                     font=self.f_small, bg=BG, fg="#9b1c1c").pack(anchor="w", padx=20)
        info = (f"{s['total']:,} files known · {s['searchable']:,} searchable by content · "
                f"{s['name_only']:,} older Word/Excel/picture files (found by name only) · "
                f"{s['ocr_done']:,} scanned documents read with OCR \u00b7 {s['scanned_pdfs']:,} scanned PDFs not read yet (found by name only)")
        tk.Label(win, text=info, font=self.f_small, bg=BG, fg=MUTED, wraplength=570, justify="left").pack(anchor="w", padx=20, pady=14)
        tk.Label(win, text=f"Index stored in {self.engine.data_dir}\nVersion {__version__} · nothing ever leaves this computer",
                 font=self.f_small, bg=BG, fg=FAINT, justify="left").pack(anchor="w", padx=20)

        def save():
            roots = list(lb.get(0, "end")) or paths.default_roots()
            self.cfg.roots = roots; self.cfg.ocr_images = img_var.get(); self.cfg.save()
            self.engine.stop(3)
            self._start_index()
            win.destroy()

        def rebuild():
            if messagebox.askyesno("Start over", "Forget everything and read all documents again?\nThis can take a while.", parent=win):
                self.engine.stop(3)
                db.wipe(self.engine.data_dir)
                self._start_index()
                win.destroy()
        bt = tk.Frame(win, bg=BG); bt.pack(side="bottom", fill="x", padx=20, pady=16)
        ttk.Button(bt, text="Save and refresh", command=save).pack(side="right")
        ttk.Button(bt, text="Cancel", command=win.destroy).pack(side="right", padx=8)
        ttk.Button(bt, text="Start over…", command=rebuild).pack(side="left")

    def _close(self):
        try:
            self.engine.stop(2)
        finally:
            self.destroy()
