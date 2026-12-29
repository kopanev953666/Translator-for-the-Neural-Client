"""Window with the translation of a Claude reply: above the input bar, never takes the focus from Claude.

Header: title, «Копировать», «Читать вслух» / «Стоп», «✕». Body: the translation with its Markdown formatting
drawn (reply_render): headings, bold, italic, code, lists, quotes, links (open in the browser), tables, rules.
"""

from __future__ import annotations

from .i18n import _T
from . import fonts

import logging
import sys
import time
from typing import Callable

from .reply_render import MARK_CHECK, MARK_DONE, MARK_RADIO, MARK_TODO, render, without_box_marks
from .reply_translate import speakable

log = logging.getLogger(__name__)

BG = "#262626"
HEAD_BG = "#1f1f1f"
FG = "#ececec"
MUTED = "#9a9a9a"
ERR = "#ff7b72"
CODE_BG = "#333333"
BTN_BG = "#3a3a3a"
BTN_HOVER = "#4a4a4a"
LINK = "#8ab4f8"
RULE = "#4a4a4a"
QUOTE_BAR = "#5a5a5a"
BOX_BG = "#2e2e2e"             # Claude's next-step box
WIDTH = 640
MAX_HEIGHT_SHARE = 0.55        # of the work area height
SPEAK_START_GRACE = 2.0        # seconds: Windows starts the voice a moment after Speak()


class ReplyWindow:
    def __init__(self, root, *, speak: Callable[[str], None], stop_speaking: Callable[[], None],
                 is_speaking: Callable[[], bool], anchor: Callable[[], tuple[int, int, int] | None],
                 work_area: Callable[[], tuple[int, int, int, int]], scale: float = 1.0):
        import tkinter as tk
        import tkinter.font as tkfont
        self.root = root
        self._speak, self._stop, self._is_speaking = speak, stop_speaking, is_speaking
        self.anchor, self.work_area = anchor, work_area
        self.k = k = max(1.0, scale)
        self.markdown = ""
        self.visible = False
        self._poll_job = None
        self._speak_started = 0.0     # monotonic time of the last Speak(), 0 = not speaking
        self._dragged = False

        w = self.win = tk.Toplevel(root)
        w.withdraw()
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg=HEAD_BG, highlightthickness=1, highlightbackground="#4a4a4a")
        body_font = tkfont.Font(family=fonts.UI, size=fonts.size(11))
        head_font = tkfont.Font(family=fonts.UI, size=fonts.size(10), weight="bold")
        mono = tkfont.Font(family=fonts.MONO, size=fonts.size(10))
        self._fonts = {}          # (size, bold, italic, mono) -> Font, for combined formatting
        self._links = 0
        self._tables = []         # embedded widgets of the current text (destroyed on new content)

        # the window has no Windows frame: thin edges to drag for resizing (top corners resize both ways)
        self._size: tuple[int, int] | None = None     # set by the user; kept while the program runs
        self._resize_from = None
        edge = max(4, round(5 * k))
        top = self._edge(w, "n", height=edge)
        top.pack(side="top", fill="x")
        top.bind("<Motion>", lambda e: top.config(cursor=_cursor(self._top_edges(e.x))))
        top.bind("<ButtonPress-1>", lambda e: self._resize_start(e, self._top_edges(e.x)))
        self._edge(w, "s", height=edge).pack(side="bottom", fill="x")
        head = tk.Frame(w, bg=HEAD_BG)
        head.pack(fill="x")
        self.title = tk.Label(head, text=_T("Перевод ответа Claude"), bg=HEAD_BG, fg=FG, font=head_font, anchor="w")
        self.title.pack(side="left", padx=(round(12 * k), 0), pady=round(6 * k))
        self.close_btn = self._button(head, "✕", self.hide)
        self.close_btn.pack(side="right", padx=(0, round(6 * k)))
        self.speak_btn = self._button(head, _T("🔊 Читать вслух"), self._toggle_speak)
        self.speak_btn.pack(side="right", padx=round(4 * k))
        self.copy_btn = self._button(head, _T("Копировать"), self._copy)
        self.copy_btn.pack(side="right", padx=round(4 * k))
        for wid in (head, self.title):
            wid.bind("<ButtonPress-1>", self._drag_start)
            wid.bind("<B1-Motion>", self._drag)

        self.footer = tk.Label(w, text="", bg=HEAD_BG, fg=MUTED, font=fonts.ui(9), anchor="w",
                               justify="left")
        self.footer.pack(side="bottom", fill="x", padx=round(12 * k), pady=(round(2 * k), round(4 * k)))
        self._edge(w, "w", width=edge).pack(side="left", fill="y")
        self._edge(w, "e", width=edge).pack(side="right", fill="y")
        body = self._body = tk.Frame(w, bg=BG)
        body.pack(fill="both", expand=True)
        self._box_widget = None    # Claude's next-step box: pinned under the text, always in view
        self.text = tk.Text(body, wrap="word", bg=BG, fg=FG, font=body_font, bd=0, highlightthickness=0,
                            padx=round(12 * k), pady=round(8 * k), insertbackground=BG, cursor="arrow",
                            spacing1=round(2 * k), spacing3=round(2 * k))
        sb = self._sb = tk.Scrollbar(body, command=self.text.yview)
        self._sb_shown = False
        self.text.configure(yscrollcommand=self._on_scroll)     # the scroll bar is shown only when needed
        self.text.pack(side="left", fill="both", expand=True)
        t = self.text
        t.tag_configure("code", background=CODE_BG)
        t.tag_configure("codeblock", font=mono, background=CODE_BG, lmargin1=round(8 * k), lmargin2=round(8 * k))
        for n, size in ((1, 15), (2, 13), (3, 12)):
            t.tag_configure(f"h{n}", spacing1=round(8 * k), spacing3=round(3 * k))
        t.tag_configure("quote", foreground="#c8c8c8", lmargin1=round(14 * k), lmargin2=round(14 * k))
        t.tag_configure("s", overstrike=True)
        t.tag_configure("link", foreground=LINK, underline=True)
        t.tag_bind("link", "<Enter>", lambda e: t.config(cursor="hand2"))
        t.tag_bind("link", "<Leave>", lambda e: t.config(cursor="arrow"))
        for lvl in range(4):
            left = round((6 + 18 * lvl) * k)
            hang = left + round(16 * k)
            t.tag_configure(f"li{lvl}", lmargin1=left, lmargin2=hang, tabs=(hang,))
        self.text.tag_configure("muted", foreground=MUTED)
        self.text.tag_configure("error", foreground=ERR)
        self.text.bind("<Key>", lambda e: "break" if e.keysym not in ("Up", "Down", "Prior", "Next") else None)
        # The window never takes the keyboard focus (Claude keeps it), so Ctrl+C cannot reach it:
        # the selection is copied by the header button or the right-click menu.
        self.text.bind("<<Selection>>", lambda e: self._update_copy_label())
        self.text.bind("<Button-3>", self._context_menu)
        self.menu = tk.Menu(w, tearoff=0)
        self.menu.add_command(label=_T("Копировать выделенное"), command=self._copy_selection)
        self.menu.add_command(label=_T("Копировать всё"), command=self._copy_all)
        self.menu.add_separator()
        self.menu.add_command(label=_T("Выделить всё"), command=self._select_all)
        for wid in (head, self.title, self.footer, sb, self.text):
            self._wheel_scrolls_text(wid)

        self.grip = tk.Label(w, text="◢", bg=HEAD_BG, fg=MUTED, font=fonts.ui(8), cursor=_cursor("se"))
        self.grip.place(relx=1.0, rely=1.0, anchor="se")
        self._bind_resize(self.grip, "se")

        self._drag_offset = (0, 0)

    # --- resizing ---
    def _edge(self, parent, edges: str, **size):
        import tkinter as tk
        f = tk.Frame(parent, bg=HEAD_BG, cursor=_cursor(edges), **size)
        if edges != "n":                   # the top edge picks its corners by the mouse position
            self._bind_resize(f, edges)
        else:
            f.bind("<B1-Motion>", self._resize)
            f.bind("<ButtonRelease-1>", self._resize_end)
        return f

    def _bind_resize(self, widget, edges: str) -> None:
        widget.bind("<ButtonPress-1>", lambda e: self._resize_start(e, edges))
        widget.bind("<B1-Motion>", self._resize)
        widget.bind("<ButtonRelease-1>", self._resize_end)

    def _top_edges(self, x: int) -> str:
        corner = round(16 * self.k)
        if x < corner:
            return "nw"
        if x > self.win.winfo_width() - corner:
            return "ne"
        return "n"

    def _resize_start(self, e, edges: str) -> None:
        g = self.win
        self._resize_from = (edges, e.x_root, e.y_root, (g.winfo_x(), g.winfo_y(), g.winfo_width(), g.winfo_height()))

    def _resize(self, e) -> None:
        if not self._resize_from:
            return
        edges, x0, y0, start = self._resize_from
        k = self.k
        left, top, right, bottom = self.work_area()
        x, y, w, h = resize_geometry(edges, start, e.x_root - x0, e.y_root - y0,
                                     round(MIN_W * k), round(MIN_H * k), (left, top, right, bottom))
        self.win.geometry(f"{w}x{h}+{x}+{y}")
        self._size = (w, h)
        self._dragged = True

    def _resize_end(self, e) -> None:
        if not self._resize_from:
            return
        self._resize_from = None
        if self.markdown:                  # tables and rules are drawn for the width: redraw for the new one
            self.win.update_idletasks()
            first = self.text.yview()[0]
            self._set_body(render(self.markdown))
            self.text.yview_moveto(first)          # the reader stays where they were

    def _button(self, parent, text, cmd):
        import tkinter as tk
        b = tk.Label(parent, text=text, bg=BTN_BG, fg=FG, font=fonts.ui(9), padx=round(10 * self.k),
                     pady=round(3 * self.k), cursor="hand2")
        b.bind("<ButtonRelease-1>", lambda e: cmd())
        b.bind("<Enter>", lambda e: b.config(bg=BTN_HOVER))
        b.bind("<Leave>", lambda e: b.config(bg=BTN_BG))
        return b

    def _on_wheel(self, e) -> str:
        """By pixels: a table is one tall "line" of the text, scrolling by lines would jump over it."""
        line_h = self.text.tk.call("font", "metrics", self.text.cget("font"), "-linespace")
        self.text.yview_scroll(wheel_units(e.delta) * int(line_h), "pixels")
        return "break"

    def _wheel_scrolls_text(self, widget) -> None:
        """Tables and rules are separate widgets inside the text: the wheel over them would not scroll it."""
        widget.bind("<MouseWheel>", self._on_wheel)
        for child in widget.winfo_children():
            self._wheel_scrolls_text(child)

    # --- content ---
    def _font_tag(self, tags: tuple[str, ...]) -> str | None:
        """One Tk tag with the font that combines bold / italic / heading size / code."""
        import tkinter.font as tkfont
        size = 15 if "h1" in tags else 13 if "h2" in tags else 12 if "h3" in tags else None
        bold = "b" in tags or size is not None
        italic = "i" in tags
        mono = "code" in tags
        if not (bold or italic or mono or size):
            return None
        key = (size or (10 if mono else 11), bold, italic, mono)
        name = "f_%d_%d_%d_%d" % key
        if key not in self._fonts:
            self._fonts[key] = tkfont.Font(family=fonts.MONO if mono else fonts.UI, size=fonts.size(key[0]),
                                           weight="bold" if bold else "normal", slant="italic" if italic else "roman")
            self.text.tag_configure(name, font=self._fonts[key])
        return name

    def _link_tag(self, url: str) -> str:
        import webbrowser
        from .reply_render import is_web_link
        self._links += 1
        name = f"url{self._links}"
        if is_web_link(url):         # a click opens web pages only, never a file or a program
            self.text.tag_bind(name, "<ButtonRelease-1>", lambda e, u=url: webbrowser.open(u))
        return name

    def _inner_width(self) -> int:
        """Width for tables, cards and rules. The scroll bar is counted even while it is hidden: it appears only
        after they are drawn, and would cover their right side."""
        k = self.k
        w = self._body.winfo_width()
        if w < 100:
            w = round(WIDTH * k) - round(20 * k)
        w -= self._sb.winfo_reqwidth()
        return w - 2 * round(12 * k) - round(6 * k)

    def _table(self, rows: list[list[str]]):
        import tkinter as tk
        k = self.k
        frame = tk.Frame(self.text, bg=RULE, bd=0)
        cols = max(len(r) for r in rows)
        padx = round(6 * k)
        # a column is the text, its paddings and the 1-pixel line: together they must not pass the window's edge
        wrap = max(round(16 * k), self._inner_width() // cols - 2 * padx - 1)
        for r, row in enumerate(rows):
            for c, cell in enumerate(row):
                tk.Label(frame, text=cell, bg=HEAD_BG if r == 0 else BG, fg=FG, anchor="nw", justify="left",
                         font=fonts.ui(10, "bold" if r == 0 else "normal"), wraplength=wrap,
                         bd=0, padx=padx, pady=round(3 * k)).grid(row=r, column=c, sticky="nsew", padx=(0, 1),
                                                                   pady=(0, 1))
        for c in range(cols):
            frame.grid_columnconfigure(c, weight=1, uniform="col")
        self._wheel_scrolls_text(frame)
        return frame

    def _box(self, parent, recap: str, ask: str, options: list[str]):
        """Claude's next-step box, drawn like in Claude: a framed panel with the recap, the question in bold
        and the answer buttons as labels (the first one highlighted, as Claude's recommended answer)."""
        import tkinter as tk
        k = self.k
        frame = tk.Frame(parent, bg=BOX_BG, highlightthickness=1, highlightbackground=RULE, bd=0)
        wrap = self._inner_width() - round(28 * k)
        pad = dict(padx=round(12 * k), anchor="w")
        tk.Frame(frame, bg=BOX_BG, width=self._inner_width() - round(4 * k), height=1).pack()   # full text width
        if recap:
            tk.Label(frame, text=recap, bg=BOX_BG, fg=FG, font=fonts.ui(10), justify="left", anchor="w",
                     wraplength=wrap).pack(fill="x", pady=(round(10 * k), round(4 * k)), **pad)
        if ask:
            tk.Label(frame, text=ask, bg=BOX_BG, fg=FG, font=fonts.ui(10, "bold"), justify="left", anchor="w",
                     wraplength=wrap).pack(fill="x", pady=(round(6 * k), round(4 * k)), **pad)
        if options:
            row = tk.Frame(frame, bg=BOX_BG)
            row.pack(fill="x", pady=(round(4 * k), 0), **pad)
            for n, label in enumerate(options):
                first = n == 0
                tk.Label(row, text=label, bg=FG if first else BTN_BG, fg=BG if first else FG,
                         font=fonts.ui(9), padx=round(10 * k), pady=round(3 * k)).pack(side="left", padx=(0, round(8 * k)))
        tk.Frame(frame, bg=BOX_BG, height=round(10 * k)).pack(fill="x")
        self._wheel_scrolls_text(frame)
        return frame

    def _card(self, caption: str, title: str, rows: list[tuple[str, str, str]]):
        """A framed card inside the text, drawn like in Claude: Claude's question with its answer options
        (each in its own frame, with a box or a circle to tick), or its task list (✓ done, ◐ being done)."""
        import tkinter as tk
        k = self.k
        outer = self._inner_width() - round(4 * k)
        frame = tk.Frame(self.text, bg=BOX_BG, highlightthickness=1, highlightbackground=RULE, bd=0)
        tk.Frame(frame, bg=BOX_BG, width=outer, height=1).pack()          # the card takes the text width
        pad = round(12 * k)
        wrap = outer - 2 * pad
        if caption:
            tk.Label(frame, text=caption, bg=BOX_BG, fg=MUTED, font=fonts.ui(9), anchor="w",
                     justify="left").pack(fill="x", padx=pad, pady=(round(8 * k), 0))
        if title:
            tk.Label(frame, text=title, bg=BOX_BG, fg=FG, font=fonts.ui(10, "bold"), anchor="w", justify="left",
                     wraplength=wrap).pack(fill="x", padx=pad, pady=(round(4 if caption else 10) * k, round(4 * k)))
        answers = any(m in (MARK_CHECK, MARK_RADIO) for m, _t, _n in rows)
        for mark, t, note in rows:
            colour = MUTED if mark in (MARK_DONE, MARK_TODO) else FG
            if answers:                     # an answer option: its own frame, like a button in Claude
                row = tk.Frame(frame, bg=BOX_BG, highlightthickness=1, highlightbackground=RULE, bd=0)
                row.pack(fill="x", padx=pad, pady=(round(4 * k), 0))
                inner_pad = round(8 * k)
            else:
                row = tk.Frame(frame, bg=BOX_BG)
                row.pack(fill="x", padx=pad, pady=(round(2 * k), 0))
                inner_pad = 0
            if mark or not note:            # a suggested task (title and brief) has no mark, like in Claude
                tk.Label(row, text=mark or "•", bg=BOX_BG, fg=colour, font=fonts.ui(10), width=2,
                         anchor="nw").pack(side="left", anchor="n", padx=(inner_pad, 0), pady=inner_pad // 2)
            texts = tk.Frame(row, bg=BOX_BG)
            texts.pack(side="left", fill="x", expand=True, padx=(0, inner_pad), pady=inner_pad // 2)
            text_wrap = wrap - round(30 * k) - 2 * inner_pad
            if t:
                tk.Label(texts, text=t, bg=BOX_BG, fg=colour, anchor="w", justify="left", wraplength=text_wrap,
                         font=fonts.ui(10, "bold" if note else "normal")).pack(fill="x")
            if note:
                tk.Label(texts, text=note, bg=BOX_BG, fg=MUTED, anchor="w", justify="left", wraplength=text_wrap,
                         font=fonts.ui(9)).pack(fill="x")
        tk.Frame(frame, bg=BOX_BG, height=round(10 * k)).pack(fill="x")
        self._wheel_scrolls_text(frame)
        return frame

    def _set_body(self, items: list[tuple]) -> None:
        import tkinter as tk
        t = self.text
        t.configure(state="normal")
        for w in self._tables:
            w.destroy()
        self._tables = []
        if self._box_widget is not None:
            self._box_widget.destroy()
            self._box_widget = None
        box = None
        t.delete("1.0", "end")
        for item in items:
            if item[0] == "text":
                _kind, text, tags, url = item
                names = [x for x in tags if x not in ("b", "i", "code")]
                if "code" in tags:
                    names.append("code")
                font = self._font_tag(tags)
                if font:
                    names.append(font)
                if url:
                    names.append(self._link_tag(url))
                t.insert("end", text, tuple(names))
            elif item[0] == "table":
                frame = self._table(item[1])
                self._tables.append(frame)
                if t.get("end-2c", "end-1c") not in ("\n", ""):
                    t.insert("end", "\n")
                t.window_create("end", window=frame, padx=0, pady=round(4 * self.k))
                t.insert("end", "\n")
            elif item[0] == "card":
                frame = self._card(item[1], item[2], item[3])
                self._tables.append(frame)
                if t.get("end-2c", "end-1c") not in ("\n", ""):
                    t.insert("end", "\n")
                t.window_create("end", window=frame, padx=0, pady=round(4 * self.k))
                t.insert("end", "\n")
            elif item[0] == "box":
                box = item
            elif item[0] == "hr":
                rule = tk.Frame(t, bg=RULE, height=max(1, round(self.k)), width=self._inner_width())
                self._wheel_scrolls_text(rule)
                self._tables.append(rule)
                if t.get("end-2c", "end-1c") not in ("\n", ""):
                    t.insert("end", "\n")
                t.window_create("end", window=rule, pady=round(6 * self.k))
                t.insert("end", "\n")
        t.delete("end-2c", "end-1c") if t.get("end-2c", "end-1c") == "\n" else None
        if box is not None:
            import tkinter as tk
            while t.get("end-2c", "end-1c") == "\n":       # the blank lines that stood before the box
                t.delete("end-2c", "end-1c")
            holder = self._box_widget = tk.Frame(self.win, bg=BG)
            self._box(holder, box[1], box[2], box[3]).pack(fill="x", padx=round(12 * self.k),
                                                           pady=(round(4 * self.k), round(10 * self.k)))
            holder.pack(side="bottom", fill="x", before=self._body)
        t.yview_moveto(0)

    def show_message(self, text: str, kind: str = "muted") -> None:
        self.markdown = ""
        self.title.config(text=window_title())
        self._set_body([("text", text, ("error" if kind == "error" else "muted",), None)])
        self.footer.config(text="")
        self._update_speak_label()
        self.show()

    def show_translation(self, markdown: str, footer: str = "", engines: list[str] | None = None) -> None:
        self.title.config(text=window_title(engines))
        if self._speaking():
            self._stop()
            self._speak_started = 0.0
        self.markdown = markdown
        self._set_body(render(markdown))
        self.footer.config(text=footer)
        self._update_speak_label()
        self.show()

    # --- buttons ---
    def _selected(self) -> str:
        try:
            return self.text.get("sel.first", "sel.last")
        except Exception:          # no selection
            return ""

    def _copy_label(self) -> str:
        return _T("Копировать выделенное") if self._selected().strip() else _T("Копировать")

    def _update_copy_label(self) -> None:
        if self.copy_btn.cget("text") != _T("Скопировано"):
            self.copy_btn.config(text=self._copy_label())

    def _copy(self) -> None:
        """The header button: the selected text if there is one, otherwise the whole translation."""
        if self._selected().strip():
            self._copy_selection()
        else:
            self._copy_all()

    def _copy_selection(self) -> None:
        self._put_in_clipboard(self._selected())

    def _copy_all(self) -> None:
        self._put_in_clipboard(without_box_marks(self.markdown))

    def _put_in_clipboard(self, text: str) -> None:
        if not text.strip():
            return
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.copy_btn.config(text=_T("Скопировано"))
            self.root.after(1500, lambda: self.copy_btn.config(text=self._copy_label()))
        except Exception:
            log.exception("copy failed")

    def _select_all(self) -> None:
        self.text.tag_add("sel", "1.0", "end-1c")
        self._update_copy_label()

    def _context_menu(self, e):
        has_sel = bool(self._selected().strip())
        self.menu.entryconfigure(0, state="normal" if has_sel else "disabled")
        self.menu.entryconfigure(1, state="normal" if self.markdown else "disabled")
        try:
            self.menu.tk_popup(e.x_root, e.y_root)
        finally:
            self.menu.grab_release()
        return "break"

    def speak_now(self) -> None:
        if not self.markdown:
            return
        self._speak_started = time.monotonic()
        self._speak(speakable(self.markdown))
        self._poll_speaking()

    def _speaking(self) -> bool:
        if not self._speak_started:
            return False
        if self._is_speaking():
            return True
        return time.monotonic() - self._speak_started < SPEAK_START_GRACE

    def toggle_speak(self) -> None:
        self._toggle_speak()

    def _toggle_speak(self) -> None:
        if self._speaking():
            self._stop()
            self._speak_started = 0.0
            self._update_speak_label()
        else:
            self.speak_now()

    def _update_speak_label(self) -> None:
        self.speak_btn.config(text=_T("■ Остановить") if self._speaking() else _T("🔊 Читать вслух"))

    def _poll_speaking(self) -> None:
        if self._poll_job is not None:
            self.root.after_cancel(self._poll_job)
            self._poll_job = None
        if not self._speaking():
            self._speak_started = 0.0
        self._update_speak_label()
        if self._speak_started:
            self._poll_job = self.root.after(300, self._poll_speaking)

    # --- placement / visibility ---
    def _place(self) -> None:
        k = self.k
        left, top, right, bottom = self.work_area()
        a = self.anchor()
        margin = round(8 * k)
        # the window grows up to all the free space above the input bar (or the whole work area without it)
        room = (a[1] - margin - top - margin) if a is not None else (bottom - top - 2 * round(16 * k))
        room = max(round(MIN_H * k), room)
        width = min(self._size[0] if self._size else round(WIDTH * k), right - left)
        height = min(self._fit_height(width, room, top + margin), room)
        if a is not None:
            ax, ay, aw = a
            x = ax + (aw - width) // 2
            y = ay - height - round(8 * k)
        else:
            x, y = right - width - round(16 * k), bottom - height - round(16 * k)
        x = max(left, min(x, right - width))
        y = max(top, min(y, bottom - height))
        self._settle(f"{width}x{height}+{x}+{y}")

    def _settle(self, geo: str) -> None:
        self.win.geometry(geo)
        # Tk on Windows drops the move of a borderless window that was just moved for measuring: repeat it
        def settle():
            self.win.geometry(geo)
            self.win.attributes("-alpha", 1.0)
        self.win.after_idle(settle)

    def _refit(self) -> None:
        """New height for a window the user moved: the bottom edge stays where it was, inside the work area."""
        left, top, right, bottom = self.work_area()
        margin = round(8 * self.k)
        self.win.update_idletasks()
        x, y, width, height = (self.win.winfo_x(), self.win.winfo_y(),
                               self.win.winfo_width(), self.win.winfo_height())
        room = max(round(MIN_H * self.k), bottom - top - 2 * margin)
        new = min(self._fit_height(width, room, top + margin), room)
        self._settle(f"{width}x{new}+{x}+{max(top, min(y + height - new, bottom - new))}")

    def _on_scroll(self, first, last) -> None:
        """The text's scroll position: the scroll bar appears only when the text does not fit."""
        self._sb.set(first, last)
        need = float(first) > 0.0 or float(last) < 1.0
        if need and not self._sb_shown:
            self._sb.pack(side="right", fill="y", before=self.text)
            self._sb_shown = True
        elif not need and self._sb_shown:
            self._sb.pack_forget()
            self._sb_shown = False

    def _fit_height(self, width: int, room: int, y: int) -> int:
        """Height that shows the whole text without scrolling: the text is laid out at the final width first
        (word wrap depends on it), then measured; header, footer and edges are what the window adds around it."""
        k = self.k
        floor = round(140 * k)
        try:
            # the tallest window, placed on screen (y = top of the free space): a window pushed past the
            # screen edge here kept its old position after the final geometry
            self.win.attributes("-alpha", 0.0)       # not seen at this size
            self.win.geometry(f"{width}x{room}+{self.win.winfo_x()}+{y}")
            # update(), not update_idletasks(): the text gets its new width only when the window is redrawn,
            # and until then it wraps at the old (or initial 1-pixel) width
            self.win.update()
            n = self.text.count("1.0", "end", "update", "ypixels")     # an int or a 1-tuple, by Python version
            body = int((n[0] if isinstance(n, tuple) else n) or 0)
            # requested sizes, not actual ones: those lag until the window is drawn
            chrome = self.win.winfo_reqheight() - self.text.winfo_reqheight()
            pad = 2 * int(self.text.cget("pady")) + round(4 * k)
            return max(floor, chrome + body + pad)
        except Exception:
            log.exception("fit height")
            return max(floor, round(room * MAX_HEIGHT_SHARE))

    def show(self) -> None:
        first = not self.visible
        if sys.platform == "darwin":
            from . import macos
            macos.show_quietly(self.win)      # Claude keeps the keyboard
        else:
            self.win.deiconify()
        if first or not self._dragged:
            self._place()
        elif self._size is None:          # moved, never resized: keep the place, fit the height to the new text
            self._refit()
        if first:
            _make_no_activate(self.win)
        self.win.attributes("-topmost", True)
        self.win.lift()
        self.visible = True

    def hide(self) -> None:
        self._stop()
        self._speak_started = 0.0
        self._dragged = False
        self.visible = False
        self.win.withdraw()

    def destroy(self) -> None:
        try:
            self._stop()
            self.win.destroy()
        except Exception:
            pass

    def _drag_start(self, e) -> None:
        self._drag_offset = (e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())

    def _drag(self, e) -> None:
        self._dragged = True
        self.win.geometry(f"+{e.x_root - self._drag_offset[0]}+{e.y_root - self._drag_offset[1]}")


MIN_W, MIN_H = 360, 160          # smallest window the user can drag it to (before screen scaling)

_CURSORS = {"n": "sb_v_double_arrow", "s": "sb_v_double_arrow", "w": "sb_h_double_arrow",
            "e": "sb_h_double_arrow", "nw": "size_nw_se", "se": "size_nw_se", "ne": "size_ne_sw",
            "sw": "size_ne_sw"}


def _cursor(edges: str) -> str:
    if sys.platform == "darwin" and edges in ("nw", "se", "ne", "sw"):   # Tk on macOS has no diagonal cursors
        return "sizing"
    return _CURSORS.get(edges, "arrow")


def resize_geometry(edges: str, start: tuple[int, int, int, int], dx: int, dy: int, min_w: int, min_h: int,
                    area: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """New (x, y, width, height) when the `edges` ("n", "se", …) of a window at `start` are dragged by dx, dy.
    The opposite edges stay put; the window keeps a minimum size and stays inside the work area."""
    x, y, w, h = start
    left, top, right, bottom = area
    if "e" in edges:
        w = max(min_w, min(w + dx, right - x))
    if "w" in edges:
        nx = max(left, min(x + dx, x + w - min_w))
        w, x = w + (x - nx), nx
    if "s" in edges:
        h = max(min_h, min(h + dy, bottom - y))
    if "n" in edges:
        ny = max(top, min(y + dy, y + h - min_h))
        h, y = h + (y - ny), ny
    return x, y, w, h


def wheel_units(delta: int) -> int:
    """Lines to scroll for a mouse wheel turn (Windows: 120 per notch, down is negative): 3 per notch,
    at least one for the small steps of touchpads."""
    if not delta:
        return 0
    lines = round(-delta / 120 * 3)
    return lines or (-1 if delta > 0 else 1)


def _make_no_activate(win) -> None:
    """Clicks on the window never take the focus away from Claude's input box."""
    if sys.platform == "darwin":
        from . import macos
        macos.make_no_activate(win)
        return
    try:
        import ctypes
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
        GWL_EXSTYLE, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = -20, 0x80, 0x08000000
        u = ctypes.windll.user32
        u.SetWindowLongW(hwnd, GWL_EXSTYLE, u.GetWindowLongW(hwnd, GWL_EXSTYLE) | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
    except Exception:
        log.exception("no-activate style not set")


def window_title(engines: list[str] | None = None) -> str:
    """«Перевод ответа Claude» and, when known, the services that translated it: «… · Google»."""
    title = _T("Перевод ответа Claude")
    return f"{title} · {', '.join(engines)}" if engines else title
