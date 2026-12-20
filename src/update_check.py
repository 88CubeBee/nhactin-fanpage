"""Kiểm tra bản mới trên GitHub Releases (mỗi ngày một lần hoặc khi người dùng bấm) và báo cho người dùng.

- Chỉ HỎI danh sách bản phát hành (GitHub API `releases`, bỏ bản nháp/thử nghiệm/tag lạ); không tự tải hay cài gì.
- Thành công → ghi các khoá nội bộ (không làm tab giao diện đang mở bị 409):
  `update_checked_day` = hôm nay, `update_latest` = bản mới nhất, `update_releases` = JSON các bản MỚI HƠN bản đang
  chạy (mới → cũ, tối đa MAX_RELEASES): số bản, tóm tắt thay đổi, link GitHub, file zip (url/size/sha256) để cài.
  Giao diện so `update_latest` với bản đang chạy để hiện dấu hiệu "có bản mới" và đọc `update_releases` để liệt kê.
- Bản mới chưa từng báo → gửi MỘT tin Zalo (qua notify, gộp theo nơi nhận) rồi ghi `update_notified` = bản đó:
  mỗi bản mới chỉ báo một lần, kể cả khi tắt/mở app nhiều lần. Tin này theo công tắc "Báo Zalo khi bật, tắt…".
- Lỗi mạng / GitHub trả lạ → việc nền thử lại sau RETRY_MINUTES; nhật ký ghi tối đa một dòng mỗi ngày.
- Tắt ở Cài đặt (`check_updates` = "0") → việc nền không hỏi GitHub, không hiện dấu hiệu, không gửi tin. Nút
  "Kiểm tra bản mới" (check_now) vẫn hỏi được, nhưng không gửi tin Zalo.
"""
import json
import re
import threading
import unicodedata
from datetime import datetime, timedelta

import core

API_BASE = "https://api.github.com"   # test thay bằng máy chủ giả
REPO = "88CubeBee/nhactin-fanpage"
RELEASES_URL = f"https://github.com/{REPO}/releases/latest"
RELEASE_TAG_URL = f"https://github.com/{REPO}/releases/tag/"
DOWNLOAD_PREFIX = "https://github.com/"   # file zip phải tải từ github.com (chuyển hướng tới CDN của GitHub)
RETRY_MINUTES = 60
FETCH_TIMEOUT = 15
PER_PAGE = 30
MAX_RELEASES = 10            # số bản mới hơn tối đa được lưu/hiện
NOTE_ITEM_MAX = 120          # gạch đầu dòng không có tiêu đề in đậm → giữ chừng này ký tự đầu
NOTE_ITEMS_MAX = 20
SUMMARY_MAX = 300
CHECK_NOW_MIN_SECONDS = 10   # chống bấm "Kiểm tra bản mới" liên tục (GitHub: 60 lượt/giờ/IP khi không đăng nhập)

CHECK_SETTING = "check_updates"
CHECKED_DAY = "update_checked_day"
LATEST = "update_latest"
NOTIFIED = "update_notified"
RELEASES = "update_releases"
INTERNAL_KEYS = (CHECKED_DAY, LATEST, NOTIFIED, RELEASES)

BUSY_TEXT = "Vừa kiểm tra xong. Chờ vài giây rồi bấm lại."
NET_TEXT = "Không vào được GitHub. Kiểm tra mạng rồi thử lại."
BAD_TEXT = "GitHub trả về dữ liệu lạ. Thử lại sau."

_CHANGES_HEADING = re.compile(r"#{1,6}\s*thay đổi\s*:?\s*#*\s*", re.I)
_BULLET = re.compile(r"[-*+]\s+(.*)")
_BOLD_TITLE = re.compile(r"\*\*(.+?)\*\*")
_SHA256 = re.compile(r"sha256:([0-9a-fA-F]{64})")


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
    """Bản mới hơn bản đang chạy mà lần kiểm tra gần nhất thấy (để hiện dấu hiệu trên giao diện), hoặc None."""
    latest = settings.get(LATEST, "")
    return latest if enabled(settings) and is_newer(latest, current) else None


def newer_releases(settings, current):
    """Các bản đã lưu ở `update_releases` còn mới hơn bản đang chạy (mới → cũ). JSON hỏng → []."""
    try:
        cached = json.loads(settings.get(RELEASES) or "[]")
    except ValueError:
        return []
    if not isinstance(cached, list):
        return []
    return [r for r in cached if isinstance(r, dict) and is_newer(r.get("version"), current)]


def _clip(text, limit):
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


def parse_changes(body):
    """Ghi chú phát hành (markdown) → {"summary", "items"} lấy từ mục "### Thay đổi".

    summary = các dòng thường trước gạch đầu dòng đầu tiên; items = tiêu đề in đậm của từng gạch đầu dòng cấp
    ngoài cùng (bỏ dấu "." / ":" cuối), không in đậm thì NOTE_ITEM_MAX ký tự đầu. Không có mục đó → rỗng.
    """
    out = {"summary": "", "items": []}
    if not isinstance(body, str):
        return out
    lines = unicodedata.normalize("NFC", body).replace("\r\n", "\n").replace("\r", "\n").split("\n")
    start = next((i for i, line in enumerate(lines) if _CHANGES_HEADING.fullmatch(line.strip())), None)
    if start is None:
        return out
    summary = []
    for line in lines[start + 1:]:
        if line.lstrip().startswith("#"):
            break                                   # mục kế tiếp ("### Tải về"…)
        if not line.strip() or line[:1].isspace():
            continue                                # dòng trống, dòng con thụt vào
        bullet = _BULLET.fullmatch(line.strip())
        if bullet is None:
            if not out["items"]:
                summary.append(line.strip())
            continue
        text = bullet.group(1).strip()
        bold = _BOLD_TITLE.match(text)
        title = bold.group(1).strip().rstrip(".:").strip() if bold else _clip(text.replace("**", ""), NOTE_ITEM_MAX)
        if title and len(out["items"]) < NOTE_ITEMS_MAX:
            out["items"].append(_clip(title, NOTE_ITEM_MAX))
    out["summary"] = _clip(" ".join(summary), SUMMARY_MAX)
    return out


def _zip_asset(assets, version):
    """File zip `NhacTinFanpage-v<bản>-windows.zip` tải từ github.com, có size + sha256 GitHub công bố; không → None."""
    if not isinstance(assets, list):
        return None
    want = f"NhacTinFanpage-v{version}-windows.zip"
    for a in assets:
        if not isinstance(a, dict) or a.get("name") != want:
            continue
        url, size = a.get("browser_download_url"), a.get("size")
        digest = _SHA256.fullmatch(str(a.get("digest") or ""))
        if (isinstance(url, str) and url.startswith(DOWNLOAD_PREFIX) and type(size) is int and size > 0
                and digest):
            return {"name": want, "url": url, "size": size, "sha256": digest.group(1).lower()}
    return None


def fetch_releases(timeout=FETCH_TIMEOUT):
    """Hỏi GitHub các bản phát hành ổn định → list {version, url, notes, asset} (mới → cũ, không trùng số bản).

    Lỗi mạng → core.NetError; GitHub trả lạ hoặc không có bản ổn định nào → ValueError.
    """
    status, js = core._http(f"{API_BASE}/repos/{REPO}/releases?per_page={PER_PAGE}", timeout=timeout)
    if status != 200 or not isinstance(js, list):
        raise ValueError(f"GitHub trả về dữ liệu lạ (HTTP {status}).")
    found = {}
    for item in js:
        if not isinstance(item, dict) or item.get("draft") or item.get("prerelease"):
            continue
        tag = item.get("tag_name")
        parsed = parse_version(tag)
        if parsed is None or parsed in found:
            continue
        version = ".".join(str(x) for x in parsed)
        # Link dựng từ tag đã kiểm tra dạng số (không dùng thẳng html_url GitHub trả về).
        found[parsed] = {"version": version, "url": RELEASE_TAG_URL + str(tag).strip(),
                         "notes": parse_changes(item.get("body")), "asset": _zip_asset(item.get("assets"), version)}
    if not found:
        raise ValueError("GitHub chưa có bản phát hành ổn định nào.")
    return [found[k] for k in sorted(found, reverse=True)]


class UpdateChecker:
    """run(now): gọi thường xuyên từ luồng việc nền, tự giới hạn một lần hỏi GitHub mỗi ngày.
    check_now(now): người dùng bấm nút, hỏi ngay (chống bấm liên tục). Hai đường dùng chung `_check`."""

    def __init__(self, store, log, current, notify, fetch=fetch_releases):
        self.store = store
        self.log = log
        self.current = current
        self.notify = notify          # notify(kind, page_ids, **kw) -> list[str] lỗi
        self.fetch = fetch
        self._lock = threading.Lock()  # việc nền và nút bấm không hỏi/báo cùng lúc (tránh báo Zalo hai lần)
        self._retry_at = None         # lỗi lần trước → chưa hỏi lại trước giờ này (chỉ trong bộ nhớ)
        self._fail_logged_day = None
        self._manual_at = None        # lần bấm "Kiểm tra bản mới" gần nhất

    @staticmethod
    def _today(now):
        return now.astimezone(core.VN_TZ).date().isoformat()

    def _check(self, now, send_notice):
        """Hỏi GitHub, lưu kết quả, báo Zalo bản mới chưa báo. Trả (latest, newer). Lỗi → NetError/ValueError."""
        releases = self.fetch()
        latest = releases[0]["version"]
        newer = [r for r in releases if is_newer(r["version"], self.current)][:MAX_RELEASES]
        self._retry_at = None
        self.store.set_internal_setting(CHECKED_DAY, self._today(now))
        self.store.set_internal_setting(LATEST, latest)
        self.store.set_internal_setting(RELEASES, json.dumps(newer, ensure_ascii=False))
        if send_notice and newer and self.store.get_settings().get(NOTIFIED) != latest:
            # Ghi "đã báo" TRƯỚC khi gửi: Zalo lỗi một nơi không làm mọi nơi khác nhận lại tin mỗi ngày.
            self.store.set_internal_setting(NOTIFIED, latest)
            self.log(f"Có bản mới {latest} (đang dùng {self.current}). Xem ở Cài đặt → Bản mới.", level="info")
            page_ids = [p["id"] for p in self.store.list_pages()]
            for err in self.notify("newver", page_ids, old=self.current, new=latest) or []:
                self.log(f"Không gửi được tin báo bản mới tới {err}", level="warn")
        return latest, newer

    def run(self, now):
        with self._lock:
            settings = self.store.get_settings()
            if not enabled(settings):
                return
            today = self._today(now)
            if settings.get(CHECKED_DAY) == today or (self._retry_at and now < self._retry_at):
                return
            try:
                self._check(now, send_notice=True)
            except (core.NetError, ValueError) as e:
                self._retry_at = now + timedelta(minutes=RETRY_MINUTES)
                if self._fail_logged_day != today:
                    self._fail_logged_day = today
                    self.log("Chưa kiểm tra được bản mới, sẽ thử lại sau.", detail=repr(e), level="info")

    def check_now(self, now=None):
        """Nút "Kiểm tra bản mới": bỏ qua giới hạn ngày. → {"ok": True, "latest", "newer"} hoặc
        {"ok": False, "code": "busy"|"net"|"bad", "error": câu dễ hiểu}."""
        now = now or datetime.now(core.VN_TZ)
        with self._lock:
            if self._manual_at and timedelta(0) <= now - self._manual_at < timedelta(seconds=CHECK_NOW_MIN_SECONDS):
                return {"ok": False, "code": "busy", "error": BUSY_TEXT}
            self._manual_at = now
            try:
                latest, newer = self._check(now, send_notice=enabled(self.store.get_settings()))
            except core.NetError as e:
                self.log("Kiểm tra bản mới: chưa vào được GitHub.", detail=repr(e), level="info")
                return {"ok": False, "code": "net", "error": NET_TEXT}
            except ValueError as e:
                self.log("Kiểm tra bản mới: GitHub trả về dữ liệu lạ.", detail=repr(e), level="info")
                return {"ok": False, "code": "bad", "error": BAD_TEXT}
            return {"ok": True, "latest": latest, "newer": newer}
