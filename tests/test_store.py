"""CSDL SQLite của bản 2.0: lược đồ + nâng cấp (store_schema) và lớp truy cập dữ liệu (store)."""
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_servers  # noqa: E402

fake_servers.isolate_env()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import core  # noqa: E402
import store as store_mod  # noqa: E402
import store_schema  # noqa: E402
from store import BotInUseError, ExistsError, StaleError, Store  # noqa: E402

TABLES = {"settings", "pages", "recipients", "page_recipients", "page_runtime", "seen_conversations",
          "daily_new_customers", "topic_keywords", "topic_ignore", "topic_daily", "unclassified_terms",
          "topic_reports_sent", "log", "bots"}
LATEST = len(store_schema.MIGRATIONS)
TOKEN_A, TOKEN_B, ZALO = "x" * 30, "y" * 30, "z" * 25


class TempDirCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nhactin-store-")
        self.path = os.path.join(self.dir, "nhactin.db")
        self.addCleanup(shutil.rmtree, self.dir, True)


# ------------------------------------------------------------------ lược đồ

class SchemaTests(TempDirCase):
    def open(self):
        conn, broken = store_schema.open_db(self.path)
        self.addCleanup(conn.close)
        return conn, broken

    def test_fresh_db_has_every_table_and_pragmas(self):
        conn, broken = self.open()
        self.assertIsNone(broken)
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue(TABLES <= names, TABLES - names)
        self.assertNotIn("topic_examples", names)
        cols = {r[1] for r in conn.execute("PRAGMA table_info(page_runtime)")}
        self.assertTrue({"jobs_day", "jobs_retry_at", "seeded_at", "insights_ok", "collect_cursor",
                         "topics_note"} <= cols)
        self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], LATEST)
        self.assertEqual(conn.execute("PRAGMA journal_mode").fetchone()[0], "wal")
        self.assertEqual(conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        self.assertEqual(conn.execute("PRAGMA secure_delete").fetchone()[0], 1)
        self.assertEqual(conn.execute("PRAGMA busy_timeout").fetchone()[0], 5000)

    def test_migrate_twice_is_noop(self):
        conn, _ = self.open()
        conn.execute("INSERT INTO settings(key, value) VALUES ('a', 'b')")
        store_schema.migrate(conn, self.path)
        self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], LATEST)
        self.assertEqual(conn.execute("SELECT value FROM settings WHERE key='a'").fetchone()[0], "b")
        self.assertEqual([f for f in os.listdir(self.dir) if ".bak-" in f], [])

    def test_backup_before_migrating_existing_data(self):
        old = sqlite3.connect(self.path)
        old.execute("CREATE TABLE cu(x)")
        old.execute("INSERT INTO cu VALUES (42)")
        old.commit()
        old.close()
        conn, _ = self.open()
        baks = [f for f in os.listdir(self.dir) if f.startswith("nhactin.db.bak-v0-")]
        self.assertEqual(len(baks), 1)
        bak = sqlite3.connect(os.path.join(self.dir, baks[0]))
        self.assertEqual(bak.execute("SELECT x FROM cu").fetchone()[0], 42)
        bak.close()
        self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], LATEST)

    def test_empty_file_needs_no_backup(self):
        self.open()
        self.assertEqual([f for f in os.listdir(self.dir) if ".bak-" in f], [])

    def test_corrupt_file_is_quarantined(self):   # S-62
        with open(self.path, "wb") as f:
            f.write(os.urandom(4096))
        conn, broken = self.open()
        self.assertIsNotNone(broken)
        self.assertTrue(broken.startswith("nhactin.db.broken-"), broken)
        self.assertTrue(os.path.isfile(os.path.join(self.dir, broken)))
        self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], LATEST)
        self.assertEqual(conn.execute("PRAGMA quick_check").fetchone()[0], "ok")

    def test_locked_db_is_not_quarantined(self):
        """CSDL đang bị khoá (một chương trình khác giữ) không phải CSDL hỏng: báo lỗi, không đổi tên file."""
        raw = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(raw.close)
        raw.execute("CREATE TABLE cu(x)")
        raw.execute("BEGIN EXCLUSIVE")
        real_connect = store_schema._connect

        def quick_connect(path):
            conn = real_connect(path)
            conn.execute("PRAGMA busy_timeout=50")
            return conn

        with mock.patch.object(store_schema, "_connect", quick_connect):
            with self.assertRaises(sqlite3.OperationalError) as ctx:
                store_schema.open_db(self.path)
        self.assertIn("locked", str(ctx.exception))
        raw.execute("ROLLBACK")
        self.assertEqual([f for f in os.listdir(self.dir) if ".broken-" in f], [])
        self.assertTrue(os.path.isfile(self.path))

    def test_only_corruption_errors_quarantine(self):
        open(self.path, "wb").close()
        for err in (sqlite3.OperationalError("database is locked"), sqlite3.OperationalError("disk I/O error"),
                    sqlite3.OperationalError("unable to open database file")):
            with mock.patch.object(store_schema, "_assert_readable", side_effect=err):
                with self.assertRaises(sqlite3.OperationalError):
                    store_schema.open_db(self.path)
            self.assertEqual([f for f in os.listdir(self.dir) if ".broken-" in f], [], err)
        with mock.patch.object(store_schema, "_assert_readable",
                               side_effect=sqlite3.DatabaseError("database disk image is malformed")):
            conn, broken = store_schema.open_db(self.path)
        conn.close()
        self.assertTrue(broken.startswith("nhactin.db.broken-"), broken)

    def test_failed_step_rolls_back(self):
        conn, _ = self.open()
        conn.close()
        raw = sqlite3.connect(self.path, isolation_level=None)
        raw.execute("PRAGMA user_version = 0")
        with mock.patch.object(store_schema, "MIGRATIONS", ["CREATE TABLE moi(x); CREATE TABLE moi(x);"]):
            with self.assertRaises(sqlite3.OperationalError):
                store_schema.migrate(raw, self.path)
        names = {r[0] for r in raw.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertNotIn("moi", names)
        self.assertEqual(raw.execute("PRAGMA user_version").fetchone()[0], 0)
        raw.close()

    def test_prune_keeps_newest_two_of_each_kind(self):
        open(self.path, "wb").close()
        stamps = ["20261201-000000", "20261202-000000", "20261203-000000", "20261204-000000"]
        for i, s in enumerate(stamps):
            for kind in ("broken", "bak-v0"):
                p = os.path.join(self.dir, f"nhactin.db.{kind}-{s}")
                open(p, "wb").close()
                os.utime(p, (1_700_000_000 + i * 100, 1_700_000_000 + i * 100))
        store_schema.prune_backups(self.path)
        left = sorted(f for f in os.listdir(self.dir) if f != "nhactin.db")
        self.assertEqual(left, ["nhactin.db.bak-v0-20261203-000000", "nhactin.db.bak-v0-20261204-000000",
                                "nhactin.db.broken-20261203-000000", "nhactin.db.broken-20261204-000000"])
        self.assertTrue(os.path.exists(self.path))


# ------------------------------------------------------------------ store

class StoreCase(TempDirCase):
    def setUp(self):
        super().setUp()
        self.s = Store(self.path)
        self.addCleanup(self.s.close)

    def page(self, fb_id="1566", token=TOKEN_A, name="Shop Mẫu", recipients=(), **extra):
        return self.s.add_page(dict(fb_page_id=fb_id, name=name, token=token, **extra), list(recipients))


class SettingsTests(StoreCase):
    def test_defaults(self):
        st = self.s.get_settings()
        self.assertEqual(st["station_name"], core.pc_name())
        self.assertEqual(st["settings_version"], "1")
        self.assertTrue(all(isinstance(v, str) for v in st.values()))

    def test_station_default_only_on_first_create(self):
        self.s.update_settings({"station_name": ""}, 1)
        self.s.close()
        self.s = Store(self.path)
        self.addCleanup(self.s.close)
        self.assertEqual(self.s.get_settings()["station_name"], "")

    def test_update_stores_strings_and_bumps_version(self):
        v = self.s.update_settings({"notify_app_state": False, "autostart_windows": True, "x_int": 7,
                                    "station_name": "Quầy 1"}, 1)
        self.assertEqual(v, 2)
        st = self.s.get_settings()
        self.assertEqual((st["notify_app_state"], st["autostart_windows"], st["x_int"]), ("0", "1", "7"))
        self.assertEqual(st["station_name"], "Quầy 1")
        self.assertEqual(st["settings_version"], "2")
        self.assertTrue(all(isinstance(x, str) for x in st.values()))

    def test_stale_version(self):   # S-29
        self.s.update_settings({"station_name": "Tab 1"}, 1)
        with self.assertRaises(StaleError):
            self.s.update_settings({"station_name": "Tab 2"}, 1)
        self.assertEqual(self.s.get_settings()["station_name"], "Tab 1")

    def test_internal_setting_ignores_version(self):
        """Khoá nội bộ (last_version) ghi được dù giao diện vừa đổi cài đặt; không làm tab khác bị 409."""
        self.s.update_settings({"station_name": "Tab 1"}, 1)
        self.s.set_internal_setting("last_version", "2.0.0")
        st = self.s.get_settings()
        self.assertEqual((st["last_version"], st["settings_version"]), ("2.0.0", "2"))
        with self.assertRaises(ValueError):  # tên bot nằm ở bảng bots, không còn là cài đặt
            self.s.set_internal_setting("zalo_bot_name", "Bot Shop")
        with self.assertRaises(ValueError):
            self.s.set_internal_setting("zalo_token", "x")
        with self.assertRaises(ValueError):
            self.s.set_internal_setting("settings_version", "9")

    def test_bad_values_rejected(self):
        with self.assertRaises(ValueError):
            self.s.update_settings({"settings_version": "9"}, 1)
        with self.assertRaises(ValueError):
            self.s.update_settings({"station_name": ["list"]}, 1)
        self.assertEqual(self.s.get_settings()["settings_version"], "1")


class PageTests(StoreCase):
    def test_add_and_get(self):
        pid = self.page(interval_min=5)
        p = self.s.get_page(pid)
        self.assertEqual((p["fb_page_id"], p["name"], p["token"], p["interval_min"]), ("1566", "Shop Mẫu", TOKEN_A, 5))
        self.assertIs(p["enabled"], True)
        self.assertIs(p["topics_enabled"], False)
        self.assertIs(p["work_hours_only"], True)
        self.assertIs(p["notify_when_cleared"], True)
        self.assertEqual((p["tpl_mode"], p["version"]), ("shared", 1))
        self.assertEqual([x["id"] for x in self.s.list_pages()], [pid])
        self.assertIsNone(self.s.get_page(9999))
        self.assertEqual(self.s.get_runtime(pid)["status"], "off")

    def test_duplicate_fb_page_id(self):
        self.page()
        with self.assertRaises(ExistsError):
            self.page(token=TOKEN_B)
        self.assertEqual(len(self.s.list_pages()), 1)

    def test_unknown_field_rejected(self):
        with self.assertRaises(ValueError):
            self.page(bogus=1)
        self.assertEqual(self.s.list_pages(), [])

    def test_update_bumps_version_and_time(self):
        with mock.patch.object(store_mod, "_now", return_value="2026-12-18T09:00:00+07:00"):
            pid = self.page()
        with mock.patch.object(store_mod, "_now", return_value="2026-12-18T10:00:00+07:00"):
            p = self.s.update_page(pid, {"interval_min": 5, "topics_enabled": True}, 1)
        self.assertEqual((p["version"], p["interval_min"], p["topics_enabled"]), (2, 5, True))
        self.assertEqual(p["updated_at"], "2026-12-18T10:00:00+07:00")
        self.assertEqual(p["created_at"], "2026-12-18T09:00:00+07:00")

    def test_update_stale_leaves_row_unchanged(self):   # S-29
        pid = self.page()
        self.s.update_page(pid, {"interval_min": 5}, 1)
        before = self.s.get_page(pid)
        with self.assertRaises(StaleError):
            self.s.update_page(pid, {"work_start": "09:00"}, 1)
        self.assertEqual(self.s.get_page(pid), before)

    def test_update_missing_page(self):
        with self.assertRaises(KeyError):
            self.s.update_page(9999, {"name": "x"}, 1)

    def test_recipient_ids_replace_links(self):
        r1 = self.s.add_recipient("c1", "Một")
        r2 = self.s.add_recipient("c2", "Hai")
        pid = self.page(recipients=[r1])
        self.assertEqual([r["id"] for r in self.s.page_recipients(pid)], [r1])
        self.s.update_page(pid, {}, 1, recipient_ids=[r2])
        self.assertEqual([r["id"] for r in self.s.page_recipients(pid)], [r2])
        self.s.update_page(pid, {"name": "Mới"}, 2)                       # None = giữ nguyên nơi nhận
        self.assertEqual([r["id"] for r in self.s.page_recipients(pid)], [r2])

    def test_unknown_recipient_rolls_back_page(self):
        with self.assertRaises(ValueError):
            self.page(recipients=[12345])
        self.assertEqual(self.s.list_pages(), [])

    def test_delete_cascades_but_keeps_recipients(self):   # S-55
        rid = self.s.add_recipient("c1", "Một")
        pid = self.page(recipients=[rid])
        self.s.save_runtime(pid, status="ok")
        self.s.mark_seen(pid, ["t_1"], "2026-12-18")
        self.s.upsert_daily_new(pid, "2026-12-18", "api", 3)
        self.s.add_topic_counts(pid, "2026-12-18", {"Giá": 1})
        self.s.bump_unclassified(pid, ["món lạ"], "2026-12-18")
        self.s.mark_report_sent(pid, "2026-12-14")
        self.s.delete_page(pid)
        self.assertIsNone(self.s.get_page(pid))
        self.assertEqual(self.s.get_runtime(pid), {})
        self.assertEqual(self.s.daily_new(pid, "2026-01-01", "2027-01-01"), {})
        self.assertEqual(self.s.topic_counts(pid, "2026-01-01", "2027-01-01"), {})
        self.assertEqual(self.s.unclassified(pid), [])
        self.assertFalse(self.s.report_sent(pid, "2026-12-14"))
        self.assertEqual(self.s.page_recipients(pid), [])
        rec = self.s.list_recipients()
        self.assertEqual([(r["chat_id"], r["pages"]) for r in rec], [("c1", [])])

    def test_set_page_enabled(self):
        pid = self.page()
        self.assertFalse(self.s.set_page_enabled(pid, True))          # đã bật sẵn
        self.assertTrue(self.s.set_page_enabled(pid, False))
        self.assertIs(self.s.get_page(pid)["enabled"], False)
        self.assertFalse(self.s.set_page_enabled(pid, False))
        self.assertFalse(self.s.set_page_enabled(9999, True))


class RecipientTests(StoreCase):
    def test_add_list_with_pages(self):
        r1 = self.s.add_recipient("c1", "Một", is_group=True)
        r2 = self.s.add_recipient("c2", "")
        a = self.page(recipients=[r1, r2])
        b = self.page(fb_id="1567", token=TOKEN_B, name="Shop B", recipients=[r1], enabled=False,
                      notify_when_cleared=False, topics_enabled=True)
        rec = {r["id"]: r for r in self.s.list_recipients()}
        flags_a = {"enabled": True, "notify_when_cleared": True, "topics_enabled": False}
        flags_b = {"enabled": False, "notify_when_cleared": False, "topics_enabled": True}
        self.assertEqual(rec[r1]["pages"], [dict(id=a, name="Shop Mẫu", **flags_a), dict(id=b, name="Shop B", **flags_b)])
        self.assertEqual(rec[r2]["pages"], [dict(id=a, name="Shop Mẫu", **flags_a)])
        for page in rec[r1]["pages"]:
            for key in flags_a:
                self.assertIs(type(page[key]), bool, key)
        self.assertIs(rec[r1]["is_group"], True)
        self.assertIsNone(rec[r2]["is_group"])

    def test_duplicate_and_empty_chat_id(self):
        self.s.add_recipient("c1", "Một")
        with self.assertRaises(ExistsError):
            self.s.add_recipient("c1", "Khác")
        with self.assertRaises(ValueError):
            self.s.add_recipient("  ", "Trống")

    def test_update_with_version(self):
        rid = self.s.add_recipient("c1", "Một")
        r = self.s.update_recipient(rid, "Nhóm Sale", 1)
        self.assertEqual((r["label"], r["version"]), ("Nhóm Sale", 2))
        with self.assertRaises(StaleError):
            self.s.update_recipient(rid, "Tab cũ", 1)
        with self.assertRaises(KeyError):
            self.s.update_recipient(9999, "x", 1)

    def test_delete_removes_links(self):   # S-07
        rid = self.s.add_recipient("c1", "Một")
        keep = self.s.add_recipient("c2", "Hai")
        pid = self.page(recipients=[rid, keep])
        self.s.delete_recipient(rid)
        self.assertEqual([r["id"] for r in self.s.page_recipients(pid)], [keep])
        self.assertIsNotNone(self.s.get_page(pid))


class RuntimeTests(StoreCase):
    def test_round_trip(self):
        pid = self.page()
        self.s.save_runtime(pid, day="2026-12-18", streak_count=3, streak_start="2026-12-18T09:00:00+07:00",
                            last_msgs=2, status="unread", status_text="2 khách", khach=2, luot=3,
                            jobs_day="2026-12-17", jobs_retry_at=None, seeded_at="2026-12-18T00:01:00+07:00",
                            insights_ok=1, collect_cursor="2026-12-18T00:00:00+07:00", topics_note="Chưa đủ quyền")
        r = self.s.get_runtime(pid)
        self.assertEqual((r["day"], r["streak_count"], r["last_msgs"], r["status"]), ("2026-12-18", 3, 2, "unread"))
        self.assertEqual((r["jobs_day"], r["seeded_at"]), ("2026-12-17", "2026-12-18T00:01:00+07:00"))
        self.assertEqual((r["collect_cursor"], r["topics_note"]), ("2026-12-18T00:00:00+07:00", "Chưa đủ quyền"))
        self.assertIsNone(r["jobs_retry_at"])

    def test_unknown_column(self):
        pid = self.page()
        with self.assertRaises(ValueError):
            self.s.save_runtime(pid, bogus=1)
        with self.assertRaises(ValueError):
            self.s.save_runtime(pid, status="ok", **{"status; DROP TABLE pages": 1})
        self.assertEqual(self.s.get_runtime(pid)["status"], "off")
        self.assertIsNotNone(self.s.get_page(pid))


class StatsTests(StoreCase):
    def test_mark_seen_counts_new_non_seeded(self):   # S-54
        pid = self.page()
        self.assertEqual(self.s.mark_seen(pid, ["a", "b"], "2026-12-17", seeded=True), 0)
        self.assertEqual(self.s.mark_seen(pid, ["a", "c", "c", "d"], "2026-12-18"), 2)
        self.assertEqual(self.s.mark_seen(pid, ["c", "d"], "2026-12-18"), 0)

    def test_daily_new_keyed_by_day_and_source(self):
        pid = self.page()
        self.s.upsert_daily_new(pid, "2026-12-17", "api", 3)
        self.s.upsert_daily_new(pid, "2026-12-17", "self", 2)
        self.s.upsert_daily_new(pid, "2026-12-18", "self", 1)
        self.s.upsert_daily_new(pid, "2026-12-18", "self", 4)                 # ghi đè
        self.s.upsert_daily_new(pid, "2026-12-10", "api", 9)                  # ngoài khoảng
        self.assertEqual(self.s.daily_new(pid, "2026-12-17", "2026-12-18"),
                         {("2026-12-17", "api"): 3, ("2026-12-17", "self"): 2, ("2026-12-18", "self"): 4})
        with self.assertRaises(sqlite3.IntegrityError):
            self.s.upsert_daily_new(pid, "2026-12-18", "khac", 1)


class TopicTests(StoreCase):
    def test_dictionary_add_remove_unique(self):
        self.assertTrue(self.s.add_keyword("Giá", "bao nhiêu tiền"))
        self.assertFalse(self.s.add_keyword("Giá", "bao nhiêu tiền"))
        self.assertTrue(self.s.add_keyword("Giá", "giá"))
        self.assertTrue(self.s.add_keyword("Đặt bàn", "đặt bàn"))
        self.assertEqual(self.s.topic_dictionary(), {"Giá": ["bao nhiêu tiền", "giá"], "Đặt bàn": ["đặt bàn"]})
        self.assertTrue(self.s.remove_keyword("Giá", "giá"))
        self.assertFalse(self.s.remove_keyword("Giá", "giá"))
        self.assertEqual(self.s.topic_dictionary()["Giá"], ["bao nhiêu tiền"])
        with self.assertRaises(ValueError):
            self.s.add_keyword("Giá", "  ")

    def test_ignore_terms(self):
        self.s.ignore_term("dạ")
        self.s.ignore_term("dạ")
        self.assertEqual(self.s.ignored_terms(), {"dạ"})

    def test_topic_counts_additive(self):
        pid = self.page()
        self.s.add_topic_counts(pid, "2026-12-17", {"Giá": 2, "_tong": 3})
        self.s.add_topic_counts(pid, "2026-12-17", {"Giá": 1})
        self.s.add_topic_counts(pid, "2026-12-18", {"_khac": 1})
        self.assertEqual(self.s.topic_counts(pid, "2026-12-17", "2026-12-18"),
                         {"2026-12-17": {"Giá": 3, "_tong": 3}, "2026-12-18": {"_khac": 1}})
        self.assertEqual(self.s.topic_counts(pid, "2026-12-18", "2026-12-18"), {"2026-12-18": {"_khac": 1}})

    def test_unclassified_sorted_and_ignored_excluded(self):
        a = self.page()
        b = self.page(fb_id="1567", token=TOKEN_B)
        self.s.bump_unclassified(a, ["món lạ", "trà sữa", "dạ"], "2026-12-17")
        self.s.bump_unclassified(a, ["trà sữa"], "2026-12-18")
        self.s.bump_unclassified(b, ["trà sữa", "món lạ"], "2026-12-16")
        self.s.ignore_term("dạ")
        got = self.s.unclassified(a)
        self.assertEqual([(x["term"], x["count"]) for x in got], [("trà sữa", 2), ("món lạ", 1)])
        self.assertEqual(got[0]["last_day"], "2026-12-18")
        allp = self.s.unclassified()
        self.assertEqual([(x["term"], x["count"]) for x in allp], [("trà sữa", 3), ("món lạ", 2)])
        self.assertEqual(len(self.s.unclassified(a, limit=1)), 1)
        self.s.drop_unclassified("trà sữa")
        self.assertEqual([x["term"] for x in self.s.unclassified()], ["món lạ"])

    def test_report_sent_once(self):
        pid = self.page()
        self.assertFalse(self.s.report_sent(pid, "2026-12-14"))
        self.assertTrue(self.s.mark_report_sent(pid, "2026-12-14"))
        self.assertFalse(self.s.mark_report_sent(pid, "2026-12-14"))
        self.assertTrue(self.s.report_sent(pid, "2026-12-14"))


class HousekeepingTests(StoreCase):
    def test_purge_old_terms_and_logs(self):
        pid = self.page()
        self.s.bump_unclassified(pid, ["cũ lắm"], "2026-09-01")
        self.s.bump_unclassified(pid, ["mới"], "2026-12-10")
        for i in range(2010):
            self.s.add_log("info", f"dòng {i}")
        self.s.purge_old("2026-12-18")
        self.assertEqual([x["term"] for x in self.s.unclassified(pid)], ["mới"])
        rows = self.s.logs(limit=5000)
        self.assertEqual(len(rows), 2000)
        self.assertEqual(rows[-1]["text"], "dòng 2009")
        self.assertEqual(rows[0]["text"], "dòng 10")

    def test_logs_after_and_page_filter(self):
        a = self.s.add_log("info", "chung")
        b = self.s.add_log("error", "page 5", page_id=5)
        self.assertEqual([r["id"] for r in self.s.logs()], [a, b])
        self.assertEqual([r["text"] for r in self.s.logs(after_id=a)], ["page 5"])
        self.assertEqual([r["text"] for r in self.s.logs(page_id=5)], ["page 5"])
        r = self.s.logs(page_id=5)[0]
        self.assertEqual(set(r), {"id", "at", "level", "page_id", "text"})
        self.assertEqual(r["level"], "error")

    def test_logs_limit_returns_newest_ascending(self):
        for i in range(5):
            self.s.add_log("info", str(i))
        self.assertEqual([r["text"] for r in self.s.logs(limit=2)], ["3", "4"])


class ConcurrencyTests(StoreCase):
    def test_two_threads_write(self):   # S-61
        errors = []

        def work(n):
            try:
                for i in range(200):
                    self.s.add_log("info", f"{n}-{i}")
            except Exception as e:  # noqa: BLE001 – test gom mọi lỗi để báo
                errors.append(e)
        ts = [threading.Thread(target=work, args=(n,)) for n in (1, 2)]
        for th in ts:
            th.start()
        for th in ts:
            th.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(self.s.logs(limit=1000)), 400)

    def test_two_connections_wait_instead_of_locked(self):   # S-61, busy_timeout
        other = Store(self.path)
        self.addCleanup(other.close)
        errors = []

        def work(st, n):
            try:
                for i in range(100):
                    st.add_log("info", f"{n}-{i}")
            except Exception as e:  # noqa: BLE001
                errors.append(e)
        ts = [threading.Thread(target=work, args=(st, n)) for n, st in ((1, self.s), (2, other))]
        for th in ts:
            th.start()
        for th in ts:
            th.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(self.s.logs(limit=1000)), 200)


class TransactionTests(StoreCase):
    def test_rollback_on_exception(self):
        with self.assertRaises(RuntimeError):
            with self.s.transaction():
                self.s.add_recipient("c1", "Một")
                self.s.add_recipient("c2", "Hai")
                raise RuntimeError("hỏng giữa chừng")
        self.assertEqual(self.s.list_recipients(), [])

    def test_commit_without_exception(self):
        with self.s.transaction():
            self.s.add_recipient("c1", "Một")
            self.s.add_recipient("c2", "Hai")
        self.assertEqual(len(self.s.list_recipients()), 2)

    def test_other_thread_waits_for_transaction(self):
        inside, done = threading.Event(), threading.Event()
        order = []

        def other():
            inside.wait(5)
            self.s.add_recipient("c3", "Ba")
            order.append("other")
            done.set()
        th = threading.Thread(target=other)
        th.start()
        with self.s.transaction():
            self.s.add_recipient("c1", "Một")
            inside.set()
            time.sleep(0.3)
            self.assertFalse(done.is_set())
            order.append("tx")
        th.join(5)
        self.assertEqual(order, ["tx", "other"])
        self.assertEqual(len(self.s.list_recipients()), 2)


class SecretTests(StoreCase):
    def test_secret_values_fresh(self):   # S-45 (phía store)
        a = self.page(token=TOKEN_A)
        self.page(fb_id="1567", token=TOKEN_B)
        self.s.update_settings({"zalo_token": ZALO}, 1)
        self.assertEqual(sorted(self.s.secret_values()), sorted([TOKEN_A, TOKEN_B, ZALO]))
        new_token = "w" * 30
        self.s.update_page(a, {"token": new_token}, 1)
        self.assertIn(new_token, self.s.secret_values())
        self.assertNotIn(TOKEN_A, self.s.secret_values())

    def test_no_empty_secrets(self):
        self.assertEqual(self.s.secret_values(), [])


class CloseTests(TempDirCase):
    def test_methods_fail_after_close(self):
        s = Store(self.path)
        s.close()
        with self.assertRaises(sqlite3.ProgrammingError):
            s.list_pages()
        with self.assertRaises(sqlite3.ProgrammingError):
            s.add_log("info", "x")

    def test_quarantined_name_exposed(self):   # S-62
        with open(self.path, "wb") as f:
            f.write(os.urandom(2048))
        s = Store(self.path)
        self.addCleanup(s.close)
        self.assertTrue(s.quarantined.startswith("nhactin.db.broken-"))
        self.assertEqual(s.list_pages(), [])


class PathTests(unittest.TestCase):
    def test_paths_follow_data_dir(self):
        self.assertEqual(store_mod.data_dir(), os.environ["NHACTIN_DATA_DIR"])
        self.assertEqual(store_mod.db_path(), os.path.join(os.environ["NHACTIN_DATA_DIR"], "nhactin.db"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
