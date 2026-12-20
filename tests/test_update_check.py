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
                         "🆕 CÓ BẢN MỚI 2.2.0\n🔹 Đang dùng bản 2.1.0\n🔹 Xem thay đổi: Cài đặt → Bản mới\n— Quầy 1")
        self.assertNotIn("http", app_notices.new_version_message("2.1.0", "2.2.0", "Quầy 1"))
        self.assertNotIn("\n— ", app_notices.new_version_message("2.1.0", "2.2.0", " "))


# Ghi chú phát hành thật (khuôn đã kiểm chứng trên GitHub): xuống dòng \r\n, mục "### Thay đổi" rồi các mục khác.
REAL_BODY = ("Bản này thêm nhiều bot Zalo.\r\n\r\n### Thay đổi\r\n\r\nGọn hơn cho người quản lý nhiều chi nhánh.\r\n\r\n"
             "- **Nhiều bot Zalo.** Mỗi chi nhánh dùng một bot riêng, nơi nhận thuộc bot đã tìm ra nó.\r\n"
             "- **Nhắc tin qua đêm:** tin chưa đọc lúc tan ca được nhắc lại sáng hôm sau.\r\n"
             "  - dòng con thụt vào: bỏ qua\r\n"
             "- Sửa lỗi nhỏ khi đổi token.\r\n\r\n"
             "### Tải về\r\n\r\n- **NhacTinFanpage-v2.1.0-windows.zip** – giải nén rồi chạy.\r\n\r\n"
             "### Kiểm tra file tải về (SHA-256)\r\n\r\n- **abc** 123\r\n")
SHA = "ab" * 32


def release(tag, body="### Thay đổi\n\nTóm tắt.\n\n- **Mục.** chi tiết\n", draft=False, prerelease=False, assets=None):
    """Một mục của GET /repos/{repo}/releases, đúng các trường GitHub trả."""
    if assets is None:
        name = f"NhacTinFanpage-{tag}-windows.zip"
        base = f"https://github.com/{update_check.REPO}/releases/download/{tag}"
        assets = [{"name": "HUONG_DAN.html", "size": 10, "digest": "sha256:" + "cd" * 32,
                   "browser_download_url": f"{base}/HUONG_DAN.html"},
                  {"name": name, "size": 12345, "digest": "sha256:" + SHA.upper(),
                   "browser_download_url": f"{base}/{name}"}]
    return {"tag_name": tag, "draft": draft, "prerelease": prerelease, "body": body, "assets": assets,
            "html_url": f"https://github.com/{update_check.REPO}/releases/tag/{tag}"}


def releases_of(*versions):
    """Kết quả fetch_releases giả (mới → cũ)."""
    return [{"version": v, "url": f"https://github.com/{update_check.REPO}/releases/tag/v{v}",
             "notes": {"summary": f"Bản {v}", "items": [f"Mục {v}"]}, "asset": None} for v in versions]


class ParseChangesTests(unittest.TestCase):
    def test_reads_summary_and_bold_titles_of_the_changes_section_only(self):
        notes = update_check.parse_changes(REAL_BODY)
        self.assertEqual(notes["summary"], "Gọn hơn cho người quản lý nhiều chi nhánh.")
        self.assertEqual(notes["items"], ["Nhiều bot Zalo", "Nhắc tin qua đêm", "Sửa lỗi nhỏ khi đổi token."])

    def test_missing_section_gives_empty_notes(self):
        for body in ("", None, "### Tải về\r\n- **x** y", 42):
            self.assertEqual(update_check.parse_changes(body), {"summary": "", "items": []}, body)

    def test_bullet_without_bold_keeps_first_120_characters(self):
        long = "Chữ" * 60
        notes = update_check.parse_changes(f"## Thay đổi\n- {long}\n* ngắn\n")
        self.assertEqual(notes["summary"], "")
        self.assertEqual(len(notes["items"][0]), update_check.NOTE_ITEM_MAX + 1)
        self.assertTrue(notes["items"][0].endswith("…"))
        self.assertEqual(notes["items"][1], "ngắn")

    def test_decomposed_unicode_heading_still_found(self):
        import unicodedata
        body = unicodedata.normalize("NFD", "### Thay đổi\nTóm tắt\n- **A.** b")
        self.assertEqual(update_check.parse_changes(body), {"summary": "Tóm tắt", "items": ["A"]})


class _GitHub(BaseHTTPRequestHandler):
    reply = (200, [])
    paths = []

    def do_GET(self):  # noqa: N802
        type(self).paths.append((self.path, self.headers.get("User-Agent")))
        status, body = type(self).reply
        data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def start_fake_github(test):
    """Máy chủ GitHub giả cho một test; trỏ update_check.API_BASE vào đó (test không bao giờ gọi GitHub thật)."""
    srv = HTTPServer(("127.0.0.1", 0), _GitHub)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    test.addCleanup(srv.server_close)
    test.addCleanup(srv.shutdown)
    p = mock.patch.object(update_check, "API_BASE", f"http://127.0.0.1:{srv.server_port}")
    p.start()
    test.addCleanup(p.stop)
    _GitHub.paths = []
    return srv


class FetchReleasesTests(unittest.TestCase):
    def setUp(self):
        start_fake_github(self)

    def test_lists_stable_releases_newest_first_with_notes_and_zip_asset(self):
        _GitHub.reply = (200, [release("v2.1.0", body=REAL_BODY), release("v2.3.0"), release("v2.2.0")])
        out = update_check.fetch_releases()
        path, agent = _GitHub.paths[0]
        self.assertEqual(path, f"/repos/{update_check.REPO}/releases?per_page=30")
        self.assertTrue(agent)  # GitHub API từ chối yêu cầu không có User-Agent
        self.assertEqual([r["version"] for r in out], ["2.3.0", "2.2.0", "2.1.0"])
        self.assertEqual(out[2]["notes"]["items"][0], "Nhiều bot Zalo")
        self.assertEqual(out[0]["notes"], {"summary": "Tóm tắt.", "items": ["Mục"]})
        self.assertEqual(out[0]["url"], f"https://github.com/{update_check.REPO}/releases/tag/v2.3.0")
        self.assertEqual(out[0]["asset"], {
            "name": "NhacTinFanpage-v2.3.0-windows.zip", "size": 12345, "sha256": SHA,
            "url": f"https://github.com/{update_check.REPO}/releases/download/v2.3.0/NhacTinFanpage-v2.3.0-windows.zip"})

    def test_skips_drafts_prereleases_odd_tags_and_duplicates(self):
        _GitHub.reply = (200, [release("v9.0.0", draft=True), release("v8.0.0", prerelease=True),
                               release("v2.2.0-beta"), release("nightly"), {"tag_name": None}, "rác",
                               release("v2.2.0"), release("2.2.0")])
        self.assertEqual([r["version"] for r in update_check.fetch_releases()], ["2.2.0"])

    def test_zip_asset_needs_matching_name_github_url_size_and_sha256(self):
        good = release("v2.2.0")["assets"][1]
        bad_assets = [
            [],
            "rác",
            [dict(good, name="NhacTinFanpage-v2.1.0-windows.zip")],          # zip của bản khác
            [dict(good, browser_download_url="https://evil.example/x.zip")],  # không phải github.com
            [dict(good, browser_download_url="http://github.com/x.zip")],     # không https
            [dict(good, size=0)],
            [dict(good, size="12")],
            [dict(good, size=True)],
            [dict(good, digest="md5:abc")],
            [dict(good, digest="sha256:xyz")],
            [{k: v for k, v in good.items() if k != "digest"}],
        ]
        for assets in bad_assets:
            _GitHub.reply = (200, [release("v2.2.0", assets=assets)])
            self.assertIsNone(update_check.fetch_releases()[0]["asset"], assets)

    def test_odd_reply_is_value_error(self):
        for reply in ((404, {"message": "Not Found"}), (403, {"message": "API rate limit exceeded"}),
                      (200, {"tag_name": "v2.2.0"}), (200, []), (200, [release("v2.0.0", draft=True)]),
                      (200, b"not json")):
            _GitHub.reply = reply
            with self.assertRaises(ValueError, msg=reply):
                update_check.fetch_releases()

    def test_network_error_is_net_error(self):
        with mock.patch.object(core, "_http", side_effect=core.NetError("Lỗi mạng: offline")):
            with self.assertRaises(core.NetError):
                update_check.fetch_releases()


class CachedReleasesTests(unittest.TestCase):
    def test_only_newer_than_running_version_and_survives_bad_json(self):
        cached = json.dumps(releases_of("2.3.0", "2.2.0"))
        self.assertEqual([r["version"] for r in update_check.newer_releases({"update_releases": cached}, "2.2.0")],
                         ["2.3.0"])
        for bad in ("", "{", "[1, 2]", '{"a": 1}', '[{"version": "x"}]'):
            self.assertEqual(update_check.newer_releases({"update_releases": bad}, "2.0.0"), [], bad)
        self.assertEqual(update_check.newer_releases({}, "2.0.0"), [])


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
        self.extra = ()

        def notify(kind, ids, **kw):
            station = self.store.get_settings().get("station_name", "")
            return app_notices.send_grouped(self.store, lambda t, c, text: self.sent.append((c, text)),
                                            kind, ids, station, **kw)
        self.checker = update_check.UpdateChecker(st, self.log, "2.1.0", notify, fetch=self.fetch)

    def fetch(self):
        self.calls += 1
        if isinstance(self.latest, Exception):
            raise self.latest
        versions = {self.latest, "2.1.0", "2.0.0", *self.extra}
        return releases_of(*sorted(versions, key=update_check.parse_version, reverse=True))

    def cached(self):
        return [r["version"] for r in json.loads(self.store.get_settings().get("update_releases") or "[]")]

    def test_caches_every_newer_release_newest_first_capped(self):
        self.checker.run(T0900)
        self.assertEqual(self.cached(), ["2.2.0"])
        many = [f"2.{n}.0" for n in range(30, 1, -1)]
        checker = update_check.UpdateChecker(self.store, self.log, "2.1.0", self.checker.notify,
                                             fetch=lambda: releases_of(*many, "2.1.0"))
        checker.run(T0900 + timedelta(days=1))
        self.assertEqual(self.cached(), many[:update_check.MAX_RELEASES])
        self.assertEqual(self.store.get_settings()["update_latest"], "2.30.0")

    def test_check_now_ignores_daily_limit_and_returns_newer_releases(self):
        self.checker.run(T0900)
        self.latest, self.extra = "2.3.0", ("2.2.0",)
        out = self.checker.check_now(T0900 + timedelta(minutes=5))
        self.assertTrue(out["ok"])
        self.assertEqual((out["latest"], [r["version"] for r in out["newer"]]), ("2.3.0", ["2.3.0", "2.2.0"]))
        self.assertEqual(self.calls, 2)
        self.assertEqual(self.cached(), ["2.3.0", "2.2.0"])
        self.assertEqual(len(self.sent), 2)  # bản 2.3.0 chưa báo → báo một lần
        # đã kiểm tra hôm nay → việc nền hằng ngày không hỏi lại
        self.checker.run(T0900 + timedelta(hours=2))
        self.assertEqual(self.calls, 2)

    def test_check_now_when_up_to_date(self):
        self.latest = "2.1.0"
        out = self.checker.check_now(T0900)
        self.assertEqual((out["ok"], out["latest"], out["newer"]), (True, "2.1.0", []))
        self.assertEqual(self.sent, [])

    def test_check_now_throttles_presses_within_ten_seconds(self):
        self.assertTrue(self.checker.check_now(T0900)["ok"])
        busy = self.checker.check_now(T0900 + timedelta(seconds=update_check.CHECK_NOW_MIN_SECONDS - 1))
        self.assertEqual((busy["ok"], busy["code"]), (False, "busy"))
        self.assertTrue(busy["error"])
        self.assertEqual(self.calls, 1)
        self.assertTrue(self.checker.check_now(T0900 + timedelta(seconds=update_check.CHECK_NOW_MIN_SECONDS))["ok"])
        self.assertEqual(self.calls, 2)

    def test_check_now_errors_are_plain_messages_and_keep_cache(self):
        self.checker.run(T0900)
        for minute, (err, code) in enumerate(((core.NetError("Lỗi mạng: offline"), "net"), (ValueError("lạ"), "bad")), 1):
            self.latest = err
            out = self.checker.check_now(T0900 + timedelta(minutes=minute))
            self.assertEqual((out["ok"], out["code"]), (False, code))
            self.assertNotIn("offline", out["error"])
        self.assertEqual(self.cached(), ["2.2.0"])

    def test_check_now_works_when_switched_off_but_sends_no_zalo(self):
        self.store.update_settings({"check_updates": False}, int(self.store.get_settings()["settings_version"]))
        out = self.checker.check_now(T0900)
        self.assertEqual([r["version"] for r in out["newer"]], ["2.2.0"])
        self.assertEqual(self.sent, [])
        self.assertIsNone(update_check.available(self.store.get_settings(), "2.1.0"))  # dấu hiệu vẫn ẩn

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
                             updates=self.checker)
        jobs._daily()
        self.assertEqual(len(self.sent), 1)
        jobs.updates = mock.Mock(run=mock.Mock(side_effect=RuntimeError("boom")))
        jobs._daily()  # không ném lỗi ra ngoài
        self.assertIn(("warn", "Kiểm tra bản mới gặp lỗi."), self.logs)


if __name__ == "__main__":
    unittest.main()
