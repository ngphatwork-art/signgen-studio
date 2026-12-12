# -*- coding: utf-8 -*-
"""Widget bo góc cho tkinter: card, button, entry, scrollable column."""
import tkinter as tk

import app_theme as T
from app_theme import (ACCENT, ACCENT_DK, DANGER_BG, DIM, LINE, MUTED, PANEL,
                       PANEL2, PANEL3, R_CARD, R_INPUT, TEXT)

F = T.FONT


def round_rect(cv, x1, y1, x2, y2, r, **kw):
    """Vẽ hình chữ nhật bo góc trên canvas."""
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]
    return cv.create_polygon(pts, smooth=True, **kw)


class RoundedCard(tk.Frame):
    """Card nền sáng hơn canvas, viền 1px, bo góc, có tiêu đề nhỏ.

    stretch=True  : card được cha kéo giãn, phần thân lấp đầy.
    stretch=False : chiều cao card = chiều cao nội dung (không bị cắt chữ).
    """

    def __init__(self, parent, title=None, right_text=None, radius=R_CARD,
                 fill=PANEL, border=LINE, pad=16, stretch=True, bg=None,
                 height=None):
        bg = bg or parent["bg"]
        super().__init__(parent, bg=bg)
        self.radius, self.fill, self.border = radius, fill, border
        self.pad, self.stretch = pad, stretch
        self.fixed_h = height

        self.cv = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0,
                            width=1, height=height or 1)
        self.cv.pack(fill="both", expand=True)

        self.body = tk.Frame(self.cv, bg=fill)
        self._win = self.cv.create_window(pad, pad, anchor="nw", window=self.body)

        if title:
            self.head = tk.Frame(self.body, bg=fill)
            self.head.pack(fill="x", pady=(0, 10))
            tk.Label(self.head, text=title, bg=fill, fg=MUTED,
                     font=(F, 9, "bold")).pack(side="left")
            if right_text:
                tk.Label(self.head, text=right_text, bg=fill, fg=DIM,
                         font=(F, 8)).pack(side="right")

        self.inner = tk.Frame(self.body, bg=fill)
        self.inner.pack(fill="both", expand=True)

        self.cv.bind("<Configure>", self._on_canvas)
        self.body.bind("<Configure>", self._on_body)
        self.after_idle(self._on_body)

    def _on_canvas(self, event):
        self.cv.delete("cardbg")
        round_rect(self.cv, 1, 1, event.width - 1, event.height - 1, self.radius,
                   fill=self.fill, outline=self.border, width=1, tags="cardbg")
        self.cv.tag_lower("cardbg")
        self.cv.itemconfigure(self._win, width=max(event.width - 2 * self.pad, 20))
        if self.stretch:
            self.cv.itemconfigure(self._win,
                                 height=max(event.height - 2 * self.pad, 10))
        elif self.fixed_h:
            self.cv.itemconfigure(self._win,
                                  height=max(self.fixed_h - 2 * self.pad, 10))
        else:
            self._on_body()

    def _on_body(self, _event=None):
        if self.stretch or self.fixed_h:
            return
        body_h = self.body.winfo_reqheight()
        if not body_h:
            return
        need = body_h + 2 * self.pad
        if int(self.cv.cget("height")) != need:
            self.cv.configure(height=need)
class RoundedButton(tk.Canvas):
    """Nút bo góc: primary / secondary / danger / ghost."""

    VARIANTS = {
        "primary": (ACCENT, "#FFFFFF", ACCENT_DK, ACCENT),
        "secondary": (PANEL2, TEXT, PANEL3, LINE),
        "danger": (DANGER_BG, "#FFB4B4", "#3A222A", "#4A2A32"),
        "ghost": (PANEL, MUTED, PANEL2, LINE),
    }

    def __init__(self, parent, text, command=None, variant="secondary",
                 radius=10, padx=16, height=36, font_size=10, bold=None,
                 width=None):
        bg = parent["bg"]
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0,
                         height=height)
        self.command = command
        self.radius = radius
        self._state = "normal"
        self._hover = False
        fill, fg, hover, border = self.VARIANTS.get(variant,
                                                    self.VARIANTS["secondary"])
        self.fill, self.fg, self.hover, self.border = fill, fg, hover, border

        bold = (variant == "primary") if bold is None else bold
        self.font = (F, font_size, "bold" if bold else "normal")
        self.text_id = self.create_text(16, height / 2, text=text, anchor="w",
                                        fill=fg, font=self.font)
        bbox = self.bbox(self.text_id)
        need = (bbox[2] - bbox[0]) + 32 if bbox else 90
        self.configure(width=width or need)

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)
        self.bind("<Configure>", lambda e: self._draw())

    def _draw(self):
        h = int(self["height"])
        w = self.winfo_width() or int(float(self["width"]))
        self.delete("bgshape")
        fill = self.hover if self._hover else self.fill
        if self._state == "disabled":
            fill = PANEL
        round_rect(self, 1, 1, w - 1, h - 1, self.radius, fill=fill,
                   outline=self.border, width=1, tags="bgshape")
        self.tag_lower("bgshape")
        self.coords(self.text_id, 16, h / 2)
        self.itemconfigure(self.text_id,
                           fill=DIM if self._state == "disabled" else self.fg)

    def _on_enter(self, _e):
        if self._state == "disabled":
            return
        self._hover = True
        self.configure(cursor="hand2")
        self._draw()

    def _on_leave(self, _e):
        self._hover = False
        self._draw()

    def _on_click(self, _e):
        if self._state == "disabled" or not self.command:
            return
        self.command()

    def configure(self, **kw):
        if "state" in kw:
            self._state = kw.pop("state")
            self._draw()
        if "text" in kw:
            self.itemconfigure(self.text_id, text=kw.pop("text"))
        if kw:
            super().configure(**kw)



class RoundedEntry(tk.Frame):
    """Ô nhập bo góc, viền đổi màu accent khi focus."""

    def __init__(self, parent, textvariable=None, show=None, radius=R_INPUT,
                 fill=PANEL2, height=34, font_size=10):
        bg = parent["bg"]
        super().__init__(parent, bg=bg, height=height)
        self.pack_propagate(False)
        self.fill, self.radius = fill, radius
        self.cv = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0,
                            height=height)
        self.cv.pack(fill="both", expand=True)
        self.entry = tk.Entry(self.cv, bd=0, relief="flat", bg=fill, fg=TEXT,
                              insertbackground=TEXT, font=(F, font_size),
                              textvariable=textvariable, show=show,
                              readonlybackground=fill, highlightthickness=0)
        self._win = self.cv.create_window(12, height / 2, anchor="w",
                                          window=self.entry)
        self._focused = False
        self.cv.bind("<Configure>", self._draw)
        self.entry.bind("<FocusIn>", lambda e: self._focus(True))
        self.entry.bind("<FocusOut>", lambda e: self._focus(False))

    def _focus(self, state):
        self._focused = state
        self._draw()

    def _draw(self, _e=None):
        w = self.cv.winfo_width() or 200
        h = int(self["height"])
        self.cv.delete("ebg")
        round_rect(self.cv, 1, 1, w - 1, h - 1, self.radius, fill=self.fill,
                   outline=ACCENT if self._focused else LINE, width=1,
                   tags="ebg")
        self.cv.tag_lower("ebg")
        self.cv.itemconfigure(self._win, width=max(w - 24, 20), height=h - 12)
        self.cv.coords(self._win, 12, h / 2)

    def get(self):
        return self.entry.get()

    def insert(self, index, text):
        self.entry.insert(index, text)

    def delete(self, first, last=None):
        self.entry.delete(first, last)

    def focus_set(self):
        self.entry.focus_set()

    def bind_key(self, event, handler):
        self.entry.bind(event, handler)

    def configure(self, **kw):
        entry_kw = {}
        for key in ("textvariable", "state", "show", "font", "fg", "bg"):
            if key in kw:
                entry_kw[key] = kw.pop(key)
        if entry_kw:
            self.entry.configure(**entry_kw)
        if kw:
            super().configure(**kw)



class ScrollColumn(tk.Frame):
    """Cột dọc cuộn được + scrollbar mảnh: sidebar không bị cắt đáy."""

    def __init__(self, parent, width=None, bg=None):
        bg = bg or parent["bg"]
        super().__init__(parent, bg=bg, width=width or 1)
        self.pack_propagate(False)

        self.cv = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.sb = tk.Scrollbar(self, orient="vertical", command=self.cv.yview,
                               width=8, bd=0, relief="flat", troughcolor=bg,
                               bg="#39405A", activebackground="#4B5468",
                               highlightthickness=0)
        self.content = tk.Frame(self.cv, bg=bg)
        self._win = self.cv.create_window(0, 0, anchor="nw", window=self.content)
        self.cv.configure(yscrollcommand=self.sb.set)
        self.cv.pack(side="left", fill="both", expand=True)
        self.sb.pack(side="right", fill="y", padx=(8, 0))

        self.content.bind("<Configure>", self._on_content)
        self.cv.bind("<Configure>", self._on_canvas)
        # Lăn chuột: bind toàn cục 1 lần, tự kiểm tra con trỏ có nằm trong cột
        # này không. Trước đây bind <Enter>/<Leave> trên canvas nên rê lên card
        # là mất lăn; unbind_all còn xoá luôn binding của cột khác.
        self.bind_all("<MouseWheel>", self._wheel, add="+")
        self.bind_all("<Button-4>", self._wheel, add="+")
        self.bind_all("<Button-5>", self._wheel, add="+")

    def _on_content(self, _e=None):
        self.cv.configure(scrollregion=self.cv.bbox("all"))

    def _on_canvas(self, event):
        self.cv.itemconfigure(self._win, width=event.width)

    def _inside(self, widget):
        """widget có nằm trong cột cuộn này không?"""
        while widget is not None:
            if widget is self:
                return True
            widget = getattr(widget, "master", None)
        return False

    def _wheel(self, event):
        if not self._inside(event.widget):
            return
        if getattr(event, "num", None) == 4:
            step = -1
        elif getattr(event, "num", None) == 5:
            step = 1
        else:
            step = -1 * int(event.delta / 120) if event.delta else 0
        if step:
            self.cv.yview_scroll(step, "units")

