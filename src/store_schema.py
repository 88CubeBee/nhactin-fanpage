"""Lược đồ CSDL SQLite của Nhắc tin Fanpage 2.x và cách nâng cấp an toàn.

- Phiên bản lược đồ lưu trong `PRAGMA user_version`; `MIGRATIONS[i]` đưa CSDL từ bản i lên bản i + 1.
- Trước mỗi bước nâng cấp một CSDL đã có bảng từ trước: sao lưu ra `<file>.bak-v<cũ>-<giờ>` (giữ tối đa 2 bản).
- Mỗi bước chạy với foreign_keys TẮT (để dựng lại bảng mà không kéo theo ON DELETE CASCADE) trong một giao dịch;
  trước COMMIT kiểm tra `foreign_key_check`: còn tham chiếu hỏng thì quay lui cả bước.
- File CSDL hỏng (không phải CSDL, "malformed", quick_check lỗi): đổi tên thành `<file>.broken-<giờ>` (giữ tối đa
  2 bản) rồi tạo CSDL mới. CSDL bị khoá/bận/lỗi ổ đĩa thì KHÔNG đổi tên: lỗi đi lên để app báo.
- KHÔNG có bảng nào chứa nội dung tin nhắn của khách (chỉ đếm số và từ rời).
Chỉ dùng thư viện chuẩn.
"""
import os
import sqlite3
from datetime import datetime

SCHEMA_V1 = """
CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE pages(
 id INTEGER PRIMARY KEY, fb_page_id TEXT NOT NULL UNIQUE, name TEXT NOT NULL, token TEXT NOT NULL,
 enabled INTEGER NOT NULL DEFAULT 1, interval_min INTEGER NOT NULL DEFAULT 10, gop_phut INTEGER NOT NULL DEFAULT 15,
 work_hours_only INTEGER NOT NULL DEFAULT 1, work_start TEXT NOT NULL DEFAULT '08:00',
 work_end TEXT NOT NULL DEFAULT '18:00',
 notify_when_cleared INTEGER NOT NULL DEFAULT 1,
 tpl_mode TEXT NOT NULL DEFAULT 'shared' CHECK(tpl_mode IN ('shared','custom')),
 tpl_remind TEXT NOT NULL DEFAULT '', tpl_cleared TEXT NOT NULL DEFAULT '',
 topics_enabled INTEGER NOT NULL DEFAULT 0, sort_order INTEGER NOT NULL DEFAULT 0,
 version INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);

CREATE TABLE recipients(id INTEGER PRIMARY KEY, chat_id TEXT NOT NULL UNIQUE, label TEXT NOT NULL DEFAULT '',
 is_group INTEGER, version INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);

CREATE TABLE page_recipients(page_id INTEGER REFERENCES pages(id) ON DELETE CASCADE,
 recipient_id INTEGER REFERENCES recipients(id) ON DELETE CASCADE, PRIMARY KEY(page_id, recipient_id));

CREATE TABLE page_runtime(page_id INTEGER PRIMARY KEY REFERENCES pages(id) ON DELETE CASCADE,
 day TEXT, streak_count INTEGER NOT NULL DEFAULT 0, streak_start TEXT, last_msgs INTEGER,
 status TEXT NOT NULL DEFAULT 'off', status_text TEXT NOT NULL DEFAULT '', khach INTEGER, luot INTEGER,
 checked_at TEXT, next_run TEXT,
 jobs_day TEXT, jobs_retry_at TEXT, seeded_at TEXT, insights_ok INTEGER,
 collect_cursor TEXT, topics_note TEXT);

CREATE TABLE seen_conversations(page_id INTEGER REFERENCES pages(id) ON DELETE CASCADE, conv_id TEXT NOT NULL,
 first_day TEXT NOT NULL, seeded INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(page_id, conv_id));

CREATE TABLE daily_new_customers(page_id INTEGER REFERENCES pages(id) ON DELETE CASCADE, day TEXT NOT NULL,
 source TEXT NOT NULL CHECK(source IN ('api','self')), value INTEGER NOT NULL, PRIMARY KEY(page_id, day, source));

CREATE TABLE topic_keywords(id INTEGER PRIMARY KEY, topic TEXT NOT NULL, phrase TEXT NOT NULL,
 UNIQUE(topic, phrase));

CREATE TABLE topic_ignore(phrase TEXT PRIMARY KEY);

CREATE TABLE topic_daily(page_id INTEGER REFERENCES pages(id) ON DELETE CASCADE, day TEXT NOT NULL,
 topic TEXT NOT NULL, count INTEGER NOT NULL, PRIMARY KEY(page_id, day, topic));

CREATE TABLE unclassified_terms(page_id INTEGER REFERENCES pages(id) ON DELETE CASCADE, term TEXT NOT NULL,
 count INTEGER NOT NULL, first_day TEXT NOT NULL, last_day TEXT NOT NULL, PRIMARY KEY(page_id, term));

CREATE TABLE topic_reports_sent(page_id INTEGER REFERENCES pages(id) ON DELETE CASCADE, week TEXT NOT NULL,
 sent_at TEXT NOT NULL, PRIMARY KEY(page_id, week));

CREATE TABLE log(id INTEGER PRIMARY KEY, at TEXT NOT NULL, level TEXT NOT NULL, page_id INTEGER,
 text TEXT NOT NULL);
"""

# Bản 2.1: nhiều bot Zalo + nhắc tin tồn qua đêm.
# - Bot 1 lấy từ cài đặt một-bot của 2.0 (zalo_token + zalo_bot_name). Có nơi nhận mà chưa có token thì vẫn tạo bot 1
#   (token trống, nhập sau) vì mỗi nơi nhận phải thuộc một bot. Không token, không nơi nhận → không tạo bot.
# - recipients dựng lại: thêm bot_id; Chat ID chỉ duy nhất TRONG một bot (Chat ID chỉ có nghĩa với bot tìm ra nó).
#   Giữ nguyên id → page_recipients vẫn trỏ đúng.
# - pages.carry_over_until: "HH:MM" = trước giờ này vẫn nhắc tin chưa đọc từ hôm qua; "" = tắt. Mặc định 10:00.
SCHEMA_V2 = """
CREATE TABLE bots(id INTEGER PRIMARY KEY, token TEXT NOT NULL DEFAULT '', name TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL);

INSERT INTO bots(id, token, name, created_at)
 SELECT 1, coalesce((SELECT trim(value) FROM settings WHERE key='zalo_token'), ''),
  CASE WHEN coalesce((SELECT trim(value) FROM settings WHERE key='zalo_token'), '') = '' THEN ''
       ELSE coalesce((SELECT value FROM settings WHERE key='zalo_bot_name'), '') END,
  strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now')
 WHERE coalesce((SELECT trim(value) FROM settings WHERE key='zalo_token'), '') <> ''
    OR EXISTS (SELECT 1 FROM recipients);

CREATE TABLE recipients_v2(id INTEGER PRIMARY KEY, bot_id INTEGER NOT NULL REFERENCES bots(id),
 chat_id TEXT NOT NULL, label TEXT NOT NULL DEFAULT '', is_group INTEGER, version INTEGER NOT NULL DEFAULT 1,
 created_at TEXT NOT NULL, UNIQUE(bot_id, chat_id));
INSERT INTO recipients_v2(id, bot_id, chat_id, label, is_group, version, created_at)
 SELECT id, 1, chat_id, label, is_group, version, created_at FROM recipients;
DROP TABLE recipients;
ALTER TABLE recipients_v2 RENAME TO recipients;

DELETE FROM settings WHERE key IN ('zalo_token', 'zalo_bot_name');

ALTER TABLE pages ADD COLUMN carry_over_until TEXT NOT NULL DEFAULT '10:00';
"""

# Tính năng "Khách mới" đã bỏ nhưng CỐ Ý không có bước xoá `seen_conversations`, `daily_new_customers` và cột
# `seeded_at`/`insights_ok`: bản 2.1 mở CSDL mới hơn thì để nguyên lược đồ rồi vẫn đọc/ghi 2 bảng này mỗi ngày
# (việc nền chạy "khách mới" trước "khách hay hỏi gì"), thiếu bảng thì "khách hay hỏi gì" của 2.1 không bao giờ chạy
# xong. Bảng chỉ còn nằm đó, app không đọc/ghi nữa.
# MIGRATIONS[i]: lược đồ bản i → bản i + 1. Chỉ thêm bước mới ở cuối, không bao giờ sửa bước cũ.
MIGRATIONS = [SCHEMA_V1, SCHEMA_V2]

BACKUP_KINDS = (".bak-", ".broken-")


def _stamp():
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def _free_name(path):
    """`path` nếu chưa có file đó, không thì `path-1`, `path-2`… (hai lần trong cùng một giây)."""
    candidate, n = path, 0
    while os.path.exists(candidate):
        n += 1
        candidate = f"{path}-{n}"
    return candidate


def prune_backups(path, keep=2):
    """Giữ `keep` bản mới nhất của mỗi loại `<file>.bak-*` và `<file>.broken-*`, xoá phần còn lại."""
    folder = os.path.dirname(os.path.abspath(path))
    base = os.path.basename(path)
    try:
        names = os.listdir(folder)
    except OSError:
        return
    for kind in BACKUP_KINDS:
        found = []
        for name in names:
            if not name.startswith(base + kind):
                continue
            full = os.path.join(folder, name)
            try:
                found.append((os.path.getmtime(full), name, full))
            except OSError:
                continue
        found.sort(reverse=True)
        for _, _, full in found[keep:]:
            try:
                os.remove(full)
            except OSError:
                pass  # file đang bị mở (vd. phần mềm diệt virus): lần sau dọn tiếp


def _connect(path):
    conn = sqlite3.connect(path, check_same_thread=False, timeout=5, isolation_level=None)
    conn.row_factory = sqlite3.Row
    return conn


class CorruptDatabase(sqlite3.DatabaseError):
    """quick_check báo CSDL hỏng."""


# Mã lỗi SQLite (byte thấp) của file hỏng / không phải CSDL. Lỗi khác (khoá, bận, ổ đĩa, không mở được) KHÔNG phải
# file hỏng: cất file đi lúc đó là mất dữ liệu tốt → để lỗi đi lên, app báo lỗi rõ ràng.
_SQLITE_CORRUPT, _SQLITE_NOTADB = 11, 26
_CORRUPT_TEXTS = ("file is not a database", "malformed")


def _is_corruption(e):
    if isinstance(e, CorruptDatabase):
        return True
    code = getattr(e, "sqlite_errorcode", None)
    if isinstance(code, int) and code & 0xFF in (_SQLITE_CORRUPT, _SQLITE_NOTADB):
        return True
    text = str(e).lower()
    return any(t in text for t in _CORRUPT_TEXTS)


def _assert_readable(conn):
    """Ném sqlite3.DatabaseError nếu file không phải CSDL hoặc bị hỏng (CorruptDatabase khi quick_check báo lỗi)."""
    rows = conn.execute("PRAGMA quick_check").fetchall()
    if [r[0] for r in rows] != ["ok"]:
        raise CorruptDatabase("quick_check: " + "; ".join(str(r[0]) for r in rows[:3]))


def _quarantine(path):
    """Cất file hỏng sang `<file>.broken-<giờ>`; bỏ -wal/-shm của nó. Trả về tên file đã cất."""
    target = _free_name(f"{path}.broken-{_stamp()}")
    os.replace(path, target)
    for suffix in ("-wal", "-shm"):
        try:
            os.remove(path + suffix)
        except FileNotFoundError:
            pass
    prune_backups(path)
    return os.path.basename(target)


def _set_pragmas(conn):
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA secure_delete=ON")
    conn.execute("PRAGMA busy_timeout=5000")


def open_db(path):
    """Mở (hoặc tạo) CSDL, cách ly file hỏng, đặt PRAGMA và nâng cấp lược đồ.

    Trả về (conn, tên file hỏng đã cất hoặc None). conn: check_same_thread=False, isolation_level=None
    (tự quản lý giao dịch bằng BEGIN IMMEDIATE/COMMIT), row_factory=sqlite3.Row.
    """
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    quarantined = None
    conn = _connect(path)
    try:
        _assert_readable(conn)
    except sqlite3.DatabaseError as e:
        conn.close()
        if not _is_corruption(e):
            raise  # khoá/bận/lỗi ổ đĩa: giữ nguyên file
        quarantined = _quarantine(path)
        conn = _connect(path)
    try:
        _set_pragmas(conn)
        migrate(conn, path)
    except BaseException:
        conn.close()
        raise
    return conn, quarantined


def _has_tables(conn):
    return conn.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0] > 0


def migrate(conn, path):
    """Đưa CSDL lên bản mới nhất. Mỗi bước nằm trọn trong một giao dịch (lỗi → quay lui, giữ bản cũ).

    CSDL của bản app mới hơn (user_version lớn hơn số bước đã biết) được để nguyên. CSDL chưa có bảng nào lúc mở
    (vừa tạo) không cần sao lưu. foreign_keys được trả về như cũ khi xong, kể cả khi lỗi.
    """
    current = conn.execute("PRAGMA user_version").fetchone()[0]
    if current >= len(MIGRATIONS):
        return
    had_data = _has_tables(conn)
    fk_on = conn.execute("PRAGMA foreign_keys").fetchone()[0]
    conn.execute("PRAGMA foreign_keys=OFF")  # PRAGMA này không có tác dụng trong giao dịch → đặt trước BEGIN
    try:
        for target in range(current + 1, len(MIGRATIONS) + 1):
            if had_data:
                backup_path = _free_name(f"{path}.bak-v{target - 1}-{_stamp()}")
                dest = sqlite3.connect(backup_path)
                try:
                    conn.backup(dest)
                finally:
                    dest.close()
                prune_backups(path)
            _run_step(conn, MIGRATIONS[target - 1], target)
    finally:
        if fk_on:
            conn.execute("PRAGMA foreign_keys=ON")


def _run_step(conn, script, target):
    """Một bước nâng cấp: BEGIN → lệnh → user_version → foreign_key_check → COMMIT (lỗi gì cũng ROLLBACK).

    Chỉ tham chiếu hỏng DO bước này tạo ra mới làm hỏng bước; dòng lệch có sẵn từ trước không chặn app mở CSDL.
    """
    def violations():
        return {tuple(r) for r in conn.execute("PRAGMA foreign_key_check").fetchall()}

    before = violations()
    try:
        conn.executescript(f"BEGIN IMMEDIATE;\n{script}\nPRAGMA user_version = {target};")
        broken = violations() - before
        if broken:
            raise sqlite3.IntegrityError(f"nâng cấp lên bản {target}: còn {len(broken)} tham chiếu hỏng")
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
