"""Nhiều bot Zalo: mỗi nơi nhận thuộc một bot, tin tới nơi nhận nào thì gửi bằng token bot của nơi đó.

- `public_bot()` là đường DUY NHẤT đưa bot ra giao diện: danh sách trường cho phép, không bao giờ có token.
- `send_cfg()` dựng phần Zalo của cfg phẳng cho `core.zalo_send_all` (dùng chung cho tin nhắc, báo cáo tuần).
Chỉ dùng thư viện chuẩn.
"""
import core

NO_TOKEN = "chưa có Token bot Zalo"


def id_hint(token):
    """"…" + 4 số cuối của mã bot (phần số đứng trước ":" trong token bot Zalo). Token không đúng dạng → "":
    không bao giờ lấy gợi ý từ phần bí mật sau dấu ":"."""
    prefix, sep, _ = (token or "").strip().partition(":")
    if not sep or not (prefix.isascii() and prefix.isdigit()):
        return ""
    return "…" + prefix[-4:]


def public_bot(bot):
    """Bot cho API: {id, name, id_hint, set, recipients}. Token không bao giờ có ở đây."""
    token = (bot.get("token") or "").strip()
    return {"id": bot["id"], "name": bot.get("name") or "", "id_hint": id_hint(token), "set": bool(token),
            "recipients": int(bot.get("recipients") or 0)}


def recipient_label(recipient):
    """Tên nơi nhận trong tin lỗi / nhật ký: tên gợi nhớ, không có thì "(chưa đặt tên) …6 số cuối"."""
    cid = recipient["chat_id"]
    return core.recipient_label({"zalo_labels": {cid: recipient.get("label") or ""}}, cid)


def targets(recipients, tokens):
    """[{chat_id, label, token, bot_id}] theo thứ tự nơi nhận; tokens = {bot_id: token} (store.bot_tokens())."""
    return [{"chat_id": r["chat_id"], "label": recipient_label(r), "bot_id": r.get("bot_id"),
             "token": (tokens.get(r.get("bot_id")) or "").strip()} for r in recipients]


def send_cfg(store, recipients):
    """Phần Zalo của cfg phẳng: zalo_targets (mỗi nơi nhận một token) + các khoá kiểu 1.x để kiểm tra cfg.

    zalo_token = token đầu tiên khác rỗng trong các nơi nhận ("" khi không nơi nào có bot đã nhập token) → validate_config
    báo "Chưa có Token bot Zalo." đúng lúc page không gửi được tới bất kỳ ai.
    """
    tgs = targets(recipients, store.bot_tokens())
    return {
        "zalo_token": next((t["token"] for t in tgs if t["token"]), ""),
        "zalo_chat_ids": ",".join(r["chat_id"] for r in recipients),
        "zalo_labels": {r["chat_id"]: r["label"] for r in recipients if (r.get("label") or "").strip()},
        "zalo_targets": tgs,
    }
