"""Chuyển cài đặt + đợt nhắc đang dở của bản 1.x (config.json, state.json) sang CSDL 2.0.

Chỉ chạy khi: có config.json, CHƯA có file dấu `migrated.v1` cạnh nó, VÀ CSDL chưa có page nào.
Trình tự (trọn gói hoặc không gì cả):
1. Sao lưu config.json → config.v1-backup.json, state.json → state.v1-backup.json (không bao giờ xoá bản gốc)
   – làm TRƯỚC mọi thao tác ghi CSDL.
2. Mọi lệnh ghi CSDL nằm trong MỘT `store.transaction()`.
3. Sau khi COMMIT xong mới ghi file dấu `migrated.v1` (nội dung: giờ ISO).
Lỗi giữa chừng → ROLLBACK, đóng CSDL, xoá nhactin.db/-wal/-shm nếu chính lần chuyển này tạo ra CSDL,
giữ nguyên file 1.x và báo MigrationError; lần mở app sau sẽ thử lại (chưa có dấu).
"""
import json
import os
import shutil
from datetime import datetime

import core
from store import Store

MARKER = "migrated.v1"
CONFIG_FILE = "config.json"
STATE_FILE = "state.json"
DB_SUFFIXES = ("", "-wal", "-shm")

# cài đặt chung chép thẳng từ config.json 1.x (luôn lưu dạng chữ)
_SETTING_KEYS = ("zalo_token", "tpl_remind", "tpl_cleared", "notify_app_state", "autostart_windows",
                 "start_monitoring_on_open", "last_version")


class MigrationError(Exception):
    """Không chuyển được cài đặt 1.x; CSDL đã được trả về như trước, file 1.x còn nguyên."""


def _read_json(path):
    """Đọc JSON object; thiếu file / hỏng / không phải object → None (giống core.load_config)."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _load_v1_config(v1_dir):
    cfg = dict(core.DEFAULT_CONFIG)
    saved = _read_json(os.path.join(v1_dir, CONFIG_FILE))
    if saved:
        cfg.update(saved)
    return cfg


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _setting_value(key, value):
    """Giá trị cài đặt 1.x → chữ; kiểu lạ → giá trị mặc định 1.x."""
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, str):
        return value
    default = core.DEFAULT_CONFIG[key]
    return ("1" if default else "0") if isinstance(default, bool) else str(default)


def _int_in(value, low, high, default):
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return n if low <= n <= high else default


def _hhmm(value, default):
    try:
        core.parse_hhmm(value)
    except (AttributeError, ValueError):
        return default
    return value.strip()


def _page_fields(cfg):
    """Dòng pages từ config 1.x, hoặc None nếu thiếu Page ID / token hợp lệ."""
    page_id, token = _text(cfg.get("page_id")), _text(cfg.get("page_token"))
    if not page_id.isdigit() or len(token) < 20:
        return None
    d = core.DEFAULT_CONFIG
    return {
        "fb_page_id": page_id,
        "name": _text(cfg.get("page_name_cache")) or page_id,
        "token": token,
        "enabled": True,  # pages.enabled là nguồn sự thật duy nhất; start_monitoring_on_open chỉ lưu ẩn
        "interval_min": _int_in(cfg.get("interval_min"), 1, 120, d["interval_min"]),
        "gop_phut": _int_in(cfg.get("gop_phut"), 1, 240, d["gop_phut"]),
        "work_hours_only": bool(cfg.get("work_hours_only", d["work_hours_only"])),
        "work_start": _hhmm(cfg.get("work_start"), d["work_start"]),
        "work_end": _hhmm(cfg.get("work_end"), d["work_end"]),
        "notify_when_cleared": bool(cfg.get("notify_when_cleared", d["notify_when_cleared"])),
        "tpl_mode": "shared",
    }


def _recipients(cfg):
    """[(chat_id, tên gợi nhớ)] theo thứ tự 1.x, bỏ trùng."""
    ids = core.chat_id_list({"zalo_chat_ids": cfg.get("zalo_chat_ids") if isinstance(
        cfg.get("zalo_chat_ids"), str) else ""})
    labels = cfg.get("zalo_labels") if isinstance(cfg.get("zalo_labels"), dict) else {}
    return [(cid, _text(labels.get(cid))) for cid in dict.fromkeys(ids)]


def _runtime(v1_dir, today):
    """Đợt nhắc đang dở trong state.json nếu là của hôm nay (quy tắc 1.x), ngược lại None."""
    st = _read_json(os.path.join(v1_dir, STATE_FILE))
    if not st or st.get("date") != today:
        return None
    try:
        count = int(st.get("streak_count") or 0)
        last = st.get("last_msgs")
        last = None if last is None else int(last)
        start = st.get("streak_start")
        start = datetime.fromisoformat(start).isoformat() if start else None
    except (TypeError, ValueError):
        return None  # file hỏng: bỏ qua như bản 1.x
    return {"day": today, "streak_count": max(count, 0), "streak_start": start, "last_msgs": last}


def _db_files(store_path):
    return [store_path + s for s in DB_SUFFIXES]


def _has_pages(store_path):
    if not os.path.exists(store_path):
        return False
    store = Store(store_path)
    try:
        return bool(store.list_pages())
    finally:
        store.close()


def needs_migration(store_path, v1_dir):
    """True khi có config.json 1.x, chưa có dấu migrated.v1 và CSDL chưa có page (không tạo CSDL mới)."""
    if not os.path.isfile(os.path.join(v1_dir, CONFIG_FILE)):
        return False
    if os.path.exists(os.path.join(v1_dir, MARKER)):
        return False
    return not _has_pages(store_path)


def _backup(v1_dir):
    for name, backup in ((CONFIG_FILE, "config.v1-backup.json"), (STATE_FILE, "state.v1-backup.json")):
        src = os.path.join(v1_dir, name)
        if os.path.isfile(src):
            shutil.copy2(src, os.path.join(v1_dir, backup))


def _write_all(store, cfg, runtime, now):
    """Mọi lệnh ghi CSDL – gọi bên trong store.transaction(). Trả về (số page, số nơi nhận, resumed)."""
    settings = {key: _setting_value(key, cfg.get(key)) for key in _SETTING_KEYS}
    settings["station_name"] = core.pc_name()
    settings["migrated_from_v1"] = now.isoformat()
    store.update_settings(settings, int(store.get_settings().get("settings_version", "1")))

    existing = {r["chat_id"]: r["id"] for r in store.list_recipients()}
    rids = []
    for cid, label in _recipients(cfg):
        rids.append(existing[cid] if cid in existing else store.add_recipient(cid, label))

    fields = _page_fields(cfg)
    if fields is None:
        return 0, len(rids), False
    page_id = store.add_page(fields, rids)
    if runtime:
        store.save_runtime(page_id, **runtime)
    return 1, len(rids), bool(runtime and runtime["streak_count"] > 0)


def migrate(store_path, v1_dir, now=None):
    """Chuyển cài đặt 1.x vào CSDL. Trả về {"pages", "recipients", "resumed"}; lỗi → MigrationError."""
    now = now or datetime.now(core.VN_TZ)
    cfg = _load_v1_config(v1_dir)
    runtime = _runtime(v1_dir, f"{now.astimezone(core.VN_TZ):%Y-%m-%d}")
    try:
        _backup(v1_dir)
    except OSError as e:
        raise MigrationError(f"Không sao lưu được cài đặt cũ: {e}") from e

    created_db = not os.path.exists(store_path)
    store = None
    try:
        store = Store(store_path)
        with store.transaction():
            pages, recipients, resumed = _write_all(store, cfg, runtime, now)
    except Exception as e:  # noqa: BLE001 – mọi lỗi đều phải trả CSDL về trạng thái cũ
        if store is not None:
            try:
                store.close()
            except Exception:  # noqa: BLE001 – đã lỗi rồi, đóng không được thì vẫn dọn file
                pass
            store = None
        if created_db:
            for path in _db_files(store_path):
                try:
                    os.remove(path)
                except OSError:
                    pass  # không có file, hoặc file còn bị khoá: CSDL đã ROLLBACK, không có page → lần sau vẫn chuyển lại
        raise MigrationError(f"Không chuyển được cài đặt cũ: {type(e).__name__}: {e}") from e
    finally:
        if store is not None:
            store.close()

    try:
        with open(os.path.join(v1_dir, MARKER), "w", encoding="utf-8") as f:
            f.write(now.isoformat())
    except OSError as e:
        # dữ liệu đã vào CSDL; chạy lại sau vẫn an toàn (nơi nhận cũ được dùng lại, có page thì không chuyển)
        raise MigrationError(f"Đã chuyển cài đặt cũ nhưng không ghi được file dấu: {e}") from e
    return {"pages": pages, "recipients": recipients, "resumed": resumed}
