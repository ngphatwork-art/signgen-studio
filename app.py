# -*- coding: utf-8 -*-
"""SignGen Studio - GUI gen 5 ảnh listing từ 1 ảnh main (OpenAI / Gemini / relay)."""
import json
import os
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import ImageTk

import api
import core
import prompts

import sys

BASE = (os.path.dirname(sys.executable) if getattr(sys, "frozen", False)
        else os.path.dirname(os.path.abspath(__file__)))
SETTINGS_FILE = os.path.join(BASE, "settings.json")

BG = "#0d1017"
PANEL = "#151a24"
PANEL2 = "#1c2331"
LINE = "#28313f"
TEXT = "#e8ecf4"
MUTED = "#8894a8"
ACCENT = "#6d8dff"
ACCENT_DK = "#4f6cd6"
OK = "#3ecf8e"
WARN = "#f0b429"
ERR = "#ff6b6b"
FONT = "Segoe UI"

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
}

MODELS = {
    "openai": ["gpt-image-2.6-sunburst", "gpt-image-2.6-flare",
               "gpt-image-2.5-sunburst", "gpt-image-2.5-flare", "gpt-image-1"],
    # Google chính thức (không có "/" trong tên)
    "gemini": ["gemini-2.5-flash-image", "gemini-3.1-flash-image",
               "gemini-3-pro-image", "gemini-3.1-flash-lite-image",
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
        "phamhuyhoang28072005/gpt-image-2.6",
        "wowztools/Nano-Banana-2",
        "wowztools/nano-banana-pro",
        "haiphu95pdp/gemini-3.1-flash-image",
        "hungdt/gemini-image-pro",
    ],
}



class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("SignGen Studio")
        self.geometry("1280x840")
        self.minsize(1100, 720)
        self.configure(bg=BG)

        self.settings = self._load_settings()
        self.items = []          # mỗi ảnh main: dict(path, sku, name, png, status, done)
        self.mode = tk.StringVar(value="auto")
        self.gate = threading.Event()
        self.decision = None
        self.repair_text = ""
        self.stopping = False
        self.running = False
        self.total_cost = 0.0
        self.preview_ref = None
        self.chips = []
        self.current_item = None

        self._build()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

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

    def _btn(self, parent, text, cmd, primary=False, width=None):
        bg = ACCENT if primary else PANEL2
        fg = "#0b0e14" if primary else TEXT
        hover = ACCENT_DK if primary else LINE
        b = tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg,
                      activebackground=hover, activeforeground=fg,
                      relief="flat", bd=0, highlightthickness=0, cursor="hand2",
                      font=(FONT, 10, "bold" if primary else "normal"),
                      padx=14, pady=7)
        if width:
            b.configure(width=width)
        b.bind("<Enter>", lambda e: b.configure(bg=hover))
        b.bind("<Leave>", lambda e: b.configure(bg=bg))
        return b

    def _card(self, parent, title):
        """Khung có tiêu đề nhỏ phía trên."""
        wrap = tk.Frame(parent, bg=PANEL, highlightbackground=LINE,
                        highlightthickness=1)
        head = tk.Frame(wrap, bg=PANEL)
        head.pack(fill="x", padx=12, pady=(10, 6))
        tk.Label(head, text=title, bg=PANEL, fg=MUTED,
                 font=(FONT, 8, "bold")).pack(side="left")
        inner = tk.Frame(wrap, bg=PANEL)
        inner.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        wrap.inner = inner
        wrap.head = head
        return wrap


    # ---------- dựng giao diện ----------
    def _build(self):
        self._build_header()

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=14, pady=(12, 0))
        body.columnconfigure(1, weight=1)
        body.columnconfigure(2, minsize=320, weight=1)
        body.rowconfigure(0, weight=1)

        self._build_sidebar(body)
        self._build_center(body)
        self._build_log(body)
        self._build_footer()

    def _build_header(self):
        head = tk.Frame(self, bg=PANEL, height=64)
        head.pack(fill="x")
        head.pack_propagate(False)

        tk.Label(head, text="◆", bg=PANEL, fg=ACCENT,
                 font=(FONT, 18, "bold")).pack(side="left", padx=(18, 8))
        tk.Label(head, text="SignGen Studio", bg=PANEL, fg=TEXT,
                 font=(FONT, 15, "bold")).pack(side="left")
        tk.Label(head, text="5 góc / ảnh main", bg=PANEL, fg=MUTED,
                 font=(FONT, 9)).pack(side="left", padx=(10, 0), pady=(4, 0))

        self.btn_start = self._btn(head, "▶  Bắt đầu", self._start, primary=True)
        self.btn_start.pack(side="right", padx=(8, 18), pady=14)
        self.btn_stop = self._btn(head, "■  Dừng", self._stop)
        self.btn_stop.pack(side="right", pady=14)
        self.btn_stop.configure(state="disabled")

        seg = tk.Frame(head, bg=PANEL2, highlightbackground=LINE, highlightthickness=1)
        seg.pack(side="right", padx=(0, 16), pady=14)
        self.mode_btns = {}
        for value, label in (("auto", "Tự động"), ("manual", "Thủ công")):
            b = tk.Radiobutton(seg, text=label, value=value, variable=self.mode,
                               indicatoron=False, bg=PANEL2, fg=MUTED,
                               selectcolor=ACCENT, activebackground=LINE,
                               activeforeground=TEXT, relief="flat", bd=0,
                               highlightthickness=0, cursor="hand2",
                               font=(FONT, 10, "bold"), padx=16, pady=6,
                               command=self._mode_changed)
            b.pack(side="left", padx=2, pady=2)
            self.mode_btns[value] = b
        self._mode_changed()

        tk.Label(head, text="chế độ:", bg=PANEL, fg=MUTED,
                 font=(FONT, 9)).pack(side="right", padx=(0, 8))
        self._btn(head, "⚙  Cài đặt", self._open_settings).pack(side="right",
                                                                pady=14, padx=(0, 10))

    def _mode_changed(self):
        for value, b in self.mode_btns.items():
            active = value == self.mode.get()
            b.configure(bg=ACCENT if active else PANEL2,
                        fg="#0b0e14" if active else MUTED)
        self.manual_mode = self.mode.get() == "manual"

    # ---------- sidebar ----------
    def _build_sidebar(self, parent):
        side = tk.Frame(parent, bg=BG, width=340)
        side.grid(row=0, column=0, sticky="nsw", padx=(0, 12))
        side.grid_propagate(False)

        card = self._card(side, "ẢNH MAIN")
        card.pack(fill="both", expand=True)
        inner = card.inner

        row = tk.Frame(inner, bg=PANEL)
        row.pack(fill="x", pady=(0, 8))
        self._btn(row, "＋ Thêm ảnh", self._add_files, primary=True).pack(side="left")
        self._btn(row, "－ Xoá", self._remove_selected).pack(side="left", padx=6)

        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Main.Treeview", background=PANEL2, fieldbackground=PANEL2,
                        foreground=TEXT, rowheight=30, borderwidth=0, font=(FONT, 10))
        style.configure("Main.Treeview.Heading", background=PANEL, foreground=MUTED,
                        relief="flat", font=(FONT, 8, "bold"))
        style.map("Main.Treeview", background=[("selected", ACCENT)],
                  foreground=[("selected", "#0b0e14")])

        self.tree = ttk.Treeview(inner, columns=("sku", "name", "done"),
                                 show="headings", style="Main.Treeview", height=10)
        for col, title, width in (("sku", "SKU", 160), ("name", "TÊN", 90),
                                  ("done", "ẢNH", 50)):
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, anchor="w")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        form = tk.Frame(inner, bg=PANEL)
        form.pack(fill="x", pady=(10, 0))
        tk.Label(form, text="Tên trên biển", bg=PANEL, fg=MUTED,
                 font=(FONT, 9)).pack(anchor="w")
        self.name_var = tk.StringVar()
        self.name_entry = tk.Entry(form, textvariable=self.name_var, bg=PANEL2,
                                   fg=TEXT, insertbackground=TEXT, relief="flat",
                                   bd=0, highlightthickness=1,
                                   highlightbackground=LINE, highlightcolor=ACCENT,
                                   font=(FONT, 11))
        self.name_entry.pack(fill="x", ipady=6, pady=(2, 0))
        self.name_entry.bind("<KeyRelease>", self._name_changed)

    # ---------- cột giữa ----------
    def _build_center(self, parent):
        center = tk.Frame(parent, bg=BG)
        center.grid(row=0, column=1, sticky="nsew")

        head = tk.Frame(center, bg=BG)
        head.pack(fill="x", pady=(0, 8))
        self.preview_title = tk.Label(head, text="KẾT QUẢ", bg=BG, fg=MUTED,
                                      font=(FONT, 8, "bold"))
        self.preview_title.pack(side="left")
        self.preview_sub = tk.Label(head, text="chưa có ảnh", bg=BG, fg=MUTED,
                                    font=(FONT, 9))
        self.preview_sub.pack(side="left", padx=10)

        chips = tk.Frame(head, bg=BG)
        chips.pack(side="right")
        for i, angle in enumerate(prompts.ANGLES):
            chip = tk.Label(chips, text=f"{angle['id']} {angle['label']}", bg=PANEL2,
                            fg=MUTED, font=(FONT, 8), padx=8, pady=3)
            chip.pack(side="left", padx=3)
            self.chips.append(chip)

        holder = tk.Frame(center, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
        holder.pack(fill="both", expand=True)
        self.preview = tk.Label(holder, text="Chọn ảnh main rồi bấm  ▶ Bắt đầu",
                                bg=PANEL, fg=MUTED, font=(FONT, 12))
        self.preview.pack(fill="both", expand=True, padx=10, pady=10)

        self._build_review(center)

    def _build_review(self, parent):
        frame = tk.Frame(parent, bg=PANEL, highlightbackground=ACCENT,
                         highlightthickness=1)
        # không pack ngay: chỉ hiện khi chế độ Thủ công đang chờ duyệt

        head = tk.Frame(frame, bg=PANEL)
        head.pack(fill="x", padx=12, pady=(10, 2))
        tk.Label(head, text="DUYỆT ẢNH", bg=PANEL, fg=ACCENT,
                 font=(FONT, 8, "bold")).pack(side="left")
        self.review_info = tk.Label(head, text="", bg=PANEL, fg=MUTED, font=(FONT, 9))
        self.review_info.pack(side="left", padx=10)

        tk.Label(frame, text="Ảnh lỗi? Gõ prompt sửa rồi bấm Sửa & gen lại:",
                 bg=PANEL, fg=MUTED, font=(FONT, 9)).pack(anchor="w", padx=12)

        self.repair_box = tk.Text(frame, height=3, bg=PANEL2, fg=TEXT, relief="flat",
                                  bd=0, highlightthickness=1, highlightbackground=LINE,
                                  highlightcolor=ACCENT, insertbackground=TEXT,
                                  font=(FONT, 10), wrap="word")
        self.repair_box.pack(fill="x", padx=12, pady=(4, 8))

        bar = tk.Frame(frame, bg=PANEL)
        bar.pack(fill="x", padx=12, pady=(0, 12))

        self.repair_code = ttk.Combobox(bar, state="readonly", width=18,
                                        values=["(không chọn)"] + list(prompts.REPAIR_PROMPTS))
        self.repair_code.set("(không chọn)")
        self.repair_code.pack(side="left")
        self.repair_code.bind("<<ComboboxSelected>>", self._insert_repair_code)

        self.btn_regen = self._btn(bar, "↻  Sửa & gen lại", self._review_regenerate,
                                   primary=True)
        self.btn_regen.pack(side="right", padx=(8, 0))
        self.btn_continue = self._btn(bar, "✓  Tiếp tục", self._review_continue)
        self.btn_continue.pack(side="right")
        self._btn(bar, "⏭  Bỏ qua", self._review_skip).pack(side="right", padx=(0, 8))

        self.review_frame = frame
        self._hide_review()

    # ---------- duyệt ảnh (chế độ Thủ công) ----------
    def _show_review(self, info):
        self.review_info.configure(text=info)
        self.repair_box.delete("1.0", "end")
        self.repair_code.set("(không chọn)")
        self.review_frame.pack(fill="x", pady=(10, 0))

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
        card = self._card(parent, "NHẬT KÝ")
        card.grid(row=0, column=2, sticky="nsew", padx=(12, 0))
        card.configure(width=320)
        card.grid_propagate(False)
        self.log = tk.Text(card.inner, bg=PANEL, fg=MUTED, relief="flat", bd=0,
                           highlightthickness=0, font=("Consolas", 9), wrap="word",
                           state="disabled")
        self.log.pack(fill="both", expand=True)
        self.log.tag_configure("ok", foreground=OK)
        self.log.tag_configure("err", foreground=ERR)
        self.log.tag_configure("warn", foreground=WARN)

    # ---------- log / trạng thái ----------
    def _log(self, text, tag=None):
        def do():
            self.log.configure(state="normal")
            self.log.insert("end", f"{time.strftime('%H:%M:%S')}  {text}\n")
            if tag:
                self.log.tag_add(tag, "end-2l", "end-1l")
            self.log.see("end")
            self.log.configure(state="disabled")
        self.after(0, do)

    def _set_status(self, text):
        self.after(0, lambda: self.status_label.configure(text=text))

    def _set_cost(self):
        self.after(0, lambda: self.cost_label.configure(text=f"${self.total_cost:.3f}"))

    def _set_progress(self, done, total):
        self.after(0, lambda: self.progress.configure(maximum=max(total, 1), value=done))

    def _show_image(self, png_bytes, caption=""):
        img = core.thumbnail(png_bytes, (640, 640))

        def do():
            self.preview_ref = ImageTk.PhotoImage(img)
            self.preview.configure(image=self.preview_ref, text="")
            self.preview_sub.configure(text=caption)
        self.after(0, do)

    def _refresh_tree(self, item):
        def do():
            self.tree.set(item["sku"], "done", f"{item['done']}/5")
            self._paint_chips(item)
        self.after(0, do)

    # ---------- chạy ----------
    def _start(self):
        if self.running:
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
            self.after(0, lambda: self.btn_start.configure(state="normal"))
            self.after(0, lambda: self.btn_stop.configure(state="disabled"))
            self._log(f"Kết thúc run · tổng ${self.total_cost:.3f}", "ok")

    def _run_sku(self, item):
        """Gen 5 góc cho 1 SKU. Trả về số ảnh đã xong."""
        try:
            png = item["png"] or core.load_main_image(item["path"])
            item["png"] = png
        except Exception as exc:  # noqa: BLE001
            self._log(f"[{item['sku']}] không đọc được ảnh main: {exc}", "err")
            return 0

        sku_dir = os.path.join(self.settings["out_dir"], item["sku"])
        prompts_dir = os.path.join(self.settings["out_dir"], "prompts_used")
        os.makedirs(prompts_dir, exist_ok=True)
        finished = sum(1 for s in item["status"] if s == 1)

        for idx, angle in enumerate(prompts.ANGLES):
            if self.stopping:
                break
            if item["status"][idx] == 1:
                continue

            self.after(0, lambda i=idx: self.chips[i].configure(fg=ACCENT))
            self._set_status(f"{item['sku']} · {angle['id']} {angle['label']}")
            attempt = 0

            while not self.stopping:
                attempt += 1
                repair = self.repair_text if attempt > 1 else ""
                prompt = prompts.build_prompt(item["name"], angle, repair)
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
                    self._log(f"[{item['sku']}] {angle['id']} lỗi: {msg[:300]}", "err")
                    break

                self.total_cost += cost
                self._set_cost()
                self._show_image(raw, f"{item['sku']} · {angle['id']} "
                                      f"{angle['label']} · lần {attempt}")

                if self.manual_mode:
                    self.gate.clear()
                    self.decision = None
                    self.after(0, lambda a=angle, at=attempt:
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

                core.save_png(raw, os.path.join(sku_dir,
                                                f"{angle['id']}_{angle['key']}_raw.png"))
                final = core.upscale(raw, self.settings["upscale"])
                final_path = core.save_png(final, os.path.join(
                    sku_dir, f"{angle['id']}_{angle['key']}.png"))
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
                self._refresh_tree(item)
                self._show_image(final, f"{item['sku']} · {angle['id']} ✓ đã lưu")
                self._log(f"[{item['sku']}] {angle['id']} xong", "ok")
                break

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
            name = core.name_from_filename(path)
            item = {"path": path, "sku": sku, "name": name, "png": None,
                    "status": [0] * 5, "done": 0}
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
        self._paint_chips(item)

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

    def _paint_chips(self, item):
        colors = {0: MUTED, 1: OK, 2: ERR, 3: WARN}
        for i, chip in enumerate(self.chips):
            state = item["status"][i] if i < len(item["status"]) else 0
            chip.configure(fg=colors.get(state, MUTED),
                           font=(FONT, 8, "bold" if state == 1 else "normal"))

    # ---------- cài đặt ----------
    def _open_settings(self):
        dlg = tk.Toplevel(self)
        dlg.title("Cài đặt API")
        dlg.configure(bg=PANEL)
        dlg.transient(self)
        dlg.grab_set()
        dlg.resizable(False, False)

        def row(r, label, widget):
            tk.Label(dlg, text=label, bg=PANEL, fg=MUTED,
                     font=(FONT, 9)).grid(row=r, column=0, sticky="w", padx=14, pady=6)
            widget.grid(row=r, column=1, sticky="ew", padx=14, pady=6)
            return widget

        provider = ttk.Combobox(dlg, state="readonly",
                                values=["openai", "gemini", "thirdparty"], width=28)
        provider.set(self.settings["provider"])
        row(0, "Nhà cung cấp", provider)

        model = ttk.Combobox(dlg, width=28,
                             values=MODELS.get(provider.get(), []))
        model.set(self.settings["model"] or MODELS.get(provider.get(), [""])[0])
        row(1, "Model", model)

        def on_provider(event=None):
            key = provider.get()
            values = MODELS.get(key, [])
            model["values"] = values
            model.set(values[0] if values else "")
        provider.bind("<<ComboboxSelected>>", on_provider)

        key = tk.Entry(dlg, bg=PANEL2, fg=TEXT, relief="flat", bd=0, show="*",
                       insertbackground=TEXT, highlightthickness=1,
                       highlightbackground=LINE, highlightcolor=ACCENT, width=30)
        key.insert(0, self.settings.get("api_key", ""))
        row(2, "API key", key)

        quality = ttk.Combobox(dlg, state="readonly",
                               values=["high", "medium", "low", "xhigh", "max"],
                               width=28)
        quality.set(self.settings["quality"])
        row(3, "Quality", quality)

        upscale = ttk.Combobox(dlg, state="readonly", width=28,
                               values=["1024", "2048", "3000", "4096"])
        upscale.set(str(self.settings["upscale"]))
        row(4, "Upscale (px)", upscale)

        out = tk.Entry(dlg, bg=PANEL2, fg=TEXT, relief="flat", bd=0,
                       insertbackground=TEXT, highlightthickness=1,
                       highlightbackground=LINE, highlightcolor=ACCENT, width=30)
        out.insert(0, self.settings["out_dir"])
        row(5, "Thư mục lưu", out)

        def browse():
            chosen = filedialog.askdirectory(initialdir=out.get() or BASE)
            if chosen:
                out.delete(0, "end")
                out.insert(0, chosen)

        tk.Button(dlg, text="…", command=browse, bg=PANEL2, fg=TEXT, relief="flat",
                  bd=0, cursor="hand2", padx=8).grid(row=5, column=2, padx=(0, 12))

        tp_base = tk.Entry(dlg, bg=PANEL2, fg=TEXT, relief="flat", bd=0,
                           insertbackground=TEXT, highlightthickness=1,
                           highlightbackground=LINE, highlightcolor=ACCENT, width=30)
        tp_base.insert(0, self.settings.get("tp_base_url") or api.DEFAULT_TP_BASE)
        row(6, "Base URL bên thứ 3", tp_base)

        gem_base = tk.Entry(dlg, bg=PANEL2, fg=TEXT, relief="flat", bd=0,
                            insertbackground=TEXT, highlightthickness=1,
                            highlightbackground=LINE, highlightcolor=ACCENT, width=30)
        gem_base.insert(0, self.settings.get("gem_base_url") or "")
        row(7, "Base URL Gemini (trống = Google)", gem_base)

        tp_mode = ttk.Combobox(dlg, state="readonly", width=28,
                               values=["auto", "edits", "chat", "generations"])
        tp_mode.set(self.settings.get("tp_mode") or "auto")
        row(8, "Kiểu gọi bên thứ 3", tp_mode)

        send_ref = tk.BooleanVar(value=bool(self.settings.get("tp_send_ref")))
        chk = tk.Checkbutton(dlg, text="Gửi kèm ảnh main cả khi fallback sang\n"
                                       "generations (edits/chat luôn gửi sẵn)",
                             variable=send_ref, bg=PANEL, fg=MUTED,
                             activebackground=PANEL, activeforeground=TEXT,
                             selectcolor=PANEL2, font=(FONT, 9), justify="left",
                             anchor="w", highlightthickness=0, bd=0)
        chk.grid(row=9, column=0, columnspan=2, sticky="w", padx=14, pady=4)

        hint = tk.Label(dlg, text="edits / auto / chat: ảnh main LUÔN được gửi kèm — "
                                  "không cần tick ô trên.\n"
                                  "generations: chỉ gửi ảnh nếu tick ô trên "
                                  "(một số relay hỗ trợ field image).",
                        bg=PANEL, fg=MUTED, font=(FONT, 8), justify="left",
                        wraplength=430)
        hint.grid(row=10, column=0, columnspan=3, sticky="w", padx=14, pady=(0, 6))

        probe_btn = self._btn(dlg, "Kiểm tra API", lambda: self._probe_api(
            {"provider": provider.get(), "api_key": key.get().strip(),
             "tp_base_url": tp_base.get().strip(),
             "gem_base_url": gem_base.get().strip()}, tp_mode, dlg))
        probe_btn.grid(row=11, column=0, sticky="w", padx=14, pady=(0, 14))

        def save():
            self.settings.update({
                "provider": provider.get(), "model": model.get().strip(),
                "api_key": key.get().strip(), "quality": quality.get(),
                "upscale": int(upscale.get()), "out_dir": out.get().strip(),
                "tp_base_url": tp_base.get().strip(),
                "tp_mode": tp_mode.get(), "tp_send_ref": send_ref.get(),
                "gem_base_url": gem_base.get().strip(),
            })
            self._save_settings()
            self._log(f"Đã lưu cài đặt: {provider.get()} / {model.get().strip()}", "ok")
            dlg.destroy()

        self._btn(dlg, "Lưu", save, primary=True).grid(row=11, column=1, columnspan=2,
                                                       sticky="e", padx=14, pady=(6, 14))

    def _probe_api(self, conf, mode_combo, dlg):
        """Dò relay trong thread riêng rồi báo kết quả vào nhật ký."""
        if not conf.get("api_key"):
            messagebox.showwarning("Thiếu key", "Nhập API key trước khi kiểm tra.")
            return

        def work():
            result = api.probe(conf)
            lines = [f"{path} → {code}" for path, code in result.items()]
            if conf.get("provider") == "gemini":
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
            self.after(0, lambda: messagebox.showinfo("Kết quả kiểm tra",
                                                     "\n".join(lines)))

        threading.Thread(target=work, daemon=True).start()

    def _build_footer(self):
        foot = tk.Frame(self, bg=BG)
        foot.pack(fill="x", padx=14, pady=10)

        style = ttk.Style(self)
        style.configure("Run.Horizontal.TProgressbar", troughcolor=PANEL2,
                        background=ACCENT, borderwidth=0, lightcolor=ACCENT,
                        darkcolor=ACCENT)
        self.progress = ttk.Progressbar(foot, style="Run.Horizontal.TProgressbar",
                                        mode="determinate")
        self.progress.pack(side="left", fill="x", expand=True, ipady=4)

        self.status_label = tk.Label(foot, text="sẵn sàng", bg=BG, fg=MUTED,
                                     font=(FONT, 9))
        self.status_label.pack(side="left", padx=12)
        self.cost_label = tk.Label(foot, text="$0.000", bg=BG, fg=MUTED,
                                   font=(FONT, 9, "bold"))
        self.cost_label.pack(side="right")
        tk.Label(foot, text="chi phí:", bg=BG, fg=MUTED,
                 font=(FONT, 9)).pack(side="right", padx=(0, 6))


if __name__ == "__main__":
    App().mainloop()

