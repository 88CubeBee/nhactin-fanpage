"""Phần lõi: đếm tin chưa đọc hôm nay trên fanpage và gửi Zalo.

Chỉ dùng thư viện chuẩn của Python (không cần cài thêm gì).
"""
import http.client
import json
import re
import os
import secrets
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

APP_VERSION = "2.1.0"


def version_tuple(v):
    try:
        return tuple(int(x) for x in str(v).strip().split("."))
    except ValueError:
        return (0,)


GRAPH_BASE = "https://graph.facebook.com/v27.0"
ZALO_BASE = "https://bot-api.zaloplatforms.com"
VN_TZ = timezone(timedelta(hours=7))  # Việt Nam không đổi giờ mùa hè
HTTP_TIMEOUT = 30
MAX_PAGES = 10  # tối đa 10 trang x 50 hội thoại mỗi lần kiểm tra

# Mã lỗi Graph API
TOKEN_ERROR_CODES = {190, 102, 10, 200}
RATE_LIMIT_CODES = {4, 17, 32, 613, 80001, 80006}

DEFAULT_CONFIG = {
    "page_id": "",
    "page_token": "",
    "zalo_token": "",
    "zalo_chat_ids": "",
    "zalo_labels": {},     # Chat ID -> tên gợi nhớ (vd "Nhóm Sale")
    "interval_min": 10,    # mỗi X phút đếm tin; còn tin chưa đọc thì nhắc Zalo
    "gop_phut": 15,        # tin cách nhau dưới X phút = 1 lượt nhắn
    "page_name_cache": "",
    "tpl_remind": "",    # rỗng = dùng mẫu mặc định
    "tpl_cleared": "",
    "work_hours_only": True,
    "work_start": "08:00",
    "work_end": "18:00",
    "notify_when_cleared": True,
    "start_monitoring_on_open": True,
    "autostart_windows": False,
    "notify_app_state": True,
    "last_version": "",
}


def pc_name():
    return os.environ.get("COMPUTERNAME") or socket.gethostname()


# ---------------------------------------------------------------- cấu hình

def config_dir():
    """Thư mục dữ liệu của app. Biến NHACTIN_DATA_DIR (test, chạy thử) thay %APPDATA%\\NhacTinFanpage."""
    env = os.environ.get("NHACTIN_DATA_DIR")
    if env:
        os.makedirs(env, exist_ok=True)
        return env
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    path = os.path.join(base, "NhacTinFanpage")
    os.makedirs(path, exist_ok=True)
    return path


def config_path():
    return os.path.join(config_dir(), "config.json")


def state_path():
    """File nhớ đợt nhắc đang dở (số lần nhắc, giờ bắt đầu) – để tắt/mở app không reset về lần 1."""
    return os.path.join(config_dir(), "state.json")


def instance_key():
    """Khoá bí mật theo người dùng Windows (nằm trong %APPDATA%), dùng để xác thực lệnh QUIT giữa 2 bản app.

    Cổng điều khiển 127.0.0.1 ai trên máy cũng gọi được (kể cả người dùng khác qua Remote Desktop);
    chỉ ai đọc được thư mục cài đặt của người này mới tắt được app (không kèm tin Zalo báo thoát).
    """
    path = os.path.join(config_dir(), "instance.key")
    try:
        with open(path, encoding="ascii") as f:
            key = f.read().strip()
        if len(key) == 32:
            return key
    except (OSError, ValueError):
        pass
    key = secrets.token_hex(16)
    with open(path, "w", encoding="ascii") as f:
        f.write(key)
    return key


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(config_path(), "r", encoding="utf-8") as f:
            saved = json.load(f)
        if isinstance(saved, dict):  # file hỏng/không phải object → dùng mặc định thay vì sập app
            cfg.update(saved)
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg):
    tmp = config_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, config_path())


def chat_id_list(cfg):
    raw = cfg.get("zalo_chat_ids", "")
    parts = raw.replace(";", ",").replace("\n", ",").split(",")
    return [p.strip() for p in parts if p.strip()]


def parse_hhmm(s):
    h, m = s.strip().split(":")
    h, m = int(h), int(m)
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError(s)
    return h * 60 + m


def in_work_hours(cfg, now=None):
    if not cfg.get("work_hours_only"):
        return True
    now = now or datetime.now(VN_TZ)
    minutes = now.hour * 60 + now.minute
    start = parse_hhmm(cfg["work_start"])
    end = parse_hhmm(cfg["work_end"])
    if start <= end:
        return start <= minutes < end
    return minutes >= start or minutes < end  # ca qua đêm


def validate_config(cfg):
    """Trả về danh sách lỗi (chuỗi tiếng Việt); rỗng = hợp lệ."""
    errors = []
    if not cfg.get("page_id", "").strip().isdigit():
        errors.append("Page ID phải là một dãy số.")
    if len(cfg.get("page_token", "").strip()) < 20:
        errors.append("Chưa có Page Token (Facebook).")
    if not cfg.get("zalo_token", "").strip():
        errors.append("Chưa có Token bot Zalo.")
    if not chat_id_list(cfg):
        errors.append("Chưa có nơi nhận Zalo nào (bấm Lấy ID…).")
    try:
        iv = int(cfg.get("interval_min", 0))
        if not 1 <= iv <= 120:
            errors.append("Nhắc tin chưa đọc mỗi: từ 1 đến 120 phút.")
    except (TypeError, ValueError):
        errors.append("Nhắc tin chưa đọc mỗi: phải là số phút.")
    try:
        if not 1 <= int(cfg.get("gop_phut", 15)) <= 240:
            errors.append("Gộp tin 1 khách trong: từ 1 đến 240 phút.")
    except (TypeError, ValueError):
        errors.append("Gộp tin 1 khách trong: phải là số phút.")
    if cfg.get("work_hours_only"):
        try:
            parse_hhmm(cfg.get("work_start", ""))
            parse_hhmm(cfg.get("work_end", ""))
        except (ValueError, AttributeError):
            errors.append("Giờ làm việc phải dạng HH:MM, ví dụ 08:00.")
    return errors


# ---------------------------------------------------------------- HTTP

class FbError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code

    @property
    def is_token_error(self):
        return self.code in TOKEN_ERROR_CODES

    @property
    def is_rate_limit(self):
        return self.code in RATE_LIMIT_CODES


class ZaloError(Exception):
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


class NetError(Exception):
    pass


def _mask(text, *secrets):
    for s in secrets:
        if s:
            text = text.replace(s, "***")
    return text


def _http(url, data=None, timeout=HTTP_TIMEOUT):
    """Trả về (status, body_json_or_None). Lỗi mạng -> NetError."""
    headers = {"User-Agent": "NhacTinFanpage/1.0"}
    body = None
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            status = resp.status
    except urllib.error.HTTPError as e:
        raw = e.read()
        status = e.code
    except (urllib.error.URLError, OSError) as e:
        raise NetError(f"Lỗi mạng: {getattr(e, 'reason', e)}") from None
    except (http.client.HTTPException, ValueError):
        # Thông báo của các lỗi này có thể chứa cả URL (có token) → không bao giờ đưa vào nhật ký.
        raise NetError("Lỗi kết nối (địa chỉ hoặc token có ký tự lạ).") from None
    try:
        return status, json.loads(raw.decode("utf-8"))
    except ValueError:
        return status, None


def fb_get(url, token):
    status, js = _http(url)
    if js is None:
        raise FbError(-1, f"Facebook trả về dữ liệu lạ (HTTP {status}).")
    if "error" in js:
        err = js["error"]
        raise FbError(int(err.get("code", -1)), _mask(str(err.get("message", "")), token))
    return js


# ---------------------------------------------------------------- Facebook

def start_of_today_utc(now=None):
    now = now or datetime.now(VN_TZ)
    local_midnight = now.astimezone(VN_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    return local_midnight.astimezone(timezone.utc)


def _carry_minutes(carry_over_until):
    """"HH:MM" → số phút sau 0 giờ; trống/sai dạng → 0 (tắt nhắc tin tồn qua đêm)."""
    try:
        return parse_hhmm(carry_over_until) if (carry_over_until or "").strip() else 0
    except (AttributeError, ValueError):
        return 0


def reminder_day(now, carry_over_until=""):
    """Ngày nhắc (date, giờ VN). Bật nhắc tin tồn tới HH:MM thì trước HH:MM vẫn còn là ngày hôm qua:
    đợt nhắc và mốc đọc tin chỉ sang ngày mới lúc HH:MM, không phải lúc 0 giờ. Tắt = ngày theo lịch."""
    local = now.astimezone(VN_TZ)
    return (local - timedelta(minutes=_carry_minutes(carry_over_until))).date()


def since_for(now, carry_over_until=""):
    """Mốc đọc tin chưa đọc (UTC): 0 giờ của ngày nhắc. Trước giờ tồn = 0 giờ hôm qua, sau đó = 0 giờ hôm nay."""
    day = reminder_day(now, carry_over_until)
    return datetime(day.year, day.month, day.day, tzinfo=VN_TZ).astimezone(timezone.utc)


def parse_fb_time(s):
    # ví dụ "2026-12-05T02:26:49+0000"
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S%z")


MSG_LIMIT = 50  # lấy giờ của tối đa 50 tin gần nhất mỗi hội thoại (chỉ giờ gửi, không lấy nội dung)
# {page_id: False} khi Facebook không cho lấy giờ tin của page đó → page đó tự chuyển sang đếm theo khách.
# Thiếu = True (mỗi page tự thử lại, page này lỗi không kéo page khác).
_expanded_ok = {}


def summarize_today(conversation_pages, since_utc, today_utc=None):
    """Tổng hợp tin chưa đọc từ since_utc trên các trang hội thoại (mới nhất trước).

    today_utc (0 giờ hôm nay, chỉ khi since_utc lùi về hôm qua để nhắc tin tồn qua đêm): khách có tin chưa đọc cũ nhất
    trước mốc này được đếm vào "tu_hom_qua"; conv_ids chỉ giữ hội thoại cập nhật từ mốc này (đếm khách mới theo ngày).

    Trả về {"khach": số khách, "tin": tổng tin chưa đọc,
            "times": [[giờ các tin chưa đọc của từng khách], ...] hoặc None nếu không có giờ tin,
            "conv_ids": [id mọi hội thoại có cập nhật hôm nay, kể cả đã đọc],
            "tu_hom_qua": số khách chờ từ hôm qua (0 khi không có today_utc)}.
    """
    khach, tin, times, have_times, conv_ids, from_yesterday = 0, 0, [], True, [], 0
    for page in conversation_pages:
        stop = False
        for c in page:
            updated = parse_fb_time(c["updated_time"])
            if updated < since_utc:
                stop = True
                break
            if c.get("id") and (today_utc is None or updated >= today_utc):
                conv_ids.append(str(c["id"]))
            n = int(c.get("unread_count") or 0)
            if n <= 0:
                continue
            khach += 1
            tin += n
            data = (c.get("messages") or {}).get("data")
            if data is None:
                have_times = False
                oldest = updated
            else:
                ts = [parse_fb_time(m["created_time"]) for m in data[:n] if m.get("created_time")]
                mine = sorted(t for t in ts if t >= since_utc) or [updated]
                times.append(mine)
                oldest = mine[0]
            if today_utc is not None and oldest < today_utc:
                from_yesterday += 1
        if stop:
            break
    return {"khach": khach, "tin": tin, "times": times if have_times else None, "conv_ids": conv_ids,
            "tu_hom_qua": from_yesterday}


def count_clusters(times, gap_min):
    """Số lượt nhắn: các tin cách nhau dưới gap_min phút gộp thành 1 lượt."""
    if not times:
        return 0
    gap = timedelta(minutes=gap_min)
    return 1 + sum(1 for a, b in zip(times, times[1:]) if b - a >= gap)


def luot_of(summary, gap_min):
    """Số lượt nhắn chưa đọc; không có giờ tin thì mỗi khách tính 1 lượt."""
    times = summary.get("times")
    if times is None:
        return summary["khach"]
    return sum(count_clusters(ts, gap_min) for ts in times)


def count_unread_today(conversation_pages, since_utc):
    """(số khách, tổng tin) – giữ cho tương thích."""
    r = summarize_today(conversation_pages, since_utc)
    return r["khach"], r["tin"]


def _iter_conversation_pages(page_id, token, fields, max_pages=None, paging=None):
    """Từng trang hội thoại (mới nhất trước), tối đa `max_pages` trang (mặc định MAX_PAGES).

    `paging` (dict, tuỳ chọn) nhận "more": True nếu đã đọc đủ số trang mà Facebook vẫn còn trang sau.
    """
    params = urllib.parse.urlencode({"fields": fields, "limit": 25, "access_token": token})
    url = f"{GRAPH_BASE}/{page_id}/conversations?{params}"
    for _ in range(MAX_PAGES if max_pages is None else max_pages):
        js = fb_get(url, token)
        yield js.get("data", [])
        url = (js.get("paging") or {}).get("next")
        if not url:
            return
    if paging is not None:
        paging["more"] = True


def fetch_summary(page_id, token, now=None, carry_over_until=""):
    """Một lần gọi Facebook: số khách, số tin chưa đọc và giờ các tin đó (không lấy nội dung).

    carry_over_until "HH:MM": trước giờ này vẫn tính cả tin chưa đọc từ hôm qua (xem since_for); "" = chỉ hôm nay.
    """
    page_id, token = page_id.strip(), token.strip()
    now = now or datetime.now(VN_TZ)
    since = since_for(now, carry_over_until)
    today = start_of_today_utc(now)
    today = today if since < today else None
    if _expanded_ok.get(page_id, True):
        try:
            fields = f"unread_count,updated_time,messages.limit({MSG_LIMIT}){{created_time}}"
            return summarize_today(_iter_conversation_pages(page_id, token, fields), since, today)
        except FbError as e:
            # Chỉ khi Facebook từ chối trường giờ tin (mã 100) mới chuyển hẳn sang đếm theo khách.
            # Lỗi khác (token, giới hạn, Page ID sai, trục trặc tạm thời mã 1/2…) → báo lên để vòng theo dõi tự thử lại.
            if e.code != 100 or "does not exist" in str(e).lower():
                raise
            _expanded_ok[page_id] = False
    return summarize_today(_iter_conversation_pages(page_id, token, "unread_count,updated_time"), since, today)


INSIGHTS_NEW_CONV_METRIC = "page_messages_new_conversations_unique"


def _vn_midnight(day):
    """'YYYY-MM-DD' → 00:00 giờ VN của ngày đó (datetime có múi giờ)."""
    return datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=VN_TZ)


def fetch_insights_new_conversations(page_id, token, since_day, until_day):
    """Số khách nhắn mới mỗi ngày theo Facebook: {'YYYY-MM-DD': số}, cho các ngày since_day..until_day.

    since/until gửi lên Graph dạng Unix timestamp (00:00 VN của since_day và của ngày sau until_day).
    `end_time` của Meta là LÚC KẾT THÚC kỳ ngày (nửa đêm giờ Thái Bình Dương) → ngày = ngày UTC của end_time trừ 1.
    Ngày của Facebook theo giờ Thái Bình Dương, không phải giờ VN (xấp xỉ chấp nhận được).
    Facebook từ chối (thiếu quyền read_insights, page < 100 lượt thích…) → FbError.
    """
    page_id, token = page_id.strip(), token.strip()
    since = int(_vn_midnight(since_day).timestamp())
    until = int((_vn_midnight(until_day) + timedelta(days=1)).timestamp())
    params = urllib.parse.urlencode({"metric": INSIGHTS_NEW_CONV_METRIC, "period": "day",
                                     "since": since, "until": until, "access_token": token})
    js = fb_get(f"{GRAPH_BASE}/{page_id}/insights?{params}", token)
    out = {}
    for metric in js.get("data") or []:
        if metric.get("name") != INSIGHTS_NEW_CONV_METRIC:
            continue
        for v in metric.get("values") or []:
            try:
                day = (parse_fb_time(v["end_time"]).astimezone(timezone.utc).date() - timedelta(days=1)).isoformat()
                value = int(v.get("value") or 0)
            except (KeyError, TypeError, ValueError):
                continue  # dòng lạ của Facebook: bỏ qua, không làm hỏng cả kết quả
            if since_day <= day <= until_day:
                out[day] = value
    return out


def fetch_customer_messages(page_id, token, since_utc, until_utc):
    """Tin KHÁCH gửi (không lấy tin của page) có since_utc <= giờ gửi < until_utc.

    Trả về (messages, truncated): messages = [{"id", "conv_id", "text", "created"}];
    truncated = True khi đã đọc đủ MAX_PAGES trang hội thoại mà chưa về tới since_utc (còn tin chưa đọc tới).
    Nội dung tin chỉ nằm trong bộ nhớ của người gọi, hàm này không ghi ở đâu cả.
    """
    page_id, token = page_id.strip(), token.strip()
    fields = "id,updated_time,messages.limit(25){id,message,from,created_time}"
    paging = {"more": False}
    out = []
    for page in _iter_conversation_pages(page_id, token, fields, paging=paging):
        for c in page:
            if parse_fb_time(c["updated_time"]) < since_utc:
                return out, False
            for m in (c.get("messages") or {}).get("data") or []:
                text = m.get("message") or ""
                sender = str((m.get("from") or {}).get("id", ""))
                if not text or not m.get("created_time") or sender == page_id:
                    continue
                created = parse_fb_time(m["created_time"])
                if since_utc <= created < until_utc:
                    out.append({"id": str(m.get("id", "")), "conv_id": str(c.get("id", "")),
                                "text": text, "created": created})
    return out, paging["more"]


def fetch_conversation_ids(page_id, token, since_utc, max_pages=40):
    """[(conv_id, updated_time)] của mọi hội thoại cập nhật từ since_utc (mới nhất trước), tối đa max_pages trang."""
    page_id, token = page_id.strip(), token.strip()
    out = []
    for page in _iter_conversation_pages(page_id, token, "id,updated_time", max_pages=max_pages):
        for c in page:
            updated = parse_fb_time(c["updated_time"])
            if updated < since_utc:
                return out
            if c.get("id"):
                out.append((str(c["id"]), updated))
    return out


def fetch_unread_today(page_id, token, now=None):
    r = fetch_summary(page_id, token, now)
    return r["khach"], r["tin"]


def fetch_page_from_token(token):
    """Page token tự biết nó thuộc page nào: trả về (page_id, tên)."""
    token = token.strip()
    try:
        js = fb_get(f"{GRAPH_BASE}/me?" + urllib.parse.urlencode({"fields": "id,name", "access_token": token}), token)
        return str(js.get("id", "")), js.get("name", "")
    except FbError as e:
        if e.code == 190:
            raise
    js = fb_get(f"{GRAPH_BASE}/me?" + urllib.parse.urlencode({"fields": "id", "access_token": token}), token)
    return str(js.get("id", "")), ""


def verify_page(page_id, token):
    """Kiểm tra Page ID + token do người quản lý đưa: khớp nhau và đọc được hộp thư.

    Không sửa/điền gì. Đúng → trả về tên page. Sai → FbError / NetError.
    """
    page_id, token = page_id.strip(), token.strip()
    try:
        owner, _ = fetch_page_from_token(token)
    except FbError as e:
        if e.code in (190, 102):
            raise
        owner = None  # thiếu quyền đọc thông tin page: bỏ qua bước so khớp
    if owner and owner != page_id:
        raise FbError(100, f"Page ID {page_id} không khớp token (token thuộc page {owner}).")
    fb_get(f"{GRAPH_BASE}/{page_id}/conversations?" + urllib.parse.urlencode(
        {"fields": "updated_time", "limit": 1, "access_token": token}), token)
    return fetch_page_name(page_id, token)


def fetch_page_name(page_id, token):
    """Tên page. Thiếu quyền đọc thông tin page thì lấy từ hộp thư; không được nữa thì trả về ID.

    Chỉ báo lỗi khi token hỏng (190) hoặc mất mạng.
    """
    page_id, token = page_id.strip(), token.strip()
    try:
        js = fb_get(f"{GRAPH_BASE}/{page_id}?" + urllib.parse.urlencode({"fields": "name", "access_token": token}), token)
        if js.get("name"):
            return js["name"]
    except FbError as e:
        if e.code == 190:
            raise
    try:
        js = fb_get(f"{GRAPH_BASE}/{page_id}/conversations?" + urllib.parse.urlencode(
            {"fields": "participants", "limit": 5, "access_token": token}), token)
        for conv in js.get("data", []):
            for person in (conv.get("participants") or {}).get("data", []):
                if str(person.get("id")) == page_id and person.get("name"):
                    return person["name"]
    except FbError as e:
        if e.code == 190:
            raise
    return page_id


# ---------------------------------------------------------------- Zalo

def _zalo_call(token, method, payload, timeout=HTTP_TIMEOUT):
    token = token.strip()
    # token nằm trong đường dẫn URL: mã hoá để ký tự lạ (dấu cách, xuống dòng…) không làm hỏng URL
    status, js = _http(f"{ZALO_BASE}/bot{urllib.parse.quote(token, safe=':')}/{method}", payload, timeout=timeout)
    if js is None:
        raise ZaloError(f"Zalo trả về dữ liệu lạ (HTTP {status}).")
    if not js.get("ok"):
        desc = js.get("description") or js.get("message") or f"HTTP {status}"
        code = js.get("error_code", status)
        raise ZaloError(_mask(f"{desc} (mã {code})", token), code=code)
    return js.get("result")


def zalo_send(token, chat_id, text):
    return _zalo_call(token, "sendMessage", {"chat_id": chat_id, "text": text[:2000]})


ZALO_GET_ME_TIMEOUT = 10
# getMe docs (bot.zaloplatforms.com/docs/apis/getMe) show result = {id, account_name, account_type,
# can_join_groups}; display_name/name are read first/last in case Zalo adds a friendlier field.
_BOT_NAME_FIELDS = ("display_name", "account_name", "name")


def zalo_get_me(token):
    """Bot Zalo này là ai: {"id", "name"} (chữ, có thể rỗng). Lỗi Zalo/mạng → ZaloError/NetError (đã che token)."""
    result = _zalo_call(token, "getMe", {}, timeout=ZALO_GET_ME_TIMEOUT)
    info = result if isinstance(result, dict) else {}
    name = next((v.strip() for v in (info.get(k) for k in _BOT_NAME_FIELDS) if isinstance(v, str) and v.strip()), "")
    bot_id = info.get("id")
    return {"id": str(bot_id) if isinstance(bot_id, (str, int)) and not isinstance(bot_id, bool) else "",
            "name": name[:100]}


def recipient_label(cfg, cid):
    name = ((cfg.get("zalo_labels") or {}).get(cid) or "").strip()
    return name or f"(chưa đặt tên) …{cid[-6:]}"


def zalo_send_all(cfg, text, per_recipient=None):
    """Gửi tới mọi nơi nhận. per_recipient(tên) → nội dung riêng cho từng nơi (tuỳ chọn).

    cfg["zalo_targets"] (bản nhiều bot: [{chat_id, label, token}]) → mỗi nơi nhận gửi bằng token bot của chính nó;
    không có thì dùng kiểu 1.x: một zalo_token cho mọi Chat ID trong zalo_chat_ids.
    Trả về danh sách lỗi, mỗi lỗi ghi TÊN nơi nhận (rỗng = gửi hết); lỗi một nơi không chặn nơi khác.
    """
    targets = cfg.get("zalo_targets")
    if targets is None:
        targets = [{"chat_id": cid, "label": recipient_label(cfg, cid), "token": cfg.get("zalo_token", "")}
                   for cid in chat_id_list(cfg)]
    errors = []
    for t in targets:
        label = t.get("label") or recipient_label(cfg, t["chat_id"])
        token = (t.get("token") or "").strip()
        if not token:
            errors.append(f"{label}: chưa có Token bot Zalo")
            continue
        try:
            zalo_send(token, t["chat_id"], per_recipient(label) if per_recipient else text)
        except (ZaloError, NetError) as e:
            errors.append(f"{label}: {e}")
    return errors


def zalo_poll_chats(token, wait=10):
    """Chờ tối đa `wait` giây, trả về các nơi vừa nhắn cho bot.

    Mỗi phần tử: {"chat_id", "group" (True/False), "sender", "text"}. Không có tin → [].
    Đây là cách DUY NHẤT để biết Chat ID: Zalo chỉ cho biết khi nơi đó nhắn cho bot.
    """
    try:
        result = _zalo_call(token, "getUpdates", {"timeout": wait}, timeout=wait + 15)
    except ZaloError as e:
        if str(e.code) == "408":  # hết thời gian chờ mà chưa có tin
            return []
        raise
    updates = result if isinstance(result, list) else ([result] if result else [])
    out = []
    for u in updates:
        msg = (u or {}).get("message") or {}
        chat = msg.get("chat") or {}
        sender = msg.get("from") or {}
        if chat.get("id"):
            out.append({
                "chat_id": str(chat["id"]),
                "group": chat.get("chat_type") == "GROUP",
                "sender": sender.get("display_name") or sender.get("name") or "?",
                "text": (msg.get("text") or "")[:40],
            })
    return out


def zalo_recent_chats(token):
    """(chat_id, mô tả, đoạn tin) – giữ cho tương thích."""
    return [(c["chat_id"], f"{c['sender']} ({'nhóm' if c['group'] else 'cá nhân'})", c["text"])
            for c in zalo_poll_chats(token, wait=30)]


# ---------------------------------------------------------------- lỗi dễ hiểu + hướng dẫn

HELP_TOKEN, HELP_PERMISSION, HELP_PAGE_ID, HELP_ZALO, HELP_NETWORK, HELP_LIMIT = (
    "Mục 1", "Mục 2", "Mục 3", "Mục 4", "Mục 5", "Mục 6")


# Tên quyền Facebook nằm trong câu báo lỗi (vd "Requires pages_messaging permission"). Tên quyền luôn viết
# thường; link tham khảo kèm theo (vd "...#reference-PAGES_ACCESS") bị bỏ trước khi tìm, kẻo nhận nhầm là quyền.
_PERM_RE = re.compile(r"\b(pages_[a-z_]+|read_insights)\b")
_URL_RE = re.compile(r"https?://\S+")


def friendly_error(e):
    """Đổi lỗi kỹ thuật thành (câu ngắn tiếng Việt, mục hướng dẫn hoặc None)."""
    if isinstance(e, NetError):
        return "Không có mạng hoặc không vào được Facebook/Zalo. App sẽ tự thử lại.", HELP_NETWORK
    if isinstance(e, ZaloError):
        return "Không gửi được Zalo. Kiểm tra Token bot Zalo và Chat ID.", HELP_ZALO
    if isinstance(e, FbError):
        text = str(e).lower()
        if e.code == 190 and ("malformed" in text or "cannot parse" in text):
            # Token dán thiếu/thừa ký tự (thường do bôi đen tay một phần ô token).
            return ("Token dán vào bị thiếu hoặc sai ký tự. Chép lại bằng nút sao chép cạnh ô token rồi dán."
                    ), HELP_TOKEN
        if e.code in (190, 102):
            return "Token Facebook không còn dùng được. Cần lấy token mới.", HELP_TOKEN
        if e.is_rate_limit:
            return "Facebook tạm giới hạn số lần kiểm tra. App tự kiểm tra thưa hơn.", HELP_LIMIT
        if "node type (user)" in text or e.code == 298 or "read_mailbox" in text:
            # read_mailbox (#298): đọc hộp thư bằng token người dùng – Facebook không cấp quyền này cho page.
            # /me là một người: dán nhầm token cá nhân (User Token) thay cho token của page.
            return ("Đây là token cá nhân, không phải Page Token. Lấy Page Token ở mục Cài đặt API Messenger "
                    "(bấm Tạo cạnh tên page)."), HELP_PERMISSION
        perms = sorted(set(_PERM_RE.findall(_URL_RE.sub(" ", str(e)))))
        if perms:
            # Ứng dụng thường đã có quyền; token mới tạo mới là thứ chưa mang quyền đó cho page này.
            return (f"Token còn thiếu quyền {', '.join(perms)}. Tạo lại token: ở bước Kết nối để tick đủ quyền "
                    "và chọn đúng page.", HELP_PERMISSION)
        if e.code in (10, 200):
            return "Token còn thiếu quyền. Cần thêm quyền rồi tạo token mới.", HELP_PERMISSION
        if e.code == 100:
            return "Page ID không đúng hoặc token không thuộc page này.", HELP_PAGE_ID
        return "Facebook đang trục trặc. App sẽ tự thử lại.", None
    return "Có lỗi không lường trước. App sẽ tự thử lại.", None


from help_page import HELP_HTML  # noqa: E402  (trang Hướng dẫn: src/help_page.py)


def help_file():
    path = os.path.join(config_dir(), "huong_dan.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(HELP_HTML)
    return path


# ---------------------------------------------------------------- nội dung tin

DEFAULT_TEMPLATES = {
    "tpl_remind": (
        "🚩 {page} | {gio} (Nhắc lần {lan})\n"
        "🔹 Khách chờ trả lời: {khach}\n"
        "🔹 Lượt nhắn chưa đọc: {luot}\n"
        "🔸 Chờ từ {cho_tu} ({cho_phut} phút)"
    ),
    "tpl_cleared": (
        "✅ {page} | {gio}\n"
        "🔹 Đã đọc hết tin hôm nay"
    ),
}

TEMPLATE_VARS = {
    "page": "tên fanpage",
    "khach": "số khách đang chờ trả lời",
    "luot": "số lượt nhắn chưa đọc (tin cách nhau dưới X phút = 1 lượt)",
    "tin_chua_doc": "số tin lẻ chưa đọc (khách gõ nhiều dòng = nhiều tin)",
    "gio": "giờ gửi (HH:MM)",
    "ngay": "ngày (dd/mm/yyyy)",
    "lan": "nhắc lần thứ mấy (từ khi có tin chưa đọc)",
    "cho_tu": "giờ của tin chưa đọc cũ nhất",
    "cho_phut": "khách đã chờ bao nhiêu phút",
    "tu_hom_qua": "số khách chờ từ hôm qua (khi bật nhắc cả tin tồn từ hôm qua)",
    "may": "tên máy đang chạy app",
    "tram": "tên hiển thị (đặt ở Cài đặt chung)",
}

SAMPLE_VALUES = {
    "page": "Shop ABC", "tin_chua_doc": "7", "khach": "2", "luot": "3", "gio": "09:26", "ngay": "05/12/2026",
    "lan": "2", "cho_tu": "09:16", "cho_phut": "10", "tu_hom_qua": "1", "may": "DESKTOP-01", "tram": "Quầy 1",
}

_VAR_RE = re.compile(r"\{(\w+)\}")
# Mẫu tin nhắc MẶC ĐỊNH ghi thêm số khách chờ từ tối qua ngay sau số khách (chỉ khi có). Mẫu người dùng tự soạn giữ
# nguyên: muốn có số này thì dùng biến {tu_hom_qua}.
_OVERNIGHT_NOTE = " ({tu_hom_qua} khách từ tối qua)"
_KHACH_VAR = "{khach}"


def template_of(cfg, key):
    tpl = (cfg.get(key) or "").strip("\n")
    return tpl if tpl.strip() else DEFAULT_TEMPLATES[key]


def remind_template(cfg, from_yesterday=0):
    """Mẫu tin nhắc của cfg; là mẫu mặc định và có khách chờ từ hôm qua → thêm "(N khách từ tối qua)"."""
    tpl = template_of(cfg, "tpl_remind")
    if from_yesterday and tpl == DEFAULT_TEMPLATES["tpl_remind"]:
        tpl = tpl.replace(_KHACH_VAR, _KHACH_VAR + _OVERNIGHT_NOTE, 1)
    return tpl


def unknown_vars(tpl):
    return sorted({v for v in _VAR_RE.findall(tpl) if v not in TEMPLATE_VARS})


def render(tpl, values):
    """Điền {biến}. Biến lạ giữ nguyên (không làm hỏng tin)."""
    return _VAR_RE.sub(lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), tpl)[:2000]


def _line_head(icon, title, page_name):
    return f"{icon} {title} | {page_name}"


def msg_token_bad(page_name, reason):
    return (f"{_line_head('⚠️', 'LỖI', page_name)}\n"
            f"🔹 {reason}\n"
            f"👉 Đang KHÔNG kiểm tra được tin. Mở app → nút Hướng dẫn")


def msg_rate_limited(page_name, minutes):
    return (f"{_line_head('⚠️', 'Facebook tạm giới hạn', page_name)}\n"
            f"🔹 Tạm kiểm tra mỗi {minutes} phút, tự trở lại bình thường")


# msg_app_on/off/exit/updated giữ nguyên chữ ký 1.x chỉ để test cũ giữ ý nghĩa; bản 2.0 soạn tin
# bật/tắt/thoát/cập nhật ở app_notices (gộp theo nơi nhận, dòng cuối là tên hiển thị). `version` không còn hiện ra.
def msg_app_on(page_name, remind_min, version, resumed=None):
    """resumed=(số lần đã nhắc, giờ bắt đầu) nếu app mở lại giữa một đợt nhắc trong ngày."""
    text = (f"{_line_head('▶️', 'BẮT ĐẦU theo dõi', page_name)}\n"
            f"🔹 Nhắc tin chưa đọc mỗi {remind_min} phút")
    if resumed and resumed[0] > 0:
        count, since = resumed
        text += (f"\n🔸 App mở lại khi còn tin chưa đọc: đã nhắc {count} lần"
                 + (f" (từ {since:%H:%M})" if since else "") + f", nhắc tiếp từ lần {count + 1}")
    return text


def msg_app_off(page_name):
    return (f"{_line_head('⏸️', 'ĐÃ TẮT theo dõi', page_name)}\n"
            f"⚠️ Sẽ KHÔNG còn nhắc tin chưa đọc")


def msg_app_exit(page_name):
    return (f"{_line_head('⏹️', 'APP ĐÃ THOÁT', page_name)}\n"
            f"⚠️ Sẽ KHÔNG còn nhắc tin chưa đọc")


def msg_app_updated(page_name, old, new):
    return (f"{_line_head('🔄', 'CẬP NHẬT', page_name)}\n"
            f"🔹 Bản {old} → {new}, cài đặt giữ nguyên")


def msg_test(now, label=None):
    return (f"🧪 Tin thử | {now:%H:%M}\n"
            + (f"🔹 Gửi tới: {label}\n" if label else "")
            + "🔹 Bot Zalo gửi được tin ✔")


# ---------------------------------------------------------------- khởi động cùng Windows

def startup_file():
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return None
    return os.path.join(appdata, r"Microsoft\Windows\Start Menu\Programs\Startup",
                        "NhacTinFanpage.cmd")


def launch_command():
    if getattr(sys, "frozen", False):
        return f'start "" "{sys.executable}" --minimized'
    pyw = sys.executable.replace("python.exe", "pythonw.exe")
    script = os.path.abspath(sys.argv[0])
    return f'start "" "{pyw}" "{script}" --minimized'


def set_autostart(enabled):
    path = startup_file()
    if not path:
        return
    if enabled:
        with open(path, "w", encoding="utf-8") as f:
            f.write("@echo off\r\nchcp 65001 >nul\r\n" + launch_command() + "\r\n")
    elif os.path.exists(path):
        os.remove(path)


# ---------------------------------------------------------------- vòng theo dõi

class Monitor:
    """Quyết định khi nào kiểm tra và khi nào gửi Zalo. Không phụ thuộc giao diện."""

    ALERT_REPEAT = timedelta(minutes=60)  # cảnh báo lỗi lặp lại tối đa 1 lần/giờ

    def __init__(self, get_cfg, log, on_status,
                 fetch=fetch_summary, get_name=fetch_page_name,
                 send=zalo_send_all, clock=None, state_file=None):
        self.state_file = state_file  # None = không lưu (dùng cho test)
        self.get_cfg = get_cfg
        self.log = log
        self.on_status = on_status
        self.fetch = fetch
        self.get_name = get_name
        self.send = send
        self.clock = clock or (lambda: datetime.now(VN_TZ))
        self.running = False
        self.next_run = None
        self.backoff = 1
        self.last_msgs = None
        self.streak_start = None   # lúc bắt đầu có tin chưa đọc
        self.streak_count = 0      # đã báo bao nhiêu lần trong đợt này
        self.force_send = False
        self.page_name = None
        self._page_name_for = None
        self._last_error_alert = {}

    def start(self):
        self.running = True
        self.backoff = 1
        self.last_msgs = None
        self.streak_start = None
        self.streak_count = 0
        self.load_state()
        self.next_run = self.clock()

    # --- nhớ đợt nhắc qua các lần tắt/mở app (chống reset về "Nhắc lần 1") ---
    def load_state(self):
        if not self.state_file:
            return
        try:
            with open(self.state_file, encoding="utf-8") as f:
                st = json.load(f)
        except (OSError, ValueError):
            return
        try:
            if st.get("date") != f"{self.clock():%Y-%m-%d}":
                return  # sang ngày mới: đếm lại
            count = int(st.get("streak_count") or 0)
            last = st.get("last_msgs")
            last = None if last is None else int(last)
            start = st.get("streak_start")
            start = datetime.fromisoformat(start) if start else None
        except (AttributeError, TypeError, ValueError):
            return  # file hỏng: bỏ qua, đếm lại từ đầu (không làm sập nút BẬT)
        self.streak_count, self.last_msgs, self.streak_start = count, last, start

    def save_state(self):
        if not self.state_file:
            return
        st = {
            "date": f"{self.clock():%Y-%m-%d}",
            "streak_count": self.streak_count,
            "streak_start": self.streak_start.isoformat() if self.streak_start else None,
            "last_msgs": self.last_msgs,
        }
        try:
            tmp = self.state_file + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(st, f)
            os.replace(tmp, self.state_file)
        except OSError:
            pass

    def resumed_info(self):
        """(số lần đã nhắc, giờ bắt đầu) nếu đang dở một đợt nhắc trong ngày, ngược lại None."""
        return (self.streak_count, self.streak_start) if self.streak_count > 0 else None

    def request_now(self):
        """Nút Đếm tin ngay = đến hạn nhắc ngay bây giờ (đếm thật, còn tin thì báo, chu kỳ tính lại)."""
        if self.running:
            self.force_send = True
            self.next_run = self.clock()

    def stop(self):
        self.running = False
        self.next_run = None

    def due(self):
        return self.running and self.next_run is not None and self.clock() >= self.next_run

    def _zalo_errors(self, errs):
        if errs:
            self.log("Không gửi được Zalo. Kiểm tra Token bot Zalo và Chat ID.",
                     detail="; ".join(errs), section=HELP_ZALO)

    def _alert_once(self, kind, text, cfg):
        now = self.clock()
        last = self._last_error_alert.get(kind)
        if last is None or now - last >= self.ALERT_REPEAT:
            self._last_error_alert[kind] = now
            self._zalo_errors(self.send(cfg, text))

    def values(self, cfg, now, summary):
        times = summary.get("times")
        luot = luot_of(summary, int(cfg.get("gop_phut", 15)))
        oldest = min((ts[0] for ts in times if ts), default=None) if times else None
        start = (oldest.astimezone(VN_TZ) if oldest else None) or self.streak_start or now
        return {
            "page": self.page_name or cfg.get("page_id", ""),
            "khach": summary["khach"], "luot": luot, "tin_chua_doc": summary["tin"],
            "gio": f"{now:%H:%M}", "ngay": f"{now:%d/%m/%Y}",
            "lan": max(self.streak_count, 1),
            "cho_tu": f"{start:%H:%M}", "cho_phut": max(0, int((now - start).total_seconds() // 60)),
            "tu_hom_qua": int(summary.get("tu_hom_qua") or 0),
            "may": pc_name(),
            "tram": cfg.get("station_name", ""),
        }

    def run_once(self):
        cfg = self.get_cfg()
        now = self.clock()
        interval = timedelta(minutes=int(cfg["interval_min"]))
        force, self.force_send = self.force_send, False

        if not in_work_hours(cfg, now):
            self.last_msgs = None
            self.streak_start = None
            self.streak_count = 0
            self.save_state()
            self.next_run = now + timedelta(minutes=1)
            self.on_status("idle", f"Ngoài giờ làm việc ({cfg['work_start']}–{cfg['work_end']}), đang chờ.")
            return

        page_id, token = cfg["page_id"], cfg["page_token"]
        try:
            if self._page_name_for != page_id or not self.page_name:
                self.page_name = self.get_name(page_id, token)
                self._page_name_for = page_id
            summary = self.fetch(page_id, token)
            if isinstance(summary, tuple):  # (khách, tin) không có giờ tin
                summary = {"khach": summary[0], "tin": summary[1], "times": None}
            convs, msgs = summary["khach"], summary["tin"]
        except FbError as e:
            name = self.page_name or page_id
            msg, section = friendly_error(e)
            detail = f"Facebook mã {e.code}: {e}"
            if e.is_rate_limit:
                self.backoff = min(self.backoff * 2, 4)
                minutes = int(cfg["interval_min"]) * self.backoff
                self.log(f"{msg} (mỗi {minutes} phút)", detail=detail, section=section)
                self.on_status("warn", msg + (f" Xem {section} ở nút Hướng dẫn." if section else ""))
                self._alert_once("rate", msg_rate_limited(name, minutes), cfg)
            elif section in (HELP_TOKEN, HELP_PERMISSION, HELP_PAGE_ID):
                self.log(msg, detail=detail, section=section)
                self.on_status("error", msg + f" Xem {section} ở nút Hướng dẫn.")
                self._alert_once("token", msg_token_bad(name, msg), cfg)
            else:
                self.log(msg, detail=detail, section=section)
                self.on_status("warn", msg + (f" Xem {section} ở nút Hướng dẫn." if section else ""))
            self.next_run = now + interval * self.backoff
            return
        except NetError as e:
            msg, section = friendly_error(e)
            self.log(msg, detail=str(e), section=section)
            self.on_status("warn", msg + (f" Xem {section} ở nút Hướng dẫn." if section else ""))
            self.next_run = now + timedelta(minutes=2)
            return

        self.backoff = 1
        self._last_error_alert.pop("token", None)
        self._last_error_alert.pop("rate", None)

        prev = self.last_msgs
        if msgs > 0:
            kind = "manual" if force else ("first" if prev is None else "remind")
            if self.streak_start is None:
                self.streak_start = now
            self.streak_count += 1
            v = self.values(cfg, now, summary)
            errs = self.send(cfg, render(remind_template(cfg, v["tu_hom_qua"]), v))
            why = {"manual": "bấm Đếm tin ngay", "first": "lần đếm đầu", "remind": "đến hạn nhắc"}[kind]
            self.log(f"{convs} khách chờ trả lời ({v['luot']} lượt nhắn) – nhắc lần {v['lan']}, {why}"
                     + ("." if errs else " → đã nhắc Zalo."))
            self._zalo_errors(errs)
        elif msgs == 0 and prev and cfg.get("notify_when_cleared"):
            errs = self.send(cfg, render(template_of(cfg, "tpl_cleared"), self.values(cfg, now, summary)))
            self.log("Đã đọc hết tin" + ("." if errs else " → đã báo Zalo."))
            self._zalo_errors(errs)
        elif msgs != prev:
            self.log(f"{convs} khách chờ trả lời." if msgs else "Không có tin chưa đọc.")
        if msgs == 0:
            self.streak_start = None
            self.streak_count = 0
        self.last_msgs = msgs
        self.save_state()

        self.next_run = now + interval
        state = "unread" if msgs > 0 else "ok"
        text = (f"{now:%H:%M} – {convs} khách chờ trả lời ({self.values(cfg, now, summary)['luot']} lượt nhắn)."
                if msgs else f"{now:%H:%M} – không có tin chưa đọc.")
        if msgs > 0:
            text += f" Nhắc lại lúc {self.next_run:%H:%M}."
        self.on_status(state, text)
