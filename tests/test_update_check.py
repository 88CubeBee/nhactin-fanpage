"""Kiểm tra bản mới: so phiên bản, hỏi GitHub tối đa 1 lần/ngày, thử lại khi lỗi, báo Zalo 1 lần mỗi bản mới."""
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_servers  # noqa: E402

fake_servers.isolate_env()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import app_jobs  # noqa: E402
import app_notices  # noqa: E402
import core  # noqa: E402
import update_check  # noqa: E402
from store import Store  # noqa: E402

ZALO = "z" * 25
T0900 = datetime(2026, 12, 19, 9, 0, tzinfo=core.VN_TZ)


class VersionTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(update_check.parse_version("v2.1.0"), (2, 1, 0))
        self.assertEqual(update_check.parse_version(" 10.0.12 "), (10, 0, 12))
        for bad in ("", None, "2.1", "2.2.0-beta", "latest", "v2.1.0.1"):
            self.assertIsNone(update_check.parse_version(bad), bad)

    def test_is_newer_compares_numbers_not_text(self):
        self.assertTrue(update_check.is_newer("2.10.0", "2.9.0"))
        self.assertTrue(update_check.is_newer("v3.0.0", "2.1.0"))
        self.assertFalse(update_check.is_newer("2.1.0", "2.1.0"))
        self.assertFalse(update_check.is_newer("2.0.9", "2.1.0"))
        self.assertFalse(update_check.is_newer("", "2.1.0"))

    def test_available_respects_switch(self):
        self.assertEqual(update_check.available({"update_latest": "2.2.0"}, "2.1.0"), "2.2.0")
        self.assertIsNone(update_check.available({"update_latest": "2.2.0", "check_updates": "0"}, "2.1.0"))
        self.assertIsNone(update_check.available({"update_latest": "2.1.0"}, "2.1.0"))
        self.assertIsNone(update_check.available({}, "2.1.0"))

    def test_new_version_message(self):
        self.assertEqual(app_notices.new_version_message("2.1.0", "2.2.0", "Quầy 1"),
                         f"🆕 CÓ BẢN MỚI 2.2.0\n🔹 Đang dùng bản 2.1.0\n🔹 Tải tại: {update_check.RELEASES_URL}\n— Quầy 1")
        self.assertNotIn("\n— ", app_notices.new_version_message("2.1.0", "2.2.0", " "))


class _GitHub(BaseHTTPRequestHandler):
    reply = (200, {"tag_name": "v2.2.0"})
    paths = []

    def do_GET(self):  # noqa: N802
        type(self).paths.append((self.path, self.headers.get("User-Agent")))
        status, body = type(self).reply
        data = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class FetchLatestTests(unittest.TestCase):
    def setUp(self):
        self.srv = HTTPServer(("127.0.0.1", 0), _GitHub)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        p = mock.patch.object(update_check, "API_BASE", f"http://127.0.0.1:{self.srv.server_port}")
        p.start()
        self.addCleanup(p.stop)
        _GitHub.paths = []

    def test_reads_tag_of_latest_release(self):
        _GitHub.reply = (200, {"tag_name": "v2.2.0", "name": "x"})
        self.assertEqual(update_check.fetch_latest(), "2.2.0")
        path, agent = _GitHub.paths[0]
        self.assertEqual(path, f"/repos/{update_check.REPO}/releases/latest")
        self.assertTrue(agent)  # GitHub API từ chối yêu cầu không có User-Agent

    def test_odd_reply_is_value_error(self):
        for reply in ((404, {"message": "Not Found"}), (200, {"tag_name": "nightly"}), (200, [])):
            _GitHub.reply = reply
            with self.assertRaises(ValueError):
                update_check.fetch_latest()


class CheckerTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nhactin-update-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.store = Store(os.path.join(self.dir, "nhactin.db"))
        self.addCleanup(self.store.close)
        st = self.store
        st.update_settings({"zalo_token": ZALO, "station_name": "Quầy 1"}, int(st.get_settings()["settings_version"]))
        r1 = st.add_recipient("chat-r1", "Nhóm Sale")
        st.add_page({"fb_page_id": "1001", "name": "A", "token": "x" * 30, "interval_min": 10}, [r1])
        st.add_page({"fb_page_id": "1002", "name": "B", "token": "y" * 30, "interval_min": 10}, [r1])
        self.sent, self.logs, self.calls = [], [], 0
        self.latest = "2.2.0"

        def notify(kind, ids, **kw):
            station = self.store.get_settings().get("station_name", "")
            return app_notices.send_grouped(self.store, lambda t, c, text: self.sent.append((c, text)),
                                            kind, ids, station, **kw)
        self.checker = update_check.UpdateChecker(st, self.log, "2.1.0", notify, fetch=self.fetch)

    def fetch(self):
        self.calls += 1
        if isinstance(self.latest, Exception):
            raise self.latest
        return self.latest

    def log(self, text, detail=None, page_id=None, level="info"):
        self.logs.append((level, text))

    def test_new_version_sends_one_grouped_message_once(self):
        self.checker.run(T0900)
        self.assertEqual(len(self.sent), 1)  # 2 page cùng 1 nơi nhận → 1 tin
        self.assertEqual(self.sent[0][0], "chat-r1")
        self.assertIn("🆕 CÓ BẢN MỚI 2.2.0", self.sent[0][1])
        self.assertIn("— Quầy 1", self.sent[0][1])
        s = self.store.get_settings()
        self.assertEqual((s["update_latest"], s["update_notified"], s["update_checked_day"]),
                         ("2.2.0", "2.2.0", "2026-12-19"))
        # cùng ngày: không hỏi lại GitHub
        self.checker.run(T0900 + timedelta(hours=3))
        self.assertEqual(self.calls, 1)
        # hôm sau, app mở lại (checker mới), vẫn bản đó: hỏi lại nhưng không báo lại
        again = update_check.UpdateChecker(self.store, self.log, "2.1.0", self.checker.notify, fetch=self.fetch)
        again.run(T0900 + timedelta(days=1))
        self.assertEqual((self.calls, len(self.sent)), (2, 1))
        # bản mới hơn nữa → báo tiếp
        self.latest = "2.3.0"
        again.run(T0900 + timedelta(days=2))
        self.assertEqual(len(self.sent), 2)
        self.assertIn("2.3.0", self.sent[1][1])

    def test_same_or_older_version_sends_nothing(self):
        for latest in ("2.1.0", "2.0.0"):
            self.latest = latest
            self.store.set_internal_setting("update_checked_day", "")
            self.checker.run(T0900)
        self.assertEqual(self.sent, [])
        self.assertIsNone(update_check.available(self.store.get_settings(), "2.1.0"))

    def test_switched_off_never_asks_github(self):
        self.store.update_settings({"check_updates": False}, int(self.store.get_settings()["settings_version"]))
        self.checker.run(T0900)
        self.assertEqual((self.calls, self.sent), (0, []))

    def test_app_notices_off_still_records_but_sends_no_zalo(self):
        self.store.update_settings({"notify_app_state": False}, int(self.store.get_settings()["settings_version"]))
        self.checker.run(T0900)
        self.assertEqual(self.sent, [])
        self.assertEqual(update_check.available(self.store.get_settings(), "2.1.0"), "2.2.0")

    def test_network_error_retries_after_an_hour_and_logs_once_a_day(self):
        self.latest = core.NetError("Lỗi mạng: offline")
        self.checker.run(T0900)
        self.checker.run(T0900 + timedelta(minutes=30))
        self.assertEqual(self.calls, 1)
        self.checker.run(T0900 + timedelta(minutes=61))
        self.assertEqual(self.calls, 2)
        self.assertEqual([t for _, t in self.logs], ["Chưa kiểm tra được bản mới, sẽ thử lại sau."])
        self.assertNotIn("update_checked_day", {k: v for k, v in self.store.get_settings().items() if v})
        self.latest = "2.2.0"
        self.checker.run(T0900 + timedelta(minutes=125))
        self.assertEqual(len(self.sent), 1)

    def test_runs_from_daily_jobs_and_errors_do_not_escape(self):
        jobs = app_jobs.Jobs(self.store, self.log, send=lambda *a: None, clock=lambda: T0900,
                             stats=mock.Mock(), updates=self.checker)
        jobs._daily()
        self.assertEqual(len(self.sent), 1)
        jobs.updates = mock.Mock(run=mock.Mock(side_effect=RuntimeError("boom")))
        jobs._daily()  # không ném lỗi ra ngoài
        self.assertIn(("warn", "Kiểm tra bản mới gặp lỗi."), self.logs)


if __name__ == "__main__":
    unittest.main()
