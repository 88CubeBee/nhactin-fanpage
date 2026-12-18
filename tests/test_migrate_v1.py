"""Chuyển cài đặt + trạng thái nhắc của bản 1.x (config.json, state.json) sang CSDL 2.0."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_servers  # noqa: E402

fake_servers.isolate_env()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import core  # noqa: E402
from migrate_v1 import MARKER, MigrationError, migrate, needs_migration  # noqa: E402
from store import Store  # noqa: E402

PAGE_TOKEN, ZALO = "x" * 30, "z" * 25
NOW = datetime(2026, 12, 18, 10, 0, tzinfo=core.VN_TZ)
TODAY = f"{NOW:%Y-%m-%d}"
STREAK_START = datetime(2026, 12, 18, 9, 10, tzinfo=core.VN_TZ)


def v1_config(**overrides):
    cfg = dict(core.DEFAULT_CONFIG)
    cfg.update({
        "page_id": "1566", "page_token": PAGE_TOKEN, "page_name_cache": "Shop Mẫu",
        "zalo_token": ZALO, "zalo_chat_ids": "c1,c2\nc3",
        "zalo_labels": {"c1": "Nhóm Sale", "c2": "Chủ"},
        "interval_min": 7, "gop_phut": 20, "work_start": "09:00", "work_end": "21:00",
        "tpl_remind": "🚩 {page} lần {lan}", "notify_app_state": False, "start_monitoring_on_open": False,
    })
    cfg.update(overrides)
    return cfg


def v1_state(day=TODAY):
    return {"date": day, "streak_count": 3, "streak_start": STREAK_START.isoformat(), "last_msgs": 2}


class MigrationCase(unittest.TestCase):
    """Mỗi test có thư mục riêng cho file 1.x và CSDL (không dùng thư mục chung của isolate_env)."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nhactin-migrate-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.db = os.path.join(self.dir, "nhactin.db")

    def write_v1(self, cfg=None, state=None, raw_config=None):
        path = os.path.join(self.dir, "config.json")
        with open(path, "w", encoding="utf-8") as f:
            if raw_config is not None:
                f.write(raw_config)
            else:
                json.dump(cfg if cfg is not None else v1_config(), f, ensure_ascii=False, indent=2)
        if state is not None:
            with open(os.path.join(self.dir, "state.json"), "w", encoding="utf-8") as f:
                json.dump(state, f)

    def file(self, name):
        return os.path.join(self.dir, name)

    def read_bytes(self, name):
        with open(self.file(name), "rb") as f:
            return f.read()

    def open_store(self):
        st = Store(self.db)
        self.addCleanup(st.close)
        return st


class HappyPathTests(MigrationCase):
    def test_full_v1_setup_is_imported(self):
        self.write_v1(state=v1_state())
        before = self.read_bytes("config.json")

        result = migrate(self.db, self.dir, now=NOW)

        self.assertEqual(result, {"pages": 1, "recipients": 3, "resumed": True})
        st = self.open_store()
        pages = st.list_pages()
        self.assertEqual(len(pages), 1)
        p = pages[0]
        self.assertEqual(p["fb_page_id"], "1566")
        self.assertEqual(p["name"], "Shop Mẫu")
        self.assertEqual(p["token"], PAGE_TOKEN)
        self.assertEqual((p["interval_min"], p["gop_phut"]), (7, 20))
        self.assertEqual((p["work_start"], p["work_end"]), ("09:00", "21:00"))
        self.assertTrue(p["work_hours_only"])
        self.assertTrue(p["notify_when_cleared"])
        self.assertTrue(p["enabled"])  # bật dù start_monitoring_on_open=False (D64)
        self.assertEqual(p["tpl_mode"], "shared")

        s = st.get_settings()
        self.assertTrue(all(isinstance(v, str) for v in s.values()))
        self.assertEqual(s["tpl_remind"], "🚩 {page} lần {lan}")
        self.assertEqual(s["zalo_token"], ZALO)
        self.assertEqual(s["notify_app_state"], "0")
        self.assertEqual(s["start_monitoring_on_open"], "0")
        self.assertEqual(s["station_name"], core.pc_name())
        self.assertTrue(s["migrated_from_v1"])
        self.assertEqual(datetime.fromisoformat(s["migrated_from_v1"]), NOW)

        recs = st.list_recipients()
        self.assertEqual([(r["chat_id"], r["label"]) for r in recs],
                         [("c1", "Nhóm Sale"), ("c2", "Chủ"), ("c3", "")])
        self.assertEqual([r["chat_id"] for r in st.page_recipients(p["id"])], ["c1", "c2", "c3"])

        rt = st.get_runtime(p["id"])
        self.assertEqual(rt["day"], TODAY)
        self.assertEqual(rt["streak_count"], 3)
        self.assertEqual(rt["last_msgs"], 2)
        self.assertEqual(datetime.fromisoformat(rt["streak_start"]), STREAK_START)
        self.assertIsNone(rt["seeded_at"])

        for name in ("config.v1-backup.json", "state.v1-backup.json", MARKER):
            self.assertTrue(os.path.exists(self.file(name)), name)
        self.assertEqual(self.read_bytes("config.json"), before)
        self.assertEqual(self.read_bytes("config.v1-backup.json"), before)
        self.assertTrue(os.path.exists(self.file("state.json")))

    def test_next_reminder_continues_at_lan_4(self):
        self.write_v1(cfg=v1_config(tpl_remind=""), state=v1_state())
        migrate(self.db, self.dir, now=NOW)
        st = self.open_store()
        page = st.list_pages()[0]
        rt = st.get_runtime(page["id"])
        settings = st.get_settings()
        cfg = {
            "page_id": page["fb_page_id"], "page_token": page["token"], "zalo_token": settings["zalo_token"],
            "interval_min": page["interval_min"], "gop_phut": page["gop_phut"],
            "work_hours_only": page["work_hours_only"], "work_start": page["work_start"],
            "work_end": page["work_end"], "notify_when_cleared": page["notify_when_cleared"],
            "tpl_remind": settings["tpl_remind"], "tpl_cleared": settings["tpl_cleared"],
            "station_name": settings["station_name"],
        }
        sent = []
        mon = core.Monitor(lambda: cfg, lambda *a, **k: None, lambda *a: None,
                           fetch=lambda pid, tok: {"khach": 1, "tin": 2, "times": None},
                           get_name=lambda pid, tok: page["name"],
                           send=lambda c, text: sent.append(text) or [],
                           clock=lambda: NOW + timedelta(minutes=5), state_file=None)
        mon.start()
        mon.streak_count = rt["streak_count"]
        mon.streak_start = datetime.fromisoformat(rt["streak_start"])
        mon.last_msgs = rt["last_msgs"]
        mon.run_once()
        self.assertEqual(len(sent), 1)
        self.assertIn("Nhắc lần 4", sent[0])

    def test_noop_when_marker_written_second_call_not_needed(self):
        self.write_v1(state=v1_state())
        migrate(self.db, self.dir, now=NOW)
        self.assertFalse(needs_migration(self.db, self.dir))


class PartialAndFailureTests(MigrationCase):
    def test_corrupt_config_imports_nothing_and_does_not_crash(self):
        self.write_v1(raw_config="{oops")
        result = migrate(self.db, self.dir, now=NOW)
        self.assertEqual(result, {"pages": 0, "recipients": 0, "resumed": False})
        st = self.open_store()
        self.assertEqual(st.list_pages(), [])
        self.assertEqual(st.list_recipients(), [])
        s = st.get_settings()
        self.assertEqual(s["zalo_token"], "")
        self.assertEqual(s["notify_app_state"], "1")
        self.assertEqual(s["tpl_remind"], "")
        self.assertTrue(os.path.exists(self.file(MARKER)))

    def test_missing_page_token_keeps_recipients_and_zalo_token(self):
        self.write_v1(cfg=v1_config(page_token=""), state=v1_state())
        result = migrate(self.db, self.dir, now=NOW)
        self.assertEqual(result, {"pages": 0, "recipients": 3, "resumed": False})
        st = self.open_store()
        self.assertEqual(st.list_pages(), [])
        self.assertEqual(len(st.list_recipients()), 3)
        self.assertEqual(st.get_settings()["zalo_token"], ZALO)

    def test_failure_rolls_back_and_deletes_db_files(self):
        self.write_v1(state=v1_state())
        before = self.read_bytes("config.json")
        real_add = Store.add_recipient
        calls = []

        def flaky(store_self, *a, **k):
            calls.append(1)
            if len(calls) == 2:
                raise OSError("đĩa đầy")
            return real_add(store_self, *a, **k)

        with mock.patch.object(Store, "add_recipient", flaky):
            with self.assertRaises(MigrationError):
                migrate(self.db, self.dir, now=NOW)
        for name in ("nhactin.db", "nhactin.db-wal", "nhactin.db-shm", MARKER):
            self.assertFalse(os.path.exists(self.file(name)), name)
        self.assertEqual(self.read_bytes("config.json"), before)
        self.assertTrue(os.path.exists(self.file("state.json")))

        # Mở lại app (S-71): chưa có dấu → chạy lại với Store mới và thành công.
        self.assertTrue(needs_migration(self.db, self.dir))
        result = migrate(self.db, self.dir, now=NOW)
        self.assertEqual(result["pages"], 1)
        st = self.open_store()
        self.assertEqual(len(st.list_pages()), 1)
        self.assertEqual(len(st.list_recipients()), 3)
        self.assertFalse(needs_migration(self.db, self.dir))

    def test_yesterday_state_is_not_resumed(self):
        yesterday = f"{NOW - timedelta(days=1):%Y-%m-%d}"
        self.write_v1(state=v1_state(day=yesterday))
        result = migrate(self.db, self.dir, now=NOW)
        self.assertFalse(result["resumed"])
        st = self.open_store()
        rt = st.get_runtime(st.list_pages()[0]["id"])
        self.assertEqual(rt["streak_count"], 0)
        self.assertIsNone(rt["streak_start"])

    def test_corrupt_state_is_ignored(self):
        with open(self.file("state.json"), "w", encoding="utf-8") as f:
            f.write("[1, 2")
        self.write_v1()
        result = migrate(self.db, self.dir, now=NOW)
        self.assertEqual((result["pages"], result["resumed"]), (1, False))

    def test_duplicate_chat_ids_imported_once(self):
        self.write_v1(cfg=v1_config(zalo_chat_ids="c1, c1;c2"))
        result = migrate(self.db, self.dir, now=NOW)
        self.assertEqual(result["recipients"], 2)


class NeedsMigrationTests(MigrationCase):
    def test_true_only_for_config_without_marker_and_no_pages(self):
        self.assertFalse(needs_migration(self.db, self.dir))  # không có config.json
        self.write_v1()
        self.assertTrue(needs_migration(self.db, self.dir))
        self.assertFalse(os.path.exists(self.db))  # kiểm tra không tạo CSDL

    def test_false_when_marker_exists_even_with_empty_db(self):
        self.write_v1()
        self.open_store()  # CSDL trống (vd vừa cách ly bản hỏng, S-72)
        with open(self.file(MARKER), "w", encoding="utf-8") as f:
            f.write(NOW.isoformat())
        self.assertFalse(needs_migration(self.db, self.dir))

    def test_false_when_db_has_a_page(self):
        self.write_v1()
        st = self.open_store()
        st.add_page({"fb_page_id": "1566", "name": "Shop Mẫu", "token": PAGE_TOKEN}, [])
        self.assertFalse(needs_migration(self.db, self.dir))

    def test_true_with_empty_existing_db(self):
        self.write_v1()
        self.open_store()
        self.assertTrue(needs_migration(self.db, self.dir))


if __name__ == "__main__":
    unittest.main()
