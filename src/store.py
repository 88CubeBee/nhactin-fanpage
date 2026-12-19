"""Lớp truy cập dữ liệu (DAO) trên CSDL SQLite của Nhắc tin Fanpage 2.x.

Quy tắc chung:
- Một kết nối dùng chung cho mọi luồng, bảo vệ bằng MỘT khoá RLock; mỗi hàm giữ khoá suốt thân hàm và
  luôn trả về dict/list thường (đọc hết dòng ngay trong khoá, không bao giờ trả con trỏ).
- Ghi luôn nằm trong giao dịch `BEGIN IMMEDIATE … COMMIT` (lỗi → ROLLBACK). Trong `with store.transaction():`
  các hàm ghi chỉ chạy lệnh, cả khối được COMMIT/ROLLBACK một lần khi ra khỏi khối.
- Sửa page/nơi nhận/cài đặt cần đúng `version` (khoá lạc quan): sai → StaleError (HTTP 409 stale).
- Trùng khoá duy nhất → ExistsError (HTTP 409 exists). Tên cột lạ → ValueError.
- `close()` rồi gọi bất kỳ hàm nào → sqlite3.ProgrammingError (cố ý không bắt).
- Giá trị cài đặt luôn là chữ: True → "1", False → "0", số → chữ số.
- Bot Zalo nằm ở bảng `bots` (token chỉ ở đây và trong secret_values). Khoá cài đặt cũ `zalo_token`/`zalo_bot_name`
  của bản một-bot vẫn đọc được (ghi được zalo_token), nhưng chỉ là cửa sổ nhìn vào BOT ĐẦU TIÊN (id nhỏ nhất).
"""
import os
import sqlite3
import threading
import unicodedata
from contextlib import contextmanager
from datetime import date, datetime, timedelta

import core
import store_schema


class StaleError(Exception):
    """Dữ liệu đã bị sửa ở nơi khác (version không khớp)."""


class ExistsError(Exception):
    """Trùng giá trị phải duy nhất (Page ID, Chat ID trong cùng một bot)."""


class BotInUseError(Exception):
    """Bot còn nơi nhận: phải xoá nơi nhận của bot trước khi xoá bot."""

    def __init__(self, count):
        super().__init__(f"bot còn {count} nơi nhận")
        self.count = count


PAGE_BOOL_COLS = ("enabled", "work_hours_only", "notify_when_cleared", "topics_enabled")
PAGE_COLS = frozenset({
    "fb_page_id", "name", "token", "enabled", "interval_min", "gop_phut", "work_hours_only", "work_start",
    "work_end", "notify_when_cleared", "tpl_mode", "tpl_remind", "tpl_cleared", "topics_enabled", "sort_order",
    "carry_over_until"})
RUNTIME_COLS = frozenset({
    "day", "streak_count", "streak_start", "last_msgs", "status", "status_text", "khach", "luot", "checked_at",
    "next_run", "jobs_day", "jobs_retry_at", "seeded_at", "insights_ok", "collect_cursor", "topics_note"})
SETTINGS_VERSION = "settings_version"
# app tự ghi, người dùng không sửa → không cần khoá version
# last_version: bản chạy lần trước; update_*: kết quả kiểm tra bản mới (update_check), ghi từ luồng nền.
INTERNAL_SETTINGS = frozenset({"last_version", "update_checked_day", "update_latest", "update_notified"})
# Khoá cài đặt của bản một-bot: đọc = token/tên của bot đầu tiên; ghi zalo_token = đổi token bot đầu tiên (chưa có bot
# thì tạo). Bảng settings không còn dòng nào mang các khoá này.
LEGACY_BOT_TOKEN, LEGACY_BOT_NAME = "zalo_token", "zalo_bot_name"
RECIPIENT_PAGE_FLAGS = ("enabled", "notify_when_cleared", "topics_enabled")
LOG_KEEP = 2000
UNCLASSIFIED_KEEP_DAYS = 13 * 7


def _now():
    return datetime.now(core.VN_TZ).isoformat()


def _norm_phrase(text):
    """Cụm từ khoá/từ bỏ qua: NFC, chữ thường, gộp khoảng trắng. (Chuẩn hoá vị trí dấu thanh do topic_classifier lo.)"""
    if not isinstance(text, str):
        raise ValueError("cụm từ phải là chữ")
    out = " ".join(unicodedata.normalize("NFC", text).lower().split())
    if not out:
        raise ValueError("cụm từ trống")
    return out


def _setting_str(key, value):
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return value
    raise ValueError(f"giá trị cài đặt '{key}' phải là chữ, số hoặc đúng/sai")


def _db_value(value):
    """Đổi giá trị Python sang kiểu SQLite lưu được (bool → 0/1, datetime → ISO)."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _page_dict(row):
    d = dict(row)
    for col in PAGE_BOOL_COLS:
        d[col] = bool(d[col])
    return d


def _recipient_dict(row):
    d = dict(row)
    d["is_group"] = None if d["is_group"] is None else bool(d["is_group"])
    return d


def _check_cols(fields, allowed, what):
    bad = sorted(k for k in fields if k not in allowed)
    if bad:
        raise ValueError(f"cột {what} không hợp lệ: {', '.join(bad)}")


def _integrity(e):
    """IntegrityError của SQLite → ExistsError (trùng) hoặc ValueError (tham chiếu/ràng buộc sai)."""
    if "UNIQUE" in str(e) or "PRIMARY KEY" in str(e):
        return ExistsError(str(e))
    return ValueError(str(e))


class Store:
    def __init__(self, path):
        self.path = path
        self._conn, self.quarantined = store_schema.open_db(path)  # quarantined: tên file hỏng đã cất hoặc None
        self._lock = threading.RLock()
        self._tx_depth = 0
        with self.transaction():
            self._conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)",
                               ("station_name", core.pc_name()))
            self._conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, '1')", (SETTINGS_VERSION,))
            for key, default in (("tpl_remind", ""), ("tpl_cleared", ""),
                                 ("notify_app_state", "1"), ("autostart_windows", "0"), ("last_version", ""),
                                 ("check_updates", "1")):
                self._conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (key, default))

    # ------------------------------------------------------------ giao dịch

    @contextmanager
    def transaction(self):
        """Giữ khoá; BEGIN IMMEDIATE; COMMIT khi ra khỏi khối, ROLLBACK khi có lỗi. Lồng nhau = gộp vào khối ngoài."""
        with self._lock:
            if self._tx_depth:
                self._tx_depth += 1
                try:
                    yield
                finally:
                    self._tx_depth -= 1
                return
            self._conn.execute("BEGIN IMMEDIATE")
            self._tx_depth = 1
            try:
                yield
                self._conn.execute("COMMIT")
            except BaseException:
                if self._conn.in_transaction:
                    self._conn.execute("ROLLBACK")
                raise
            finally:
                self._tx_depth = 0

    def _rows(self, sql, params=()):
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    def _one(self, sql, params=()):
        with self._lock:
            row = self._conn.execute(sql, params).fetchone()
            return None if row is None else dict(row)

    def close(self):
        with self._lock:
            self._conn.close()

    def secret_values(self):
        """Mọi token page + token bot Zalo (khác rỗng), đọc mới mỗi lần để che ngay token vừa đổi."""
        with self._lock:
            vals = [r[0] for r in self._conn.execute(
                "SELECT token FROM pages UNION ALL SELECT token FROM bots").fetchall()]
        return [v for v in vals if v and v.strip()]

    # ------------------------------------------------------------ cài đặt chung

    def get_settings(self):
        """Mọi cài đặt chung + zalo_token/zalo_bot_name của bot đầu tiên ("" khi chưa có bot)."""
        with self._lock:
            out = {r[0]: r[1] for r in self._conn.execute("SELECT key, value FROM settings").fetchall()}
            bot = self._conn.execute("SELECT token, name FROM bots ORDER BY id LIMIT 1").fetchone()
        out[LEGACY_BOT_TOKEN] = bot[0] if bot else ""
        out[LEGACY_BOT_NAME] = bot[1] if bot else ""
        return out

    def update_settings(self, changes, version):
        """Ghi các cài đặt; `version` phải bằng settings_version hiện tại. Trả về settings_version mới."""
        if SETTINGS_VERSION in changes:
            raise ValueError("không được tự sửa settings_version")
        if LEGACY_BOT_NAME in changes:
            raise ValueError("tên bot đổi ở bot, không ở cài đặt chung")
        values = {}
        for key, value in changes.items():
            if not isinstance(key, str) or not key:
                raise ValueError("tên cài đặt không hợp lệ")
            values[key] = _setting_str(key, value)
        with self.transaction():
            row = self._conn.execute("SELECT value FROM settings WHERE key=?", (SETTINGS_VERSION,)).fetchone()
            current = int(row[0]) if row else 1
            if current != int(version):
                raise StaleError("settings")
            bot_token = values.pop(LEGACY_BOT_TOKEN, None)
            if bot_token is not None:
                self._set_first_bot_token(bot_token.strip())
            for key, value in values.items():
                self._conn.execute("INSERT INTO settings(key, value) VALUES (?, ?) "
                                   "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
            self._conn.execute("INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE "
                               "SET value=excluded.value", (SETTINGS_VERSION, str(current + 1)))
        return current + 1

    def set_internal_setting(self, key, value):
        """Ghi một khoá nội bộ (INTERNAL_SETTINGS) không qua settings_version: không bao giờ StaleError, không làm tab
        giao diện đang mở bị 409. Khoá người dùng sửa được → ValueError (phải đi qua update_settings)."""
        if key not in INTERNAL_SETTINGS:
            raise ValueError("không phải cài đặt nội bộ")
        value = _setting_str(key, value)
        with self.transaction():
            self._conn.execute("INSERT INTO settings(key, value) VALUES (?, ?) "
                               "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    # ------------------------------------------------------------ bot Zalo

    def _first_bot_id(self):
        row = self._conn.execute("SELECT id FROM bots ORDER BY id LIMIT 1").fetchone()
        return row[0] if row else None

    def _set_first_bot_token(self, token):
        """Đường ghi kiểu một-bot (đang trong giao dịch): đổi token bot đầu tiên, chưa có bot thì tạo (token khác rỗng).
        Tên bot giữ nguyên: người gọi (giao diện) tự xoá/lấy lại tên khi token thật sự đổi."""
        bot_id = self._first_bot_id()
        if bot_id is None:
            if token:
                self._conn.execute("INSERT INTO bots(token, name, created_at) VALUES (?, '', ?)", (token, _now()))
            return
        self._conn.execute("UPDATE bots SET token = ? WHERE id = ?", (token, bot_id))

    _BOT_SELECT = ("SELECT b.id, b.token, b.name, b.created_at, "
                   "(SELECT count(*) FROM recipients r WHERE r.bot_id = b.id) AS recipients FROM bots b")

    def list_bots(self):
        """[{id, token, name, created_at, recipients: số nơi nhận}] theo id. CÓ token: không đưa thẳng ra API."""
        return self._rows(f"{self._BOT_SELECT} ORDER BY b.id")

    def get_bot(self, bot_id):
        return self._one(f"{self._BOT_SELECT} WHERE b.id = ?", (bot_id,))

    def bot_tokens(self):
        """{bot_id: token} – gửi tin tới mỗi nơi nhận bằng đúng bot của nơi đó."""
        with self._lock:
            return {r[0]: r[1] for r in self._conn.execute("SELECT id, token FROM bots").fetchall()}

    def add_bot(self, token, name=""):
        with self.transaction():
            return self._conn.execute("INSERT INTO bots(token, name, created_at) VALUES (?, ?, ?)",
                                      ((token or "").strip(), (name or "").strip(), _now())).lastrowid

    def update_bot(self, bot_id, token=None, name=None):
        """Đổi token và/hoặc tên. Đổi sang token khác mà không đưa tên → tên cũ bị xoá. Không có bot → KeyError."""
        with self.transaction():
            row = self._conn.execute("SELECT token FROM bots WHERE id=?", (bot_id,)).fetchone()
            if row is None:
                raise KeyError(bot_id)
            if token is not None:
                token = token.strip()
                if token != row[0] and name is None:
                    name = ""
                self._conn.execute("UPDATE bots SET token=? WHERE id=?", (token, bot_id))
            if name is not None:
                self._conn.execute("UPDATE bots SET name=? WHERE id=?", (name.strip(), bot_id))
        return self.get_bot(bot_id)

    def delete_bot(self, bot_id):
        """Xoá bot không còn nơi nhận. Còn nơi nhận → BotInUseError(số nơi); không có bot → KeyError."""
        with self.transaction():
            if self._conn.execute("SELECT 1 FROM bots WHERE id=?", (bot_id,)).fetchone() is None:
                raise KeyError(bot_id)
            count = self._conn.execute("SELECT count(*) FROM recipients WHERE bot_id=?", (bot_id,)).fetchone()[0]
            if count:
                raise BotInUseError(count)
            self._conn.execute("DELETE FROM bots WHERE id=?", (bot_id,))

    # ------------------------------------------------------------ pages

    def list_pages(self):
        with self._lock:
            return [_page_dict(r) for r in
                    self._conn.execute("SELECT * FROM pages ORDER BY sort_order, id").fetchall()]

    def get_page(self, page_id):
        with self._lock:
            row = self._conn.execute("SELECT * FROM pages WHERE id=?", (page_id,)).fetchone()
            return None if row is None else _page_dict(row)

    def _link_recipients(self, page_id, recipient_ids):
        self._conn.execute("DELETE FROM page_recipients WHERE page_id=?", (page_id,))
        for rid in dict.fromkeys(int(r) for r in recipient_ids):
            self._conn.execute("INSERT INTO page_recipients(page_id, recipient_id) VALUES (?, ?)", (page_id, rid))

    def add_page(self, fields, recipient_ids):
        """Thêm page (cần fb_page_id, name, token) + nơi nhận + dòng page_runtime. Trả về id."""
        _check_cols(fields, PAGE_COLS, "page")
        now = _now()
        cols = list(fields) + ["created_at", "updated_at"]
        vals = [_db_value(fields[c]) for c in fields] + [now, now]
        try:
            with self.transaction():
                cur = self._conn.execute(
                    f"INSERT INTO pages({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", vals)
                page_id = cur.lastrowid
                self._conn.execute("INSERT INTO page_runtime(page_id) VALUES (?)", (page_id,))
                self._link_recipients(page_id, recipient_ids or [])
        except sqlite3.IntegrityError as e:
            raise _integrity(e) from None
        return page_id

    def update_page(self, page_id, changes, version, recipient_ids=None):
        """Sửa page khi `version` khớp; tăng version + updated_at. recipient_ids None = giữ nguyên nơi nhận.

        Page không tồn tại → KeyError; version cũ → StaleError (dòng không đổi).
        """
        _check_cols(changes, PAGE_COLS, "page")
        try:
            with self.transaction():
                row = self._conn.execute("SELECT version FROM pages WHERE id=?", (page_id,)).fetchone()
                if row is None:
                    raise KeyError(page_id)
                if row[0] != int(version):
                    raise StaleError(f"page {page_id}")
                sets = [f"{c}=?" for c in changes] + ["version=version+1", "updated_at=?"]
                vals = [_db_value(v) for v in changes.values()] + [_now(), page_id]
                self._conn.execute(f"UPDATE pages SET {', '.join(sets)} WHERE id=?", vals)
                if recipient_ids is not None:
                    self._link_recipients(page_id, recipient_ids)
        except sqlite3.IntegrityError as e:
            raise _integrity(e) from None
        return self.get_page(page_id)

    def delete_page(self, page_id):
        """Xoá page và mọi dữ liệu của nó (runtime, thống kê, chủ đề, liên kết); nơi nhận được giữ lại."""
        with self.transaction():
            self._conn.execute("DELETE FROM pages WHERE id=?", (page_id,))

    def set_page_enabled(self, page_id, enabled):
        """Bật/tắt theo dõi (nguồn sự thật duy nhất). True nếu giá trị thực sự đổi (khi đổi: tăng version)."""
        with self.transaction():
            cur = self._conn.execute(
                "UPDATE pages SET enabled=?, version=version+1, updated_at=? WHERE id=? AND enabled<>?",
                (int(bool(enabled)), _now(), page_id, int(bool(enabled))))
            return cur.rowcount > 0

    # ------------------------------------------------------------ nơi nhận Zalo

    def list_recipients(self):
        """Mọi nơi nhận, mỗi nơi kèm "pages": [{"id", "name", "enabled", "notify_when_cleared", "topics_enabled"}]
        các page đang gửi tới nơi đó (cờ đúng/sai cho biết nơi nhận đang nhận những loại tin nào)."""
        flags = ", ".join(f"p.{c}" for c in RECIPIENT_PAGE_FLAGS)
        with self._lock:
            recs = [_recipient_dict(r) for r in
                    self._conn.execute("SELECT * FROM recipients ORDER BY id").fetchall()]
            links = self._conn.execute(
                f"SELECT pr.recipient_id, p.id, p.name, {flags} FROM page_recipients pr "
                "JOIN pages p ON p.id = pr.page_id ORDER BY p.sort_order, p.id").fetchall()
        by_rid = {}
        for rid, pid, name, *values in links:
            item = {"id": pid, "name": name}
            item.update((c, bool(v)) for c, v in zip(RECIPIENT_PAGE_FLAGS, values))
            by_rid.setdefault(rid, []).append(item)
        for r in recs:
            r["pages"] = by_rid.get(r["id"], [])
        return recs

    def add_recipient(self, chat_id, label, is_group=None, bot_id=None):
        """Thêm nơi nhận của bot `bot_id`. bot_id None = bot đầu tiên; chưa có bot nào thì tạo một bot token trống
        (đường của dữ liệu một-bot cũ, token nhập sau). Bot không có → ValueError; trùng Chat ID trong bot → ExistsError."""
        chat_id = (chat_id or "").strip()
        if not chat_id:
            raise ValueError("Chat ID trống")
        try:
            with self.transaction():
                if bot_id is None:
                    bot_id = self._first_bot_id()
                    if bot_id is None:
                        bot_id = self._conn.execute("INSERT INTO bots(token, name, created_at) VALUES ('', '', ?)",
                                                    (_now(),)).lastrowid
                cur = self._conn.execute(
                    "INSERT INTO recipients(bot_id, chat_id, label, is_group, created_at) VALUES (?, ?, ?, ?, ?)",
                    (int(bot_id), chat_id, (label or "").strip(), None if is_group is None else int(bool(is_group)),
                     _now()))
                return cur.lastrowid
        except sqlite3.IntegrityError as e:
            raise _integrity(e) from None

    def update_recipient(self, rid, label, version):
        """Đổi tên gợi nhớ khi `version` khớp. Không có → KeyError; version cũ → StaleError."""
        with self.transaction():
            row = self._conn.execute("SELECT version FROM recipients WHERE id=?", (rid,)).fetchone()
            if row is None:
                raise KeyError(rid)
            if row[0] != int(version):
                raise StaleError(f"recipient {rid}")
            self._conn.execute("UPDATE recipients SET label=?, version=version+1 WHERE id=?",
                               ((label or "").strip(), rid))
            return _recipient_dict(self._conn.execute("SELECT * FROM recipients WHERE id=?", (rid,)).fetchone())

    def delete_recipient(self, rid):
        with self.transaction():
            self._conn.execute("DELETE FROM recipients WHERE id=?", (rid,))

    def page_recipients(self, page_id):
        with self._lock:
            return [_recipient_dict(r) for r in self._conn.execute(
                "SELECT r.* FROM recipients r JOIN page_recipients pr ON pr.recipient_id = r.id "
                "WHERE pr.page_id=? ORDER BY r.id", (page_id,)).fetchall()]

    # ------------------------------------------------------------ trạng thái chạy (thay state.json)

    def get_runtime(self, page_id):
        """Dòng page_runtime dạng dict; page không tồn tại → {}."""
        row = self._one("SELECT * FROM page_runtime WHERE page_id=?", (page_id,))
        return row or {}

    def save_runtime(self, page_id, **fields):
        """Ghi các cột page_runtime đã cho (cột lạ → ValueError). Page đã bị xoá → không làm gì."""
        _check_cols(fields, RUNTIME_COLS, "page_runtime")
        if not fields:
            return
        sets = ", ".join(f"{c}=?" for c in fields)
        with self.transaction():
            self._conn.execute(f"UPDATE page_runtime SET {sets} WHERE page_id=?",
                               [_db_value(v) for v in fields.values()] + [page_id])

    # ------------------------------------------------------------ khách mới

    def mark_seen(self, page_id, conv_ids, day, seeded=False):
        """Ghi hội thoại lần đầu thấy (trùng thì bỏ qua). Trả về số hội thoại MỚI không phải gieo sẵn."""
        added = 0
        with self.transaction():
            for cid in dict.fromkeys(str(c) for c in conv_ids):
                cur = self._conn.execute(
                    "INSERT OR IGNORE INTO seen_conversations(page_id, conv_id, first_day, seeded) VALUES (?, ?, ?, ?)",
                    (page_id, cid, day, int(bool(seeded))))
                added += cur.rowcount
        return 0 if seeded else added

    def upsert_daily_new(self, page_id, day, source, value):
        with self.transaction():
            self._conn.execute(
                "INSERT INTO daily_new_customers(page_id, day, source, value) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(page_id, day, source) DO UPDATE SET value=excluded.value",
                (page_id, day, source, int(value)))

    def daily_new(self, page_id, since_day, until_day):
        """{(day, source): value} cho since_day..until_day (tính cả hai đầu)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT day, source, value FROM daily_new_customers WHERE page_id=? AND day BETWEEN ? AND ?",
                (page_id, since_day, until_day)).fetchall()
        return {(d, s): v for d, s, v in rows}

    # ------------------------------------------------------------ chủ đề khách hay hỏi

    def topic_dictionary(self):
        """{chủ đề: [cụm từ]} theo thứ tự thêm vào."""
        out = {}
        with self._lock:
            rows = self._conn.execute("SELECT topic, phrase FROM topic_keywords ORDER BY id").fetchall()
        for topic, phrase in rows:
            out.setdefault(topic, []).append(phrase)
        return out

    def add_keyword(self, topic, phrase):
        topic = (topic or "").strip()
        if not topic:
            raise ValueError("chủ đề trống")
        with self.transaction():
            cur = self._conn.execute("INSERT OR IGNORE INTO topic_keywords(topic, phrase) VALUES (?, ?)",
                                     (topic, _norm_phrase(phrase)))
            return cur.rowcount > 0

    def remove_keyword(self, topic, phrase):
        with self.transaction():
            cur = self._conn.execute("DELETE FROM topic_keywords WHERE topic=? AND phrase=?",
                                     ((topic or "").strip(), _norm_phrase(phrase)))
            return cur.rowcount > 0

    def ignore_term(self, phrase):
        with self.transaction():
            self._conn.execute("INSERT OR IGNORE INTO topic_ignore(phrase) VALUES (?)", (_norm_phrase(phrase),))

    def ignored_terms(self):
        with self._lock:
            return {r[0] for r in self._conn.execute("SELECT phrase FROM topic_ignore").fetchall()}

    def add_topic_counts(self, page_id, day, counts):
        """Cộng dồn số đếm {chủ đề: số} của một ngày."""
        with self.transaction():
            for topic, n in counts.items():
                self._conn.execute(
                    "INSERT INTO topic_daily(page_id, day, topic, count) VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(page_id, day, topic) DO UPDATE SET count = count + excluded.count",
                    (page_id, day, topic, int(n)))

    def topic_counts(self, page_id, since_day, until_day):
        """{day: {chủ đề: số}} cho since_day..until_day (tính cả hai đầu)."""
        out = {}
        with self._lock:
            rows = self._conn.execute(
                "SELECT day, topic, count FROM topic_daily WHERE page_id=? AND day BETWEEN ? AND ? ORDER BY day",
                (page_id, since_day, until_day)).fetchall()
        for day, topic, n in rows:
            out.setdefault(day, {})[topic] = n
        return out

    def bump_unclassified(self, page_id, terms, day):
        """+1 cho mỗi từ chưa phân loại (chỉ từ rời, không bao giờ cả câu)."""
        with self.transaction():
            for term in terms:
                self._conn.execute(
                    "INSERT INTO unclassified_terms(page_id, term, count, first_day, last_day) VALUES (?, ?, 1, ?, ?) "
                    "ON CONFLICT(page_id, term) DO UPDATE SET count = count + 1, "
                    "first_day = min(first_day, excluded.first_day), last_day = max(last_day, excluded.last_day)",
                    (page_id, term, day, day))

    def unclassified(self, page_id=None, limit=100):
        """[{term, count, last_day}] nhiều nhất trước, bỏ các từ đã đánh dấu bỏ qua. page_id None = cộng mọi page."""
        where, params = "", []
        if page_id is not None:
            where, params = "AND u.page_id = ?", [page_id]
        with self._lock:
            return [dict(r) for r in self._conn.execute(
                "SELECT u.term AS term, sum(u.count) AS count, max(u.last_day) AS last_day FROM unclassified_terms u "
                f"WHERE u.term NOT IN (SELECT phrase FROM topic_ignore) {where} "
                "GROUP BY u.term ORDER BY count DESC, term LIMIT ?", params + [int(limit)]).fetchall()]

    def drop_unclassified(self, phrase):
        with self.transaction():
            self._conn.execute("DELETE FROM unclassified_terms WHERE term=?", (phrase,))

    def mark_report_sent(self, page_id, week):
        """Đánh dấu đã gửi báo cáo tuần. True chỉ ở lần đầu."""
        with self.transaction():
            cur = self._conn.execute("INSERT OR IGNORE INTO topic_reports_sent(page_id, week, sent_at) VALUES (?, ?, ?)",
                                     (page_id, week, _now()))
            return cur.rowcount > 0

    def report_sent(self, page_id, week):
        return self._one("SELECT 1 AS x FROM topic_reports_sent WHERE page_id=? AND week=?", (page_id, week)) is not None

    # ------------------------------------------------------------ dọn dẹp + nhật ký thân thiện

    def purge_old(self, today):
        """Xoá từ chưa phân loại không gặp lại quá 13 tuần; giữ 2000 dòng nhật ký mới nhất."""
        cutoff = (date.fromisoformat(today) - timedelta(days=UNCLASSIFIED_KEEP_DAYS)).isoformat()
        with self.transaction():
            self._conn.execute("DELETE FROM unclassified_terms WHERE last_day < ?", (cutoff,))
            self._conn.execute("DELETE FROM log WHERE id NOT IN (SELECT id FROM log ORDER BY id DESC LIMIT ?)",
                               (LOG_KEEP,))

    def add_log(self, level, text, page_id=None):
        with self.transaction():
            cur = self._conn.execute("INSERT INTO log(at, level, page_id, text) VALUES (?, ?, ?, ?)",
                                     (_now(), level, page_id, text))
            return cur.lastrowid

    def logs(self, after_id=0, page_id=None, limit=200):
        """Tối đa `limit` dòng MỚI NHẤT có id > after_id, trả về theo thứ tự cũ → mới."""
        where, params = "id > ?", [int(after_id)]
        if page_id is not None:
            where += " AND page_id = ?"
            params.append(page_id)
        rows = self._rows(f"SELECT id, at, level, page_id, text FROM log WHERE {where} ORDER BY id DESC LIMIT ?",
                          params + [int(limit)])
        rows.reverse()
        return rows


def data_dir():
    """Thư mục dữ liệu (theo NHACTIN_DATA_DIR nếu có)."""
    return core.config_dir()


def db_path():
    return os.path.join(data_dir(), "nhactin.db")
