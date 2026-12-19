"""Kiểm tra bản mới trên GitHub Releases, mỗi ngày một lần, và báo cho người dùng.

- Chỉ HỎI phiên bản mới nhất (GitHub API `releases/latest`, bỏ qua bản nháp/thử nghiệm); không tự tải hay cài gì.
  Người dùng tự tải theo hướng dẫn (mục "Lên bản mới").
- Thành công → ghi `update_checked_day` = hôm nay và `update_latest` = bản mới nhất (khoá nội bộ, không làm tab
  giao diện đang mở bị 409). Giao diện so `update_latest` với bản đang chạy để hiện dải "Có bản mới".
- Bản mới chưa từng báo → gửi MỘT tin Zalo (qua notify, gộp theo nơi nhận) rồi ghi `update_notified` = bản đó:
  mỗi bản mới chỉ báo một lần, kể cả khi tắt/mở app nhiều lần. Tin này theo công tắc "Báo Zalo khi bật, tắt…".
- Lỗi mạng / GitHub trả lạ → thử lại sau RETRY_MINUTES; nhật ký ghi tối đa một dòng mỗi ngày.
- Tắt ở Cài đặt (`check_updates` = "0") → không hỏi GitHub, không hiện dải, không gửi tin.
"""
import re
from datetime import timedelta

import core

API_BASE = "https://api.github.com"   # test thay bằng máy chủ giả
REPO = "88CubeBee/nhactin-fanpage"
RELEASES_URL = f"https://github.com/{REPO}/releases/latest"
RETRY_MINUTES = 60
FETCH_TIMEOUT = 15

CHECK_SETTING = "check_updates"
CHECKED_DAY = "update_checked_day"
LATEST = "update_latest"
NOTIFIED = "update_notified"
INTERNAL_KEYS = (CHECKED_DAY, LATEST, NOTIFIED)


def parse_version(text):
    """"v2.1.0" / "2.1.0" → (2, 1, 0); dạng khác (bản thử "2.2.0-beta", chữ lạ) → None."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", str(text or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None


def is_newer(latest, current):
    a, b = parse_version(latest), parse_version(current)
    return bool(a and b and a > b)


def enabled(settings):
    return settings.get(CHECK_SETTING, "1") != "0"


def available(settings, current):
    """Bản mới hơn bản đang chạy mà lần kiểm tra gần nhất thấy (để hiện dải trên giao diện), hoặc None."""
    latest = settings.get(LATEST, "")
    return latest if enabled(settings) and is_newer(latest, current) else None


def fetch_latest(timeout=FETCH_TIMEOUT):
    """Hỏi GitHub bản phát hành mới nhất → "2.2.0". Lỗi mạng → core.NetError; GitHub trả lạ → ValueError."""
    status, js = core._http(f"{API_BASE}/repos/{REPO}/releases/latest", timeout=timeout)
    tag = js.get("tag_name") if status == 200 and isinstance(js, dict) else None
    version = parse_version(tag)
    if version is None:
        raise ValueError(f"GitHub trả về dữ liệu lạ (HTTP {status}).")
    return ".".join(str(x) for x in version)


class UpdateChecker:
    """Gọi run(now) thường xuyên (luồng việc nền); tự giới hạn còn một lần hỏi GitHub mỗi ngày."""

    def __init__(self, store, log, current, notify, fetch=fetch_latest):
        self.store = store
        self.log = log
        self.current = current
        self.notify = notify          # notify(kind, page_ids, **kw) -> list[str] lỗi
        self.fetch = fetch
        self._retry_at = None         # lỗi lần trước → chưa hỏi lại trước giờ này (chỉ trong bộ nhớ)
        self._fail_logged_day = None

    def run(self, now):
        settings = self.store.get_settings()
        if not enabled(settings):
            return
        today = now.astimezone(core.VN_TZ).date().isoformat()
        if settings.get(CHECKED_DAY) == today or (self._retry_at and now < self._retry_at):
            return
        try:
            latest = self.fetch()
        except (core.NetError, ValueError) as e:
            self._retry_at = now + timedelta(minutes=RETRY_MINUTES)
            if self._fail_logged_day != today:
                self._fail_logged_day = today
                self.log("Chưa kiểm tra được bản mới, sẽ thử lại sau.", detail=repr(e), level="info")
            return
        self._retry_at = None
        self.store.set_internal_setting(CHECKED_DAY, today)
        self.store.set_internal_setting(LATEST, latest)
        if not is_newer(latest, self.current) or settings.get(NOTIFIED) == latest:
            return
        # Ghi "đã báo" TRƯỚC khi gửi: Zalo lỗi một nơi không làm mọi nơi khác nhận lại tin mỗi ngày.
        self.store.set_internal_setting(NOTIFIED, latest)
        self.log(f"Có bản mới {latest} (đang dùng {self.current}). Tải ở trang Releases trên GitHub.", level="info")
        page_ids = [p["id"] for p in self.store.list_pages()]
        for err in self.notify("newver", page_ids, old=self.current, new=latest) or []:
            self.log(f"Không gửi được tin báo bản mới tới {err}", level="warn")
