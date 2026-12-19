"""Phần logic của khung app (nhactin_app.pyw) không cần tkinter/pystray – test được trên Linux.

- Khoá 1 bản/máy: cổng lock_port() (47811 như 1.x; đổi bằng NHACTIN_LOCK_PORT khi test/chạy thử).
- Khởi động cùng Windows: ghi NhacTinFanpage.cmd (thư mục cách ly khi có NHACTIN_DATA_DIR).
- Thứ tự thoát cố định: dừng page → tin thoát (≤ 8 s) → tắt executor → đóng cổng khoá → đóng CSDL → thoát.
- build_services: nơi DUY NHẤT dựng Services (app và test end-to-end dùng chung). Module của các lane
  khác chỉ được import BÊN TRONG hàm này để file này import được khi các lane đó chưa có.
"""
import os
import sys
import threading
import time
import webbrowser
from datetime import datetime

import core

APP_TITLE = "Nhắc tin Fanpage"
DEFAULT_LOCK_PORT = 47811
STARTUP_FILE_NAME = "NhacTinFanpage.cmd"

TRAY_COLORS = {"off": (156, 163, 175), "unread": (220, 38, 38), "error": (220, 38, 38)}
TRAY_DEFAULT = (249, 115, 22)  # cam: đang theo dõi

BANNER_MIGRATION_FAILED = "Không chuyển được cài đặt cũ"
BANNER_TRAY_FAILED = "Không tạo được icon ở khay – dùng nút Thoát trên giao diện"


def decide_on_existing(mine, running_reply):
    """Bản này (mine) mở ra khi đã có bản khác giữ cổng khoá. running_reply = trả lời VERSION (None = không trả lời).

    too_old_unknown: bản rất cũ không hiểu VERSION → báo người dùng tự tắt.
    ask_replace: bản đang chạy cũ hơn → hỏi có thay không.
    show_and_exit: cùng bản hoặc bản đang chạy mới hơn → nhờ nó mở giao diện, bản này thoát.
    """
    if running_reply is None:
        return "too_old_unknown"
    if core.version_tuple(mine) > core.version_tuple(running_reply):
        return "ask_replace"
    return "show_and_exit"


def lock_port():
    return int(os.environ.get("NHACTIN_LOCK_PORT") or DEFAULT_LOCK_PORT)


def tray_rgb(state):
    """Màu icon khay theo trạng thái xấu nhất (runner.tray_state(): off | ok | unread | error)."""
    return TRAY_COLORS.get(state, TRAY_DEFAULT)


def tooltip(states):
    """Chữ khi rê chuột lên icon khay. states = runner.states() (mỗi page một dict có "status")."""
    n = sum(1 for s in states if s.get("status", "off") != "off")
    return f"{APP_TITLE} – {n} page đang theo dõi"[:120]  # Windows giới hạn ~128 ký tự


def startup_cmd_text(frozen, executable, script):
    """Nội dung NhacTinFanpage.cmd (giống core.set_autostart của 1.x): mở app thu nhỏ khi Windows khởi động."""
    if frozen:
        launch = f'start "" "{executable}" --minimized'
    else:
        pyw = executable.replace("python.exe", "pythonw.exe")
        launch = f'start "" "{pyw}" "{script}" --minimized'
    return "@echo off\r\nchcp 65001 >nul\r\n" + launch + "\r\n"


def autostart_writer(data_dir_env):
    """Hàm bật/tắt tự mở cùng Windows.

    Có NHACTIN_DATA_DIR (test, chạy thử) → chỉ ghi/xoá <thư mục đó>\\startup\\NhacTinFanpage.cmd,
    không bao giờ đụng thư mục Startup thật của Windows. Không có → core.set_autostart (như 1.x).
    """
    if not data_dir_env:
        return lambda on: core.set_autostart(on)
    path = os.path.join(data_dir_env, "startup", STARTUP_FILE_NAME)

    def write(on):
        if on:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            text = startup_cmd_text(bool(getattr(sys, "frozen", False)), sys.executable,
                                    os.path.abspath(sys.argv[0]))
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(text)
        elif os.path.exists(path):
            os.remove(path)
    return write


class ShowLimiter:
    """Lệnh SHOW (mở thêm app) mở trình duyệt tối đa 1 lần mỗi `seconds` giây (chống bị gọi dồn)."""

    def __init__(self, seconds=5, clock=time.monotonic):
        self.seconds, self.clock = seconds, clock
        self._last = None
        self._lock = threading.Lock()

    def allow(self):
        with self._lock:
            now = self.clock()
            if self._last is not None and now - self._last < self.seconds:
                return False
            self._last = now
            return True


def _quietly(fn, *args):
    """Một bước thoát lỗi không được chặn các bước sau (app phải thoát được)."""
    try:
        return fn(*args)
    except Exception:  # noqa: BLE001
        return None


def run_exit_sequence(runner, notify, lock_sock, store, exit_fn=os._exit, notify_timeout=8, send_notice=True):
    """Thoát hẳn theo đúng thứ tự; không bước nào làm kẹt hay chặn việc thoát.

    Tin "đã thoát" gửi trong luồng nền, chờ tối đa notify_timeout giây (mạng chậm vẫn thoát được).
    """
    stopped = _quietly(runner.stop_all) or []
    if send_notice and stopped:
        t = threading.Thread(target=_quietly, args=(notify, "exit", stopped), name="exit-notice", daemon=True)
        t.start()
        t.join(notify_timeout)
    _quietly(runner.shutdown)
    if lock_sock is not None:
        _quietly(lock_sock.close)
    _quietly(store.close)
    exit_fn(0)


def startup_notices(notify, runner, store, log, started, prev, me):
    """Tin lúc mở app: "bắt đầu" cho các page vừa bật, "cập nhật" khi đổi phiên bản (một lần cho mỗi bản).

    last_version ghi bằng set_internal_setting (không qua settings_version) → giao diện lưu cài đặt cùng lúc cũng
    không làm lần ghi này hỏng và tin cập nhật không bị gửi lại ở lần mở sau. Lỗi chỉ ghi nhật ký.
    """
    try:
        if started:
            for err in notify("on", started, resumed=runner.resumed()) or []:
                log("Không gửi được tin bắt đầu theo dõi.", detail=err, level="warn")
        if prev != me:
            if prev:
                log(f"Cập nhật phiên bản: {prev} → {me}.")
                ids = [p["id"] for p in store.list_pages()]
                for err in notify("update", ids, old=prev, new=me) or []:
                    log("Không gửi được tin cập nhật.", detail=err, level="warn")
            store.set_internal_setting("last_version", me)
    except Exception as e:  # noqa: BLE001
        log("Không gửi được tin trạng thái lúc mở app.", detail=repr(e), level="warn")


def _vn_now():
    return datetime.now(core.VN_TZ)


def build_services(data_dir, clock=None, request_quit=None, open_url=None, migrate=True, check_updates=True):
    """Bước 3 khi khởi động: CSDL (cách ly file hỏng) → chuyển từ 1.x → dựng mọi phần → Services.

    Trả về (services, runner, jobs, store, log). Chưa chạy luồng nào (app/test tự start).
    clock: hàm trả về giờ có múi giờ (mặc định giờ VN hiện tại), truyền cho runner và jobs.
    migrate=False (--smoke): không chuyển dữ liệu 1.x. check_updates=False (--smoke): không hỏi GitHub bản mới.
    """
    import app_jobs
    import app_log
    import app_notices
    import migrate_v1
    import new_customer_stats
    import page_runner
    import store as store_mod
    import store_schema
    import topic_jobs
    import update_check
    import web_api
    import web_auth
    import zalo_listener

    clock_now = clock or _vn_now
    db = os.path.join(data_dir, "nhactin.db")
    banners, notes = [], []

    # 1) CSDL hỏng → cất sang nhactin.db.broken-<giờ> TRƯỚC khi xét chuyển dữ liệu 1.x
    conn, quarantined = store_schema.open_db(db)
    conn.close()
    if quarantined:
        banners.append(f"Dữ liệu hỏng, đã cất bản hỏng ở {quarantined} và bắt đầu lại")
        notes.append(("warn", "CSDL hỏng, đã cất riêng và tạo CSDL mới.", quarantined))

    # 2–3) chuyển từ 1.x (config.json + state.json nằm cùng thư mục dữ liệu). Lúc này app CHƯA mở Store nào
    # (kết nối ở bước 1 đã đóng) → migrate tự mở/đóng CSDL của nó. "Hôm nay" của đợt nhắc dở = đồng hồ của app.
    try:
        if migrate and migrate_v1.needs_migration(db, data_dir):
            res = migrate_v1.migrate(db, data_dir, now=clock_now())
            notes.append(("info", f"Đã chuyển cài đặt từ bản 1.x: {res.get('pages', 0)} page, "
                                  f"{res.get('recipients', 0)} nơi nhận.", None))
    except Exception as e:  # noqa: BLE001  (MigrationError hoặc lỗi lạ: app vẫn phải chạy được)
        banners.append(BANNER_MIGRATION_FAILED)
        notes.append(("error", BANNER_MIGRATION_FAILED + ". Lần mở sau app sẽ thử lại.", repr(e)))

    store = store_mod.Store(db)
    log = app_log.AppLog(store, os.path.join(data_dir, "nhat_ky.txt"), secrets=store.secret_values)
    if store.quarantined:  # file hỏng giữa bước 1 và lúc mở (hiếm) – vẫn báo
        banners.append(f"Dữ liệu hỏng, đã cất bản hỏng ở {store.quarantined} và bắt đầu lại")
    for level, text, detail in notes:
        log(text, detail=detail, level=level)

    try:
        topic_jobs.seed_default_dictionary(store)
    except Exception as e:  # noqa: BLE001  (thiếu file từ khoá không được làm app không mở)
        log("Không nạp được bộ từ khoá mặc định.", detail=repr(e), level="warn")

    def on_seen(page_id, ids):
        return new_customer_stats.record_seen(store, page_id, ids, clock_now())

    def notify(kind, ids, **kw):
        station = store.get_settings().get("station_name", "")
        return app_notices.send_grouped(store, core.zalo_send, kind, ids, station, **kw)

    runner = page_runner.PageRunner(store, log, clock=clock, on_seen=on_seen)
    updates = update_check.UpdateChecker(store, log, core.APP_VERSION, notify) if check_updates else None
    jobs = app_jobs.Jobs(store, log, clock=clock, updates=updates)
    services = web_api.Services(
        store=store, runner=runner, jobs=jobs, zalo_listener=zalo_listener.ZaloListener(store, log=log), log=log,
        # WebAuth đo hạn nonce/phiên bằng số giây (time.monotonic), không dùng `clock` (giờ VN) của runner/jobs.
        auth=web_auth.WebAuth(), version=core.APP_VERSION,
        open_url=open_url or webbrowser.open, notify=notify,
        set_autostart=autostart_writer(os.environ.get("NHACTIN_DATA_DIR")),
        request_quit=request_quit or (lambda: None), banners=banners)
    return services, runner, jobs, store, log
