"""Nhắc tin Fanpage – báo Zalo số tin chưa đọc hôm nay.

Chạy: bấm đúp file này (cần Python) hoặc dùng bản NhacTinFanpage.exe.
"""
import hmac
import os
import queue
import socket
import sys
import threading
import time
from datetime import datetime

import tkinter as tk
from tkinter import messagebox, ttk

import core

try:  # icon ở khay góc phải (cạnh đồng hồ) – thiếu thư viện thì thu nhỏ xuống thanh tác vụ như cũ
    import pystray
    from PIL import Image, ImageDraw
except Exception:  # noqa: BLE001
    pystray = None

TRAY_COLORS = {"off": (156, 163, 175), "unread": (220, 38, 38), "error": (220, 38, 38)}
TRAY_DEFAULT = (249, 115, 22)  # cam: đang theo dõi


def tray_image(rgb):
    """Icon lá cờ 64x64 (giống icon fanpage), màu theo trạng thái."""
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((10, 4, 16, 62), radius=3, fill=(55, 65, 81, 255))           # cán cờ
    d.polygon([(16, 6), (58, 6), (48, 20), (58, 34), (16, 34)], fill=rgb + (255,))  # lá cờ
    return img

APP_TITLE = "Nhắc tin Fanpage"
LOCK_PORT = 47811  # mỗi máy chỉ 1 bản chạy (tránh nhắc Zalo trùng)

COLORS = {
    "off": ("#6b7280", "● ĐANG TẮT"),
    "idle": ("#2563eb", "● ĐANG BẬT – ngoài giờ"),
    "ok": ("#16a34a", "● ĐANG BẬT"),
    "unread": ("#d97706", "● ĐANG BẬT – CÓ TIN CHƯA ĐỌC"),
    "warn": ("#d97706", "● ĐANG BẬT – có trục trặc"),
    "error": ("#dc2626", "● LỖI – cần xử lý"),
    "running": ("#16a34a", "● ĐANG BẬT"),
}


def choose(parent, message, buttons):
    """Hộp thoại có nút tiếng Việt (không phụ thuộc ngôn ngữ Windows).

    buttons: [(mã, chữ trên nút), ...]; nút đầu là mặc định (Enter).
    Đóng cửa sổ / Esc = nút cuối. Trả về mã nút được bấm.
    """
    result = {"v": buttons[-1][0]}
    win = tk.Toplevel(parent)
    win.title(APP_TITLE)
    win.resizable(False, False)
    if parent.winfo_viewable():
        win.transient(parent)
    win.attributes("-topmost", True)
    frm = ttk.Frame(win, padding=(20, 16))
    frm.pack(fill="both", expand=True)
    ttk.Label(frm, text=message, justify="left", wraplength=440).pack(anchor="w")
    row = ttk.Frame(frm)
    row.pack(anchor="e", pady=(16, 0))

    def pick(code):
        result["v"] = code
        win.destroy()
    for i, (code, label) in enumerate(buttons):
        b = ttk.Button(row, text=label, command=lambda c=code: pick(c))
        b.pack(side="left", padx=4)
        if i == 0:
            b.focus_set()
            win.bind("<Return>", lambda e, c=code: pick(c))
    win.bind("<Escape>", lambda e: win.destroy())
    win.protocol("WM_DELETE_WINDOW", win.destroy)
    win.update_idletasks()
    x = (win.winfo_screenwidth() - win.winfo_reqwidth()) // 2
    y = (win.winfo_screenheight() - win.winfo_reqheight()) // 3
    win.geometry(f"+{x}+{y}")
    win.lift()
    win.grab_set()
    win.wait_window()
    return result["v"]


def ask_fields(parent, message, fields, ok_label="Lưu"):
    """Hộp nhập liệu nút tiếng Việt. fields: [(nhãn, giá trị sẵn)]. Trả về list giá trị hoặc None."""
    result = {"v": None}
    win = tk.Toplevel(parent)
    win.title(APP_TITLE)
    win.resizable(False, False)
    if parent.winfo_viewable():
        win.transient(parent)
    frm = ttk.Frame(win, padding=(20, 16))
    frm.pack(fill="both", expand=True)
    ttk.Label(frm, text=message, justify="left", wraplength=440).grid(row=0, column=0, columnspan=2, sticky="w")
    entries = []
    for i, (label, value) in enumerate(fields, start=1):
        ttk.Label(frm, text=label).grid(row=i, column=0, sticky="w", pady=(10, 0), padx=(0, 8))
        e = ttk.Entry(frm, width=40)
        e.insert(0, value)
        e.grid(row=i, column=1, sticky="we", pady=(10, 0))
        entries.append(e)
    row = ttk.Frame(frm)
    row.grid(row=len(fields) + 1, column=0, columnspan=2, sticky="e", pady=(16, 0))

    def ok(*_):
        result["v"] = [e.get().strip() for e in entries]
        win.destroy()
    ttk.Button(row, text=ok_label, command=ok).pack(side="left", padx=4)
    ttk.Button(row, text="Hủy", command=win.destroy).pack(side="left", padx=4)
    win.bind("<Return>", ok)
    win.bind("<Escape>", lambda e: win.destroy())
    if entries:
        entries[0].focus_set()
        entries[0].select_range(0, "end")
    win.update_idletasks()
    win.geometry(f"+{(win.winfo_screenwidth() - win.winfo_reqwidth()) // 2}"
                 f"+{(win.winfo_screenheight() - win.winfo_reqheight()) // 3}")
    win.grab_set()
    win.wait_window()
    return result["v"]


def suggest_label(c):
    """Tên gợi ý từ chữ vừa gõ (bỏ phần @tag ở đầu nếu có)."""
    text = c["text"].strip()
    if text.startswith("@") and " " in text:
        text = text.split(" ", 1)[1].strip()
    if c["group"]:
        return f"Nhóm – {text}" if text else "Nhóm"
    return f"Chat riêng – {c['sender']}"


def try_lock():
    """Giữ cổng làm khoá + kênh nhận lệnh từ bản mở sau."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", LOCK_PORT))
        s.listen(5)
    except OSError:
        s.close()
        return None
    return s


def instance_request(cmd):
    """Gửi 1 lệnh tới bản đang chạy: VERSION | SHOW <bản> | QUIT <bản> <khoá>. Trả lời hoặc None."""
    try:
        with socket.create_connection(("127.0.0.1", LOCK_PORT), timeout=3) as c:
            c.settimeout(5)
            c.sendall(f"{cmd}\n".encode())
            return c.recv(64).decode(errors="ignore").strip() or None
    except OSError:
        return None


class ChatPicker:
    """Nghe 2 phút, hiện TỪNG NƠI vừa nhắn cho bot (chat riêng, từng nhóm) để tick chọn nơi nhận."""
    LISTEN_SECONDS = 120
    GUIDE = (
        "Mỗi NƠI NHẬN có 1 Chat ID riêng: chat riêng với bot = 1 ID, mỗi nhóm = 1 ID.\n"
        "Zalo không hiện ID ở đâu cả – app chỉ biết khi nơi đó NHẮN CHO BOT.\n\n"
        "Trong 2 phút tới, ở MỖI nơi muốn nhận tin nhắc, gửi cho bot 1 tin có chữ dễ nhận ra:\n"
        "   • Chat riêng với bot: gõ  toi\n"
        "   • Trong nhóm (đã thêm bot): gõ  @  rồi CHỌN bot trong danh sách hiện ra\n"
        "     (tên bot chuyển màu xanh = đã tag), gõ tiếp  nhom A  rồi gửi.\n"
        "     ⚠ Gõ tay chữ \"@TênBot\" mà không chọn từ danh sách thì bot KHÔNG nhận được.\n\n"
        "Mỗi nơi hiện thành 1 dòng bên dưới. Nhìn chữ vừa gõ để biết dòng nào là nơi nào → tick → Thêm."
    )

    def __init__(self, app, token):
        self.app, self.token = app, token
        self.q, self.stop = queue.Queue(), threading.Event()
        self.rows = {}  # chat_id -> (BooleanVar, Checkbutton)
        self.done = False
        self.current = set(core.chat_id_list({"zalo_chat_ids": app.vars["zalo_chat_ids"].get()}))
        win = self.win = tk.Toplevel(app.root)
        win.title("Lấy Chat ID Zalo – nơi nhận tin nhắc")
        win.protocol("WM_DELETE_WINDOW", self.close)
        frm = ttk.Frame(win, padding=14)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text=self.GUIDE, justify="left", font=("Segoe UI", 10)).pack(anchor="w")
        self.status = ttk.Label(frm, text="", foreground="#2563eb", font=("Segoe UI", 10, "bold"))
        self.status.pack(anchor="w", pady=(12, 4))
        self.box = ttk.LabelFrame(frm, text="Nơi đã nhắn cho bot", padding=8)
        self.box.pack(fill="both", expand=True)
        self.empty = ttk.Label(self.box, text="(chưa có nơi nào – hãy nhắn cho bot)", foreground="#6b7280")
        self.empty.pack(anchor="w")
        btns = ttk.Frame(frm)
        btns.pack(fill="x", pady=(10, 0))
        ttk.Button(btns, text="Đóng", command=self.close).pack(side="right", padx=4)
        ttk.Button(btns, text="Thêm nơi đã tick", command=self.add).pack(side="right", padx=4)
        self.deadline = time.time() + self.LISTEN_SECONDS
        app.log("Đang nghe tin nhắn tới bot Zalo để lấy Chat ID (2 phút)…")
        threading.Thread(target=self.listen, daemon=True).start()
        win.after(300, self.pump)

    def listen(self):
        try:
            while not self.stop.is_set() and time.time() < self.deadline:
                wait = max(1, min(10, int(self.deadline - time.time())))
                for c in core.zalo_poll_chats(self.token, wait=wait):
                    self.q.put(("chat", c))
        except (core.ZaloError, core.NetError) as e:
            self.q.put(("error", e))
            return
        self.q.put(("done", None))

    def pump(self):
        if self.stop.is_set():
            return
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "chat":
                    self.add_row(data)
                elif kind == "error":
                    self.done = True
                    msg, _ = core.friendly_error(data)
                    self.status.configure(text="⚠ " + msg, foreground="#dc2626")
                    self.app.log(msg, detail=str(data), section=core.HELP_ZALO)
                elif kind == "done":
                    self.done = True
                    if self.rows:
                        self.status.configure(text="Đã nghe xong 2 phút. Cần thêm nơi khác: bấm Lấy ID lần nữa.",
                                              foreground="#16a34a")
                    else:
                        self.status.configure(
                            text="Hết 2 phút mà không thấy tin nào. Kiểm tra: đã nhắn đúng bot chưa? Trong nhóm đã "
                                 "TAG bot (gõ @ rồi chọn bot, tên chuyển xanh) chưa? Bot có đang dùng chung với "
                                 "hệ thống khác cũng đọc tin không (xem Hướng dẫn Mục 4)?",
                            foreground="#d97706")
        except queue.Empty:
            pass
        if not self.done:
            left = max(0, int(self.deadline - time.time()))
            self.status.configure(text=f"● Đang nghe… còn {left} giây. Nhắn cho bot ở từng nơi cần nhận tin.")
        self.win.after(300, self.pump)

    def add_row(self, c):
        cid = c["chat_id"]
        where = "👥 Nhóm" if c["group"] else "👤 Chat riêng"
        info = f"{where} – {c['sender']} gõ: “{c['text']}”   (ID …{cid[-6:]})"
        if cid in self.rows:  # cùng nơi nhắn lại: cập nhật tin mới nhất
            self.rows[cid][1].configure(text=info)
            return
        if self.empty is not None:
            self.empty.destroy()
            self.empty = None
        line = ttk.Frame(self.box)
        line.pack(fill="x", anchor="w", pady=3)
        var = tk.BooleanVar(value=cid not in self.current)
        cb = ttk.Checkbutton(line, variable=var, text=info)
        cb.pack(anchor="w")
        name = tk.StringVar(value=self.app.labels.get(cid) or suggest_label(c))
        sub = ttk.Frame(line)
        sub.pack(anchor="w", padx=(24, 0))
        if cid in self.current:
            ttk.Label(sub, text=f"✔ đã có trong app với tên: {core.recipient_label(self.app.current_recipients_cfg(), cid)}",
                      foreground="#16a34a").pack(side="left")
        else:
            ttk.Label(sub, text="Đặt tên:").pack(side="left")
            ttk.Entry(sub, textvariable=name, width=36).pack(side="left", padx=(6, 0))
        self.rows[cid] = (var, cb, name)
        self.app.log(f"Thấy {where.split(' ', 1)[1].lower()} nhắn bot (ID …{cid[-6:]}).")

    def add(self):
        picked = [(cid, name.get().strip()) for cid, (var, _, name) in self.rows.items()
                  if var.get() and cid not in self.current]
        if not picked:
            messagebox.showinfo(APP_TITLE, "Chưa tick nơi mới nào.", parent=self.win)
            return
        for cid, label in picked:
            self.app.add_recipient(cid, label)
        names = ", ".join(label or cid[-6:] for cid, label in picked)
        self.app.log(f"Đã thêm và lưu nơi nhận: {names}.")
        self.close()
        messagebox.showinfo(APP_TITLE, f"Đã thêm {len(picked)} nơi nhận: {names}.\n\n"
                                       "Đã lưu. Bấm Gửi thử Zalo: mỗi nơi nhận 1 tin thử ghi đúng tên của nơi đó.")

    def close(self):
        self.stop.set()
        self.win.destroy()


class App:
    def __init__(self, root, start_minimized, lock, replaced_from=None):
        self.root = root
        self.tray = None  # icon khay góc phải (tạo sau khi dựng giao diện)
        self.lock = lock
        self.cfg = core.load_config()
        self.cfg_lock = threading.Lock()
        self.events = queue.Queue()
        self.quit_event = threading.Event()

        self.monitor = core.Monitor(
            get_cfg=self.get_cfg,
            log=lambda m, detail=None, section=None: self.events.put(("log", (m, detail, section))),
            on_status=lambda s, t: self.events.put(("status", (s, t))),
            state_file=core.state_path(),
        )
        self.monitor_lock = threading.Lock()

        root.title(APP_TITLE)
        root.resizable(False, True)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.build_ui()
        self.fill_form()
        self.set_status("off", "Bấm BẬT để bắt đầu theo dõi.")

        threading.Thread(target=self.worker, daemon=True).start()
        threading.Thread(target=self.serve_lock, daemon=True).start()
        root.title(f"{APP_TITLE} v{core.APP_VERSION}")
        self.log(f"Mở app bản {core.APP_VERSION} trên máy {core.pc_name()} "
                 f"({'tự khởi động cùng Windows' if start_minimized else 'mở tay'}).",
                 detail=f"thư mục cài đặt + nhật ký: {core.config_dir()}")
        if replaced_from:
            self.log(f"Đã thay thế bản đang chạy {replaced_from} (bản cũ đã tự tắt).")
        prev = self.cfg.get("last_version")
        if prev != core.APP_VERSION:
            if prev:
                self.log(f"Cập nhật phiên bản: {prev} → {core.APP_VERSION}.")
                self.notify_zalo(core.msg_app_updated(self.page_label(), prev, core.APP_VERSION))
            self.cfg["last_version"] = core.APP_VERSION
            try:
                core.save_config(self.cfg)
            except OSError as e:
                self.log("Không ghi được cài đặt.", detail=str(e))
        if self.cfg.get("autostart_windows"):
            try:  # lối tắt khởi động luôn trỏ vào bản đang chạy (bản mới nhất)
                core.set_autostart(True)
            except OSError as e:
                self.log("Không cài được tự mở cùng Windows.", detail=str(e))
        root.after(200, self.pump_events)

        if self.cfg.get("start_monitoring_on_open") and not core.validate_config(self.cfg):
            self.toggle(force_on=True)
        self.tray_tip_shown = False
        self.setup_tray()
        if start_minimized:
            self.hide_window()

    # ------------------------------------------------------------ giao diện
    def build_ui(self):
        pad = {"padx": 8, "pady": 4}
        top = ttk.Frame(self.root, padding=10)
        top.pack(fill="both", expand=True)

        # Trạng thái
        st = ttk.Frame(top)
        st.pack(fill="x")
        self.status_label = tk.Label(st, text="", font=("Segoe UI", 13, "bold"), anchor="w")
        self.status_label.pack(fill="x")
        self.detail_label = ttk.Label(st, text="", anchor="w")
        self.detail_label.pack(fill="x")
        self.next_label = ttk.Label(st, text="", anchor="w", foreground="#6b7280")
        self.next_label.pack(fill="x")

        btns = ttk.Frame(top)
        btns.pack(fill="x", pady=(8, 8))
        self.toggle_btn = tk.Button(btns, text="BẬT theo dõi", width=16, font=("Segoe UI", 11, "bold"),
                                    command=self.toggle)
        self.toggle_btn.pack(side="left")
        ttk.Button(btns, text="Đếm tin ngay", command=self.check_now).pack(side="left", padx=6)
        ttk.Button(btns, text="Gửi thử Zalo", command=self.test_zalo).pack(side="left")
        ttk.Button(btns, text="Hướng dẫn", command=self.open_help).pack(side="right")

        # Cài đặt
        box = ttk.LabelFrame(top, text="Cài đặt", padding=8)
        box.pack(fill="x")
        self.vars = {
            "page_id": tk.StringVar(),
            "page_token": tk.StringVar(),
            "zalo_token": tk.StringVar(),
            "zalo_chat_ids": tk.StringVar(),
            "interval_min": tk.StringVar(),
            "gop_phut": tk.StringVar(),
            "work_hours_only": tk.BooleanVar(),
            "work_start": tk.StringVar(),
            "work_end": tk.StringVar(),
            "notify_when_cleared": tk.BooleanVar(),
            "start_monitoring_on_open": tk.BooleanVar(),
            "autostart_windows": tk.BooleanVar(),
            "notify_app_state": tk.BooleanVar(),
        }
        r = 0

        def row(label, widget, extra=None):
            nonlocal r
            ttk.Label(box, text=label).grid(row=r, column=0, sticky="w", **pad)
            widget.grid(row=r, column=1, sticky="we", **pad)
            if extra:
                extra.grid(row=r, column=2, sticky="w", **pad)
            r += 1

        row("Page ID (Facebook):", ttk.Entry(box, textvariable=self.vars["page_id"], width=42),
            ttk.Button(box, text="Kiểm tra", width=8, command=self.verify_page))
        self.page_token_entry = ttk.Entry(box, textvariable=self.vars["page_token"], width=42, show="•")
        row("Page Token (Facebook):", self.page_token_entry,
            ttk.Button(box, text="Hiện", width=6, command=lambda: self.reveal(self.page_token_entry)))
        self.zalo_token_entry = ttk.Entry(box, textvariable=self.vars["zalo_token"], width=42, show="•")
        row("Token bot Zalo:", self.zalo_token_entry,
            ttk.Button(box, text="Hiện", width=6, command=lambda: self.reveal(self.zalo_token_entry)))
        self.recip_tree = ttk.Treeview(box, columns=("name", "id"), show="headings", height=3)
        self.recip_tree.heading("name", text="Tên nơi nhận")
        self.recip_tree.heading("id", text="Chat ID")
        self.recip_tree.column("name", width=190)
        self.recip_tree.column("id", width=150)
        self.recip_tree.bind("<Double-1>", lambda e: self.rename_recipient())
        rbtn = ttk.Frame(box)
        ttk.Button(rbtn, text="Lấy ID…", width=9, command=self.find_chat_ids).pack(fill="x")
        ttk.Button(rbtn, text="Thêm tay…", width=9, command=self.add_recipient_manual).pack(fill="x", pady=2)
        ttk.Button(rbtn, text="Đổi tên", width=9, command=self.rename_recipient).pack(fill="x")
        ttk.Button(rbtn, text="Xoá", width=9, command=self.remove_recipient).pack(fill="x", pady=2)
        ttk.Button(rbtn, text="Gửi thử", width=9, command=self.ping_recipient).pack(fill="x")
        row("Nơi nhận tin Zalo:", self.recip_tree, rbtn)
        row("Nhắc tin chưa đọc mỗi (phút):",
            ttk.Spinbox(box, from_=1, to=120, increment=1, textvariable=self.vars["interval_min"], width=6))
        row("Gộp tin 1 khách trong (phút):",
            ttk.Spinbox(box, from_=1, to=240, increment=1, textvariable=self.vars["gop_phut"], width=6))
        ttk.Label(box, text="Khách nhắn nhiều tin liên tiếp trong khoảng này = 1 lượt nhắn\n"
                            "(khách gõ 10 dòng liền nhau vẫn chỉ tính 1 lượt, đỡ đếm thừa).",
                  foreground="#6b7280", justify="left").grid(row=r, column=1, sticky="w", padx=8)
        r += 1

        hours = ttk.Frame(box)
        ttk.Checkbutton(hours, text="Chỉ chạy trong giờ", variable=self.vars["work_hours_only"]).pack(side="left")
        ttk.Entry(hours, textvariable=self.vars["work_start"], width=6).pack(side="left", padx=(8, 2))
        ttk.Label(hours, text="đến").pack(side="left")
        ttk.Entry(hours, textvariable=self.vars["work_end"], width=6).pack(side="left", padx=2)
        row("Giờ làm việc:", hours)

        ttk.Checkbutton(box, text="Báo Zalo khi đã đọc hết tin", variable=self.vars["notify_when_cleared"]).grid(
            row=r, column=1, sticky="w", padx=8); r += 1
        ttk.Checkbutton(box, text="Tự BẬT theo dõi khi mở app",
                        variable=self.vars["start_monitoring_on_open"]).grid(row=r, column=1, sticky="w", padx=8); r += 1
        ttk.Checkbutton(box, text="Tự mở app khi khởi động Windows",
                        variable=self.vars["autostart_windows"]).grid(row=r, column=1, sticky="w", padx=8); r += 1
        ttk.Checkbutton(box, text="Báo Zalo khi BẬT / TẮT / thoát / cập nhật app",
                        variable=self.vars["notify_app_state"]).grid(row=r, column=1, sticky="w", padx=8); r += 1
        actions = ttk.Frame(box)
        actions.grid(row=r, column=1, sticky="we", **pad)
        ttk.Button(actions, text="Mẫu tin Zalo…", command=self.edit_templates).pack(side="left")
        ttk.Button(actions, text="Lưu cài đặt", command=self.save).pack(side="right")
        box.columnconfigure(1, weight=1)

        # Nhật ký
        logbox = ttk.LabelFrame(top, text="Nhật ký", padding=6)
        logbox.pack(fill="both", expand=True, pady=(8, 0))
        self.log_text = tk.Text(logbox, height=8, width=70, state="disabled", font=("Consolas", 9))
        self.log_text.pack(fill="both", expand=True)

    def reveal(self, entry):
        entry.configure(show="" if entry.cget("show") else "•")

    def fill_form(self):
        for k, v in self.vars.items():
            v.set(self.cfg.get(k, core.DEFAULT_CONFIG[k]))
        self.labels = dict(self.cfg.get("zalo_labels") or {})
        self.refresh_recipients()

    def has_unsaved(self):
        """So các ô trên màn hình với cài đặt đã lưu (bỏ qua khoá cũ còn sót trong file)."""
        form, saved = self.form_values(), self.get_cfg()
        return any(form[k] != saved.get(k, core.DEFAULT_CONFIG.get(k)) for k in form)

    # ------------------------------------------------------------ nơi nhận Zalo
    def current_recipients_cfg(self):
        return {"zalo_chat_ids": self.vars["zalo_chat_ids"].get(), "zalo_labels": self.labels}

    def refresh_recipients(self):
        self.recip_tree.delete(*self.recip_tree.get_children())
        cfg = self.current_recipients_cfg()
        for cid in core.chat_id_list(cfg):
            self.recip_tree.insert("", "end", iid=cid, values=(core.recipient_label(cfg, cid), cid))

    def persist_recipients(self):
        """Nơi nhận + tên lưu NGAY (không cần bấm Lưu cài đặt) để không bao giờ mất tên."""
        rc = self.current_recipients_cfg()
        ids = core.chat_id_list(rc)
        with self.cfg_lock:
            self.cfg["zalo_chat_ids"] = ", ".join(ids)
            self.cfg["zalo_labels"] = {c: self.labels[c] for c in ids if self.labels.get(c)}
            snapshot = dict(self.cfg)
        try:
            core.save_config(snapshot)
        except OSError as e:
            self.log("Không lưu được danh sách nơi nhận.", detail=str(e))

    def ping_recipient(self):
        """Gửi tin thử CHỈ tới nơi đang chọn – để biết ID này là chat/nhóm nào."""
        cid = self.selected_recipient()
        if not cid:
            return
        token = self.vars["zalo_token"].get().strip()
        if not token:
            messagebox.showwarning(APP_TITLE, "Cần Token bot Zalo trước.")
            return
        label = core.recipient_label(self.current_recipients_cfg(), cid)
        self.log(f"Gửi thử tới 1 nơi: {label}…")

        def job():
            text = core.msg_test(datetime.now(core.VN_TZ), f"{label} (ID …{cid[-6:]})")
            try:
                core.zalo_send(token, cid, text)
                self.events.put(("info", f"Đã gửi tin thử tới: {label} (ID …{cid[-6:]}).\n\n"
                                         "Mở Zalo xem tin hiện ở chat/nhóm nào → đó là nơi của ID này.\n"
                                         "Rồi chọn dòng này → Đổi tên cho dễ nhớ."))
            except (core.ZaloError, core.NetError) as e:
                self.report(e)
        threading.Thread(target=job, daemon=True).start()

    def add_recipient(self, cid, label):
        ids = core.chat_id_list(self.current_recipients_cfg())
        if cid not in ids:
            ids.append(cid)
        if label:
            self.labels[cid] = label
        self.vars["zalo_chat_ids"].set(", ".join(ids))
        self.refresh_recipients()
        self.persist_recipients()

    def selected_recipient(self):
        sel = self.recip_tree.selection()
        if not sel:
            messagebox.showinfo(APP_TITLE, "Bấm chọn 1 dòng trong danh sách nơi nhận trước.")
            return None
        return sel[0]

    def add_recipient_manual(self):
        vals = ask_fields(self.root, "Thêm nơi nhận bằng Chat ID có sẵn (do người quản lý đưa):",
                          [("Chat ID:", ""), ("Tên gợi nhớ:", "")], ok_label="Thêm")
        if vals and vals[0]:
            self.add_recipient(vals[0], vals[1])
            self.log(f"Đã thêm và lưu nơi nhận: {vals[1] or vals[0]}.")

    def rename_recipient(self):
        cid = self.selected_recipient()
        if not cid:
            return
        vals = ask_fields(self.root, f"Đổi tên nơi nhận (ID …{cid[-6:]}):",
                          [("Tên gợi nhớ:", self.labels.get(cid, ""))])
        if vals is not None:
            if vals[0]:
                self.labels[cid] = vals[0]
            else:
                self.labels.pop(cid, None)
            self.refresh_recipients()
            self.persist_recipients()
            self.log(f"Đã lưu tên nơi nhận …{cid[-6:]} → {vals[0] or '(chưa đặt tên)'}.")

    def remove_recipient(self):
        cid = self.selected_recipient()
        if not cid:
            return
        label = core.recipient_label(self.current_recipients_cfg(), cid)
        if choose(self.root, f"Xoá nơi nhận “{label}”?\nNơi này sẽ không nhận tin nhắc nữa.",
                  [("del", "Xoá"), ("no", "Giữ lại")]) != "del":
            return
        ids = [i for i in core.chat_id_list(self.current_recipients_cfg()) if i != cid]
        self.labels.pop(cid, None)
        self.vars["zalo_chat_ids"].set(", ".join(ids))
        self.refresh_recipients()
        self.persist_recipients()
        self.log(f"Đã xoá nơi nhận: {label}.")

    def form_values(self):
        cfg = {}
        for k, v in self.vars.items():
            val = v.get()
            cfg[k] = val.strip() if isinstance(val, str) else val
        for k in ("interval_min", "gop_phut"):
            try:
                cfg[k] = int(cfg[k])
            except ValueError:
                pass
        cfg["last_version"] = core.APP_VERSION
        cfg["zalo_labels"] = {cid: self.labels[cid] for cid in core.chat_id_list(cfg) if self.labels.get(cid)}
        saved = self.get_cfg()
        for k in core.DEFAULT_TEMPLATES:  # mẫu tin sửa ở cửa sổ riêng → giữ nguyên
            cfg[k] = saved.get(k, "")
        # tên page đã nhớ: giữ nếu vẫn cùng Page ID
        cfg["page_name_cache"] = saved.get("page_name_cache", "") if saved.get("page_id") == cfg["page_id"] else ""
        return cfg

    # ------------------------------------------------------------ hành động
    def open_help(self):
        try:
            os.startfile(core.help_file()) if sys.platform == "win32" else None
        except OSError as e:
            self.log("Không mở được file hướng dẫn.", detail=str(e))

    def report(self, exc_or_msg, detail=None, section=None):
        """Báo lỗi cho người dùng: câu ngắn + (nếu có) hỏi mở hướng dẫn. Chi tiết chỉ vào nhật ký."""
        if isinstance(exc_or_msg, Exception):
            msg, section = core.friendly_error(exc_or_msg)
            detail = detail or f"{type(exc_or_msg).__name__}: {exc_or_msg}"
        else:
            msg = exc_or_msg
        self.events.put(("help", (msg, detail, section)))

    def page_label(self):
        cfg = self.get_cfg()
        return self.monitor.page_name or cfg.get("page_name_cache") or cfg.get("page_id") or "?"

    def remember_page_name(self, name):
        """Nhớ tên page để các tin Zalo (tắt/thoát/cập nhật) hiện tên thay vì ID."""
        cfg = self.get_cfg()
        if name and name != cfg.get("page_id") and name != cfg.get("page_name_cache"):
            with self.cfg_lock:
                self.cfg["page_name_cache"] = name
                snapshot = dict(self.cfg)
            try:
                core.save_config(snapshot)
            except OSError:
                pass

    def notify_zalo(self, text, wait=False):
        """Báo Zalo về trạng thái app (bật/tắt/thoát/cập nhật). wait=True: chờ tối đa 8 giây."""
        cfg = self.get_cfg()
        if not cfg.get("notify_app_state") or not cfg.get("zalo_token") or not core.chat_id_list(cfg):
            return
        result = []

        def job():
            result.append(core.zalo_send_all(cfg, text))
            if not wait:
                self.events.put(("zalo_result", (text, result[0])))
        t = threading.Thread(target=job, daemon=True)
        t.start()
        if wait:
            t.join(8)
            self.on_zalo_result(text, result[0] if result else ["không kịp gửi (quá 8 giây)"])

    def on_zalo_result(self, text, errs):
        head = text.split(". ")[0]
        if errs:
            self.log("Không gửi được Zalo. Kiểm tra Token bot Zalo và Chat ID.",
                     detail=f"{head} | {'; '.join(errs)}", section=core.HELP_ZALO)
        else:
            self.log(f"Đã báo Zalo: {head}.")

    def get_cfg(self):
        with self.cfg_lock:
            return dict(self.cfg)

    def save(self, quiet=False):
        cfg = self.form_values()
        errors = core.validate_config(cfg)
        if errors:
            messagebox.showwarning(APP_TITLE, "Chưa lưu được:\n\n• " + "\n• ".join(errors))
            return False
        if not self.write_config(cfg):
            return False
        with self.cfg_lock:  # chỉ đổi cài đặt trong app khi đã ghi file thành công (app và file luôn khớp)
            old = self.cfg
            self.cfg = cfg
        changed = [k for k in cfg if k != "last_version" and old.get(k) != cfg[k]]
        names = {"page_token": "Page Token", "zalo_token": "Token Zalo", "page_id": "Page ID",
                 "zalo_chat_ids": "nơi nhận Zalo", "zalo_labels": "tên nơi nhận",
                 "interval_min": "chu kỳ nhắc", "gop_phut": "gộp tin"}
        if changed:
            shown = [names.get(k, k) + ("" if "token" in k or k.startswith("zalo_") else f"={cfg[k]}")
                     for k in changed]
            self.log("Đổi cài đặt: " + ", ".join(shown))
        try:
            core.set_autostart(cfg["autostart_windows"])
        except OSError as e:
            self.log("Không cài được tự mở cùng Windows.", detail=str(e))
        with self.monitor_lock:
            self.monitor.page_name = None  # đổi page → lấy lại tên
            if self.monitor.running:
                # áp dụng cài đặt mới nhưng KHÔNG gửi tin ngay: chỉ dời lịch nếu chu kỳ mới ngắn hơn
                soon = self.monitor.clock() + core.timedelta(minutes=int(cfg["interval_min"]))
                if self.monitor.next_run is None or soon < self.monitor.next_run:
                    self.monitor.next_run = soon
        self.log("Đã lưu cài đặt.")
        if not quiet:
            messagebox.showinfo(APP_TITLE, "Đã lưu cài đặt.")
        return True

    def write_config(self, cfg):
        """Ghi file cài đặt; lỗi (ổ đầy, file bị khoá…) thì báo người dùng và trả về False."""
        try:
            core.save_config(cfg)
            return True
        except OSError as e:
            self.log("Không lưu được cài đặt.", detail=str(e))
            messagebox.showerror(APP_TITLE, "Không lưu được cài đặt (ổ đĩa đầy hoặc file đang bị khoá).\n"
                                            "Cài đặt cũ vẫn giữ nguyên. Thử lại sau.")
            return False

    def toggle(self, force_on=False):
        with self.monitor_lock:
            running = self.monitor.running
        if running and not force_on:
            with self.monitor_lock:
                self.monitor.stop()
            self.set_status("off", "Đã tắt theo dõi.")
            self.log("TẮT theo dõi (bấm tay).")
            self.notify_zalo(core.msg_app_off(self.page_label()))
            return
        if not force_on:
            if self.has_unsaved() and not self.save(quiet=True):
                return
            errors = core.validate_config(self.get_cfg())
            if errors:
                messagebox.showwarning(APP_TITLE, "Cần điền đủ cài đặt:\n\n• " + "\n• ".join(errors))
                return
        with self.monitor_lock:
            self.monitor.start()
        self.set_status("running", "Đang kiểm tra lần đầu…")
        cfg = self.get_cfg()
        self.log(f"BẬT theo dõi ({'tự bật khi mở app' if force_on else 'bấm tay'}): "
                 f"nhắc tin chưa đọc mỗi {cfg['interval_min']} phút"
                 + (f", giờ làm {cfg['work_start']}–{cfg['work_end']}" if cfg.get('work_hours_only') else ", cả ngày")
                 + ".")

        with self.monitor_lock:
            resumed = self.monitor.resumed_info()
        if resumed:
            self.log(f"Nhắc tiếp đợt đang dở: đã nhắc {resumed[0]} lần trước khi app tắt, lần tới là lần {resumed[0] + 1}.")

        def announce():  # lấy tên page trước rồi mới báo Zalo
            name = self.page_label()
            if name == cfg["page_id"]:
                try:
                    name = core.fetch_page_name(cfg["page_id"], cfg["page_token"])
                    self.events.put(("page_name", name))
                except (core.FbError, core.NetError):
                    pass
            self.notify_zalo(core.msg_app_on(name, cfg["interval_min"], core.APP_VERSION, resumed=resumed))
        threading.Thread(target=announce, daemon=True).start()

    def check_now(self):
        with self.monitor_lock:
            running = self.monitor.running
            if running:
                self.monitor.request_now()
        if running:
            self.log("Đếm tin ngay = nhắc ngay (còn tin chưa đọc thì báo Zalo, chu kỳ tính lại từ bây giờ)…")
            return
        cfg = self.form_values()
        if not cfg["page_id"] or not cfg["page_token"]:
            messagebox.showwarning(APP_TITLE, "Cần Page ID và Page Token trước.")
            return
        self.log("Đang đếm tin (app đang TẮT nên chỉ xem, không gửi Zalo)…")

        def job():
            try:
                name = core.fetch_page_name(cfg["page_id"], cfg["page_token"])
                summary = core.fetch_summary(cfg["page_id"], cfg["page_token"])
                convs, msgs = summary["khach"], summary["tin"]
                luot = core.luot_of(summary, int(cfg.get("gop_phut", 15)))
                self.events.put(("count_off", f"{datetime.now(core.VN_TZ):%H:%M} – đếm tay: {convs} khách chờ trả lời "
                                              f"({luot} lượt nhắn). App đang TẮT, không gửi Zalo."))
                self.events.put(("page_name", name))
                self.events.put(("info", f"Fanpage {name}: {convs} khách chờ trả lời ({luot} lượt nhắn).\n\n"
                                         "App đang TẮT nên không gửi Zalo. Bấm BẬT theo dõi để được nhắc."))
            except (core.FbError, core.NetError) as e:
                self.report(e)
        threading.Thread(target=job, daemon=True).start()

    def edit_templates(self):
        """Cửa sổ sửa mẫu tin Zalo: có mặc định, biến {…}, xem trước."""
        win = tk.Toplevel(self.root)
        win.title("Mẫu tin Zalo")
        frm = ttk.Frame(win, padding=12)
        frm.pack(fill="both", expand=True)
        cfg = self.get_cfg()
        names = {"tpl_remind": "🚩 Khi còn tin chưa đọc (mỗi lần nhắc)",
                 "tpl_cleared": "✅ Khi đã đọc hết"}
        boxes = {}
        for i, (key, title) in enumerate(names.items()):
            ttk.Label(frm, text=title, font=("Segoe UI", 10, "bold")).grid(row=i * 2, column=0, sticky="w", pady=(6, 2))
            t = tk.Text(frm, height=6, width=56, font=("Segoe UI", 10), wrap="word", undo=True)
            t.insert("1.0", core.template_of(cfg, key))
            t.grid(row=i * 2 + 1, column=0, sticky="we")
            boxes[key] = t

        vars_text = "Biến dùng được (gõ cả dấu ngoặc):\n" + "\n".join(
            f"{{{k}}} – {v}" for k, v in core.TEMPLATE_VARS.items())
        ttk.Label(frm, text=vars_text, justify="left", foreground="#374151").grid(
            row=0, column=1, rowspan=4, sticky="nw", padx=(14, 0), pady=(6, 0))
        ttk.Label(frm, text="Xem trước (số liệu mẫu):", font=("Segoe UI", 10, "bold")).grid(
            row=4, column=1, sticky="sw", padx=(14, 0))
        preview = tk.Text(frm, height=6, width=44, font=("Segoe UI", 10), wrap="word",
                          state="disabled", background="#f3f4f6")
        preview.grid(row=5, column=1, sticky="nwe", padx=(14, 0))
        focus = {"key": "tpl_remind"}

        def show_preview(key=None):
            key = key or focus["key"]
            focus["key"] = key
            text = core.render(boxes[key].get("1.0", "end-1c"), core.SAMPLE_VALUES)
            preview.configure(state="normal")
            preview.delete("1.0", "end")
            preview.insert("1.0", text)
            preview.configure(state="disabled")
        for key, t in boxes.items():
            t.bind("<KeyRelease>", lambda e, k=key: show_preview(k))
            t.bind("<FocusIn>", lambda e, k=key: show_preview(k))
        show_preview()

        def reset():
            if choose(win, "Đưa các mẫu về mặc định?", [("yes", "Về mặc định"), ("no", "Hủy")]) != "yes":
                return
            for key, t in boxes.items():
                t.delete("1.0", "end")
                t.insert("1.0", core.DEFAULT_TEMPLATES[key])
            show_preview()

        def save():
            texts = {k: t.get("1.0", "end-1c").strip("\n") for k, t in boxes.items()}
            bad = sorted({v for txt in texts.values() for v in core.unknown_vars(txt)})
            if bad and choose(win, "Có biến không nhận ra: " + ", ".join("{" + b + "}" for b in bad) +
                              "\nChúng sẽ hiện nguyên chữ trong tin Zalo.",
                              [("fix", "Quay lại sửa"), ("keep", "Vẫn lưu")]) != "keep":
                return
            # trùng mặc định thì lưu rỗng (sau này mặc định đổi vẫn theo)
            new = {k: "" if txt == core.DEFAULT_TEMPLATES[k] else txt for k, txt in texts.items()}
            snapshot = dict(self.get_cfg(), **new)
            if not self.write_config(snapshot):
                return
            with self.cfg_lock:
                self.cfg.update(new)
            changed = [names[k] for k in texts if snapshot[k]]
            self.log("Đã lưu mẫu tin Zalo" + (f" (đang dùng mẫu riêng: {len(changed)}/{len(names)})." if changed else " (mặc định)."))
            win.destroy()

        btns = ttk.Frame(frm)
        btns.grid(row=6, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(btns, text="Về mặc định", command=reset).pack(side="left", padx=4)
        ttk.Button(btns, text="Hủy", command=win.destroy).pack(side="left", padx=4)
        ttk.Button(btns, text="Lưu mẫu", command=save).pack(side="left", padx=4)

    def verify_page(self):
        """Chỉ kiểm tra Page ID + Page Token đang điền. Không tự điền/sửa gì."""
        cfg = self.form_values()
        if not cfg["page_id"] or not cfg["page_token"]:
            messagebox.showwarning(APP_TITLE, "Cần điền cả Page ID và Page Token trước.")
            return
        self.log("Đang kiểm tra Page ID + Page Token…")

        def job():
            try:
                name = core.verify_page(cfg["page_id"], cfg["page_token"])
                self.events.put(("info", f"✔ Page ID và Page Token khớp nhau, dùng được.\n"
                                         f"Fanpage: {name}\n\nNếu vừa sửa, nhớ bấm Lưu cài đặt."))
            except (core.FbError, core.NetError) as e:
                self.report(e)
        threading.Thread(target=job, daemon=True).start()

    def test_zalo(self):
        cfg = self.form_values()
        if not cfg["zalo_token"] or not core.chat_id_list(cfg):
            messagebox.showwarning(APP_TITLE, "Cần Token bot Zalo và ít nhất 1 nơi nhận.")
            return
        self.log("Đang gửi thử Zalo…")

        def job():
            now = datetime.now(core.VN_TZ)
            errs = core.zalo_send_all(cfg, None, per_recipient=lambda label: core.msg_test(now, label))
            if errs:
                self.report("Không gửi được Zalo. Kiểm tra Token bot Zalo và Chat ID.",
                            detail="; ".join(errs), section=core.HELP_ZALO)
            else:
                names = ", ".join(core.recipient_label(cfg, c) for c in core.chat_id_list(cfg))
                self.events.put(("info", f"Đã gửi tin thử tới: {names}.\n\nMở Zalo kiểm tra: mỗi nơi nhận 1 tin ghi đúng tên của nơi đó."))
        threading.Thread(target=job, daemon=True).start()

    def find_chat_ids(self):
        cfg = self.form_values()
        if not cfg["zalo_token"]:
            messagebox.showwarning(APP_TITLE, "Cần điền Token bot Zalo trước.")
            return
        ChatPicker(self, cfg["zalo_token"])

    # ------------------------------------------------------------ luồng nền
    def serve_lock(self):
        """Trả lời bản mở sau: VERSION → báo bản của mình; SHOW → hiện cửa sổ; QUIT → nhường bản mới."""
        self.lock.settimeout(1)
        while not self.quit_event.is_set():
            try:
                conn, _ = self.lock.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            action = None
            with conn:
                conn.settimeout(3)
                try:
                    cmd, _, other = conn.recv(64).decode(errors="ignore").strip().partition(" ")
                    if cmd == "VERSION":
                        reply = core.APP_VERSION
                    elif cmd == "SHOW":
                        reply, action = "OK", ("show", other)
                    elif cmd == "QUIT":
                        ver, _, key = other.partition(" ")
                        # chỉ nhường cho bản MỚI HƠN của chính người dùng này (biết instance.key)
                        if hmac.compare_digest(key.encode(), core.instance_key().encode()) and \
                                core.version_tuple(ver) > core.version_tuple(core.APP_VERSION):
                            reply, action = "OK", ("replace", ver)
                        else:
                            reply = "NO"
                    else:
                        reply = "NO"
                    conn.sendall(f"{reply}\n".encode())
                    conn.recv(64)  # chờ bên kia đóng trước
                except OSError:
                    pass
            if action:
                self.events.put(action)
                if action[0] == "replace":
                    return

    def worker(self):
        while not self.quit_event.is_set():
            with self.monitor_lock:
                due = self.monitor.due()
            if due:
                try:
                    self.monitor.run_once()
                except Exception as e:  # không để luồng chết
                    self.events.put(("log", ("Có lỗi không lường trước. App sẽ tự thử lại.", repr(e), None)))
                    with self.monitor_lock:
                        if self.monitor.running:
                            self.monitor.next_run = self.monitor.clock() + core.timedelta(minutes=2)
            self.quit_event.wait(1)

    def pump_events(self):
        try:
            while True:
                kind, data = self.events.get_nowait()
                if kind == "log":
                    if isinstance(data, tuple):
                        self.log(*data)
                    else:
                        self.log(data)
                elif kind == "help":
                    msg, detail, section = data
                    self.log(msg, detail=detail, section=section)
                    if section and choose(self.root, f"{msg}\n\nCách sửa: xem {section} trong Hướng dẫn.",
                                          [("help", f"Mở hướng dẫn ({section})"), ("later", "Để sau")]) == "help":
                        self.open_help()
                    elif not section:
                        messagebox.showwarning(APP_TITLE, msg)
                elif kind == "count_off":
                    with self.monitor_lock:
                        running = self.monitor.running
                    if not running:
                        self.set_status("off", data)
                elif kind == "page_name":
                    self.remember_page_name(data)
                elif kind == "status":
                    with self.monitor_lock:
                        running = self.monitor.running
                        name = self.monitor.page_name
                    self.remember_page_name(name)
                    if running:
                        self.set_status(*data)
                elif kind == "info":
                    self.log(data.split("\n")[0])
                    messagebox.showinfo(APP_TITLE, data)
                elif kind == "warn":
                    self.log(data.replace("\n", " "))
                    messagebox.showwarning(APP_TITLE, data)
                elif kind == "zalo_result":
                    self.on_zalo_result(*data)
                elif kind == "tray":
                    self.on_tray(data)
                elif kind == "show":
                    self.log(f"Có người mở thêm app (bản {data or '?'}) → chỉ đưa cửa sổ này lên, không chạy thêm bản nữa.")
                    self.show_window()
                elif kind == "replace":
                    self.log(f"Bản mới {data} đã được mở và xác nhận thay thế → bản {core.APP_VERSION} tự tắt.")
                    self.quit_event.set()
                    self.root.destroy()
                    return
        except queue.Empty:
            pass
        with self.monitor_lock:
            nxt = self.monitor.next_run if self.monitor.running else None
        self.next_label.configure(text=f"Lần kiểm tra tới: {nxt:%H:%M:%S}" if nxt else "")
        self.root.after(500, self.pump_events)

    # ------------------------------------------------------------ khay góc phải
    def setup_tray(self):
        if pystray is None:
            self.log("Không có icon khay (thiếu thư viện) – thu nhỏ sẽ xuống thanh tác vụ.")
            return
        ev = self.events

        def toggle_text(item):
            return "TẮT theo dõi" if self.monitor.running else "BẬT theo dõi"
        menu = pystray.Menu(
            pystray.MenuItem("Mở cửa sổ", lambda *_: ev.put(("tray", "open")), default=True),
            pystray.MenuItem("Đếm tin ngay", lambda *_: ev.put(("tray", "count"))),
            pystray.MenuItem(toggle_text, lambda *_: ev.put(("tray", "toggle"))),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Thoát", lambda *_: ev.put(("tray", "quit"))),
        )
        try:
            self.tray = pystray.Icon("NhacTinFanpage", tray_image(TRAY_COLORS["off"]),
                                     f"{APP_TITLE} – đang tắt", menu)
            self.tray.run_detached()
        except Exception as e:  # noqa: BLE001
            self.tray = None
            self.log("Không tạo được icon khay – thu nhỏ sẽ xuống thanh tác vụ.", detail=repr(e))

    def update_tray(self, state, detail):
        if not self.tray:
            return
        try:
            self.tray.icon = tray_image(TRAY_COLORS.get(state, TRAY_DEFAULT))
            self.tray.title = f"{APP_TITLE} – {detail}"[:120]  # Windows giới hạn ~128 ký tự
            self.tray.update_menu()
        except Exception:  # noqa: BLE001
            pass

    def hide_window(self):
        if self.tray:
            self.root.withdraw()
            if not self.tray_tip_shown:
                self.tray_tip_shown = True
                try:
                    self.tray.notify("App vẫn đang chạy ở góc phải màn hình (icon lá cờ). "
                                     "Bấm đúp vào icon để mở lại.", APP_TITLE)
                except Exception:  # noqa: BLE001
                    pass
        else:
            self.root.iconify()

    def show_window(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def on_tray(self, action):
        if action == "open":
            self.show_window()
        elif action == "count":
            self.check_now()
        elif action == "toggle":
            self.toggle()
        elif action == "quit":
            self.show_window()
            self.on_close(from_tray=True)

    def set_status(self, state, detail):
        color, title = COLORS.get(state, COLORS["warn"])
        self.status_label.configure(text=title, fg=color)
        self.detail_label.configure(text=detail)
        self.update_tray(state, detail)
        on = state != "off"
        self.toggle_btn.configure(text="TẮT theo dõi" if on else "BẬT theo dõi",
                                  bg="#fee2e2" if on else "#dcfce7")

    def log(self, msg, detail=None, section=None):
        """Màn hình: câu ngắn. File nhat_ky.txt: thêm chi tiết kỹ thuật (để gỡ lỗi)."""
        stamp = f"{datetime.now(core.VN_TZ):%d/%m/%Y %H:%M:%S}"
        shown = msg + (f" (Hướng dẫn: {section})" if section else "")
        self.log_text.configure(state="normal")
        self.log_text.insert("end", f"{datetime.now(core.VN_TZ):%d/%m %H:%M}  {shown}\n")
        if int(self.log_text.index("end-1c").split(".")[0]) > 300:
            self.log_text.delete("1.0", "50.0")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")
        line = f"{stamp}  [v{core.APP_VERSION}] {shown}" + (f"  || chi tiết: {detail}" if detail else "")
        try:
            path = os.path.join(core.config_dir(), "nhat_ky.txt")
            if os.path.exists(path) and os.path.getsize(path) > 1_000_000:  # >1 MB → cất bản cũ
                os.replace(path, os.path.join(core.config_dir(), "nhat_ky_cu.txt"))
            with open(path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass

    def on_close(self, from_tray=False):
        if self.has_unsaved():
            ans = choose(self.root, "Có cài đặt đã sửa nhưng CHƯA LƯU.",
                         [("save", "Lưu rồi tiếp tục"), ("drop", "Bỏ thay đổi"), ("back", "Quay lại")])
            if ans == "back":
                return
            if ans == "save" and not self.save(quiet=True):
                return
            if ans == "drop":
                self.fill_form()
        with self.monitor_lock:
            running = self.monitor.running
        where = "icon lá cờ ở góc phải màn hình" if self.tray else "thanh tác vụ"
        if running:
            buttons = [("quit", "Thoát hẳn"), ("back", "Quay lại")] if from_tray else \
                [("min", "Thu nhỏ (vẫn nhắc)"), ("quit", "Thoát hẳn"), ("back", "Quay lại")]
            ans = choose(self.root,
                         "App đang theo dõi tin nhắn fanpage.\n\n"
                         + ("" if from_tray else f"Thu nhỏ: app vẫn chạy ({where}), vẫn nhắc Zalo.\n")
                         + "Thoát hẳn: app tắt, KHÔNG còn nhắc (Zalo sẽ nhận báo đã thoát).",
                         buttons)
            if ans == "back":
                return
            if ans == "min":
                self.hide_window()
                self.log(f"Thu nhỏ ({where}), vẫn đang theo dõi.")
                return
            self.log("THOÁT app khi đang theo dõi (bấm tay).")
            self.notify_zalo(core.msg_app_exit(self.page_label()), wait=True)
        else:
            self.log("THOÁT app.")
        self.quit_event.set()
        if self.tray:
            try:
                self.tray.stop()
            except Exception:  # noqa: BLE001
                pass
        self.root.destroy()


def main():
    if sys.platform == "win32":
        try:  # chữ nét trên màn hình độ phân giải cao
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    minimized = "--minimized" in sys.argv
    me = core.APP_VERSION
    lock = try_lock()
    replaced_from = None
    if lock is None:
        running = instance_request("VERSION")
        r = tk.Tk(); r.withdraw()
        if running is None:
            messagebox.showwarning(
                APP_TITLE,
                "Đang có một bản Nhắc tin Fanpage RẤT CŨ chạy trên máy này, không tự tắt được.\n\n"
                "Hãy tắt bản đó: mở cửa sổ của nó → bấm X → chọn thoát hẳn. Rồi mở lại app này.")
            return
        mine, theirs = core.version_tuple(me), core.version_tuple(running)
        if mine > theirs:
            ok = minimized or choose(
                r,
                f"Máy này đang chạy bản {running}.\nBạn vừa mở bản MỚI HƠN: {me}.\n\n"
                f"Thay bằng bản mới: bản {running} tự tắt, bản {me} chạy thay (cài đặt giữ nguyên).\n"
                f"Giữ bản cũ: bản {running} tiếp tục chạy, đóng bản mới.",
                [("new", f"Thay bằng bản {me}"), ("old", f"Giữ bản {running}")]) == "new"
            if not ok:
                instance_request(f"SHOW {me}")
                return
            if instance_request(f"QUIT {me} {core.instance_key()}") == "OK":
                for _ in range(30):  # chờ bản cũ tắt hẳn (tối đa 15 giây)
                    time.sleep(0.5)
                    lock = try_lock()
                    if lock:
                        break
            if lock is None:
                messagebox.showerror(APP_TITLE, f"Bản {running} không chịu tắt. Hãy tắt nó bằng tay "
                                                f"(X → Thoát hẳn) rồi mở lại bản {me}.")
                return
            replaced_from = running
            r.destroy()
        else:
            instance_request(f"SHOW {me}")
            if mine == theirs:
                if not minimized:
                    messagebox.showinfo(APP_TITLE, f"App (bản {running}) đang chạy rồi.\n"
                                                   f"Đã đưa cửa sổ của nó lên, không mở thêm.")
            else:
                messagebox.showwarning(
                    APP_TITLE,
                    f"Máy này đang chạy bản MỚI HƠN ({running}).\n"
                    f"Bản bạn vừa mở ({me}) cũ hơn nên sẽ KHÔNG chạy.\n\n"
                    f"Nên xoá file bản cũ để khỏi nhầm.")
            return
    root = tk.Tk()
    App(root, start_minimized=minimized, lock=lock, replaced_from=replaced_from)
    root.mainloop()
    lock.close()


if __name__ == "__main__":
    main()
