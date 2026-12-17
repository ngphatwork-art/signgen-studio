# -*- coding: utf-8 -*-
"""SignGen Studio - GUI gen 5 ảnh listing từ 1 ảnh main (OpenAI / Gemini / relay)."""
import json
import os
import queue
import shutil
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

import api
import core
import pro_prompts
import prompts
from app_theme import (ACCENT, ACCENT_DK, ACCENT_SOFT, BG, DANGER_BG, DIM, ERR,
                       FONT, LINE, LINE_SOFT, MUTED, OK, PANEL, PANEL2, PANEL3,
                       R_CARD, R_INPUT, TEXT, WARN)
import ui_kit
import updater
from ui_kit import RoundedButton, RoundedCard, RoundedEntry, ScrollColumn

# Bật DPI awareness trước khi tạo cửa sổ: nếu không, Windows 125%/150% sẽ
# phóng to font mà không phóng to layout -> chữ bị cắt, control tràn ra ngoài.
if sys.platform == "win32":
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass

BASE = (os.path.dirname(sys.executable) if getattr(sys, "frozen", False)
        else os.path.dirname(os.path.abspath(__file__)))
SETTINGS_FILE = os.path.join(BASE, "settings.json")


DEFAULTS = {
    "provider": "openai",
    "model": "gpt-image-2.6-sunburst",
    "quality": "high",
    "upscale": 2048,
    "out_dir": os.path.join(BASE, "output"),
    "api_key": "",
    "skip_existing": True,
    # bên thứ 3 (relay tương thích chuẩn OpenAI)
    "tp_base_url": api.DEFAULT_TP_BASE if hasattr(api, "DEFAULT_TP_BASE") else "https://api.xah.io",
    "tp_mode": "auto",
    "tp_send_ref": False,
    "read_model": "gemini-3.8-flash",
}

MODELS = {
    "openai": ["gpt-image-2.6-sunburst", "gpt-image-2.6-flare",
               "gpt-image-2.5-sunburst", "gpt-image-2.5-flare", "gpt-image-1"],
    # Google chính thức — tên đã kiểm tra bằng /v1beta/models
    "gemini": ["gemini-nano-banana-3",
               "gemini-nano-banana-2.1",
               "nano-banana-pro-preview",
               "gemini-3-pro-image",
               "gemini-3.1-flash-image",
               "gemini-3.1-flash-lite-image",
               "gemini-2.5-flash-image",
               # của relay xah.io (bắt buộc có tiền tố seller)
               "haiphu95pdp/gemini-3.1-flash-image",
               "daongocson12022004/gemini-3.1-flash-image",
               "wowztools/Nano-Banana-2", "wowztools/nano-banana-pro",
               "hungdt/gemini-image-pro"],
    "thirdparty": [
        "cuzem3/gpt-image-2.5-sunburst",
        "martha02091945/gpt-image-2.6-sunburst",
        "phamhuyhoang28072005/gpt-image-2.6-sunburst",
        "cuzem3/gpt-image-2.5",
        "haiphu95pdp/gpt-image-2",
        "wowztools/Nano-Banana-2",
        "wowztools/nano-banana-pro",
        "haiphu95pdp/gemini-3.1-flash-image",
    ],
    # fal.ai (queue API) — model chính: FLUX 3.1 Fast Edit
    "fal": ["blackforestlabs/flux-3.1/fast/edit-image"],
}

# model đọc ảnh (vision) khi dùng fal (openrouter/router/vision)
FAL_READ_MODELS = ["google/gemini-3.1-flash-lite", "google/gemini-2.5-flash",
                   "google/gemini-2.5-flash-lite", "openai/gpt-4o",
                   "openai/gpt-4.1", "qwen/qwen3-vl-32b-instruct",
                   "x-ai/grok-4-fast"]

# model đọc ảnh (vision) — gemini-2.5-flash đã bị Google khoá với user mới
READ_MODELS = ["gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash",
               "gemini-3.5-flash", "gemini-3.5-flash-lite",
               "gemini-flash-latest", "gemini-3.1-pro-preview",
               "gemini-2.5-flash"]



class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("SignGen Studio")
        self.geometry("1360x880")
        self.minsize(1180, 740)
        self.configure(bg=BG)


        self.settings = self._load_settings()
        self.items = []          # mỗi ảnh main: dict(path, sku, name, png, status, done)
        self.mode = tk.StringVar(value="auto")
        self.pro_refs = {}       # góc -> đường dẫn ảnh mẫu bố cục (chế độ Pro)
        self.gate = threading.Event()
        self.decision = None
        self.repair_text = ""
        self.stopping = False
        self.running = False
        self.total_cost = 0.0
        # 429 hết quota: nhiều luồng Pro cùng lỗi -> chỉ báo 1 lần
        self._quota_lock = threading.Lock()
        self._quota_reported = False
        self.preview_ref = None
        self.chips = []
        self.current_item = None
        self.gallery = {}        # sku -> {angle_index: bytes_png}
        self.thumbs = {}         # refs ảnh thu nhỏ trong dải gallery
        self.thumb_btns = {}
        self.active_angle = None
        self.big = []            # refs ảnh lớn giữ chống garbage-collect
        self.last_png = None
        self._resize_job = None

        # theme phải set TRƯỚC khi cấu hình style, nếu không style sẽ bị reset
        ttk.Style(self).theme_use("clam")

        # hàng đợi cập nhật UI từ worker thread (tkinter không thread-safe)
        self._q = queue.Queue()

        self._build()
        self._pump()
        self._apply_edit_lock()   # mặc định các ô chỉ đọc cho đến khi tick
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(1200, self._check_update)

    # ---------- cập nhật phiên bản ----------
    def _check_update(self, manual=False):
        """Gọi GitHub Releases ở thread nền; có bản mới thì hiện banner."""
        def done(info):
            self.post(lambda: self._on_update_result(info, manual))
        updater.check_async(done)

    def _on_update_result(self, info, manual=False):
        if not info:
            if manual:
                messagebox.showinfo(
                    "Kiểm tra cập nhật",
                    f"Bạn đang dùng bản mới nhất (v{updater.APP_VERSION}).")
            return
        self._log(f"Có bản mới {info['latest']} (bạn đang dùng "
                  f"v{updater.APP_VERSION}) — {info['url']}", "warn")
        bar = self.update_bar
        if not bar or bar.winfo_ismapped():
            return
        for w in bar.winfo_children():
            w.destroy()
        txt = tk.Label(bar, text=f"⬆  {info['latest']} — tải về",
                       bg=PANEL2, fg=WARN, font=(FONT, 8, "bold"),
                       cursor="hand2", padx=8, pady=4)
        txt.pack(side="left")
        close = tk.Label(bar, text="✕", bg=PANEL2, fg=DIM, font=(FONT, 7),
                         cursor="hand2", padx=6)
        close.pack(side="left")
        url = info["url"]
        for w in (bar, txt):
            w.bind("<Button-1>", lambda e: self._open_url(url))
        close.bind("<Button-1>", lambda e: bar.pack_forget())
        bar.pack(side="left", padx=(0, 10), pady=14)
        if manual:
            messagebox.showinfo(
                "Có bản mới",
                f"Bản {info['latest']} mới hơn bản bạn đang dùng "
                f"(v{updater.APP_VERSION}).\n\nBấm dải màu vàng ở góc trên "
                f"hoặc vào đây để tải:\n{url}")

    @staticmethod
    def _open_url(url):
        try:
            import webbrowser
            webbrowser.open(url)
        except Exception:  # noqa: BLE001
            pass

    # ---------- cầu nối thread an toàn ----------
    def post(self, fn):
        """Đưa hàm vào hàng đợi để main thread thực thi (gọi được từ thread)."""
        self._q.put(fn)

    def _pump(self):
        try:
            while True:
                fn = self._q.get_nowait()
                try:
                    fn()
                except Exception as exc:  # noqa: BLE001
                    print("UI task error:", exc)
        except queue.Empty:
            pass
        self.after(60, self._pump)

    # ---------- tiện ích ----------
    def _load_settings(self):
        data = dict(DEFAULTS)
        if os.path.exists(SETTINGS_FILE):
            try:
                with open(SETTINGS_FILE, encoding="utf-8") as f:
                    saved = json.load(f)
                data.update({k: v for k, v in saved.items() if k in DEFAULTS})
            except (json.JSONDecodeError, OSError):
                pass
        if not data.get("api_key"):
            data["api_key"] = api.available_key()
        return data

    def _save_settings(self):
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(self.settings, f, ensure_ascii=False, indent=2)

    def _btn(self, parent, text, cmd, primary=False, width=None, danger=False):
        """Nút bo góc: chuyển tham số cũ sang ui_kit."""
        variant = ("primary" if primary
                   else "danger" if danger else "secondary")
        return RoundedButton(parent, text, cmd, variant=variant, radius=10,
                             height=38)

    def _card(self, parent, title, right_text=None, stretch=True):
        """Card bo góc dùng ui_kit.RoundedCard."""
        return RoundedCard(parent, title=title, right_text=right_text,
                           radius=R_CARD, stretch=stretch)

    def _field(self, parent, width=30, show=None):
        """Ô nhập bo góc dùng ui_kit.RoundedEntry (width bỏ qua, fill theo layout)."""
        return RoundedEntry(parent, show=show)




    # ---------- dựng giao diện ----------
    def _build(self):
        self._build_footer()      # dựng footer trước để giữ chỗ đáy
        self._build_header()

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=18, pady=16)
        body.columnconfigure(1, weight=1)
        body.columnconfigure(2, minsize=300)
        body.rowconfigure(0, weight=1)

        self._build_sidebar(body)
        self._build_center(body)
        self._build_log(body)


    def _build_header(self):
        head = tk.Frame(self, bg=PANEL, height=66)
        head.pack(fill="x")
        head.pack_propagate(False)
        tk.Frame(self, bg=LINE_SOFT, height=1).pack(fill="x")

        # --- trái: logo tròn + tên + pill badge ---
        left = tk.Frame(head, bg=PANEL)
        left.pack(side="left", padx=(20, 0))

        logo = tk.Canvas(left, width=32, height=32, bg=PANEL,
                         highlightthickness=0)
        logo.pack(side="left", pady=17)
        ui_kit.round_rect(logo, 2, 2, 30, 30, 10, fill=ACCENT, outline="")
        logo.create_text(16, 16, text="◆", fill="#FFFFFF",
                         font=(FONT, 10, "bold"))

        tk.Label(left, text="SignGen Studio", bg=PANEL, fg=TEXT,
                 font=(FONT, 15, "bold")).pack(side="left", padx=(12, 10))

        pill = tk.Frame(left, bg=PANEL2, highlightbackground=LINE_SOFT,
                        highlightthickness=1)
        pill.pack(side="left", pady=21)
        tk.Label(pill, text=f"v{updater.APP_VERSION} · 5 góc / ảnh main",
                 bg=PANEL2, fg=MUTED, font=(FONT, 8), padx=10, pady=4).pack()

        # banner "có bản mới" - ẩn đến khi check update tìm thấy bản mới
        self.update_bar = tk.Frame(head, bg=PANEL2,
                                   highlightbackground=WARN,
                                   highlightthickness=1)
        self.update_bar.pack(side="left", padx=(0, 10), pady=14)
        self.update_bar.pack_forget()

        # --- phải: nút hành động + segmented pill ---
        self.btn_start = self._btn(head, "▶   Bắt đầu", self._start, primary=True)
        self.btn_start.pack(side="right", padx=(0, 20), pady=14)
        self.btn_stop = self._btn(head, "■   Dừng", self._stop)
        self.btn_stop.pack(side="right", pady=14)
        self.btn_stop.configure(state="disabled")

        self._btn(head, "⚙   Cài đặt", self._open_settings).pack(
            side="right", padx=(0, 10), pady=14)

        seg = tk.Frame(head, bg=PANEL2, highlightbackground=LINE_SOFT,
                       highlightthickness=1)
        seg.pack(side="right", padx=(0, 14), pady=14)
        self.mode_btns = {}
        for value, label in (("auto", "Tự động"), ("manual", "Thủ công"),
                             ("pro", "Pro")):
            b = tk.Radiobutton(seg, text=label, value=value, variable=self.mode,
                               indicatoron=False, bg=PANEL2, fg=MUTED,
                               selectcolor=ACCENT, activebackground=ACCENT,
                               activeforeground="#FFFFFF", relief="flat", bd=0,
                               highlightthickness=0, cursor="hand2",
                               font=(FONT, 10, "bold"), padx=18, pady=7,
                               command=self._mode_changed)
            b.pack(side="left", padx=3, pady=4)
            self.mode_btns[value] = b
        self._mode_changed()

    def _mode_changed(self):
        for value, b in self.mode_btns.items():
            active = value == self.mode.get()
            b.configure(bg=ACCENT if active else PANEL2,
                        fg="#FFFFFF" if active else MUTED)
        self.manual_mode = self.mode.get() == "manual"
        self.pro_mode = self.mode.get() == "pro"
        # panel Pro chỉ hiện ở chế độ Pro
        if hasattr(self, "pro_card"):
            if self.pro_mode:
                self.pro_card.pack(fill="x", pady=(0, 14))
            else:
                self.pro_card.pack_forget()


    # ---------- sidebar ----------
    def _build_sidebar(self, parent):
        # cột trái cuộn được: card PRO dài bao nhiêu cũng không bị cắt đáy
        col = ScrollColumn(parent, width=356, bg=BG)
        col.grid(row=0, column=0, sticky="nsw", padx=(0, 16))
        side = col.content
        self.side_scroll = col

        card = self._card(side, "ẢNH MAIN", stretch=False)
        card.pack(fill="x", pady=(0, 14))
        inner = card.inner

        row = tk.Frame(inner, bg=PANEL)
        row.pack(fill="x", pady=(0, 12))
        self._btn(row, "＋  Thêm ảnh", self._add_files, primary=True).pack(
            side="left")
        self._btn(row, "－  Xoá", self._remove_selected, danger=True).pack(
            side="left", padx=8)

        # hàng 2: làm lại / chọn lại danh sách
        row2 = tk.Frame(inner, bg=PANEL)
        row2.pack(fill="x", pady=(0, 12))
        self.btn_regen = self._btn(row2, "↺  Gen lại từ đầu", self._regen_selected)
        self.btn_regen.pack(side="left")
        self._btn(row2, "↻  Chọn lại ảnh", self._reselect_files).pack(
            side="left", padx=8)

        style = ttk.Style(self)
        style.configure("Main.Treeview", background=PANEL2, fieldbackground=PANEL2,
                        foreground=TEXT, rowheight=34, borderwidth=0,
                        font=(FONT, 10))
        style.configure("Main.Treeview.Heading", background=PANEL2,
                        foreground=MUTED, relief="flat",
                        font=(FONT, 8, "bold"), padding=(10, 8))
        style.map("Main.Treeview", background=[("selected", ACCENT)],
                  foreground=[("selected", "#FFFFFF")])
        style.layout("Main.Treeview",
                     [("Main.Treeview.treearea", {"sticky": "nswe"})])

        wrap = tk.Frame(inner, bg=PANEL2)
        wrap.pack(fill="x")
        self.tree = ttk.Treeview(wrap, columns=("sku", "name", "done"),
                                 show="headings", style="Main.Treeview",
                                 height=6)
        for col, title, width, anchor in (("sku", "SKU", 170, "w"),
                                          ("name", "TÊN", 100, "w"),
                                          ("done", "ẢNH", 60, "center")):
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, anchor=anchor)
        self.tree.pack(fill="x")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        # ô tên
        form = tk.Frame(inner, bg=PANEL)
        form.pack(fill="x", pady=(14, 0))
        tk.Label(form, text="TÊN TRÊN BIỂN", bg=PANEL, fg=MUTED,
                 font=(FONT, 8, "bold")).pack(anchor="w", pady=(0, 6))
        self.name_var = tk.StringVar()
        self.name_entry = RoundedEntry(form, textvariable=self.name_var,
                                       height=38, font_size=11)
        self.name_entry.pack(fill="x")
        self.name_entry.bind_key("<KeyRelease>", self._name_changed)
        tk.Label(form, text="Dùng cho tiêu đề & chữ trên ảnh gen ra",
                 bg=PANEL, fg=DIM, font=(FONT, 8)).pack(anchor="w", pady=(6, 0))

        # tick để mở khoá sửa tay (mặc định khoá: tool tự đọc tự điền)
        self.edit_var = tk.BooleanVar(value=False)
        check = tk.Checkbutton(form, text="Cho sửa tay", variable=self.edit_var,
                               command=self._apply_edit_lock, bg=PANEL, fg=MUTED,
                               activebackground=PANEL, activeforeground=TEXT,
                               selectcolor=PANEL2, relief="flat", bd=0,
                               highlightthickness=0, cursor="hand2",
                               font=(FONT, 8))
        check.pack(anchor="w", pady=(6, 0))

        self._build_pro_panel(side)

    # ---------- panel chế độ Pro ----------
    def _build_pro_panel(self, parent):
        card = RoundedCard(parent, title="CHẾ ĐỘ PRO",
                           right_text="tự đọc khi bấm Bắt đầu",
                           radius=R_CARD, fill=PANEL, stretch=False)
        self.pro_card = card
        inner = card.inner

        tk.Label(inner, text="Khi bấm Bắt đầu, tool tự đọc Tên / Chủ đề / "
                             "Màu nhấn từ ảnh main rồi gen 5 ảnh.",
                 bg=PANEL, fg=MUTED, font=(FONT, 8), justify="left",
                 wraplength=280).pack(anchor="w", pady=(0, 10))

        for key, label, hint in (
                ("pro_name", "TÊN", "để trống = tự đọc từ ảnh"),
                ("pro_theme", "CHỦ ĐỀ", "vd: pastel pink unicorn and rainbow"),
                ("pro_accent", "MÀU NHẤN", "vd: soft pink")):
            tk.Label(inner, text=label, bg=PANEL, fg=MUTED,
                     font=(FONT, 8, "bold")).pack(anchor="w", pady=(6, 4))
            var = tk.StringVar(value="")
            entry = RoundedEntry(inner, textvariable=var, height=34)
            entry.pack(fill="x")
            setattr(self, key + "_var", var)
            setattr(self, key + "_entry", entry)
            tk.Label(inner, text=hint, bg=PANEL, fg=DIM,
                     font=(FONT, 7)).pack(anchor="w", pady=(3, 0))

        self._bind_pro_vars()

        ref_head = tk.Frame(inner, bg=PANEL)
        ref_head.pack(fill="x", pady=(12, 6))
        tk.Label(ref_head, text="ẢNH MẪU BỐ CỤC (tuỳ chọn)", bg=PANEL, fg=MUTED,
                 font=(FONT, 8, "bold")).pack(side="left")
        self.ref_clear_all = tk.Label(ref_head, text="xoá hết", bg=PANEL, fg=DIM,
                                      font=(FONT, 8), cursor="hand2")
        self.ref_clear_all.pack(side="right")
        self.ref_clear_all.bind("<Button-1>", lambda e: self._pro_clear_all_refs())
        self._pro_refs_row(inner)
        tk.Label(inner, text="Trái: chọn/đổi ảnh · Phải: xoá ô", bg=PANEL,
                 fg=DIM, font=(FONT, 7)).pack(anchor="w", pady=(4, 0))

    def _bind_pro_vars(self):
        """Ghi mỗi lần sửa 3 ô vào đúng ảnh đang chọn (không lưu vào settings)."""
        for key in ("pro_name", "pro_theme", "pro_accent"):
            getattr(self, key + "_var").trace_add(
                "write", lambda *_, k=key: self._pro_field_changed(k))

    def _pro_field_changed(self, key):
        item = self.current_item
        if not item:
            return
        val = getattr(self, key + "_var").get().strip()
        item.setdefault("pro", {})[key[4:]] = val

    def _load_pro_fields(self, item):
        """Nạp 3 ô Pro theo ảnh đang chọn; ảnh mới thêm luôn trống."""
        pro = item.get("pro") or {}
        for key in ("pro_name", "pro_theme", "pro_accent"):
            getattr(self, key + "_var").set(pro.get(key[4:], ""))

    def _apply_edit_lock(self):
        """Tick 'Cho sửa tay' -> mở khoá các ô; bỏ tick -> chỉ đọc."""
        state = "normal" if self.edit_var.get() else "readonly"
        self.name_entry.configure(state=state)
        for key in ("pro_name", "pro_theme", "pro_accent"):
            getattr(self, key + "_entry").configure(state=state)

    def _pro_refs_row(self, inner):
        row = tk.Frame(inner, bg=PANEL)
        row.pack(fill="x")
        self.pro_ref_labels = {}
        for i, angle in enumerate(pro_prompts.PRO_ANGLES):
            row.columnconfigure(i, weight=1, uniform="pr")
            cell = RoundedCard(row, radius=8, fill=PANEL2, pad=4, stretch=False)
            cell.grid(row=0, column=i, padx=(0 if i == 0 else 6, 0), sticky="ew")

            bar = tk.Frame(cell.inner, bg=PANEL2)
            bar.pack(fill="x")
            tk.Label(bar, text=angle["id"], bg=PANEL2, fg=DIM,
                     font=(FONT, 7)).pack(side="left", padx=(2, 0))
            x = tk.Label(bar, text="✕", bg=PANEL2, fg=DIM, font=(FONT, 7),
                         cursor="hand2")
            x.pack(side="right", padx=(0, 2))
            x.bind("<Button-1>", lambda e, idx=i: self._pro_clear_ref(idx))

            lbl = tk.Label(cell.inner, text="+", bg=PANEL2, fg=DIM,
                           font=(FONT, 10), height=1)
            lbl.pack(fill="both", expand=True)
            for w in (cell, cell.cv, cell.inner, lbl):
                w.bind("<Button-1>", lambda e, idx=i: self._pro_pick_ref(idx))
                w.bind("<Button-3>", lambda e, idx=i: self._pro_clear_ref(idx))
            self.pro_ref_labels[i] = lbl


    # ---------- cột giữa ----------
    def _build_center(self, parent):
        center = tk.Frame(parent, bg=BG)
        center.grid(row=0, column=1, sticky="nsew")
        self.center = center

        # --- thanh tiêu đề ---
        head = tk.Frame(center, bg=BG)
        head.pack(fill="x", pady=(0, 10))
        tk.Label(head, text="KẾT QUẢ", bg=BG, fg=MUTED,
                 font=(FONT, 9, "bold")).pack(side="left")
        self.preview_sub = tk.Label(head, text="chưa có ảnh", bg=BG, fg=MUTED,
                                    font=(FONT, 9))
        self.preview_sub.pack(side="left", padx=10)

        self._btn(head, "⤢   Upscale ảnh", self._open_upscale).pack(side="right")
        self.btn_regen_angle = self._btn(head, "↻   Gen lại ảnh này",
                                         self._regen_angle)
        self.btn_regen_angle.pack(side="right", padx=(0, 8))

        # --- tab 5 góc ---
        tabs = tk.Frame(center, bg=BG)
        tabs.pack(fill="x", pady=(0, 12))
        for i in range(len(prompts.ANGLES)):
            tabs.columnconfigure(i, weight=1, uniform="tab")

        self.chips = []
        for i, angle in enumerate(prompts.ANGLES):
            tab = RoundedCard(tabs, radius=R_CARD, fill=PANEL, pad=10,
                              stretch=False)
            tab.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))

            top = tk.Frame(tab.inner, bg=PANEL)
            top.pack(fill="x")
            dot = tk.Label(top, text="●", bg=PANEL, fg="#4B5563", font=(FONT, 7))
            dot.pack(side="left")
            num = tk.Label(top, text=angle["id"], bg=PANEL, fg=MUTED,
                           font=(FONT, 8, "bold"))
            num.pack(side="left", padx=(6, 0))

            label = tk.Label(tab.inner, text=angle["label"], bg=PANEL, fg=MUTED,
                             font=(FONT, 8), justify="left", anchor="nw",
                             wraplength=96, height=3)
            label.pack(fill="x", pady=(6, 0))

            def _rewrap(event, lbl=label):
                lbl.configure(wraplength=max(event.width, 60))

            tab.inner.bind("<Configure>", _rewrap)

            for w in (tab, tab.cv, top, dot, num, label):
                w.bind("<Button-1>", lambda e, idx=i: self._select_angle(idx))

            tab.dot, tab.num, tab.label = dot, num, label
            self.chips.append(tab)

        # --- khung ảnh lớn ---
        holder = RoundedCard(center, radius=R_CARD, fill=PANEL, pad=12,
                             stretch=True)
        holder.pack(fill="both", expand=True)
        holder.body.rowconfigure(0, weight=1)
        holder.body.columnconfigure(0, weight=1)

        self.empty_state = tk.Frame(holder.inner, bg=PANEL)
        tk.Label(self.empty_state, text="🖼", bg=PANEL, fg="#374151",
                 font=(FONT, 44)).pack()
        tk.Label(self.empty_state, text="Chọn ảnh main rồi bấm  ▶ Bắt đầu",
                 bg=PANEL, fg=MUTED, font=(FONT, 12)).pack(pady=(10, 4))
        tk.Label(self.empty_state, text="Ảnh gen ra sẽ hiện ngay tại đây",
                 bg=PANEL, fg=DIM, font=(FONT, 9)).pack()
        self.empty_state.place(relx=0.5, rely=0.5, anchor="center")

        self.preview = tk.Label(holder.inner, bg=PANEL, bd=0,
                                highlightthickness=0)
        self.preview.pack(fill="both", expand=True)
        self.preview.bind("<Configure>", self._on_preview_resize)

        # --- dải gallery 5 ảnh ---
        self.gallery_frame = tk.Frame(center, bg=BG, height=86)
        self.gallery_frame.pack(fill="x", pady=(12, 0))
        self.gallery_frame.pack_propagate(False)
        for i in range(5):
            self.gallery_frame.columnconfigure(i, weight=1, uniform="gal")
        self.thumb_btns = {}
        for i, angle in enumerate(prompts.ANGLES):
            cell = RoundedCard(self.gallery_frame, radius=R_INPUT, fill=PANEL,
                               pad=5, stretch=False, height=86)
            cell.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 8, 0))
            img = tk.Label(cell.inner, bg=PANEL2, text="—", fg=DIM,
                           font=(FONT, 9))
            img.pack(fill="both", expand=True)
            for w in (cell, cell.cv, cell.inner, img):
                w.bind("<Button-1>", lambda e, idx=i: self._select_angle(idx))
            cell.img = img
            self.thumb_btns[i] = cell

        self._build_review(center)

        self._gallery_job = None
        self.gallery_frame.bind("<Configure>", self._gallery_resized)

    def _gallery_resized(self, _event=None):
        """Dải thumbnail đổi bề rộng -> vẽ lại ảnh nhỏ cho vừa ô."""
        if self._gallery_job:
            self.after_cancel(self._gallery_job)
        self._gallery_job = self.after(180, self._redraw_thumbs)

    def _redraw_thumbs(self):
        self._gallery_job = None
        if self.current_item:
            self._refresh_gallery(self.current_item)


    def _build_review(self, parent):
        frame = RoundedCard(parent, radius=R_CARD, fill=PANEL, pad=16,
                            border=ACCENT, stretch=False)
        # không pack ngay: chỉ hiện khi chế độ Thủ công đang chờ duyệt

        head = tk.Frame(frame.inner, bg=PANEL)
        head.pack(fill="x", pady=(0, 6))
        tk.Label(head, text="DUYỆT ẢNH", bg=PANEL, fg=ACCENT,
                 font=(FONT, 9, "bold")).pack(side="left")
        self.review_info = tk.Label(head, text="", bg=PANEL, fg=MUTED,
                                    font=(FONT, 9))
        self.review_info.pack(side="left", padx=10)

        tk.Label(frame.inner, text="Ảnh lỗi? Gõ prompt sửa rồi bấm Sửa & gen lại:",
                 bg=PANEL, fg=MUTED, font=(FONT, 9)).pack(anchor="w")

        self.repair_box = tk.Text(frame.inner, height=3, bg=PANEL2, fg=TEXT,
                                  relief="flat", bd=0, highlightthickness=1,
                                  highlightbackground=LINE, highlightcolor=ACCENT,
                                  insertbackground=TEXT, font=(FONT, 10),
                                  wrap="word", padx=10, pady=8)
        self.repair_box.pack(fill="x", pady=(6, 10))

        bar = tk.Frame(frame.inner, bg=PANEL)
        bar.pack(fill="x")

        self.repair_code = ttk.Combobox(frame.inner, state="readonly", width=20,
                                        values=["(không chọn)"] + list(prompts.REPAIR_PROMPTS),
                                        font=(FONT, 9))
        self.repair_code.set("(không chọn)")
        self.repair_code.pack(fill="x", pady=(0, 8))
        self.repair_code.bind("<<ComboboxSelected>>", self._insert_repair_code)

        bar = tk.Frame(frame.inner, bg=PANEL)
        bar.pack(fill="x")
        self.btn_regen = self._btn(bar, "↻  Sửa & gen lại",
                                   self._review_regenerate, primary=True)
        self.btn_regen.pack(side="right")
        self.btn_continue = self._btn(bar, "✓  Tiếp tục", self._review_continue)
        self.btn_continue.pack(side="right", padx=(0, 8))
        self._btn(bar, "⏭  Bỏ qua", self._review_skip).pack(side="left")

        self.review_frame = frame
        self._hide_review()

    # ---------- duyệt ảnh (chế độ Thủ công) ----------
    def _show_review(self, info):
        self.review_info.configure(text=info)
        self.repair_box.delete("1.0", "end")
        self.repair_code.set("(không chọn)")
        self.review_frame.pack(fill="x", pady=(12, 0), before=self.gallery_frame)


    def _hide_review(self):
        self.review_frame.pack_forget()

    def _review_decide(self, decision, repair_text=""):
        self.decision = (decision, repair_text)
        self.gate.set()

    def _review_continue(self):
        self._hide_review()
        self._review_decide("continue")

    def _review_skip(self):
        self._hide_review()
        self._review_decide("skip")

    def _review_regenerate(self):
        text = self.repair_box.get("1.0", "end").strip()
        if not text:
            messagebox.showwarning("Thiếu prompt sửa",
                                   "Nhập prompt sửa trước khi bấm Sửa & gen lại.")
            return
        self._hide_review()
        self._review_decide("regen", text)

    def _insert_repair_code(self, event=None):
        code = self.repair_code.get()
        if code in prompts.REPAIR_PROMPTS:
            self.repair_box.delete("1.0", "end")
            self.repair_box.insert("1.0", prompts.REPAIR_PROMPTS[code])

    # ---------- log ----------
    def _build_log(self, parent):
        card = RoundedCard(parent, title="NHẬT KÝ", radius=R_CARD, fill=PANEL,
                           pad=16, stretch=True)
        card.grid(row=0, column=2, sticky="nsew", padx=(16, 0))
        card.configure(width=306)
        card.grid_propagate(False)
        self.log_card = card

        clear = tk.Label(card.head, text="xoá", bg=PANEL, fg=DIM,
                         font=(FONT, 8), cursor="hand2")
        clear.pack(side="right")
        clear.bind("<Button-1>", lambda e: self._clear_log())

        self.log = tk.Text(card.inner, bg=PANEL2, fg=MUTED, relief="flat", bd=0,
                           highlightthickness=0, font=("Consolas", 9),
                           wrap="word", state="disabled", padx=12, pady=10,
                           spacing1=2, spacing3=2, width=1)
        self.log.pack(side="left", fill="both", expand=True)
        sb = tk.Scrollbar(card.inner, orient="vertical", command=self.log.yview,
                          width=8, bd=0, relief="flat", troughcolor=PANEL2,
                          bg="#39405A", activebackground="#4B5468",
                          highlightthickness=0)
        sb.pack(side="right", fill="y")
        self.log.configure(yscrollcommand=sb.set)
        self.log.tag_configure("ok", foreground=OK)
        self.log.tag_configure("err", foreground=ERR)
        self.log.tag_configure("warn", foreground=WARN)
        self.log.tag_configure("ts", foreground="#4B5563")

    def _clear_log(self):
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    # ---------- log / trạng thái ----------
    def _log(self, text, tag=None):
        def do():
            self.log.configure(state="normal")
            self.log.insert("end", f"{time.strftime('%H:%M:%S')}  ", ("ts",))
            self.log.insert("end", f"{text}\n", (tag,) if tag else ())
            self.log.see("end")
            self.log.configure(state="disabled")
        self.post(do)

    def _set_status(self, text):
        self.post(lambda: self.status_label.configure(text=text))

    def _set_cost(self):
        self.post(lambda: self.cost_label.configure(text=f"${self.total_cost:.3f}"))

    def _set_progress(self, done, total):
        self.post(lambda: self.progress.configure(maximum=max(total, 1), value=done))

    def _show_image(self, png_bytes, caption=""):
        """Hiện ảnh trong khung lớn (tự co theo kích thước khung) + cập nhật caption."""
        self.last_png = png_bytes

        def do():
            w = max(self.preview.winfo_width(), 120)
            h = max(self.preview.winfo_height(), 120)
            img = core.rounded_thumbnail(png_bytes, (w - 24, h - 24), 12)
            photo = ImageTk.PhotoImage(img)
            self.big.append(photo)          # giữ ref
            self.preview_ref = photo
            self.preview.configure(image=photo, text="")
            self.empty_state.place_forget()
            if caption:
                self.preview_sub.configure(text=caption)
        self.post(do)

    def _on_preview_resize(self, event=None):
        """Khung ảnh đổi kích thước -> vẽ lại ảnh vừa khung (debounce 120ms)."""
        if event is not None and event.widget is not self.preview:
            return
        if not getattr(self, "last_png", None):
            return
        # debounce nhưng vẽ ngay nếu khung vừa bị thu nhỏ mạnh (chuyển mode)
        if self._resize_job:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(120, self._rerender_preview)

    def _rerender_preview(self):
        self._resize_job = None
        if not getattr(self, "last_png", None):
            return
        self.update_idletasks()
        w = max(self.preview.winfo_width(), 120)
        h = max(self.preview.winfo_height(), 120)
        img = core.rounded_thumbnail(self.last_png, (w - 24, h - 24), 12)
        photo = ImageTk.PhotoImage(img)
        self.big.append(photo)
        self.preview_ref = photo
        self.preview.configure(image=photo, text="")

    def _refresh_gallery(self, item=None):
        """Vẽ lại 5 ô thumbnail theo ảnh đã gen của SKU đang chọn."""
        item = item or self.current_item
        data = self.gallery.get(item["sku"], {}) if item else {}
        sku = item["sku"] if item else ""

        def do():
            for i, cell in self.thumb_btns.items():
                png = data.get(i)
                if png:
                    photo = ImageTk.PhotoImage(
                        core.rounded_thumbnail(png, (152, 86), 8))
                    self.thumbs[(sku, i)] = photo
                    cell.img.configure(image=photo, text="", bg=PANEL)
                else:
                    cell.img.configure(image="", text="—", fg="#4B5563",
                                       bg=PANEL2)
            self._paint_tabs()
        self.post(do)

    def _select_angle(self, idx):
        """Click tab/thumbnail -> xem ảnh của góc đó."""
        item = self.current_item
        if not item:
            return
        self.active_angle = idx
        png = self.gallery.get(item["sku"], {}).get(idx)
        angle = prompts.ANGLES[idx]
        if png:
            self._show_image(png, f"{item['sku']} · {angle['id']} {angle['label']}")
        self._paint_tabs()

    def _paint_tabs(self):
        """Tô lại 5 tab: góc đang xem = accent, góc đã có ảnh = xanh, lỗi = đỏ."""
        item = self.current_item
        status = item["status"] if item else [0] * 5
        have = self.gallery.get(item["sku"], {}) if item else {}
        dot_color = {0: "#4B5563", 1: OK, 2: ERR, 3: WARN}
        for i, tab in enumerate(self.chips):
            active = (i == self.active_angle)
            state = status[i] if i < len(status) else 0
            fill = PANEL3 if active else PANEL
            tab.fill = fill
            tab.border = ACCENT if active else LINE
            for w in (tab.body, tab.inner, tab.dot.master, tab.dot, tab.num,
                      tab.label):
                w.configure(bg=fill)
            tab.cv.delete("cardbg")
            w_, h_ = tab.cv.winfo_width(), tab.cv.winfo_height()
            if w_ > 2 and h_ > 2:
                ui_kit.round_rect(tab.cv, 1, 1, w_ - 1, h_ - 1, tab.radius,
                                  fill=fill, outline=tab.border,
                                  width=2 if active else 1, tags="cardbg")
                tab.cv.tag_lower("cardbg")
            tab.dot.configure(fg=OK if i in have else dot_color.get(state, MUTED))
            tab.num.configure(fg=ACCENT if active else MUTED)
            tab.label.configure(fg=TEXT if active else MUTED)

    def _refresh_tree(self, item):
        def do():
            self.tree.set(item["sku"], "done", f"{item['done']}/5")
            self._refresh_gallery(item)
        self.post(do)


    # ---------- chạy ----------
    def _start(self):
        if self.running:
            return
        if getattr(self, "pro_mode", False):
            self._pro_generate()
            return
        if not self.items:
            messagebox.showwarning("Chưa có ảnh", "Thêm ít nhất 1 ảnh main.")
            return
        if not self.settings.get("api_key"):
            messagebox.showwarning("Thiếu key", "Bấm ⚙ Cài đặt để nhập API key.")
            self._open_settings()
            return
        if self.settings["provider"] == "gemini":
            model = self.settings.get("model", "")
            relay_base = bool((self.settings.get("gem_base_url") or "").strip())
            if relay_base and "/" not in model:
                messagebox.showwarning(
                    "Sai tên model",
                    f"Đang trỏ tới relay nhưng model '{model}' không có tiền tố seller.\n"
                    "Ví dụ đúng: wowztools/Nano-Banana-2")
                return
            if not relay_base and "/" in model:
                messagebox.showwarning(
                    "Sai tên model",
                    f"'{model}' là model của relay, Google không có tên này.\n\n"
                    "Chọn gemini-3.1-flash-image (hoặc gemini-3-pro-image) nếu dùng "
                    "key Google, hoặc điền Base URL Gemini = https://api.xah.io.")
                return

        if (self.settings["provider"] == "thirdparty"
                and (self.settings.get("tp_mode") or "auto") == "generations"):
            ok = messagebox.askyesno(
                "Cảnh báo chất lượng",
                "Kiểu 'generations' KHÔNG gửi ảnh main cho model — ảnh gen sẽ chỉ\n"
                "theo mô tả chữ, sản phẩm dễ sai khác ảnh gốc.\n\n"
                "Vẫn chạy? (Nên bấm 'Kiểm tra API' trong Cài đặt trước.)")
            if not ok:
                return
        self.running = True
        self.stopping = False
        self.repair_text = ""
        self.btn_start.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self._log(f"Bắt đầu {len(self.items)} ảnh main × 5 góc = "
                  f"{len(self.items) * 5} ảnh · "
                  f"{'Thủ công' if self.manual_mode else 'Tự động'}", "ok")
        threading.Thread(target=self._pipeline, daemon=True).start()

    def _stop(self):
        if messagebox.askyesno("Dừng", "Dừng run này?"):
            self.stopping = True
            self.gate.set()

    def _on_close(self):
        self.stopping = True
        self.gate.set()
        self.destroy()

    def _pipeline(self):
        total = len(self.items) * 5
        done = 0
        try:
            for item in self.items:
                if self.stopping:
                    break
                done += self._run_sku(item)
                self._set_progress(done, total)
        finally:
            self.running = False
            self.post(lambda: self.btn_start.configure(state="normal"))
            self.post(lambda: self.btn_stop.configure(state="disabled"))
            self._log(f"Kết thúc run · tổng ${self.total_cost:.3f}", "ok")

    # ---------- đóng gói ----------
    def _save_main_upscaled(self, item):
        """Upscale ảnh main gốc (giữ đúng tỉ lệ) -> <SKU>/1.png.

        Ảnh main đọc từ file gốc trên đĩa, không phải bản đã thu nhỏ 2048
        dùng để gửi API. Trả về bytes đã lưu (None nếu lỗi).
        """
        try:
            with open(item["path"], "rb") as f:
                src = f.read()
            final = core.upscale_aspect(src, self.settings["upscale"])
            core.save_png(final, os.path.join(self.settings["out_dir"],
                                              item["sku"], core.MAIN_FILE))
            return final
        except Exception as exc:  # noqa: BLE001
            self._log(f"[{item['sku']}] không lưu được ảnh main upscale: {exc}",
                      "warn")
            return None

    def _finalize_sku(self, item):
        """Chốt thư mục SKU: đúng 6 ảnh final 1.png..6.png.

        1.png (ảnh main đã upscale) + 2..6.png (5 góc đã upscale) nằm chung
        1 thư mục. Xoá mọi *.zip, *_raw.png và các file theo tên cũ
        (00_main.png, 01_personalization.png...) còn sót từ bản trước.
        """
        sku_dir = os.path.join(self.settings["out_dir"], item["sku"])
        if not os.path.isdir(sku_dir):
            return
        keep = {core.MAIN_FILE} | {core.angle_file(i) for i in range(5)}
        removed = 0
        for name in os.listdir(sku_dir):
            path = os.path.join(sku_dir, name)
            if not os.path.isfile(path):
                continue
            low = name.lower()
            if name in keep:
                continue
            if low.endswith(".png") or low.endswith(".zip"):
                try:
                    os.remove(path)
                    removed += 1
                except OSError as exc:  # noqa: BLE001
                    self._log(f"[{item['sku']}] không xoá được {name}: {exc}",
                              "warn")
        zip_path = os.path.join(self.settings["out_dir"], item["sku"] + ".zip")
        if os.path.isfile(zip_path):
            try:
                os.remove(zip_path)
                removed += 1
            except OSError as exc:  # noqa: BLE001
                self._log(f"[{item['sku']}] không xoá được zip: {exc}", "warn")

        files = sorted(f for f in os.listdir(sku_dir)
                       if f.lower().endswith(".png"))
        if removed:
            self._log(f"[{item['sku']}] đã xoá {removed} file cũ (raw/zip/"
                      f"tên cũ)")
        if len(files) >= 6:
            self._log(f"[{item['sku']}] đủ 6 ảnh (1..6.png) trong {sku_dir}",
                      "ok")
        else:
            self._log(f"[{item['sku']}] hiện có {len(files)}/6 ảnh trong "
                      f"{sku_dir}", "warn")

    def _run_sku(self, item, only=None):
        """Gen 5 góc cho 1 SKU (only=[idx] -> chỉ gen góc đó).
        Trả về số ảnh đã xong."""
        try:
            png = item["png"] or core.load_main_image(item["path"])
            item["png"] = png
        except Exception as exc:  # noqa: BLE001
            self._log(f"[{item['sku']}] không đọc được ảnh main: {exc}", "err")
            return 0

        sku_dir = os.path.join(self.settings["out_dir"], item["sku"])
        prompts_dir = os.path.join(self.settings["out_dir"], "prompts_used")
        os.makedirs(prompts_dir, exist_ok=True)
        self._save_main_upscaled(item)   # 00_main.png nằm chung thư mục SKU
        finished = sum(1 for s in item["status"] if s == 1)

        for idx, angle in enumerate(prompts.ANGLES):
            if self.stopping:
                break
            if only is not None and idx not in only:
                continue
            if item["status"][idx] == 1 and only is None:
                continue

            self.post(lambda i=idx: self._mark_generating(i))
            self._set_status(f"{item['sku']} · {angle['id']} {angle['label']}")
            attempt = 0

            while not self.stopping:
                attempt += 1
                repair = self.repair_text if attempt > 1 else ""
                shown = (item["name"] or core.name_from_filename(item["path"])
                         or item["sku"])
                prompt = prompts.build_prompt(shown, angle, repair)
                self._log(f"[{item['sku']}] gen {angle['id']} lần {attempt} "
                          f"({api.LAST_MODE or self.settings['provider']})")
                try:
                    raw, cost = api.generate(png, prompt, self.settings,
                                             self.settings["quality"])
                except api.ApiError as exc:
                    msg = str(exc)
                    item["status"][idx] = 2
                    self._refresh_tree(item)
                    if "HẾT CREDITS" in msg:
                        self.stopping = True
                        self._log("TÀI KHOẢN HẾT CREDITS — đã dừng run. "
                                  "Nạp tiền tại platform.openai.com/settings/"
                                  "organization/billing rồi bấm Bắt đầu lại "
                                  "(ảnh đã xong được giữ nguyên).", "err")
                        break
                    if "401" in msg or "invalid_api_key" in msg:
                        self.stopping = True
                        self._log("API key sai hoặc không hợp lệ — đã dừng run. "
                                  "Kiểm tra lại ở ⚙ Cài đặt.", "err")
                        break
                    if "HẾT QUOTA" in msg:
                        self.stopping = True
                        self._log(f"[{item['sku']}] {angle['id']}: {msg}", "err")
                        self._log("Đã dừng run để khỏi tốn thời gian — xem cách "
                                  "chạy tiếp ở dòng trên (ảnh đã xong giữ nguyên).",
                                  "warn")
                        break
                    self._log(f"[{item['sku']}] {angle['id']} lỗi: {msg[:300]}", "err")
                    break

                self.total_cost += cost
                self._set_cost()
                self._show_image(raw, f"{item['sku']} · {angle['id']} "
                                      f"{angle['label']} · lần {attempt}")
                self.gallery.setdefault(item["sku"], {})[idx] = raw
                self.active_angle = idx
                self._refresh_gallery(item)

                if self.manual_mode:
                    self.gate.clear()
                    self.decision = None
                    self.post(lambda a=angle, at=attempt:
                               self._show_review(f"{item['sku']} · {a['id']} "
                                                 f"{a['label']} · lần {at}"))
                    self.gate.wait()
                    decision, repair_text = self.decision or ("continue", "")
                    if self.stopping:
                        break
                    if decision == "skip":
                        item["status"][idx] = 3
                        self._refresh_tree(item)
                        self._log(f"[{item['sku']}] {angle['id']} bỏ qua.", "warn")
                        break
                    if decision == "regen":
                        self.repair_text = repair_text
                        self._log(f"[{item['sku']}] {angle['id']} gen lại có sửa.",
                                  "warn")
                        continue
                    self.repair_text = ""

                final = core.upscale(raw, self.settings["upscale"])
                final_path = core.save_png(final, os.path.join(
                    sku_dir, core.angle_file(idx)))
                with open(os.path.join(prompts_dir, f"{item['sku']}_{angle['id']}.txt"),
                          "w", encoding="utf-8") as f:
                    f.write(prompt)
                core.append_manifest(sku_dir, {
                    "angle_id": angle["id"], "angle": angle["key"],
                    "file": os.path.basename(final_path), "attempt": attempt,
                    "cost_usd": round(cost, 4),
                    "upscale": self.settings["upscale"],
                    "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                })

                item["status"][idx] = 1
                item["done"] += 1
                finished += 1
                self.gallery.setdefault(item["sku"], {})[idx] = final
                self._refresh_tree(item)
                self._show_image(final, f"{item['sku']} · {angle['id']} ✓ đã lưu")
                self._log(f"[{item['sku']}] {angle['id']} xong", "ok")
                break

        self._finalize_sku(item)
        return finished

    # ---------- thao tác ----------
    def _add_files(self):
        files = filedialog.askopenfilenames(
            title="Chọn ảnh main",
            filetypes=[("Ảnh", "*.png *.jpg *.jpeg *.webp")])
        for path in files:
            sku = os.path.splitext(os.path.basename(path))[0]
            if any(it["sku"] == sku for it in self.items):
                self._log(f"Bỏ qua vì trùng SKU: {sku}", "warn")
                continue
            name = ""      # để trống: tool tự đọc từ ảnh, hoặc tick "Cho sửa tay"
            item = {"path": path, "sku": sku, "name": name, "png": None,
                    "status": [0] * 5, "done": 0,
                    "pro": {"name": "", "theme": "", "accent": ""}}
            self.items.append(item)
            self.tree.insert("", "end", iid=sku, values=(sku, name, "0/5"))
        if files:
            first = self.items[-1]["sku"] if self.items else None
            if first:
                self.tree.selection_set(first)
                self._log(f"Đã thêm {len(files)} ảnh main.")

    def _find(self, sku):
        return next((it for it in self.items if it["sku"] == sku), None)

    def _on_select(self, event=None):
        sel = self.tree.selection()
        if not sel:
            return
        item = self._find(sel[0])
        if not item:
            return
        self.current_item = item
        self.name_var.set(item["name"])
        self._load_pro_fields(item)
        # chuyển sang xem ảnh đầu tiên đã có của SKU này
        self.active_angle = next(
            (i for i in range(5) if i in self.gallery.get(item["sku"], {})), None)
        self._refresh_gallery(item)
        if self.active_angle is None:
            self.preview.configure(image="")
            self.empty_state.place(relx=0.5, rely=0.5, anchor="center")
            self.preview_sub.configure(text="chưa có ảnh")
        else:
            self._select_angle(self.active_angle)

    def _mark_generating(self, idx):
        """Đánh dấu tab đang gen (dot nhấp nháy màu accent)."""
        tab = self.chips[idx]
        tab.dot.configure(fg=ACCENT)

    def _name_changed(self, event=None):
        item = self.current_item
        if not item:
            return
        item["name"] = self.name_var.get().strip() or item["sku"]
        self.tree.set(item["sku"], "name", item["name"])

    def _remove_selected(self):
        for sku in self.tree.selection():
            self.tree.delete(sku)
            self.items = [it for it in self.items if it["sku"] != sku]

    def _regen_selected(self):
        """Gen lại từ đầu cho ảnh đang chọn: dời ảnh cũ vào _old_<time>/,
        đưa trạng thái về 0/5 để lần Bắt đầu tới gen lại đủ 5 góc."""
        if self.running:
            messagebox.showwarning("Đang chạy", "Bấm ■ Dừng rồi hãy làm lại.")
            return
        sel = list(self.tree.selection())
        if not sel:
            messagebox.showwarning("Chưa chọn ảnh",
                                   "Chọn 1 (hoặc nhiều) ảnh main trong danh "
                                   "sách rồi bấm Gen lại từ đầu.")
            return
        if not messagebox.askyesno(
                "Gen lại từ đầu",
                f"Gen lại 5 ảnh cho {len(sel)} ảnh main?\n\n"
                "Ảnh cũ trong thư mục output sẽ được dời vào "
                "_old_<thời gian>/ (không mất), rồi tool gen lại từ góc 01."):
            return

        ts = time.strftime("%Y%m%d_%H%M%S")
        moved = 0
        for sku in sel:
            item = self._find(sku)
            if not item:
                continue
            sku_dir = os.path.join(self.settings["out_dir"], sku)
            if os.path.isdir(sku_dir):
                old_dir = os.path.join(sku_dir, f"_old_{ts}")
                for name in os.listdir(sku_dir):
                    p = os.path.join(sku_dir, name)
                    if not os.path.isfile(p) or not name.lower().endswith(".png"):
                        continue
                    # 1.png là ảnh main upscale từ đúng file gốc — gen lại
                    # 5 góc không đổi ảnh main nên giữ nguyên, khỏi dời đi
                    # rồi phải tự tạo lại.
                    if name == core.MAIN_FILE:
                        continue
                    os.makedirs(old_dir, exist_ok=True)
                    try:
                        shutil.move(p, os.path.join(old_dir, name))
                        moved += 1
                    except OSError as exc:  # noqa: BLE001
                        self._log(f"[{sku}] không dời được {name}: {exc}", "warn")
            item["status"] = [0] * 5
            item["done"] = 0
            self.gallery.pop(sku, None)
            self.tree.set(sku, "done", "0/5")
            self._log(f"[{sku}] đã đặt lại 0/5 — lần chạy tới gen lại từ đầu")

        if self.current_item and self.current_item["sku"] in sel:
            self.active_angle = None
            self._refresh_gallery(self.current_item)
            self.preview.configure(image="")
            self.preview_sub.configure(text="chưa có ảnh")
            self.empty_state.place(relx=0.5, rely=0.5, anchor="center")
            self._paint_tabs()
        self._log(f"Đã dời {moved} ảnh cũ vào _old_{ts}/. Bấm ▶ Bắt đầu để gen lại.",
                  "ok")

    def _regen_angle(self):
        """Gen lại đúng góc đang xem của SKU đang chọn (dời ảnh cũ vào _old_)."""
        if self.running:
            messagebox.showwarning("Đang chạy", "Bấm ■ Dừng rồi hãy gen lại.")
            return
        item = self.current_item
        if not item:
            messagebox.showwarning("Chưa chọn ảnh",
                                   "Chọn 1 ảnh main trong danh sách trước.")
            return
        if self.active_angle is None and not self.gallery.get(item["sku"]):
            messagebox.showwarning(
                "Chưa có ảnh", "Ảnh main này chưa gen ảnh nào.\nBấm ▶ Bắt đầu.")
            return
        idx = self.active_angle if self.active_angle is not None else 0
        angle = prompts.ANGLES[idx]
        if not messagebox.askyesno(
                "Gen lại ảnh này",
                f"Gen lại {angle['id']} {angle['label']} cho {item['sku']}?\n\n"
                "Ảnh cũ của góc này được dời vào _old_<thời gian>/ (không mất)."):
            return

        ts = time.strftime("%Y%m%d_%H%M%S")
        sku_dir = os.path.join(self.settings["out_dir"], item["sku"])
        if os.path.isdir(sku_dir):
            old_dir = os.path.join(sku_dir, f"_old_{ts}")
            target = core.angle_file(idx)
            for name in os.listdir(sku_dir):
                if name != target or not name.endswith(".png"):
                    continue
                os.makedirs(old_dir, exist_ok=True)
                try:
                    shutil.move(os.path.join(sku_dir, name),
                                os.path.join(old_dir, name))
                except OSError as exc:  # noqa: BLE001
                    self._log(f"[{item['sku']}] không dời được {name}: {exc}",
                              "warn")
        if item["status"][idx] == 1:
            item["status"][idx] = 0
            item["done"] = max(0, item["done"] - 1)
        self.gallery.get(item["sku"], {}).pop(idx, None)
        self._refresh_tree(item)
        self._log(f"[{item['sku']}] gen lại {angle['id']} {angle['label']} "
                  f"(ảnh cũ dời vào _old_{ts}/)")

        self.running = True
        self.stopping = False
        self.btn_start.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        if self.pro_mode:
            pro = item.get("pro") or {}
            prefill = (pro.get("name", "").strip(),
                       pro.get("theme", "").strip(),
                       pro.get("accent", "").strip())

            def run_pro():
                try:
                    got = self._pro_auto_run(item, prefill, (0, 1), only=[idx])
                    self._log(f"[Pro] {angle['id']} hoàn tất "
                              f"({got} ảnh mới)", "ok")
                finally:
                    self._pro_done()
                    self._set_status("sẵn sàng")
            threading.Thread(target=run_pro, daemon=True).start()
        else:
            self.repair_text = ""

            def run_auto():
                try:
                    got = self._run_sku(item, only=[idx])
                    self._log(f"[{item['sku']}] {angle['id']} hoàn tất "
                              f"({got} ảnh mới)", "ok")
                finally:
                    self.running = False
                    self.post(lambda: self.btn_start.configure(state="normal"))
                    self.post(lambda: self.btn_stop.configure(state="disabled"))
                    self._set_status("sẵn sàng")
            threading.Thread(target=run_auto, daemon=True).start()

    def _reselect_files(self):
        """Xoá danh sách hiện tại rồi chọn lại ảnh main từ đầu."""
        if self.running:
            messagebox.showwarning("Đang chạy", "Bấm ■ Dừng rồi hãy chọn lại.")
            return
        if self.items and not messagebox.askyesno(
                "Chọn lại ảnh main",
                "Bỏ toàn bộ danh sách hiện tại và chọn lại ảnh main?\n\n"
                "Ảnh đã gen trong thư mục output vẫn được giữ nguyên."):
            return
        for it in list(self.items):
            self.tree.delete(it["sku"])
        self.items = []
        self.gallery = {}
        self.current_item = None
        self.active_angle = None
        self.name_var.set("")
        for key in ("pro_name", "pro_theme", "pro_accent"):
            getattr(self, key + "_var").set("")
        self.preview.configure(image="")
        self.preview_sub.configure(text="chưa có ảnh")
        self.empty_state.place(relx=0.5, rely=0.5, anchor="center")
        self._paint_tabs()
        self._log("Đã xoá danh sách — chọn lại ảnh main.")
        self._add_files()

    def _paint_chips(self, item):
        """Tương thích ngược — giờ hiển thị qua _paint_tabs/gallery."""
        self._refresh_gallery(item)

    # ---------- cài đặt ----------
    # ---------- upscale ảnh ----------
    def _open_upscale(self):
        dlg = tk.Toplevel(self)
        dlg.title("Upscale ảnh")
        dlg.configure(bg=PANEL)
        dlg.transient(self)
        dlg.grab_set()
        dlg.resizable(False, False)

        tk.Label(dlg, text="UPSCALE ẢNH", bg=PANEL, fg=ACCENT,
                 font=(FONT, 10, "bold")).grid(row=0, column=0, columnspan=3,
                                               sticky="w", padx=18, pady=(18, 4))
        tk.Label(dlg, text="Tăng độ phân giải ảnh PNG (Pillow LANCZOS, miễn phí, "
                           "không gọi API).",
                 bg=PANEL, fg=MUTED, font=(FONT, 9), wraplength=430,
                 justify="left").grid(row=1, column=0, columnspan=3, sticky="w",
                                      padx=18, pady=(0, 12))

        path_var = tk.StringVar(value="")
        path_entry = self._field(dlg, width=42)
        path_entry.configure(textvariable=path_var, state="readonly")
        path_entry.grid(row=2, column=0, columnspan=2, sticky="ew", padx=18, pady=6)

        def pick_file():
            f = filedialog.askopenfilename(
                title="Chọn 1 ảnh để upscale",
                filetypes=[("PNG", "*.png"), ("Ảnh", "*.jpg *.jpeg *.webp")])
            if f:
                path_var.set(f)
        def pick_dir():
            d = filedialog.askdirectory(title="Chọn cả thư mục (upscale mọi PNG)")
            if d:
                path_var.set(d)

        btns = tk.Frame(dlg, bg=PANEL)
        btns.grid(row=3, column=0, columnspan=3, sticky="w", padx=18, pady=(0, 8))
        self._btn(btns, "Chọn 1 ảnh", pick_file).pack(side="left")
        self._btn(btns, "Chọn thư mục", pick_dir).pack(side="left", padx=8)

        target = ttk.Combobox(dlg, state="readonly", width=12,
                              values=["1024", "2048", "3000", "4096"])
        target.set(str(self.settings.get("upscale", 2048)))
        tk.Label(dlg, text="Kích thước đích", bg=PANEL, fg=MUTED,
                 font=(FONT, 9)).grid(row=4, column=0, sticky="w", padx=18, pady=6)
        target.grid(row=4, column=1, sticky="w", padx=6, pady=6)

        info = tk.Label(dlg, text="", bg=PANEL, fg=MUTED, font=(FONT, 9),
                        wraplength=430, justify="left")
        info.grid(row=5, column=0, columnspan=3, sticky="w", padx=18, pady=6)

        prog = ttk.Progressbar(dlg, style="Studio.Horizontal.TProgressbar",
                               mode="determinate", length=280)
        prog.grid(row=6, column=0, columnspan=3, sticky="ew", padx=18, pady=(0, 8))

        def worker(files, tgt):
            ok = fail = 0
            for n, path in enumerate(files, 1):
                try:
                    with Image.open(path) as im:
                        im = im.convert("RGB")
                        if max(im.size) >= tgt:
                            info.after(0, lambda p=path: info.configure(
                                text=f"Bỏ qua {os.path.basename(p)} — đã đủ lớn"))
                        else:
                            im = im.resize((tgt, tgt), Image.LANCZOS)
                            out = os.path.splitext(path)[0] + f"_{tgt}px.png"
                            im.save(out, format="PNG")
                            ok += 1
                            info.after(0, lambda p=path, o=out: info.configure(
                                text=f"Đã lưu {os.path.basename(o)}"))
                except Exception as exc:  # noqa: BLE001
                    fail += 1
                    info.after(0, lambda e=exc: info.configure(
                        text=f"Lỗi: {e}"))
                prog.after(0, lambda n=n, t=len(files): prog.configure(
                    maximum=t, value=n))
            msg = f"Xong: {ok} ảnh đã upscale, {fail} lỗi."
            info.after(0, lambda: info.configure(text=msg))
            self._log(msg, "ok" if not fail else "warn")

        def run():
            raw = path_var.get()
            if not raw:
                messagebox.showwarning("Chưa chọn", "Chọn ảnh hoặc thư mục trước.",
                                       parent=dlg)
                return
            tgt = int(target.get())
            if os.path.isdir(raw):
                files = [os.path.join(raw, f) for f in os.listdir(raw)
                         if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))]
            else:
                files = [raw]
            if not files:
                messagebox.showinfo("Trống", "Không tìm thấy ảnh nào.", parent=dlg)
                return
            threading.Thread(target=worker, args=(files, tgt), daemon=True).start()

        bar = tk.Frame(dlg, bg=PANEL)
        bar.grid(row=7, column=0, columnspan=3, sticky="ew", padx=18, pady=(0, 18))
        self._btn(bar, "Upscale ngay", run, primary=True).pack(side="right")
        self._btn(bar, "Đóng", dlg.destroy).pack(side="right", padx=8)

    def _open_settings(self):
        dlg = tk.Toplevel(self)
        dlg.title("Cài đặt API")
        dlg.configure(bg=PANEL)
        dlg.transient(self)
        dlg.grab_set()
        dlg.resizable(False, False)

        tk.Label(dlg, text="CÀI ĐẶT API", bg=PANEL, fg=ACCENT,
                 font=(FONT, 10, "bold")).grid(row=0, column=0, columnspan=3,
                                               sticky="w", padx=20, pady=(18, 10))

        def row(r, label, widget):
            tk.Label(dlg, text=label, bg=PANEL, fg=MUTED,
                     font=(FONT, 9)).grid(row=r + 1, column=0, sticky="w",
                                          padx=20, pady=7)
            widget.grid(row=r + 1, column=1, columnspan=2, sticky="ew",
                        padx=(0, 20), pady=7)
            return widget

        provider = ttk.Combobox(dlg, state="readonly",
                                values=["openai", "gemini", "thirdparty", "fal"],
                                width=30)
        provider.set(self.settings["provider"])
        row(0, "Nhà cung cấp", provider)

        model = ttk.Combobox(dlg, width=30,
                             values=MODELS.get(provider.get(), []))
        model.set(self.settings["model"] or MODELS.get(provider.get(), [""])[0])
        row(1, "Model", model)

        def on_provider(event=None):
            key = provider.get()
            values = MODELS.get(key, [])
            model["values"] = values
            model.set(values[0] if values else "")
            rvals = FAL_READ_MODELS if key == "fal" else READ_MODELS
            read_model["values"] = rvals
            if read_model.get() not in rvals:
                read_model.set(rvals[0])
        provider.bind("<<ComboboxSelected>>", on_provider)

        key = self._field(dlg, width=44, show="*")
        key.insert(0, self.settings.get("api_key", ""))
        row(2, "API key", key)


        quality = ttk.Combobox(dlg, state="readonly",
                               values=["high", "medium", "low", "xhigh", "max"],
                               width=30)
        quality.set(self.settings["quality"])
        row(3, "Quality", quality)

        upscale = ttk.Combobox(dlg, state="readonly", width=30,
                               values=["1024", "2048", "3000", "4096"])
        upscale.set(str(self.settings["upscale"]))
        row(4, "Upscale (px)", upscale)

        outwrap = tk.Frame(dlg, bg=PANEL)
        tk.Label(dlg, text="Thư mục lưu", bg=PANEL, fg=MUTED,
                 font=(FONT, 9)).grid(row=6, column=0, sticky="w", padx=20, pady=7)
        outwrap.grid(row=6, column=1, columnspan=2, sticky="ew", padx=(0, 20), pady=7)
        out = self._field(outwrap, width=34)
        out.insert(0, self.settings["out_dir"])
        out.pack(side="left", fill="x", expand=True, ipady=4)
        self._btn(outwrap, "…", lambda: self._pick_dir(out), width=2).pack(
            side="left", padx=(8, 0))

        tp_base = self._field(dlg, width=44)
        tp_base.insert(0, self.settings.get("tp_base_url") or api.DEFAULT_TP_BASE)
        row(7, "Base URL bên thứ 3", tp_base)

        gem_base = self._field(dlg, width=44)
        gem_base.insert(0, self.settings.get("gem_base_url") or "")
        row(8, "Base URL Gemini (trống = Google)", gem_base)

        tp_mode = ttk.Combobox(dlg, state="readonly", width=30,
                               values=["auto", "edits", "chat", "generations"])
        tp_mode.set(self.settings.get("tp_mode") or "auto")
        row(9, "Kiểu gọi bên thứ 3", tp_mode)

        read_model = ttk.Combobox(dlg, width=30,
                                  values=(FAL_READ_MODELS
                                          if provider.get() == "fal"
                                          else READ_MODELS))
        cur_read = self.settings.get("read_model") or ""
        if not cur_read:
            cur_read = (FAL_READ_MODELS[0] if provider.get() == "fal"
                        else READ_MODELS[0])
        read_model.set(cur_read)
        row(10, "Model đọc ảnh (Pro)", read_model)

        conc = ttk.Combobox(dlg, state="readonly", width=30,
                            values=["1", "2", "3", "4", "5"])
        conc.set(str(self.settings.get("pro_concurrency", 3)))
        row(11, "Số request song song (Pro)", conc)

        send_ref = tk.BooleanVar(value=bool(self.settings.get("tp_send_ref")))
        tk.Checkbutton(dlg, text="Gửi kèm ảnh main cả khi fallback sang generations "
                                 "(edits/chat luôn gửi)",
                       variable=send_ref, bg=PANEL, fg=MUTED,
                       activebackground=PANEL, activeforeground=TEXT,
                       selectcolor=PANEL2, font=(FONT, 9), justify="left",
                       anchor="w", highlightthickness=0, bd=0).grid(
            row=11, column=0, columnspan=3, sticky="w", padx=20, pady=(2, 2))

        tk.Label(dlg, text="edits / auto / chat: ảnh main luôn được gửi kèm.\n"
                           "generations: chỉ gửi ảnh nếu tick ô trên.",
                 bg=PANEL, fg="#6B7280", font=(FONT, 8), justify="left").grid(
            row=12, column=0, columnspan=3, sticky="w", padx=20, pady=(0, 10))

        bar = tk.Frame(dlg, bg=PANEL)
        bar.grid(row=13, column=0, columnspan=3, sticky="ew", padx=20, pady=(0, 18))
        self._btn(bar, "Kiểm tra API", lambda: self._probe_api(
            {"provider": provider.get(), "api_key": key.get().strip(),
             "tp_base_url": tp_base.get().strip(),
             "gem_base_url": gem_base.get().strip()}, tp_mode, dlg)).pack(side="left")

        self._btn(bar, "⟳  Lấy model từ API key", lambda: self._fetch_models(
            provider, key, tp_base, gem_base, model, read_model, dlg)).pack(
                side="left", padx=8)

        def save():
            self.settings.update({
                "provider": provider.get(), "model": model.get().strip(),
                "api_key": key.get().strip(), "quality": quality.get(),
                "upscale": int(upscale.get()), "out_dir": out.get().strip(),
                "tp_base_url": tp_base.get().strip(),
                "tp_mode": tp_mode.get(), "tp_send_ref": send_ref.get(),
                "gem_base_url": gem_base.get().strip(),
                "read_model": read_model.get().strip(),
                "pro_concurrency": int(conc.get()),
            })
            self._save_settings()
            self._log(f"Đã lưu cài đặt: {provider.get()} / {model.get().strip()}", "ok")
            dlg.destroy()

        self._btn(bar, "Lưu", save, primary=True).pack(side="right")
        self._btn(bar, "Huỷ", dlg.destroy).pack(side="right", padx=8)
        self._btn(bar, "⬆  Kiểm tra cập nhật",
                  lambda: self._check_update(manual=True)).pack(side="left",
                                                               padx=(0, 8))
        tk.Label(bar, text=f"v{updater.APP_VERSION}", bg=PANEL, fg=DIM,
                 font=(FONT, 8)).pack(side="left")

    # ---------- chế độ Pro ----------
    def _pro_pick_ref(self, idx):
        """Chọn hoặc đổi ảnh mẫu bố cục cho 1 góc."""
        path = filedialog.askopenfilename(
            title=f"Ảnh mẫu bố cục cho ảnh {idx + 1}",
            filetypes=[("Ảnh", "*.png *.jpg *.jpeg *.webp")])
        if not path:
            return
        self.pro_refs[idx] = path
        lbl = self.pro_ref_labels[idx]
        try:
            with Image.open(path) as im:
                im = im.convert("RGB")
                im.thumbnail((52, 30), Image.LANCZOS)
                photo = ImageTk.PhotoImage(im)
            self.big.append(photo)
            lbl.configure(image=photo, text="", height=1, fg=OK)
        except Exception:  # noqa: BLE001
            lbl.configure(image="", text="✓", fg=OK)
        self._log(f"[Pro] ảnh mẫu {idx + 1}: {os.path.basename(path)}")

    def _pro_clear_ref(self, idx):
        """Xoá ảnh mẫu của 1 góc (bấm ✕ hoặc chuột phải)."""
        if idx not in self.pro_refs:
            return
        self.pro_refs.pop(idx, None)
        lbl = self.pro_ref_labels[idx]
        lbl.configure(image="", text="+", fg=DIM)
        self._log(f"[Pro] đã xoá ảnh mẫu {idx + 1}")

    def _pro_clear_all_refs(self):
        for idx in list(self.pro_refs):
            self._pro_clear_ref(idx)
        self.pro_refs.clear()

    def _pro_generate(self):
        """Bấm Bắt đầu ở chế độ Pro: chạy cho TẤT CẢ ảnh main trong danh sách.
        Mỗi ảnh tự đọc Tên / Chủ đề / Màu nhấn riêng (hoặc dùng giá trị đã điền)."""
        if not self.items:
            messagebox.showwarning("Chưa có ảnh", "Thêm ít nhất 1 ảnh main.")
            return
        if not self.settings.get("api_key"):
            messagebox.showwarning("Thiếu key", "Bấm ⚙ Cài đặt để nhập API key.")
            return

        # chỉ chạy ảnh còn thiếu; ảnh đã đủ 5 thì bỏ qua
        batch = []
        for it in self.items:
            if it["done"] >= 5 and all(s == 1 for s in it["status"]):
                continue
            pro = it.get("pro") or {}
            batch.append((it, (pro.get("name", "").strip(),
                               pro.get("theme", "").strip(),
                               pro.get("accent", "").strip())))
        if not batch:
            messagebox.showinfo("Đã xong", "Tất cả ảnh main đã đủ 5 ảnh.")
            return

        self.running = True
        self.stopping = False
        self.btn_start.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self._log(f"[Pro] bắt đầu {len(batch)} ảnh main × 5 góc = "
                  f"{len(batch) * 5} ảnh", "ok")
        threading.Thread(target=self._pro_batch, args=(batch,),
                         daemon=True).start()

    def _pro_batch(self, batch):
        """Chạy lần lượt từng ảnh main; mỗi ảnh tự đọc thông tin riêng."""
        total = len(batch) * 5
        done = 0
        try:
            for n, (item, prefill) in enumerate(batch, 1):
                if self.stopping:
                    break
                self._log(f"[Pro] ({n}/{len(batch)}) ảnh main {item['sku']}")
                got = self._pro_auto_run(item, prefill, (done, total))
                done += got
                self._set_progress(done, total)
        finally:
            self._set_status("sẵn sàng")
            self._log(f"[Pro] kết thúc run · {done}/{total} ảnh", "ok")
            self._pro_done()

    def _pro_auto_run(self, item, prefill=("", "", ""), prog=(0, 5), only=None):
        """Đọc Tên/Chủ đề/Màu nhấn từ ảnh main rồi gen. 3 ô để trống =
        hoàn toàn tự động; đã điền sẵn thì dùng giá trị đó, bỏ qua bước đọc.
        Trả về số ảnh đã tạo xong cho ảnh main này."""
        name, theme, accent = prefill

        if name and theme and accent:
            self._log(f"[Pro] dùng thông tin đã điền: {name} · {theme} · "
                      f"{accent}")
        else:
            self._set_status("đang đọc thông tin từ ảnh main…")
            self._log("[Pro] tự đọc Tên / Chủ đề / Màu nhấn từ ảnh main…")
            try:
                png = item["png"] or core.load_main_image(item["path"])
                item["png"] = png
                raw = api.read_image(png, pro_prompts.READ_PROMPT, self.settings)
                data, err = pro_prompts.parse_read_json(raw)
            except api.ApiError as exc:
                data, err = None, str(exc)

            if data:
                name, theme, accent = (data["name"], data["theme"],
                                       data["accent"])

                def apply():
                    # lưu kết quả đọc vào đúng ảnh này (không ghi settings)
                    item.setdefault("pro", {}).update(
                        {"name": name, "theme": theme, "accent": accent})
                    item["name"] = name
                    self.tree.set(item["sku"], "name", name)
                    if self.current_item is item:
                        self.pro_name_var.set(name)
                        self.pro_theme_var.set(theme)
                        self.pro_accent_var.set(accent)
                        self.name_var.set(name)
                self.post(apply)
                self._log(f"[Pro] đọc được: {name} · {theme} · {accent}", "ok")
            else:
                self._log(f"[Pro] không đọc được ảnh: {err}", "warn")
                if "no longer available" in err or "NOT_FOUND" in err:
                    self._log("[Pro] model đọc ảnh đã bị Google khoá. Vào Cài "
                              "đặt bấm “⟳ Lấy model từ API key” rồi chọn model "
                              "chữ mới nhất (vd gemini-flash-latest).", "warn")
                if not (name and theme and accent):
                    def unlock_ask():
                        self.edit_var.set(True)
                        self._apply_edit_lock()
                        messagebox.showwarning(
                            "Không đọc được thông tin",
                            f"{err}\n\nĐã mở khoá các ô — nhập tay Tên / Chủ đề "
                            "/ Màu nhấn rồi bấm Bắt đầu lại.")
                    self.post(unlock_ask)
                    self.post(lambda: self._set_status("sẵn sàng"))
                    self._log("[Pro] cần nhập tay 3 ô rồi chạy lại.", "err")
                    return 0
                self._log("[Pro] dùng giá trị đang có trong 3 ô.", "warn")

        if self.stopping:
            return 0
        return self._pro_pipeline(item, name, theme, accent, prog=prog, only=only)

    def _pro_pipeline(self, item, name, theme, accent, prog=(0, 5), only=None):
        """Sinh 5 ảnh Pro song song có giới hạn, mỗi ảnh độc lập.
        prog = (base, total) cho thanh tiến trình của cả lô.
        only=[idx] -> chỉ gen góc đó (dùng cho nút Gen lại ảnh này).
        Trả về số ảnh tạo xong trong lần này."""
        try:
            png = item["png"] or core.load_main_image(item["path"])
            item["png"] = png
        except Exception as exc:  # noqa: BLE001
            self._log(f"[Pro] không đọc được ảnh main: {exc}", "err")
            return 0

        sku_dir = os.path.join(self.settings["out_dir"], item["sku"])
        prompts_dir = os.path.join(self.settings["out_dir"], "prompts_used")
        os.makedirs(prompts_dir, exist_ok=True)
        self._save_main_upscaled(item)   # 00_main.png nằm chung thư mục SKU
        done_count = [0]

        def one(idx, angle):
            if self.stopping:
                return
            # gen lại 1 góc chỉ định: luôn gen dù đã có ảnh
            if only is None:
                # bỏ qua góc đã có ảnh thành công (không gen lại tốn tiền)
                if item["status"][idx] == 1:
                    return
            elif idx not in only:
                return
            ref_path = self.pro_refs.get(idx)
            has_ref = bool(ref_path)
            prompt, err = pro_prompts.build_pro_prompt(
                angle, name, theme, accent, has_ref=has_ref)
            if err:
                self._log(f"[Pro] {angle['id']} lỗi prompt: {err}", "err")
                item["status"][idx] = 2
                self._refresh_tree(item)
                return

            images = [png]
            if has_ref:
                try:
                    images.append(core.load_main_image(ref_path))
                except Exception as exc:  # noqa: BLE001
                    self._log(f"[Pro] ảnh mẫu {angle['id']} lỗi: {exc}", "warn")

            self._set_status(f"{item['sku']} · Pro {angle['id']} {angle['label']}…")
            self.post(lambda i=idx: self._mark_generating(i))
            try:
                raw, _text = api.edit_multi(images, prompt, self.settings)
            except api.ApiError as exc:
                msg = str(exc)
                item["status"][idx] = 2
                self._refresh_tree(item)
                if "HẾT QUOTA" in msg:
                    # 5 luồng cùng dính 429 -> chỉ báo 1 lần rồi dừng cả lô.
                    with self._quota_lock:
                        first = not self._quota_reported
                        self._quota_reported = True
                    self.stopping = True
                    if first:
                        self._log(f"[Pro] {angle['id']}: {msg}", "err")
                        self._log("Đã dừng run — key hiện tại không có hạn mức "
                                  "cho model tạo ảnh.", "warn")
                    return
                self._log(f"[Pro] {angle['id']} lỗi: {msg[:250]}", "err")
                if "safety" in msg.lower() or "blocked" in msg.lower():
                    self._log("[Pro] ảnh có trẻ em dễ bị chặn — thử lại "
                              "hoặc đổi prompt.", "warn")
                return
            if raw is None:
                self._log(f"[Pro] {angle['id']}: model chỉ trả chữ, không có ảnh",
                          "err")
                item["status"][idx] = 2
                self._refresh_tree(item)
                return

            final = core.upscale(raw, self.settings["upscale"])
            path = core.save_png(final, os.path.join(
                sku_dir, core.angle_file(idx)))
            with open(os.path.join(prompts_dir,
                                   f"{item['sku']}_{angle['id']}_pro.txt"),
                      "w", encoding="utf-8") as f:
                f.write(prompt)

            self.gallery.setdefault(item["sku"], {})[idx] = final
            item["status"][idx] = 1
            item["done"] += 1
            done_count[0] += 1
            self._refresh_tree(item)
            self._show_image(final, f"{item['sku']} · Pro {angle['id']} "
                                    f"{angle['label']} ✓")
            self._log(f"[Pro] {angle['id']} xong → {os.path.basename(path)}", "ok")
            self._set_progress(min(prog[0] + done_count[0], prog[1]), prog[1])

        try:
            limit = max(1, min(int(self.settings.get("pro_concurrency", 3)), 5))
        except (TypeError, ValueError):
            limit = 3

        threads = []
        for idx, angle in enumerate(pro_prompts.PRO_ANGLES):
            if self.stopping:
                break
            t = threading.Thread(target=one, args=(idx, angle), daemon=True)
            t.start()
            threads.append(t)
            if len(threads) >= limit:
                for th in threads:
                    th.join()
                threads = []
        for th in threads:
            th.join()

        core.append_manifest(sku_dir, {
            "mode": "pro", "name": name, "theme": theme, "accent": accent,
            "model": self.settings["model"], "done": done_count[0],
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        })
        self._finalize_sku(item)
        self._log(f"[Pro] {item['sku']} xong {done_count[0]}/5 ảnh", "ok")
        return done_count[0]

    def _pro_done(self):
        self.running = False
        self.post(lambda: self.btn_start.configure(state="normal"))
        self.post(lambda: self.btn_stop.configure(state="disabled"))

    def _fetch_models(self, provider, key, tp_base, gem_base, model_combo,
                      read_combo, dlg):
        """Lấy danh sách model thật từ API key, điền vào 2 combobox."""
        if not key.get().strip():
            messagebox.showwarning("Thiếu key", "Nhập API key trước.", parent=dlg)
            return
        conf = {"provider": provider.get(), "api_key": key.get().strip(),
                "tp_base_url": tp_base.get().strip(),
                "gem_base_url": gem_base.get().strip()}

        def work():
            try:
                images, texts = api.list_models(conf)
            except api.ApiError as exc:
                self._log(f"Lấy model lỗi: {exc}", "err")
                self.post(lambda: messagebox.showwarning(
                    "Không lấy được model", str(exc)[:400], parent=dlg))
                return

            def apply():
                if images:
                    model_combo["values"] = images
                    if model_combo.get() not in images:
                        model_combo.set(images[0])
                if texts:
                    read_combo["values"] = texts
                    current = read_combo.get()
                    old = list(READ_MODELS)
                    if current in old or current not in texts:
                        read_combo.set(texts[0])
                self._log(f"Lấy được {len(images)} model ảnh và "
                          f"{len(texts)} model chữ từ API.", "ok")
                demo = ", ".join(images[:5]) or "(không có)"
                messagebox.showinfo(
                    "Đã lấy danh sách model",
                    f"{len(images)} model tạo ảnh:\n{demo}\n\n"
                    f"{len(texts)} model chữ (dùng cho đọc ảnh ở chế độ Pro).",
                    parent=dlg)
            self.post(apply)

        threading.Thread(target=work, daemon=True).start()

    def _pick_dir(self, entry):
        chosen = filedialog.askdirectory(initialdir=entry.get() or BASE)
        if chosen:
            entry.delete(0, "end")
            entry.insert(0, chosen)

    def _probe_api(self, conf, mode_combo, dlg):
        """Dò relay trong thread riêng rồi báo kết quả vào nhật ký."""
        if not conf.get("api_key"):
            messagebox.showwarning("Thiếu key", "Nhập API key trước khi kiểm tra.")
            return

        def work():
            result = api.probe(conf)
            lines = [f"{path} → {code}" for path, code in result.items()]
            if conf.get("provider") == "fal":
                code = result.get("api.fal.ai/v1/models")
                if code == 200:
                    lines.append("KẾT LUẬN: key fal HỢP LỆ. Model mặc định "
                                 "blackforestlabs/flux-3.1/fast/edit-image "
                                 "(ảnh 1:1, tính phí theo Upscale: 1k/2k/4k).")
                elif code in (401, 403):
                    lines.append("KẾT LUẬN: key fal bị từ chối (401/403). "
                                 "Kiểm tra lại key ở fal.ai/dashboard → Keys.")
                else:
                    lines.append(f"KẾT LUẬN: không kết nối được fal (mã {code}). "
                                 "Kiểm tra mạng rồi thử lại.")
                ok = code == 200
            elif conf.get("provider") == "gemini":
                code = result.get("/v1beta/models")
                if code == 200:
                    lines.append("KẾT LUẬN: key Gemini HỢP LỆ, endpoint trả lời bình "
                                 "thường. Chọn model gemini-2.5-flash-image để chạy.")
                elif code in (401, 403):
                    lines.append("KẾT LUẬN: key bị từ chối (401/403). Kiểm tra lại key, "
                                 "hoặc xoá Base URL Gemini nếu đang trỏ về relay.")
                else:
                    lines.append(f"KẾT LUẬN: không kết nối được endpoint (mã {code}). "
                                 "Kiểm tra mạng hoặc Base URL Gemini.")
                ok = code == 200
            else:
                edits_ok = api.supports_edits(result)
                if edits_ok:
                    lines.append("KẾT LUẬN: relay CÓ hỗ trợ edits → giữ được sản phẩm gốc.")
                else:
                    lines.append("KẾT LUẬN: relay KHÔNG có /v1/images/edits → chỉ gen bằng "
                                 "prompt, hoặc dùng kiểu gọi chat/gemini.")
                ok = edits_ok
            for line in lines:
                self._log(line, "ok" if ok and "KẾT LUẬN" in line else "warn")
            self.post(lambda: messagebox.showinfo("Kết quả kiểm tra",
                                                     "\n".join(lines)))

        threading.Thread(target=work, daemon=True).start()

    def _build_footer(self):
        foot = tk.Frame(self, bg=PANEL, height=50)
        foot.pack(fill="x", side="bottom")
        foot.pack_propagate(False)
        tk.Frame(self, bg=LINE_SOFT, height=1).pack(fill="x", side="bottom")

        style = ttk.Style(self)
        style.configure("Studio.TFrame", background=PANEL)
        # scrollbar tối cho mọi widget dùng style mặc định
        style.configure("TScrollbar", troughcolor=PANEL, background="#39405A",
                        bordercolor=PANEL, arrowcolor=MUTED, borderwidth=0,
                        darkcolor="#39405A", lightcolor="#39405A", arrowsize=12)
        style.map("TScrollbar", background=[("active", "#4B5468")],
                  arrowcolor=[("active", TEXT)])

        # thanh tiến trình bo góc, tự vẽ
        self.progress = _RoundedProgress(foot)
        self.progress.pack(side="left", fill="x", expand=True, padx=(20, 16))
        self._progress_max = 1
        self._progress_val = 0

        self.status_label = tk.Label(foot, text="sẵn sàng", bg=PANEL, fg=MUTED,
                                     font=(FONT, 9))
        self.status_label.pack(side="left", padx=(0, 16))

        self.cost_label = tk.Label(foot, text="$0.000", bg=PANEL, fg=ACCENT,
                                   font=("Consolas", 10, "bold"))
        self.cost_label.pack(side="right", padx=(0, 20))
        tk.Label(foot, text="chi phí ước tính", bg=PANEL, fg=MUTED,
                 font=(FONT, 9)).pack(side="right")

        # combobox style dùng chung
        style.configure("TCombobox", fieldbackground=PANEL2, background=PANEL2,
                        foreground=TEXT, arrowcolor=MUTED, bordercolor=LINE,
                        borderwidth=1, lightcolor=PANEL2, darkcolor=PANEL2)
        style.map("TCombobox", fieldbackground=[("readonly", PANEL2)],
                  foreground=[("readonly", TEXT)])


class _RoundedProgress(tk.Canvas):
    """Thanh tiến trình bo góc mảnh, tông accent."""

    def __init__(self, parent, height=8):
        super().__init__(parent, bg=PANEL, highlightthickness=0, bd=0,
                         height=height, width=40)
        self.h = height
        self.max = 1
        self.val = 0
        self.bind("<Configure>", lambda e: self._draw())

    def configure(self, **kw):
        if "maximum" in kw:
            self.max = max(int(kw.pop("maximum")), 1)
        if "value" in kw:
            self.val = kw.pop("value") or 0
        if kw:
            super().configure(**kw)
        self._draw()

    def _draw(self):
        w = self.winfo_width()
        if w < 4:
            return
        y1, y2 = 1, self.h - 1
        self.delete("all")
        ui_kit.round_rect(self, 1, y1, w - 1, y2, (y2 - y1) / 2,
                          fill=PANEL2, outline="")
        frac = max(0.0, min(self.val / self.max, 1.0))
        if frac > 0:
            end = max(1 + frac * (w - 2), 6)
            ui_kit.round_rect(self, 1, y1, end, y2, (y2 - y1) / 2,
                              fill=ACCENT, outline="")

if __name__ == "__main__":
    App().mainloop()

