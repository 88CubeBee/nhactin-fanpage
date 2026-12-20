"""Nhắc tin Fanpage 2.0 – app chạy ngầm (icon lá cờ ở khay) + giao diện web trên 127.0.0.1.

Chạy: bấm đúp NhacTinFanpage.exe (hoặc file này nếu có Python).
Cờ: --minimized (tự mở cùng Windows: không mở trình duyệt, tự thay bản cũ không hỏi)
    --after-update (bản vừa được nút "Tải và cài" mở lên: tự thay bản cũ không hỏi như --minimized, rồi MỞ
                 giao diện; xoá file bản cũ NhacTinFanpage.old.exe còn sót)
    --smoke     (kiểm tra khởi động: ghi "SMOKE OK port=…" vào nhật ký rồi thoát, mã 0; không hộp thoại.
                 Thiếu NHACTIN_DATA_DIR → từ chối, mã 2. Không chuyển dữ liệu 1.x, không bật page, không gửi tin)
Test/chạy thử: luôn đặt NHACTIN_DATA_DIR và NHACTIN_LOCK_PORT để không đụng dữ liệu thật và bản đang chạy.

Luồng (như 1.x): luồng chính = cửa sổ Tk ẩn + mainloop; icon khay chạy run_detached; menu khay và lệnh
SHOW/QUIT từ cổng khoá CHỈ đẩy sự kiện vào hàng đợi; pump() (root.after 200 ms) xử lý trên luồng chính
(hộp thoại, mở trình duyệt, thoát). Không luồng nào khác đụng tới Tk.
Không có logic nghiệp vụ ở đây: chỉ gọi module + app_shell_helpers.
"""
import hmac
import os
import queue
import socket
import sys
import threading
import time
import webbrowser
from datetime import datetime

import tkinter as tk
from tkinter import messagebox, ttk

import app_shell_helpers as shell
import core
import self_update

try:  # icon ở khay góc phải (cạnh đồng hồ) – thiếu thư viện thì vẫn chạy, thoát bằng nút Thoát trên giao diện
    import pystray
    from PIL import Image, ImageDraw
except Exception:  # noqa: BLE001
    pystray = None

APP_TITLE = shell.APP_TITLE
TRAY_REFRESH_SECONDS = 5
REPLACE_WAIT_TRIES = 30  # x 0.5 s = chờ bản cũ tắt tối đa 15 giây


def tray_image(rgb):
    """Icon lá cờ 64x64 (giống icon fanpage), màu theo trạng thái."""
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((10, 4, 16, 62), radius=3, fill=(55, 65, 81, 255))           # cán cờ
    d.polygon([(16, 6), (58, 6), (48, 20), (58, 34), (16, 34)], fill=rgb + (255,))  # lá cờ
    return img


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
    win.focus_force()
    win.grab_set()
    win.wait_window()
    return result["v"]


# ---------------------------------------------------------------- khoá 1 bản / máy (giao thức 1.x)

def try_lock():
    """Giữ cổng làm khoá + kênh nhận lệnh từ bản mở sau."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", shell.lock_port()))
        s.listen(5)
    except OSError:
        s.close()
        return None
    return s


def instance_request(cmd):
    """Gửi 1 lệnh tới bản đang chạy: VERSION | SHOW <bản> | QUIT <bản> <khoá>. Trả lời hoặc None."""
    try:
        with socket.create_connection(("127.0.0.1", shell.lock_port()), timeout=3) as c:
            c.settimeout(5)
            c.sendall(f"{cmd}\n".encode())
            return c.recv(64).decode(errors="ignore").strip() or None
    except OSError:
        return None


def serve_lock(lock, events, stop):
    """Trả lời bản mở sau: VERSION → bản của mình; SHOW → mở giao diện; QUIT → nhường bản mới hơn."""
    lock.settimeout(1)
    while not stop.is_set():
        try:
            conn, _ = lock.accept()
        except socket.timeout:
            continue
        except OSError:  # cổng khoá đã đóng (đang thoát)
            return
        action = None
        with conn:
            conn.settimeout(3)
            try:
                cmd, _, other = conn.recv(64).decode(errors="ignore").strip().partition(" ")
                if cmd == "VERSION":
                    reply = core.APP_VERSION
                elif cmd == "SHOW":
                    reply, action = "OK", ("show",)
                elif cmd == "QUIT":
                    ver, _, key = other.partition(" ")
                    # chỉ nhường cho bản MỚI HƠN của chính người dùng này (biết instance.key)
                    if hmac.compare_digest(key.encode(), core.instance_key().encode()) and \
                            core.version_tuple(ver) > core.version_tuple(core.APP_VERSION):
                        reply = "OK"
                        action = ("quit", False, f"Bản mới {ver} đã được mở và xác nhận thay thế → "
                                                 f"bản {core.APP_VERSION} tự tắt.")
                    else:
                        reply = "NO"
                else:
                    reply = "NO"
                conn.sendall(f"{reply}\n".encode())
                conn.recv(64)  # chờ bên kia đóng trước
            except OSError:
                pass
        if action:
            events.put(action)
            if action[0] == "quit":
                return


def negotiate(me, minimized):
    """Đã có bản khác giữ cổng khoá. Trả về socket khoá nếu bản này được chạy, None nếu bản này phải thoát."""
    running = instance_request("VERSION")
    decision = shell.decide_on_existing(me, running)
    root = tk.Tk()
    root.withdraw()
    try:
        if decision == "too_old_unknown":
            messagebox.showwarning(
                APP_TITLE,
                "Đang có một bản Nhắc tin Fanpage RẤT CŨ chạy trên máy này, không tự tắt được.\n\n"
                "Hãy tắt bản đó: mở cửa sổ của nó → bấm X → chọn thoát hẳn. Rồi mở lại app này.")
            return None
        if decision == "show_and_exit":
            if not minimized:  # tự mở cùng Windows khi đã có bản chạy: không bật trình duyệt bất ngờ
                instance_request(f"SHOW {me}")
            if core.version_tuple(running) > core.version_tuple(me):
                messagebox.showwarning(
                    APP_TITLE,
                    f"Máy này đang chạy bản MỚI HƠN ({running}).\n"
                    f"Bản bạn vừa mở ({me}) cũ hơn nên sẽ KHÔNG chạy.\n\n"
                    f"Nên xoá file bản cũ để khỏi nhầm.")
            return None
        ok = minimized or choose(
            root,
            f"Máy này đang chạy bản {running}.\nBạn vừa mở bản MỚI HƠN: {me}.\n\n"
            f"Thay bằng bản mới: bản {running} tự tắt, bản {me} chạy thay (cài đặt giữ nguyên).\n"
            f"Giữ bản cũ: bản {running} tiếp tục chạy, đóng bản mới.",
            [("new", f"Thay bằng bản {me}"), ("old", f"Giữ bản {running}")]) == "new"
        if not ok:
            instance_request(f"SHOW {me}")
            return None
        lock = None
        if instance_request(f"QUIT {me} {core.instance_key()}") == "OK":
            for _ in range(REPLACE_WAIT_TRIES):  # chờ bản cũ tắt hẳn
                time.sleep(0.5)
                lock = try_lock()
                if lock:
                    break
        if lock is None:
            messagebox.showerror(APP_TITLE, f"Bản {running} không chịu tắt. Hãy tắt nó bằng tay "
                                            f"(Thoát hẳn) rồi mở lại bản {me}.")
        return lock
    finally:
        root.destroy()


# ---------------------------------------------------------------- chạy app

def _startup_failed(data_dir, what, err, quiet):
    """Lỗi trước khi có nhật ký đầy đủ: ghi 1 dòng vào nhat_ky.txt và báo người dùng (trừ --smoke)."""
    try:
        with open(os.path.join(data_dir, "nhat_ky.txt"), "a", encoding="utf-8") as f:
            f.write(f"{datetime.now(core.VN_TZ):%d/%m %H:%M:%S}  {what}  | {err!r}\n")
    except OSError:
        pass
    if not quiet:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(APP_TITLE, f"{what}\n\nTắt máy mở lại thử. Vẫn bị thì gửi file nhat_ky.txt cho quản lý.")
        root.destroy()


def _every(seconds, fn, stop, log, name):
    """Gọi fn mỗi `seconds` giây trong luồng nền tới khi stop; lỗi chỉ ghi nhật ký, luồng không chết."""
    def run():
        while not stop.is_set():
            try:
                fn()
            except Exception as e:  # noqa: BLE001
                log("Có lỗi không lường trước. App sẽ tự thử lại.", detail=f"{name}: {e!r}", level="error")
            stop.wait(seconds)
    threading.Thread(target=run, name=name, daemon=True).start()


def run_app(lock, minimized, smoke, after_update=False, test_update_api=None):
    me = core.APP_VERSION
    data_dir = core.config_dir()
    events = queue.Queue()
    stop = threading.Event()
    open_url = webbrowser.open
    try:
        services, runner, jobs, store, log = shell.build_services(
            data_dir, request_quit=lambda: events.put(("quit", True, "THOÁT app (nút Thoát trên giao diện).")),
            open_url=open_url, migrate=not smoke, check_updates=not smoke)
    except Exception as e:  # noqa: BLE001
        lock.close()
        _startup_failed(data_dir, "App không khởi động được (không mở được dữ liệu).", e, smoke)
        return 1
    how = "sau khi tải và cài bản mới" if after_update else ("tự khởi động cùng Windows" if minimized else "mở tay")
    log(f"Mở app bản {me} ({how}{', kiểm tra khởi động' if smoke else ''}).", detail=f"thư mục dữ liệu: {data_dir}")
    if test_update_api:
        log("Chạy thử: kiểm tra và tải bản mới từ máy chủ thử, không phải GitHub.", detail=test_update_api,
            level="warn")
    # Bản exe: xoá NhacTinFanpage.old.exe của lần "Tải và cài" trước (bản cũ có thể còn đang tắt → thử lại vài lần).
    if getattr(sys, "frozen", False) and not smoke:
        threading.Thread(target=self_update.cleanup_old_with_retry, args=(sys.executable, log),
                         name="cleanup-old", daemon=True).start()

    try:
        import web_server  # module của giao diện web (chỉ import khi chạy app thật)
        server, port = web_server.make_server(services)
    except Exception as e:  # noqa: BLE001
        log("Không mở được cổng cho giao diện.", detail=repr(e), level="error")
        lock.close()
        store.close()
        _startup_failed(data_dir, "App không mở được giao diện (các cổng 47812–47821 đều bận).", e, smoke)
        return 1

    # 4) các luồng nền. --smoke: không chạy vòng nhắc tin (không gọi Facebook, không gửi Zalo).
    if not smoke:
        _every(1, runner.tick, stop, log, "runner-tick")
    jobs.start()
    _every(30, jobs.tick, stop, log, "jobs-tick")
    threading.Thread(target=server.serve_forever, name="web", daemon=True).start()
    threading.Thread(target=serve_lock, args=(lock, events, stop), name="lock", daemon=True).start()

    # 5) bật các page đang bật; 6) tin "bắt đầu" + tin cập nhật (luồng nền: mạng chậm không làm chậm lúc mở).
    # --smoke: bỏ cả hai (không bật page, không gửi tin, không ghi last_version).
    if not smoke:
        try:
            started = runner.start_all()
        except Exception as e:  # noqa: BLE001
            started = []
            log("Không bật được các page.", detail=repr(e), level="error")
        prev = store.get_settings().get("last_version", "")
        threading.Thread(target=shell.startup_notices, name="startup-notices", daemon=True,
                         args=(services.notify, runner, store, log, started, prev, me)).start()

    # 7) lối tắt khởi động luôn trỏ vào bản đang chạy (bản mới nhất)
    try:
        services.set_autostart(store.get_settings().get("autostart_windows") == "1")
    except OSError as e:
        log("Không cài được tự mở cùng Windows.", detail=repr(e), level="warn")

    tray = {"icon": None, "state": None}

    def finish(code):
        stop.set()
        if tray["icon"] is not None:
            try:
                tray["icon"].stop()
            except Exception:  # noqa: BLE001
                pass
        close = getattr(log, "close", None)
        if close:
            close()
        os._exit(code)

    # 8) --smoke: chứng minh khởi động trọn vẹn rồi thoát (không hộp thoại, không tin thoát)
    if smoke:
        log(f"SMOKE OK port={port}")
        shell.run_exit_sequence(runner, services.notify, lock, store, exit_fn=finish, send_notice=False)
        return 0

    def open_ui():
        try:
            open_url(services.auth.new_login_url())
        except Exception as e:  # noqa: BLE001
            log("Không mở được trình duyệt.", detail=repr(e), level="warn")

    # 9) mở giao diện (trừ khi tự mở cùng Windows)
    if not minimized:
        open_ui()

    root = tk.Tk()
    root.withdraw()
    root.report_callback_exception = lambda exc, val, tb: log(
        "Có lỗi không lường trước.", detail=repr(val), level="error")

    # 10) icon khay; lỗi → vẫn chạy, thoát bằng nút Thoát trên giao diện
    try:
        if pystray is None:
            raise RuntimeError("thiếu thư viện pystray/pillow")
        menu = pystray.Menu(
            pystray.MenuItem("Mở giao diện", lambda *_: events.put(("open",)), default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Thoát hẳn", lambda *_: events.put(("quit_ask",))),
        )
        state = runner.tray_state()
        icon = pystray.Icon("NhacTinFanpage", tray_image(shell.tray_rgb(state)), shell.tooltip(runner.states()), menu)
        icon.run_detached()
        tray["icon"], tray["state"] = icon, state
    except Exception as e:  # noqa: BLE001
        log("Không tạo được icon khay.", detail=repr(e), level="warn")
        try:
            services.banners.append(shell.BANNER_TRAY_FAILED)
        except Exception as e2:  # noqa: BLE001
            log("Không hiện được thông báo trên giao diện.", detail=repr(e2), level="warn")

    limiter = shell.ShowLimiter()
    exiting = {"v": False}
    last_refresh = {"t": 0.0}

    def do_exit(send_notice, text):
        if exiting["v"]:
            return
        exiting["v"] = True
        log(text)
        stop.set()
        shell.run_exit_sequence(runner, services.notify, lock, store, exit_fn=finish, send_notice=send_notice)

    def handle(ev):
        kind = ev[0]
        if kind == "show":
            if limiter.allow():
                log("Có người mở thêm app → chỉ mở giao diện, không chạy thêm bản nữa.")
                open_ui()
        elif kind == "open":
            open_ui()
        elif kind == "quit_ask":
            ans = choose(root,
                         "App đang theo dõi tin nhắn fanpage.\n\n"
                         "Thoát hẳn: app tắt, KHÔNG còn nhắc (Zalo sẽ nhận báo đã thoát).",
                         [("quit", "Thoát hẳn"), ("back", "Quay lại")])
            if ans == "quit":
                do_exit(True, "THOÁT app (bấm Thoát hẳn ở khay).")
        elif kind == "quit":
            do_exit(ev[1], ev[2])

    def refresh_tray():
        icon = tray["icon"]
        if icon is None or time.monotonic() - last_refresh["t"] < TRAY_REFRESH_SECONDS:
            return
        last_refresh["t"] = time.monotonic()
        try:
            state = runner.tray_state()
            if state != tray["state"]:
                icon.icon = tray_image(shell.tray_rgb(state))
                tray["state"] = state
            icon.title = shell.tooltip(runner.states())
        except Exception as e:  # noqa: BLE001
            log("Không cập nhật được icon khay.", detail=repr(e), level="warn")

    def pump():
        try:
            while True:
                handle(events.get_nowait())
        except queue.Empty:
            pass
        finally:
            refresh_tray()
            root.after(200, pump)

    # 11) vòng chính
    root.after(200, pump)
    root.mainloop()
    return 0


def main():
    if sys.platform == "win32":
        try:  # chữ nét trên màn hình độ phân giải cao
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            pass
    minimized = "--minimized" in sys.argv
    after_update = self_update.AFTER_UPDATE_FLAG in sys.argv
    smoke = "--smoke" in sys.argv
    if smoke and not os.environ.get("NHACTIN_DATA_DIR"):
        # Kiểm tra khởi động không bao giờ được đụng dữ liệu thật.
        print("--smoke cần NHACTIN_DATA_DIR (thư mục tạm) và NHACTIN_LOCK_PORT khác 47811.", file=sys.stderr)
        return 2
    # Chỉ khi chạy thử (có NHACTIN_DATA_DIR + NHACTIN_UPDATE_API trỏ 127.0.0.1); bản dùng thật luôn hỏi GitHub.
    test_update_api = self_update.apply_test_override()
    lock = try_lock()
    if lock is None:
        if smoke:  # kiểm tra khởi động không bao giờ hiện hộp thoại
            return 1
        # --after-update: người dùng đã bấm "Tải và cài" → thay bản cũ không hỏi (như tự mở cùng Windows)
        lock = negotiate(core.APP_VERSION, minimized or after_update)
        if lock is None:
            return 0
    return run_app(lock, minimized and not after_update, smoke, after_update, test_update_api)


if __name__ == "__main__":
    sys.exit(main())
