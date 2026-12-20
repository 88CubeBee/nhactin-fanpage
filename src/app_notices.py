"""Tin báo trạng thái app của bản 2.0 (bật / tắt / thoát / cập nhật / có bản mới) gửi qua Zalo.

Đây là nơi DUY NHẤT soạn các tin này (core.msg_app_* chỉ giữ cho test 1.x). Quy tắc:
- Gộp theo NƠI NHẬN: mỗi nơi nhận một tin liệt kê các page của nó (mỗi page một dòng 🔹).
- Tin "bật" ghi chu kỳ riêng của từng page; page đang dở một đợt nhắc có thêm dòng 🔸.
- Tin bật/tắt/thoát kết thúc bằng dòng `— <tên hiển thị>` (vd "— Giám thị"; bỏ dòng này khi tên trống).
- Không bao giờ có dòng "Máy:" hay số phiên bản – trừ tin cập nhật (chỉ ghi bản cũ → bản mới) và tin có bản mới.
"""
from datetime import datetime

import core
import zalo_bots

_HEADS = {
    "on": "▶️ BẮT ĐẦU theo dõi",
    "off": "⏸️ ĐÃ TẮT theo dõi",
    "exit": "⏹️ APP ĐÃ THOÁT",
}
_STOP_LINE = "⚠️ Sẽ KHÔNG còn nhắc tin chưa đọc"
KINDS = ("on", "off", "exit", "update", "newver")


def _hhmm(since):
    """Giờ bắt đầu đợt nhắc dạng HH:MM; nhận datetime hoặc chữ ISO; không có/hỏng → ''."""
    if isinstance(since, str) and since:
        try:
            since = datetime.fromisoformat(since)
        except ValueError:
            return ""
    if isinstance(since, datetime):
        if since.tzinfo is not None:
            since = since.astimezone(core.VN_TZ)
        return f"{since:%H:%M}"
    return ""


def _resumed_line(name, info):
    count, since = (tuple(info) + (None, None))[:2]
    try:
        count = int(count or 0)
    except (TypeError, ValueError):
        return None
    if count <= 0:
        return None
    hhmm = _hhmm(since)
    return (f"🔸 {name}: đã nhắc {count} lần" + (f" (từ {hhmm})" if hhmm else "")
            + f", nhắc tiếp từ lần {count + 1}")


def status_message(kind, pages, station, resumed=None):
    """Tin bật/tắt/thoát. pages = [(tên page, chu kỳ phút)]; resumed = {tên page: (số lần, giờ bắt đầu)}."""
    if kind not in _HEADS:
        raise ValueError(f"loại tin không hợp lệ: {kind}")
    resumed = resumed or {}
    lines = [_HEADS[kind]]
    for name, interval in pages:
        if kind == "on":
            lines.append(f"🔹 {name} (mỗi {interval} phút)")
            extra = _resumed_line(name, resumed[name]) if name in resumed else None
            if extra:
                lines.append(extra)
        else:
            lines.append(f"🔹 {name}")
    if kind != "on":
        lines.append(_STOP_LINE)
    station = (station or "").strip()
    if station:
        lines.append(f"— {station}")
    return "\n".join(lines)


def update_message(page_names, old, new):
    """Tin cập nhật phiên bản (không có dòng tên hiển thị)."""
    lines = ["🔄 CẬP NHẬT"] + [f"🔹 {name}" for name in page_names]
    lines.append(f"🔹 Bản {old} → {new}, cài đặt giữ nguyên")
    return "\n".join(lines)


def new_version_message(current, latest, station):
    """Tin "có bản mới" (update_check gửi một lần cho mỗi bản). Không liệt kê page; ký tên để biết máy nào cần lên.
    Không kèm link tải: tin tới cả nhóm Zalo, người quản lý app tự xem thay đổi và quyết định trong app."""
    lines = [f"🆕 CÓ BẢN MỚI {latest}", f"🔹 Đang dùng bản {current}", "🔹 Xem thay đổi: Cài đặt → Bản mới"]
    station = (station or "").strip()
    if station:
        lines.append(f"— {station}")
    return "\n".join(lines)


def send_grouped(store, send_one=core.zalo_send, kind="on", page_ids=(), station="",
                 resumed=None, old="", new=""):
    """Gửi một tin cho mỗi nơi nhận, liệt kê các page (trong page_ids) gửi tới nơi đó.

    send_one(zalo_token, chat_id, text) – token là của bot mà nơi nhận đó thuộc về.
    resumed = {page_id: (số lần, giờ bắt đầu)} (chỉ dùng cho "on").
    Không gửi gì khi cài đặt notify_app_state = "0", hoặc tin cập nhật mà bản cũ = bản mới.
    Trả về danh sách lỗi "tên nơi nhận: lý do" (rỗng = gửi hết); lỗi một nơi không chặn nơi khác.
    """
    if kind not in KINDS:
        raise ValueError(f"loại tin không hợp lệ: {kind}")
    settings = store.get_settings()
    if settings.get("notify_app_state", "1") == "0":
        return []
    if kind == "update" and str(old) == str(new):
        return []

    # nơi nhận → các page của nó, giữ thứ tự page_ids; page đã xoá/không có thì bỏ qua
    groups = {}
    for pid in dict.fromkeys(page_ids):
        page = store.get_page(pid)
        if page is None:
            continue
        for rec in store.page_recipients(pid):
            groups.setdefault(rec["id"], (rec, []))[1].append(page)

    tokens = store.bot_tokens()
    resumed = resumed or {}
    errors = []
    for rid in sorted(groups):
        rec, pages = groups[rid]
        label = zalo_bots.recipient_label(rec)
        token = (tokens.get(rec.get("bot_id")) or "").strip()
        if kind == "update":
            text = update_message([p["name"] for p in pages], old, new)
        elif kind == "newver":
            text = new_version_message(old, new, station)
        else:
            by_name = {p["name"]: resumed[p["id"]] for p in pages if p["id"] in resumed}
            text = status_message(kind, [(p["name"], p["interval_min"]) for p in pages], station, by_name)
        if not token:
            errors.append(f"{label}: chưa có Token bot Zalo")
            continue
        try:
            send_one(token, rec["chat_id"], text)
        except (core.ZaloError, core.NetError) as e:
            errors.append(f"{label}: {e}")
    return errors
