"""Lược đồ CSDL SQLite của Nhắc tin Fanpage 2.0 và cách nâng cấp an toàn.

- Phiên bản lược đồ lưu trong `PRAGMA user_version`; `MIGRATIONS[i]` đưa CSDL từ bản i lên bản i + 1.
- Trước mỗi bước nâng cấp một CSDL đã có bảng: sao lưu ra `<file>.bak-v<cũ>-<giờ>` (giữ tối đa 2 bản).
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

# MIGRATIONS[i]: lược đồ bản i → bản i + 1. Chỉ thêm bước mới ở cuối, không bao giờ sửa bước cũ.
MIGRATIONS = [SCHEMA_V1]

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

    CSDL của bản app mới hơn (user_version lớn hơn số bước đã biết) được để nguyên.
    """
    current = conn.execute("PRAGMA user_version").fetchone()[0]
    for target in range(current + 1, len(MIGRATIONS) + 1):
        if _has_tables(conn):
            backup_path = _free_name(f"{path}.bak-v{target - 1}-{_stamp()}")
            dest = sqlite3.connect(backup_path)
            try:
                conn.backup(dest)
            finally:
                dest.close()
            prune_backups(path)
        try:
            conn.executescript(f"BEGIN IMMEDIATE;\n{MIGRATIONS[target - 1]}\nPRAGMA user_version = {target};\nCOMMIT;")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
