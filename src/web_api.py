"""API JSON `/api/*` của giao diện web + hộp `Services` chứa mọi thứ API cần.

- `dispatch(services, method, path, query, body)` → (status, headers, body bytes). web_server đã kiểm tra
  phiên/Host/Origin/X-Requested-With và giới hạn 1 MB trước khi gọi vào đây.
- Không bao giờ trả token: mọi phản hồi page/cài đặt/bot đi qua `public_page()` / `public_settings()` /
  `zalo_bots.public_bot()` (danh sách trường cho phép, không phải danh sách cấm → cột bí mật mới thêm sau này cũng
  không lọt ra).
- Lỗi: `{"error": "<câu tiếng Việt ngắn>", "code": "<mã máy>"}`; chi tiết kỹ thuật chỉ vào nhật ký.
- Module của lane khác (topic_jobs, topic_classifier) chỉ được import bên trong handler.
"""
import json
import re
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import app_notices
import core
import self_update
import topic_classifier
import update_check
import zalo_bots
from store import BotInUseError, ExistsError, StaleError
from zalo_listener import ListenerBusy

TPL_MAX = 5000
BOT_NAME_MAX = 60
STATION_MAX = 40
LABEL_MAX = 60
TOPIC_MAX = 60
PHRASE_MAX = 100
CHAT_ID_MAX = 100
UNCLASSIFIED_MAX = 500
LISTEN_SECONDS = 120

STALE_TEXT = "Đã có thay đổi ở tab khác. Bấm Tải lại."
EXISTS_PAGE = "Page này đã có trong danh sách"
EXISTS_RECIPIENT = "Nơi nhận này đã có trong danh sách"
EXISTS_BOT = "Bot này đã có trong danh sách"
NO_BOT_TEXT = "Không tìm thấy bot này. Bấm Tải lại."
LISTEN_BUSY = "Đang tìm bằng bot khác. Chờ lượt tìm đó xong rồi thử lại."
NO_ZALO_TOKEN = "Chưa có token bot Zalo. Nhập ở mục Cài đặt."
NET_TEXT = "Không có mạng hoặc không vào được Facebook/Zalo. Thử lại sau."
INTERNAL_TEXT = "Có lỗi không lường trước. Thử lại sau."
BOT_BAD_TEXT = "Token bot Zalo không dùng được. Kiểm tra lại token."
# Tin mẫu (GET /api/messages/samples): chỉ để xem trước, không gửi đi.
SAMPLE_OLD_VERSION = "1.0.1"
SAMPLE_TOKEN_REASON = "Token Facebook không còn dùng được. Cần lấy token mới."
SAMPLE_RATE_LIMIT_MIN = 30
SAMPLE_INTERVAL_MIN = 10

STATE_PAGE_KEYS = ("id", "name", "enabled", "status", "status_text", "khach", "luot", "next_run", "checked_at")
PUBLIC_PAGE_KEYS = ("id", "fb_page_id", "name", "enabled", "interval_min", "gop_phut", "work_hours_only",
                    "work_start", "work_end", "carry_over_until", "notify_when_cleared", "tpl_mode", "tpl_remind",
                    "tpl_cleared", "topics_enabled", "sort_order", "version", "created_at", "updated_at")
SETTING_TEXT_KEYS = ("station_name", "tpl_remind", "tpl_cleared", "last_version")
SETTING_BOOL_KEYS = ("notify_app_state", "autostart_windows", "check_updates")


class Services:
    """Mọi thứ API cần, truyền bằng tên (chỉ app_shell_helpers.build_services dựng hộp này)."""

    def __init__(self, *, store, runner, jobs, zalo_listener, log, auth, version, open_url, notify,
                 set_autostart, request_quit, banners, background=None, installer=None):
        self.store = store
        self.runner = runner
        self.jobs = jobs
        self.zalo_listener = zalo_listener
        self.log = log
        self.auth = auth
        self.version = version
        self.open_url = open_url
        self.notify = notify              # notify(kind, page_ids, **kw) -> list[str] lỗi
        self.set_autostart = set_autostart
        self.request_quit = request_quit
        self.banners = banners            # list[str], hiện ở đầu trang Tổng quan
        # background(fn): chạy fn ở luồng nền, lần lượt theo thứ tự gọi (tin báo bật/tắt không làm nút chờ Zalo).
        # Mặc định: một luồng riêng (luồng chỉ được tạo ở lần gọi đầu). Test truyền `lambda fn: fn()`.
        self.background = background or ThreadPoolExecutor(max_workers=1, thread_name_prefix="notice").submit
        # Nút "Tải và cài": chỉ chạy khi người dùng bấm, chỉ ở bản exe (installer.supported).
        self.installer = installer or self_update.Installer(log, banners=self.banners)


class ApiError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


# ------------------------------------------------------------------ bộ lọc bí mật

def _secret(value):
    """Bí mật → {"set", "hint"}; chỉ lộ 4 ký tự cuối khi bí mật đủ dài để 4 ký tự đó không đoán ra được."""
    value = (value or "").strip()
    if not value:
        return {"set": False, "hint": ""}
    return {"set": True, "hint": "…" + value[-4:] if len(value) >= 12 else "…"}


def public_page(page):
    out = {k: page[k] for k in PUBLIC_PAGE_KEYS if k in page}
    out["token"] = _secret(page.get("token"))
    return out


bot_id_hint = zalo_bots.id_hint


def public_settings(settings):
    """Cài đặt chung cho API. zalo_token/zalo_bot = bot đầu tiên (giữ cho giao diện một-bot cũ; bot nào cũng ở
    /api/bots)."""
    out = {k: settings.get(k, "") for k in SETTING_TEXT_KEYS}
    for k in SETTING_BOOL_KEYS:
        out[k] = settings.get(k, "0") == "1"
    out["zalo_token"] = _secret(settings.get("zalo_token"))
    token = (settings.get("zalo_token") or "").strip()
    out["zalo_bot"] = {"set": bool(token), "id_hint": bot_id_hint(token),
                       "name": settings.get("zalo_bot_name", "") if token else ""}
    try:
        out["version"] = int(settings.get("settings_version") or 1)
    except ValueError:
        out["version"] = 1
    return out


# ------------------------------------------------------------------ đọc + kiểm tra dữ liệu gửi lên

class _Request:
    def __init__(self, groups, query, body):
        self.ids = [int(g) for g in groups]
        self.query = {k: v[-1] for k, v in urllib.parse.parse_qs(query or "", keep_blank_values=True).items()}
        self.body = body or b""

    def json(self):
        if not self.body.strip():
            return {}
        try:
            data = json.loads(self.body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ApiError(400, "bad_json", "Dữ liệu gửi lên không đọc được.") from None
        if not isinstance(data, dict):
            raise ApiError(400, "bad_json", "Dữ liệu gửi lên không đọc được.")
        return data


def _bad(message):
    return ApiError(400, "bad_input", message)


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _version(data):
    v = data.get("version")
    if not _is_int(v):
        raise _bad("Thiếu phiên bản dữ liệu. Bấm Tải lại.")
    return v


def _text(v, maxlen, what):
    if not isinstance(v, str):
        raise _bad(f"{what}: phải là chữ.")
    if len(v) > maxlen:
        raise _bad(f"{what}: dài quá {maxlen} ký tự.")
    return v


def _bool(v, what):
    if not isinstance(v, bool):
        raise _bad(f"{what}: phải là bật hoặc tắt.")
    return v


def _int_range(lo, hi, what):
    def check(v):
        if not _is_int(v) or not lo <= v <= hi:
            raise _bad(f"{what}: từ {lo} đến {hi}.")
        return v
    return check


def _hhmm(what):
    def check(v):
        try:
            minutes = core.parse_hhmm(v)
        except (ValueError, AttributeError):
            raise _bad(f"{what}: dạng giờ:phút, ví dụ 08:00.") from None
        return f"{minutes // 60:02d}:{minutes % 60:02d}"
    return check


def _hhmm_or_off(what):
    """Giờ HH:MM, hoặc "" = tắt."""
    check = _hhmm(what)

    def check_or_off(v):
        if isinstance(v, str) and not v.strip():
            return ""
        return check(v)
    return check_or_off


def _choice(options, what):
    def check(v):
        if v not in options:
            raise _bad(f"{what}: không hợp lệ.")
        return v
    return check


PAGE_FIELDS = {
    "interval_min": _int_range(1, 120, "Chu kỳ nhắc (phút)"),
    "gop_phut": _int_range(1, 240, "Gộp tin (phút)"),
    "work_hours_only": lambda v: _bool(v, "Chỉ nhắc trong giờ làm"),
    "work_start": _hhmm("Giờ bắt đầu"),
    "work_end": _hhmm("Giờ kết thúc"),
    "carry_over_until": _hhmm_or_off("Nhắc cả tin tồn từ hôm qua tới"),
    "notify_when_cleared": lambda v: _bool(v, "Báo khi đọc hết"),
    "tpl_mode": _choice(("shared", "custom"), "Kiểu mẫu tin"),
    "tpl_remind": lambda v: _text(v, TPL_MAX, "Mẫu tin nhắc"),
    "tpl_cleared": lambda v: _text(v, TPL_MAX, "Mẫu tin đọc hết"),
    "topics_enabled": lambda v: _bool(v, "Khách hay hỏi gì"),
    "sort_order": _int_range(0, 1_000_000, "Thứ tự"),
}


def _clean_token(v):
    """Token dán vào: bỏ dấu cách/xuống dòng ở bất kỳ đâu và dấu nháy bao quanh."""
    return "".join(_text(v, 2000, "Token").split()).strip("\"'")


def _token_field(data):
    token = _clean_token(data.get("token", ""))
    if not token:
        raise _bad("Chưa dán token.")
    return token


def _recipient_ids(v):
    if not isinstance(v, list) or not all(_is_int(x) and x > 0 for x in v):
        raise _bad("Danh sách nơi nhận không hợp lệ.")
    return v


def _query_int(req, key, default=None, lo=0, hi=2**31):
    raw = req.query.get(key, "")
    if raw == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        raise _bad(f"Tham số {key} không hợp lệ.") from None
    return max(lo, min(hi, value))


def _today():
    return datetime.now(core.VN_TZ).date()


def _quietly(svc, what, fn, *args):
    """Gọi phần việc phụ sau khi dữ liệu đã lưu (nạp lại page, gieo thống kê…): lỗi chỉ ghi nhật ký."""
    try:
        fn(*args)
    except Exception as e:  # noqa: BLE001 – dữ liệu đã lưu, không biến lỗi phụ thành lỗi của cả yêu cầu
        svc.log(f"Đã lưu nhưng {what} chưa được. App sẽ tự thử lại.", detail=f"{type(e).__name__}: {e}", level="warn")


# ------------------------------------------------------------------ trạng thái + cài đặt chung

def _station(svc):
    return svc.store.get_settings().get("station_name") or core.pc_name()


def _update_info(svc):
    """Có bản mới hơn bản đang chạy (và không tắt kiểm tra) → {"version", "url", "releases": các bản mới hơn,
    mới → cũ} (giao diện hiện chấm cạnh Cài đặt + "có bản X"); không → None."""
    settings = svc.store.get_settings()
    latest = update_check.available(settings, svc.version)
    if not latest:
        return None
    return {"version": latest, "url": update_check.RELEASES_URL,
            "releases": update_check.newer_releases(settings, svc.version)}


UPDATE_ERROR_STATUS = {"busy": 429, "net": 502, "bad": 502}
NO_UPDATE_CHECK_TEXT = "Bản chạy này không kiểm tra bản mới."


def h_update_check(svc, req):
    """Nút "Kiểm tra bản mới": hỏi GitHub ngay (kể cả khi tắt kiểm tra hằng ngày). Trả các bản mới hơn để liệt kê."""
    checker = getattr(svc.jobs, "updates", None)
    if checker is None:  # --smoke: app không dựng bộ kiểm tra bản mới
        raise ApiError(503, "no_update_check", NO_UPDATE_CHECK_TEXT)
    result = checker.check_now()
    if not result["ok"]:
        raise ApiError(UPDATE_ERROR_STATUS.get(result["code"], 502), result["code"], result["error"])
    return {"ok": True, "current": svc.version, "latest": result["latest"], "releases": result["newer"],
            "update": _update_info(svc)}


UPDATE_INSTALL_REFUSED = ("not_frozen", "busy", "installed", "no_asset", "release_changed", "no_write")


def h_update_install(svc, req):
    """Nút "Tải và cài bản X" (người dùng đã xác nhận trong hộp thoại của app). Chỉ bản exe; cài bản mới nhất đã
    lưu ở lần kiểm tra gần nhất, và chỉ khi đó đúng là bản người dùng vừa thấy (`version`). Chạy ở luồng nền,
    tiến độ xem qua /api/state → app.install. 202 = đã bắt đầu."""
    data = req.json()
    version = data.get("version")
    if not isinstance(version, str) or update_check.parse_version(version) is None:
        raise _bad("Thiếu số bản cần cài.")
    releases = update_check.newer_releases(svc.store.get_settings(), svc.version)
    try:
        svc.installer.start(releases, version)
    except self_update.UpdateError as e:
        svc.log(f"Không bắt đầu tải và cài bản {version}: {e.message}", detail=e.detail or e.code, level="info")
        raise ApiError(409 if e.code in UPDATE_INSTALL_REFUSED else 500, e.code, e.message) from None
    return json_response(202, {"ok": True, "install": svc.installer.status()})


def h_state(svc, req):
    return {"app": {"version": svc.version, "station": _station(svc),
                    "banners": [str(b) for b in svc.banners], "update": _update_info(svc),
                    "can_install": svc.installer.supported, "install": svc.installer.status()},
            "pages": [{k: row.get(k) for k in STATE_PAGE_KEYS} for row in svc.runner.states()],
            "tray_state": svc.runner.tray_state()}


def _settings_out(svc):
    out = public_settings(svc.store.get_settings())
    out["vars"] = core.TEMPLATE_VARS
    out["defaults"] = core.DEFAULT_TEMPLATES
    return out


def h_settings_get(svc, req):
    return _settings_out(svc)


def h_settings_put(svc, req):
    data = req.json()
    version = _version(data)
    changes = {}
    if "station_name" in data:
        station = _text(data["station_name"], 1000, "Tên hiển thị").strip()[:STATION_MAX]
        changes["station_name"] = station or core.pc_name()
    if "zalo_token" in data:
        changes["zalo_token"] = _clean_token(data["zalo_token"])  # "" = xoá
    for key, what in (("tpl_remind", "Mẫu tin nhắc"), ("tpl_cleared", "Mẫu tin đọc hết")):
        if key in data:
            changes[key] = _text(data[key], TPL_MAX, what)
    for key, what in (("notify_app_state", "Báo trạng thái app"), ("autostart_windows", "Tự mở cùng Windows"),
                      ("check_updates", "Kiểm tra bản mới")):
        if key in data:
            changes[key] = _bool(data[key], what)
    # start_monitoring_on_open và mọi khoá lạ khác: bỏ qua (pages.enabled là công tắc duy nhất).
    before = svc.store.get_settings()
    new_version = svc.store.update_settings(changes, version)
    auto = changes.get("autostart_windows")
    if auto is not None and (before.get("autostart_windows") == "1") != auto:
        try:
            svc.set_autostart(auto)
        except Exception as e:  # noqa: BLE001 – ghi lại, trả cài đặt về như cũ, báo người dùng
            svc.log("Không đặt được tự mở cùng Windows.", detail=f"{type(e).__name__}: {e}", level="warn")
            svc.store.update_settings({"autostart_windows": not auto}, new_version)
            raise ApiError(500, "autostart", "Không đặt được tự mở cùng Windows.") from None
    if "zalo_token" in changes and changes["zalo_token"] != before.get("zalo_token", ""):
        # Đường một-bot cũ (bot đầu tiên): tên bot cũ không còn đúng với token mới → xoá trước, rồi hỏi Zalo tên bot
        # mới (lỗi chỉ ghi nhật ký).
        bots = svc.store.list_bots()
        if bots:
            svc.zalo_listener.forget_bot(bots[0]["id"])
            _quietly(svc, "xoá tên bot Zalo cũ", svc.store.update_bot, bots[0]["id"], None, "")
            if changes["zalo_token"]:
                _quietly(svc, "lấy tên bot Zalo", _check_bot, svc, bots[0]["id"], changes["zalo_token"])
        # Page đang chờ token bot Zalo được bật ngay, không phải đợi lần thử lại kế tiếp.
        _quietly(svc, "bật lại các page", svc.runner.reload_all)
    return _settings_out(svc)


def _check_bot(svc, bot_id, token):
    """Hỏi Zalo getMe bằng token bot; thành công → lưu tên bot. Lỗi Zalo/mạng không ném ra ngoài.

    Trả về {"ok", "name", "id_hint"} (+ "error" khi không được). Token không bao giờ có trong kết quả/nhật ký:
    core._zalo_call đã che token trong lỗi Zalo; lỗi mạng không chứa URL.
    """
    out = {"ok": False, "name": "", "id_hint": bot_id_hint(token)}
    try:
        me = core.zalo_get_me(token)
    except core.ZaloError as e:
        svc.log(BOT_BAD_TEXT, detail=f"Kiểm tra bot Zalo: {e}", level="warn")
        return dict(out, error=BOT_BAD_TEXT)
    except core.NetError as e:
        svc.log(NET_TEXT, detail=f"Kiểm tra bot Zalo: {e}", level="warn")
        return dict(out, error=NET_TEXT)
    if me["name"]:
        try:
            svc.store.update_bot(bot_id, name=me["name"])
        except KeyError:
            pass  # bot vừa bị xoá ở tab khác: chỉ trả kết quả kiểm tra
    return dict(out, ok=True, name=me["name"])


def h_zalo_check(svc, req):
    """Kiểm tra bot đầu tiên (giao diện một-bot cũ); bot nào cũng kiểm tra được ở /api/bots/{id}/check."""
    bots = svc.store.list_bots()
    token = (bots[0]["token"] if bots else "").strip()
    if not token:
        return {"ok": False, "name": "", "id_hint": "", "error": NO_ZALO_TOKEN}
    return _check_bot(svc, bots[0]["id"], token)


# ------------------------------------------------------------------ bot Zalo (nhiều bot)

def _bot_or_404(svc, bot_id):
    bot = svc.store.get_bot(bot_id)
    if bot is None:
        raise ApiError(404, "not_found", NO_BOT_TEXT)
    return bot


def _bot_name(v):
    return _text(v, BOT_NAME_MAX, "Tên bot").strip()


def _unique_token(svc, token, bot_id=None):
    if any(b["token"] == token and b["id"] != bot_id for b in svc.store.list_bots()):
        raise ApiError(409, "exists", EXISTS_BOT)


def _bots_out(svc):
    return [zalo_bots.public_bot(b) for b in svc.store.list_bots()]


def h_bots_get(svc, req):
    return _bots_out(svc)


def h_bot_add(svc, req):
    """Thêm bot: lưu token (+ tên tự đặt nếu có), hỏi Zalo tên bot khi chưa đặt tên. Trả về bot + kết quả kiểm tra."""
    data = req.json()
    token = _token_field(data)
    name = _bot_name(data.get("name", ""))
    _unique_token(svc, token)
    bot_id = svc.store.add_bot(token, name)
    check = _check_bot(svc, bot_id, token) if not name else {"ok": True}
    svc.log("Đã thêm bot Zalo.")
    out = zalo_bots.public_bot(svc.store.get_bot(bot_id))
    if not check["ok"]:
        out["warning"] = check["error"]
    return out


def h_bot_put(svc, req):
    """Đổi token và/hoặc tên bot. Đổi token: tên cũ bị xoá rồi hỏi Zalo tên mới; page chờ token được bật lại ngay."""
    bot = _bot_or_404(svc, req.ids[0])
    data = req.json()
    token = _token_field(data) if "token" in data else None
    name = _bot_name(data["name"]) if "name" in data else None
    if token is not None:
        _unique_token(svc, token, bot["id"])
    try:
        svc.store.update_bot(bot["id"], token=token, name=name)
    except KeyError:
        raise ApiError(404, "not_found", NO_BOT_TEXT) from None
    warning = ""
    if token is not None and token != bot["token"]:
        svc.zalo_listener.forget_bot(bot["id"])  # nơi tìm bằng token cũ không được gắn vào token mới
        svc.log("Đã đổi token bot Zalo.")
        if name is None:
            check = _check_bot(svc, bot["id"], token)
            warning = "" if check["ok"] else check["error"]
        _quietly(svc, "bật lại các page", svc.runner.reload_all)
    out = zalo_bots.public_bot(_bot_or_404(svc, bot["id"]))
    if warning:
        out["warning"] = warning
    return out


def h_bot_delete(svc, req):
    bot = _bot_or_404(svc, req.ids[0])
    try:
        svc.store.delete_bot(bot["id"])
    except BotInUseError as e:
        raise ApiError(409, "in_use", f"Bot còn {e.count} nơi nhận. Xoá các nơi nhận đó trước.") from None
    except KeyError:
        raise ApiError(404, "not_found", NO_BOT_TEXT) from None
    svc.zalo_listener.forget_bot(bot["id"])  # đang tìm bằng bot vừa xoá → dừng, bot khác tìm được ngay
    return _bots_out(svc)


def h_bot_check(svc, req):
    bot = _bot_or_404(svc, req.ids[0])
    token = (bot["token"] or "").strip()
    if not token:
        return {"ok": False, "name": "", "id_hint": "", "error": NO_ZALO_TOKEN}
    return _check_bot(svc, bot["id"], token)


# ------------------------------------------------------------------ pages

def _page_or_404(svc, page_id):
    page = svc.store.get_page(page_id)
    if page is None:
        raise ApiError(404, "not_found", "Không tìm thấy page này. Bấm Tải lại.")
    return page


def _page_out(svc, page_id):
    out = public_page(_page_or_404(svc, page_id))
    out["recipient_ids"] = [r["id"] for r in svc.store.page_recipients(page_id)]
    return out


def _fb_problem(e):
    return core.friendly_error(e)[0]


def _token_problem(svc, e):
    """Câu ngắn cho người dùng + ghi câu gốc của Facebook vào Nhật ký (fb_get đã che token) để quản lý xem."""
    text = _fb_problem(e)
    svc.log(f"Kiểm tra token page: {text}", detail=f"Facebook #{e.code}: {e}", level="warn")
    return text


def _inspect_token(svc, token):
    """Hỏi Facebook token thuộc page nào, đọc được hộp thư không. NetError để dispatch trả 502."""
    empty = {"fb_page_id": "", "name": "", "can_read_inbox": False}
    try:
        fb_id, name = core.fetch_page_from_token(token)
    except core.FbError as e:
        return dict(empty, problems=[_token_problem(svc, e)])
    if not fb_id:
        return dict(empty, problems=["Token này không thuộc page nào. Cần token của page."])
    problems, inbox = [], True
    try:
        name = core.verify_page(fb_id, token) or name or fb_id
    except core.FbError as e:
        inbox = False
        problems.append(_token_problem(svc, e))
        name = name or fb_id
    if any(p["fb_page_id"] == fb_id for p in svc.store.list_pages()):
        problems.append(EXISTS_PAGE)
    return {"fb_page_id": fb_id, "name": name, "can_read_inbox": inbox, "problems": problems}


def h_check_token(svc, req):
    return _inspect_token(svc, _token_field(req.json()))


def h_page_add(svc, req):
    data = req.json()
    token = _token_field(data)
    rids = _recipient_ids(data.get("recipient_ids", []))
    info = _inspect_token(svc, token)
    if not info["fb_page_id"]:
        raise ApiError(400, "bad_token", info["problems"][0])
    try:
        page_id = svc.store.add_page({"fb_page_id": info["fb_page_id"], "name": info["name"] or info["fb_page_id"],
                                      "token": token, "topics_enabled": 1}, rids)  # page mới: đếm chủ đề bật sẵn
    except ExistsError:
        raise ApiError(409, "exists", EXISTS_PAGE) from None
    except ValueError:
        raise _bad("Nơi nhận đã chọn không còn. Bấm Tải lại.") from None
    svc.log(f"Đã thêm page {info['name']}.", page_id=page_id)
    _quietly(svc, "bật theo dõi page", svc.runner.reload_page, page_id)
    return _page_out(svc, page_id)


def h_page_get(svc, req):
    return _page_out(svc, req.ids[0])


def h_page_put(svc, req):
    page_id = req.ids[0]
    page = _page_or_404(svc, page_id)
    data = req.json()
    version = _version(data)
    changes = {key: check(data[key]) for key, check in PAGE_FIELDS.items() if key in data}
    rids = _recipient_ids(data["recipient_ids"]) if "recipient_ids" in data else None
    if "token" in data:
        token = _token_field(data)
        try:
            owner, _ = core.fetch_page_from_token(token)
        except core.FbError as e:
            raise ApiError(400, "bad_token", _fb_problem(e)) from None
        if owner != page["fb_page_id"]:
            raise ApiError(400, "token_other_page", "Token này thuộc page khác")
        changes["token"] = token
    try:
        svc.store.update_page(page_id, changes, version, rids)
    except KeyError:
        raise ApiError(404, "not_found", "Không tìm thấy page này. Bấm Tải lại.") from None
    except ValueError:
        raise _bad("Nơi nhận đã chọn không còn. Bấm Tải lại.") from None
    if "token" in changes:
        svc.log("Đã đổi token page.", page_id=page_id)
    _quietly(svc, "áp dụng cài đặt mới", svc.runner.reload_page, page_id)
    return _page_out(svc, page_id)


def h_page_delete(svc, req):
    page = _page_or_404(svc, req.ids[0])
    svc.store.delete_page(page["id"])
    svc.log(f"Đã xoá page {page['name']}.")
    _quietly(svc, "dừng theo dõi page", svc.runner.reload_page, page["id"])
    return {"ok": True}


def h_page_enabled(svc, req):
    page_id = req.ids[0]
    on = _bool(req.json().get("enabled"), "Bật/tắt")
    _page_or_404(svc, page_id)
    res = svc.runner.set_enabled(page_id, on)
    # Tin BẮT ĐẦU chỉ khi page thật sự vừa chạy; tin TẮT khi công tắc thật sự đổi → đúng một tin mỗi lần.
    # Gửi ở luồng nền để công tắc trả lời ngay.
    if (res["started"] if on else res["changed"]):
        def send_notice():
            try:
                errors = svc.notify("on" if on else "off", [page_id]) or []
                if errors:
                    svc.log("Không gửi được tin báo bật/tắt tới một số nơi nhận.", detail="; ".join(errors),
                            page_id=page_id, level="warn")
            except Exception as e:  # noqa: BLE001 – tin báo hỏng không được làm hỏng việc bật/tắt
                svc.log("Không gửi được tin báo bật/tắt.", detail=f"{type(e).__name__}: {e}", page_id=page_id,
                        level="warn")
        _quietly(svc, "gửi tin báo bật/tắt", svc.background, send_notice)
    out = _page_out(svc, page_id)
    out["running"] = bool(res["running"])
    out["status_text"] = res["status_text"]  # bật mà chưa chạy được: lý do để giao diện báo ngay
    return out


def h_page_check_now(svc, req):
    _page_or_404(svc, req.ids[0])
    svc.runner.check_now(req.ids[0])
    return {"queued": True}


def h_page_topics(svc, req):
    _page_or_404(svc, req.ids[0])
    kind = req.query.get("kind", "week")
    if kind not in ("week", "month"):
        raise _bad("Chọn theo tuần hoặc theo tháng.")
    import topic_jobs
    return topic_jobs.topics_summary(svc.store, req.ids[0], kind, _today().isoformat())


def h_page_topics_run(svc, req):
    _page_or_404(svc, req.ids[0])
    svc.jobs.run_topics_now(req.ids[0])
    return {"queued": True}


# ------------------------------------------------------------------ từ khoá "khách hay hỏi gì"

def _dictionary(svc):
    # Cụm không dấu đã có bản có dấu (vd "khau phan" bên "khẩu phần") không hiện: bộ lọc tự khớp cách gõ không dấu.
    return {"topics": [{"topic": t, "phrases": topic_classifier.without_unaccented_twins(p)}
                       for t, p in svc.store.topic_dictionary().items()]}


def _norm_phrase(text):
    """Chuẩn hoá như bộ lọc (dấu thanh, chữ thường…) để cụm từ người dùng gõ khớp được tin khách."""
    text = _text(text, PHRASE_MAX, "Cụm từ")
    try:
        import topic_classifier
        words = topic_classifier.normalize_words(text)
    except ImportError:
        words = text.lower().split()
    phrase = " ".join(words)
    if not phrase:
        raise _bad("Cụm từ trống hoặc chỉ có số.")
    return phrase


def _topic_name(v):
    topic = _text(v, TOPIC_MAX, "Tên nhóm").strip()
    if not topic:
        raise _bad("Chưa có tên nhóm.")
    return topic


def h_keywords_get(svc, req):
    return _dictionary(svc)


def h_keywords_add(svc, req):
    data = req.json()
    topic, phrase = _topic_name(data.get("topic")), _norm_phrase(data.get("phrase"))
    twin = topic_classifier.covering_phrase(phrase, svc.store.topic_dictionary().get(topic, []))
    if twin:
        raise _bad(f"Không cần thêm “{phrase}”: đã có “{twin}”, khách gõ không dấu vẫn khớp.")
    svc.store.add_keyword(topic, phrase)
    return _dictionary(svc)


def h_keywords_remove(svc, req):
    data = req.json()
    topic = _topic_name(data.get("topic"))
    try:
        phrase = _text(data.get("phrase"), PHRASE_MAX, "Cụm từ")
        svc.store.remove_keyword(topic, phrase)
    except ValueError:
        raise _bad("Cụm từ trống.") from None
    # Xoá "khẩu phần" thì xoá luôn bản không dấu ẩn đi theo nó, nếu không còn cụm có dấu nào khác che nó.
    left = svc.store.topic_dictionary().get(topic, [])
    removed = " ".join(phrase.lower().split())
    for twin in [p for p in left if topic_classifier.covering_phrase(p, [removed])]:
        if not topic_classifier.covering_phrase(twin, left):
            svc.store.remove_keyword(topic, twin)
    return _dictionary(svc)


def h_topics_assign(svc, req):
    data = req.json()
    term = _text(data.get("term"), PHRASE_MAX, "Từ")
    svc.store.add_keyword(_topic_name(data.get("topic")), _norm_phrase(term))
    svc.store.drop_unclassified(term)
    return _dictionary(svc)


def h_unclassified(svc, req):
    page_id = _query_int(req, "page_id")
    limit = _query_int(req, "limit", 100, 1, UNCLASSIFIED_MAX)
    return svc.store.unclassified(page_id, limit)


def h_topics_ignore(svc, req):
    phrase = _text(req.json().get("phrase"), PHRASE_MAX, "Từ")
    try:
        svc.store.ignore_term(phrase)
    except ValueError:
        raise _bad("Từ trống.") from None
    return {"ok": True}


def h_topics_export(svc, req):
    what = req.query.get("what", "keywords")
    if what not in ("keywords", "unclassified"):
        raise _bad("Chỉ xuất được từ khoá hoặc từ chưa phân loại.")
    import topic_jobs
    data = topic_jobs.export_csv(svc.store, what, _query_int(req, "page_id"))
    name = "tu-khoa.csv" if what == "keywords" else "tu-chua-phan-loai.csv"
    return 200, {"Content-Type": "text/csv; charset=utf-8",
                 "Content-Disposition": f'attachment; filename="{name}"'}, data


def h_topics_import(svc, req):
    if not req.body.strip():
        raise _bad("File trống.")
    import topic_jobs
    return topic_jobs.import_csv(svc.store, req.body)


# ------------------------------------------------------------------ nơi nhận Zalo

def _recipient_or_404(svc, rid):
    for r in svc.store.list_recipients():
        if r["id"] == rid:
            return r
    raise ApiError(404, "not_found", "Không tìm thấy nơi nhận này. Bấm Tải lại.")


def h_recipients_get(svc, req):
    return svc.store.list_recipients()


def h_recipients_add(svc, req):
    data = req.json()
    chat_id = _text(data.get("chat_id"), CHAT_ID_MAX, "Chat ID").strip()
    if not chat_id:
        raise _bad("Chưa có Chat ID.")
    label = _text(data.get("label", ""), LABEL_MAX, "Tên gợi nhớ").strip()
    is_group = data.get("is_group")
    if is_group is not None:
        _bool(is_group, "Nhóm")
    bot_id = data.get("bot_id")  # bot đã tìm ra Chat ID này; thiếu = bot đầu tiên (giao diện cũ)
    if bot_id is not None:
        if not (_is_int(bot_id) and bot_id > 0):
            raise _bad("Bot không hợp lệ.")
        _bot_or_404(svc, bot_id)
    try:
        svc.store.add_recipient(chat_id, label, is_group, bot_id)
    except ExistsError:
        raise ApiError(409, "exists", EXISTS_RECIPIENT) from None
    except ValueError:
        raise ApiError(404, "not_found", NO_BOT_TEXT) from None
    return svc.store.list_recipients()


def h_recipient_put(svc, req):
    data = req.json()
    version = _version(data)
    label = _text(data.get("label", ""), LABEL_MAX, "Tên gợi nhớ")
    try:
        return svc.store.update_recipient(req.ids[0], label, version)
    except KeyError:
        raise ApiError(404, "not_found", "Không tìm thấy nơi nhận này. Bấm Tải lại.") from None


def h_recipient_delete(svc, req):
    rec = _recipient_or_404(svc, req.ids[0])
    svc.store.delete_recipient(rec["id"])
    for page in rec["pages"]:
        _quietly(svc, "áp dụng nơi nhận mới", svc.runner.reload_page, page["id"])
    return {"ok": True}


def h_recipient_test(svc, req):
    rec = _recipient_or_404(svc, req.ids[0])
    token = (svc.store.bot_tokens().get(rec["bot_id"]) or "").strip()  # bot của chính nơi nhận này
    if not token:
        return {"ok": False, "error": NO_ZALO_TOKEN}
    try:
        core.zalo_send(token, rec["chat_id"], core.msg_test(datetime.now(core.VN_TZ), rec["label"] or None))
    except (core.ZaloError, core.NetError) as e:
        text = core.friendly_error(e)[0]
        svc.log(text, detail=f"Gửi thử tới {rec['label'] or rec['chat_id']}: {e}", level="warn")
        return {"ok": False, "error": text}
    return {"ok": True}


def h_listen_start(svc, req):
    """Bắt đầu tìm nơi nhận bằng bot `bot_id` (thiếu = bot đầu tiên). Nơi tìm được sẽ thuộc bot đó."""
    bot_id = req.json().get("bot_id")
    if bot_id is None:
        bots = svc.store.list_bots()
        bot = bots[0] if bots else None
    elif _is_int(bot_id) and bot_id > 0:
        bot = _bot_or_404(svc, bot_id)
    else:
        raise _bad("Bot không hợp lệ.")
    if bot is None or not (bot["token"] or "").strip():
        raise ApiError(400, "no_zalo_token", NO_ZALO_TOKEN)
    try:
        svc.zalo_listener.start(LISTEN_SECONDS, bot["id"])
    except ListenerBusy:
        raise ApiError(409, "busy", LISTEN_BUSY) from None
    return svc.zalo_listener.status()


def h_listen_status(svc, req):
    return svc.zalo_listener.status()


# ------------------------------------------------------------------ mẫu tin, nhật ký, thoát

def h_preview(svc, req):
    data = req.json()
    tpl = _text(data.get("tpl", ""), TPL_MAX, "Mẫu tin")
    key = data.get("key")
    if not tpl.strip() and key in core.DEFAULT_TEMPLATES:
        tpl = core.DEFAULT_TEMPLATES[key]
    values = core.SAMPLE_VALUES
    page_id = data.get("page_id")
    if page_id is not None:
        if not _is_int(page_id):
            raise _bad("Page không hợp lệ.")
        # Xem trước theo page thật: tên page, tên hiển thị, tên máy thật; các số khác vẫn là số mẫu.
        values = dict(values, page=_page_or_404(svc, page_id)["name"], tram=_station(svc), may=core.pc_name())
    return {"text": core.render(tpl, values), "unknown_vars": core.unknown_vars(tpl)}


def _last_week_monday():
    today = _today()
    return today - timedelta(days=today.weekday() + 7)


def h_message_samples(svc, req):
    """Các tin trạng thái/lỗi mẫu dựng bằng đúng hàm soạn tin thật (chỉ đọc, không gửi)."""
    page_id = _query_int(req, "page_id")
    if page_id is not None:
        pages = [_page_or_404(svc, page_id)]
    else:
        all_pages = svc.store.list_pages()
        pages = [p for p in all_pages if p["enabled"]] or all_pages
    pairs = [(p["name"], p["interval_min"]) for p in pages] or [(core.SAMPLE_VALUES["page"], SAMPLE_INTERVAL_MIN)]
    names = [name for name, _ in pairs]
    station = _station(svc)
    out = {kind: app_notices.status_message(kind, pairs, station) for kind in ("on", "off", "exit")}
    out["update"] = app_notices.update_message(names, SAMPLE_OLD_VERSION, svc.version)
    major, minor, _ = update_check.parse_version(svc.version) or (2, 0, 0)
    out["newver"] = app_notices.new_version_message(svc.version, f"{major}.{minor + 1}.0", station)
    out["error"] = core.msg_token_bad(names[0], SAMPLE_TOKEN_REASON)
    out["rate_limited"] = core.msg_rate_limited(names[0], SAMPLE_RATE_LIMIT_MIN)
    if page_id is not None:
        import topic_jobs
        out["report"] = topic_jobs.weekly_report_text(svc.store, pages[0], _last_week_monday().isoformat())
    return out


def h_log(svc, req):
    return svc.store.logs(_query_int(req, "after", 0), _query_int(req, "page_id"))


def h_quit(svc, req):
    svc.request_quit()
    return {"ok": True}


# ------------------------------------------------------------------ bảng đường dẫn

_ID = r"(\d{1,9})"
ROUTES = [(m, re.compile(p), fn) for m, p, fn in (
    ("GET", r"/api/state", h_state),
    ("GET", r"/api/settings", h_settings_get),
    ("PUT", r"/api/settings", h_settings_put),
    ("POST", r"/api/update/check", h_update_check),
    ("POST", r"/api/update/install", h_update_install),
    ("POST", r"/api/pages/check-token", h_check_token),
    ("POST", r"/api/pages", h_page_add),
    ("GET", rf"/api/pages/{_ID}", h_page_get),
    ("PUT", rf"/api/pages/{_ID}", h_page_put),
    ("DELETE", rf"/api/pages/{_ID}", h_page_delete),
    ("POST", rf"/api/pages/{_ID}/enabled", h_page_enabled),
    ("POST", rf"/api/pages/{_ID}/check-now", h_page_check_now),
    ("GET", rf"/api/pages/{_ID}/topics", h_page_topics),
    ("POST", rf"/api/pages/{_ID}/topics/run", h_page_topics_run),
    ("GET", r"/api/topics/keywords", h_keywords_get),
    ("POST", r"/api/topics/keywords", h_keywords_add),
    ("DELETE", r"/api/topics/keywords", h_keywords_remove),
    ("POST", r"/api/topics/assign", h_topics_assign),
    ("GET", r"/api/topics/unclassified", h_unclassified),
    ("POST", r"/api/topics/ignore", h_topics_ignore),
    ("GET", r"/api/topics/export\.csv", h_topics_export),
    ("POST", r"/api/topics/import", h_topics_import),
    ("GET", r"/api/recipients", h_recipients_get),
    ("POST", r"/api/recipients", h_recipients_add),
    ("PUT", rf"/api/recipients/{_ID}", h_recipient_put),
    ("DELETE", rf"/api/recipients/{_ID}", h_recipient_delete),
    ("POST", rf"/api/recipients/{_ID}/test", h_recipient_test),
    ("POST", r"/api/zalo/listen", h_listen_start),
    ("GET", r"/api/zalo/listen", h_listen_status),
    ("POST", r"/api/zalo/check", h_zalo_check),
    ("GET", r"/api/bots", h_bots_get),
    ("POST", r"/api/bots", h_bot_add),
    ("PUT", rf"/api/bots/{_ID}", h_bot_put),
    ("DELETE", rf"/api/bots/{_ID}", h_bot_delete),
    ("POST", rf"/api/bots/{_ID}/check", h_bot_check),
    ("POST", r"/api/templates/preview", h_preview),
    ("GET", r"/api/messages/samples", h_message_samples),
    ("GET", r"/api/log", h_log),
    ("POST", r"/api/app/quit", h_quit),
)]


def _json_default(obj):
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    raise TypeError(type(obj).__name__)


def json_response(status, obj):
    body = json.dumps(obj, ensure_ascii=False, default=_json_default).encode("utf-8")
    return status, {"Content-Type": "application/json; charset=utf-8"}, body


def error_response(status, code, message):
    return json_response(status, {"error": message, "code": code})


def dispatch(services, method, path, query, body):
    """Chạy handler của `/api/...`; mọi lỗi thành JSON lỗi (không bao giờ ném ra ngoài)."""
    try:
        path_known = False
        for route_method, rx, fn in ROUTES:
            match = rx.fullmatch(path)
            if not match:
                continue
            path_known = True
            if route_method != method:
                continue
            result = fn(services, _Request(match.groups(), query, body))
            return result if isinstance(result, tuple) else json_response(200, result)
        if path_known:
            return error_response(405, "method", "Không hỗ trợ thao tác này.")
        return error_response(404, "not_found", "Không tìm thấy.")
    except ApiError as e:
        return error_response(e.status, e.code, e.message)
    except StaleError:
        return error_response(409, "stale", STALE_TEXT)
    except core.NetError as e:
        services.log(NET_TEXT, detail=f"{method} {path}: {e}", level="warn")
        return error_response(502, "upstream", NET_TEXT)
    except Exception as e:  # noqa: BLE001 – lỗi bất ngờ: ghi chi tiết, trả câu ngắn
        try:
            services.log("Có lỗi khi xử lý yêu cầu từ giao diện.", detail=f"{method} {path}: {type(e).__name__}: {e}",
                         level="error")
        except Exception:  # noqa: BLE001 – nhật ký hỏng cũng không được làm sập server
            pass
        return error_response(500, "internal", INTERNAL_TEXT)
