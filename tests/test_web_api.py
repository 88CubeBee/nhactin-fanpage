"""API JSON /api/*: phiên, khoá lạc quan (409), không bao giờ trả token, gọi Facebook/Zalo giả.

Module của lane khác (topic_jobs, topic_classifier) được thay bằng module giả trong
sys.modules cho từng test (mock.patch.dict) – web_api chỉ import chúng bên trong handler.
"""
import json
import os
import sys
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_servers  # noqa: E402

fake_servers.isolate_env()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import core  # noqa: E402
import self_update  # noqa: E402
import update_check  # noqa: E402
import test_web_server as tws  # noqa: E402
import web_api  # noqa: E402

TOK_GOOD = "GOOD" + "a" * 30
TOK_GOOD2 = "GOOD" + "c" * 30
TOK_OTHER = "x" * 30
ZALO_TOK = "z" * 25
BOT_SECRET = "s" * 30
BOT_TOK = "123456789:" + BOT_SECRET                 # fake getMe answers account_name only
BOT_DISPLAY_SECRET = "DISPLAY" + "d" * 20
BOT_DISPLAY_TOK = "987654321:" + BOT_DISPLAY_SECRET  # fake getMe also answers display_name
SECRETS = (TOK_GOOD, TOK_GOOD2, TOK_OTHER, ZALO_TOK, BOT_SECRET, BOT_DISPLAY_SECRET)
NO_BOT = {"set": False, "id_hint": "", "name": ""}

TOPICS_SUMMARY = {"periods": [{"start": "2026-12-14", "total": 5, "topics": [{"topic": "Giá", "count": 3}],
                               "khac": 1}], "note": "Facebook không cho đọc nội dung tin của page này"}
CSV_BYTES = "\ufefftopic,phrase\r\nGiá,bao nhiêu tiền\r\n".encode("utf-8")


class ApiCase(unittest.TestCase):
    def setUp(self):
        self.fake_srv, base = fake_servers.start_fake_server()
        self.addCleanup(self.fake_srv.server_close)
        self.addCleanup(self.fake_srv.shutdown)
        for name, value in (("GRAPH_BASE", base), ("ZALO_BASE", base)):
            p = mock.patch.object(core, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.topic_jobs = tws.make_fake_module(
            "topic_jobs", topics_summary=TOPICS_SUMMARY, export_csv=CSV_BYTES,
            import_csv={"added": 1, "skipped": 2, "errors": [3]})
        self.classifier = tws.make_fake_module(
            "topic_classifier", normalize_words=lambda text: text.lower().replace("hoà", "hòa").split())
        p = mock.patch.dict(sys.modules, {"topic_jobs": self.topic_jobs, "topic_classifier": self.classifier})
        p.start()
        self.addCleanup(p.stop)
        self.h = tws.WebHarness(banners=["Không chuyển được cài đặt cũ"])
        self.addCleanup(self.h.close)
        self.store = self.h.store

    def assertNoSecret(self, body):
        text = body if isinstance(body, str) else (
            body.decode("utf-8", "replace") if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False))
        for s in SECRETS:
            self.assertNotIn(s, text)

    def call(self, method, path, obj=None, **kw):
        status, headers, body = self.h.call(method, path, obj, **kw)
        self.assertNoSecret(body)
        return status, body

    def add_page(self, fb_page_id="1566", token=TOK_GOOD, name="Shop Mẫu", recipient_ids=()):
        return self.store.add_page({"fb_page_id": fb_page_id, "name": name, "token": token}, list(recipient_ids))

    def settings_version(self):
        return int(self.store.get_settings()["settings_version"])


class StateAndAuthTests(ApiCase):
    def test_state_requires_session(self):
        """S-44."""
        status, _, body = self.h.raw("GET", "/api/state")
        self.assertEqual((status, json.loads(body)["code"]), (401, "auth"))

    def test_state_shape_without_secrets(self):
        self.add_page()
        status, body = self.call("GET", "/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(body["app"]["version"], "2.0.0")
        self.assertEqual(body["app"]["station"], self.store.get_settings()["station_name"])
        self.assertEqual(body["app"]["banners"], ["Không chuyển được cài đặt cũ"])
        self.assertNotIn("ui_ok", body["app"])
        self.assertEqual(body["tray_state"], "ok")
        self.assertEqual(set(body["pages"][0]), {"id", "name", "enabled", "status", "status_text", "khach",
                                                  "luot", "next_run", "checked_at"})
        self.assertIsNone(body["app"]["update"])

    def test_state_shows_newer_version_until_switched_off(self):
        self.store.set_internal_setting("update_latest", "2.0.0")  # bằng bản đang chạy → không báo
        self.assertIsNone(self.call("GET", "/api/state")[1]["app"]["update"])
        self.store.set_internal_setting("update_latest", "2.1.0")
        rel = {"version": "2.1.0", "url": "https://github.com/88CubeBee/nhactin-fanpage/releases/tag/v2.1.0",
               "notes": {"summary": "Tóm tắt", "items": ["Nhiều bot Zalo"]}, "asset": None}
        old = dict(rel, version="2.0.0")   # bản đã lưu từ trước nhưng không còn mới hơn bản đang chạy
        self.store.set_internal_setting("update_releases", json.dumps([rel, old]))
        self.assertEqual(self.call("GET", "/api/state")[1]["app"]["update"],
                         {"version": "2.1.0", "url": "https://github.com/88CubeBee/nhactin-fanpage/releases/latest",
                          "releases": [rel]})
        self.assertTrue(self.call("GET", "/api/settings")[1]["check_updates"])
        status, body = self.call("PUT", "/api/settings", {"version": self.settings_version(), "check_updates": False})
        self.assertEqual((status, body["check_updates"]), (200, False))
        self.assertIsNone(self.call("GET", "/api/state")[1]["app"]["update"])

    def _checker(self, replies):
        """UpdateChecker thật, GitHub thay bằng hàm trả lần lượt `replies` (lỗi thì ném)."""
        def fetch():
            reply = replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return [{"version": v, "url": f"https://github.com/{update_check.REPO}/releases/tag/v{v}",
                     "notes": {"summary": f"Bản {v}", "items": []}, "asset": None} for v in reply]
        checker = update_check.UpdateChecker(self.store, self.h.log, "2.0.0", self.h.services.notify, fetch=fetch)
        self.h.jobs.updates = checker
        return checker

    def test_update_check_now_lists_newer_releases_and_shows_indicator(self):
        self._checker([["2.2.0", "2.1.0", "2.0.0"]])
        status, body = self.call("POST", "/api/update/check")
        self.assertEqual(status, 200)
        self.assertEqual((body["ok"], body["current"], body["latest"]), (True, "2.0.0", "2.2.0"))
        self.assertEqual([r["version"] for r in body["releases"]], ["2.2.0", "2.1.0"])
        self.assertEqual(body["update"]["version"], "2.2.0")
        self.assertEqual(self.call("GET", "/api/state")[1]["app"]["update"]["releases"], body["releases"])
        self.assertEqual(self.h.notified, [("newver", [])])  # bản mới chưa báo → một tin Zalo

    def test_update_check_now_up_to_date_throttled_and_errors(self):
        checker = self._checker([["2.0.0"], core.NetError("Lỗi mạng: offline"), ValueError("lạ")])
        status, body = self.call("POST", "/api/update/check")
        self.assertEqual((status, body["latest"], body["releases"], body["update"]), (200, "2.0.0", [], None))
        status, body = self.call("POST", "/api/update/check")         # bấm lại ngay
        self.assertEqual((status, body["code"]), (429, "busy"))
        checker._manual_at = None
        status, body = self.call("POST", "/api/update/check")
        self.assertEqual((status, body["code"], body["error"]), (502, "net", update_check.NET_TEXT))
        checker._manual_at = None
        status, body = self.call("POST", "/api/update/check")
        self.assertEqual((status, body["code"]), (502, "bad"))
        self.assertEqual(self.call("GET", "/api/update/check")[0], 405)

    def test_update_check_now_when_switched_off_hides_indicator_but_answers(self):
        self._checker([["2.1.0", "2.0.0"]])
        self.call("PUT", "/api/settings", {"version": self.settings_version(), "check_updates": False})
        status, body = self.call("POST", "/api/update/check")
        self.assertEqual(status, 200)
        self.assertEqual([r["version"] for r in body["releases"]], ["2.1.0"])
        self.assertIsNone(body["update"])
        self.assertEqual(self.h.notified, [])

    def test_update_check_without_checker_is_clear_error(self):
        status, body = self.call("POST", "/api/update/check")   # FakeJobs không có updates (như bản --smoke)
        self.assertEqual((status, body["code"]), (503, "no_update_check"))

    # ---- Tải và cài (chỉ khi người dùng bấm, chỉ bản exe)
    def _store_releases(self, *versions, asset=True):
        rels = [{"version": v, "url": f"https://github.com/{update_check.REPO}/releases/tag/v{v}",
                 "notes": {"summary": "", "items": []},
                 "asset": {"name": f"NhacTinFanpage-v{v}-windows.zip", "url": "https://github.com/x.zip",
                           "size": 10, "sha256": "a" * 64} if asset else None} for v in versions]
        self.store.set_internal_setting("update_latest", versions[0])
        self.store.set_internal_setting("update_releases", json.dumps(rels))
        return rels

    def _installer(self, frozen=True, **steps):
        exe_dir = self.h.dir
        calls = []
        defaults = {"download": lambda asset, d, v, progress=None: calls.append(("download", v)) or "x.part",
                    "install": lambda z, e: calls.append(("install", z)),
                    "launch": lambda e: calls.append(("launch", e)),
                    "rollback": lambda e: calls.append(("rollback", e)) or "restored"}
        defaults.update(steps)
        inst = self_update.Installer(self.h.log, frozen=frozen, exe_path=os.path.join(exe_dir, "NhacTinFanpage.exe"),
                                     spawn=lambda fn: fn(), launch_timeout=0, sleep=lambda s: None, **defaults)
        self.h.services.installer = inst
        return inst, calls

    def test_state_says_whether_install_is_supported(self):
        app = self.call("GET", "/api/state")[1]["app"]
        self.assertEqual((app["can_install"], app["install"]), (False, None))   # chạy từ mã nguồn
        self._installer()
        self.assertTrue(self.call("GET", "/api/state")[1]["app"]["can_install"])

    def test_install_failure_banner_shows_on_overview(self):
        # lỗi nặng sau khi đã thay file (không còn exe chạy được…) phải hiện mãi ở Tổng quan, không chỉ ở khối cài
        self.assertIs(self.h.services.installer.banners, self.h.services.banners)
        self.h.services.installer.banners.append(self_update.TEXTS["swap_broken"])
        self.assertIn(self_update.TEXTS["swap_broken"], self.call("GET", "/api/state")[1]["app"]["banners"])

    def test_install_refused_when_running_from_source(self):
        self._store_releases("2.1.0")
        status, body = self.call("POST", "/api/update/install", {"version": "2.1.0"})
        self.assertEqual((status, body["code"], body["error"]), (409, "not_frozen", self_update.TEXTS["not_frozen"]))

    def test_install_refused_without_asset_or_for_other_version_or_bad_body(self):
        _, calls = self._installer()
        status, body = self.call("POST", "/api/update/install", {"version": "2.1.0"})
        self.assertEqual((status, body["code"]), (409, "no_asset"))             # chưa có bản mới nào
        self._store_releases("2.1.0", asset=False)
        self.assertEqual(self.call("POST", "/api/update/install", {"version": "2.1.0"})[1]["code"], "no_asset")
        self._store_releases("2.2.0", "2.1.0")
        status, body = self.call("POST", "/api/update/install", {"version": "2.1.0"})
        self.assertEqual((status, body["code"]), (409, "release_changed"))
        for bad in ({}, {"version": 5}, {"version": "abc"}):
            self.assertEqual(self.call("POST", "/api/update/install", bad)[0], 400, bad)
        self.assertEqual(self.call("GET", "/api/update/install")[0], 405)
        self.assertEqual(calls, [])

    def test_install_refused_while_already_running(self):
        self._store_releases("2.1.0")
        gate = threading.Event()
        inst, _ = self._installer(download=lambda *a, **k: gate.wait(5) or "x.part")
        inst.spawn = lambda fn: threading.Thread(target=fn, daemon=True).start()
        self.addCleanup(gate.set)
        status, body = self.call("POST", "/api/update/install", {"version": "2.1.0"})
        self.assertEqual((status, body["install"]["state"]), (202, "downloading"))
        status, body = self.call("POST", "/api/update/install", {"version": "2.1.0"})
        self.assertEqual((status, body["code"]), (409, "busy"))
        self.assertEqual(self.call("GET", "/api/state")[1]["app"]["install"]["state"], "downloading")

    def test_install_runs_and_reports_progress_in_state(self):
        self._store_releases("2.1.0")
        _, calls = self._installer()
        status, body = self.call("POST", "/api/update/install", {"version": "2.1.0"})
        self.assertEqual(status, 202)
        self.assertEqual([c[0] for c in calls], ["download", "install", "launch", "rollback"])
        st = self.call("GET", "/api/state")[1]["app"]["install"]
        # launch_timeout=0 trong test: bản mới "không mở lên" → lỗi dễ hiểu, bản đang chạy vẫn chạy
        self.assertEqual((st["state"], st["version"], st["code"]), ("error", "2.1.0", "no_restart"))
        self.assertTrue(st["manual_url"].startswith("https://github.com/"))

    def test_install_works_even_when_daily_check_is_off(self):
        self._store_releases("2.1.0")
        self.call("PUT", "/api/settings", {"version": self.settings_version(), "check_updates": False})
        _, calls = self._installer()
        self.assertEqual(self.call("POST", "/api/update/install", {"version": "2.1.0"})[0], 202)
        self.assertEqual(calls[0], ("download", "2.1.0"))

    def test_cross_site_post_is_blocked(self):
        """S-40: trang lạ không gửi được X-Requested-With / Origin đúng."""
        self.h.login()
        status, _, _ = self.h.raw("POST", "/api/app/quit", b"", {"Cookie": self.h.cookie})
        self.assertEqual(status, 403)
        status, _, _ = self.h.raw("POST", "/api/app/quit", b"", {
            "Cookie": self.h.cookie, "X-Requested-With": "nhactin", "Origin": "http://evil.com"})
        self.assertEqual(status, 403)
        self.assertEqual(self.h.quits, [])

    def test_request_rules(self):
        status, body = self.call("POST", "/api/templates/preview", raw_body=b"x" * (1024 * 1024 + 1))
        self.assertEqual(status, 413)
        status, body = self.call("POST", "/api/templates/preview", raw_body=b"{not json")
        self.assertEqual((status, body["code"]), (400, "bad_json"))
        status, body = self.call("POST", "/api/templates/preview", raw_body=b"[1, 2]")
        self.assertEqual((status, body["code"]), (400, "bad_json"))
        status, body = self.call("GET", "/api/x")
        self.assertEqual(status, 404)
        self.assertIn("error", body)
        status, body = self.call("DELETE", "/api/state")
        self.assertEqual(status, 405)
        status, body = self.call("GET", "/api/pages/abc")
        self.assertEqual(status, 404)

    def test_quit(self):
        status, body = self.call("POST", "/api/app/quit")
        self.assertEqual((status, body), (200, {"ok": True}))
        self.assertEqual(self.h.quits, [True])


class SettingsTests(ApiCase):
    def test_get_settings_masks_token(self):
        """S-45."""
        self.store.update_settings({"zalo_token": ZALO_TOK, "start_monitoring_on_open": "1"}, 1)
        status, body = self.call("GET", "/api/settings")
        self.assertEqual(status, 200)
        self.assertEqual(body["zalo_token"], {"set": True, "hint": "…" + ZALO_TOK[-4:]})
        self.assertNotIn("start_monitoring_on_open", body)
        self.assertEqual(body["version"], 2)
        self.assertIs(body["notify_app_state"], True)
        self.assertIs(body["autostart_windows"], False)
        self.assertIn("tram", body["vars"])

    def test_put_stale_is_409(self):
        """S-29 (cài đặt chung)."""
        v = self.settings_version()
        status, _ = self.call("PUT", "/api/settings", {"version": v, "station_name": "Quầy 2"})
        self.assertEqual(status, 200)
        status, body = self.call("PUT", "/api/settings", {"version": v, "station_name": "Quầy 3"})
        self.assertEqual((status, body["code"]), (409, "stale"))
        self.assertEqual(body["error"], "Đã có thay đổi ở tab khác. Bấm Tải lại.")
        self.assertEqual(self.store.get_settings()["station_name"], "Quầy 2")

    def test_station_name_rules(self):
        """S-49."""
        status, body = self.call("PUT", "/api/settings", {"version": self.settings_version(),
                                                          "station_name": "  " + "A" * 200})
        self.assertEqual(body["station_name"], "A" * 40)
        status, body = self.call("PUT", "/api/settings", {"version": body["version"], "station_name": "   "})
        self.assertEqual(body["station_name"], core.pc_name())
        status, body = self.call("PUT", "/api/settings", {"version": body["version"], "station_name": "<script>"})
        self.assertEqual(body["station_name"], "<script>")

    def test_hidden_setting_ignored_and_autostart(self):
        self.store.update_settings({"start_monitoring_on_open": "1"}, 1)
        status, body = self.call("PUT", "/api/settings", {"version": self.settings_version(),
                                                          "start_monitoring_on_open": False,
                                                          "autostart_windows": True})
        self.assertEqual(status, 200)
        self.assertEqual(self.store.get_settings()["start_monitoring_on_open"], "1")
        self.assertEqual(self.store.get_settings()["autostart_windows"], "1")
        self.assertEqual(self.h.autostart, [True])
        status, body = self.call("PUT", "/api/settings", {"version": body["version"], "autostart_windows": True})
        self.assertEqual(self.h.autostart, [True])
        self.call("PUT", "/api/settings", {"version": body["version"], "autostart_windows": False})
        self.assertEqual(self.h.autostart, [True, False])

    def test_zalo_token_change_and_clear(self):
        status, body = self.call("PUT", "/api/settings", {"version": self.settings_version(),
                                                          "zalo_token": "  " + ZALO_TOK + "\n"})
        self.assertEqual(body["zalo_token"]["set"], True)
        self.assertEqual(self.store.get_settings()["zalo_token"], ZALO_TOK)
        status, body = self.call("PUT", "/api/settings", {"version": body["version"], "zalo_token": ""})
        self.assertEqual(body["zalo_token"], {"set": False, "hint": ""})

    def test_zalo_token_change_reloads_all_pages(self):
        status, body = self.call("PUT", "/api/settings", {"version": self.settings_version(), "station_name": "Q2"})
        self.assertNotIn(("reload_all",), self.h.runner.calls)
        status, body = self.call("PUT", "/api/settings", {"version": body["version"], "zalo_token": ZALO_TOK})
        self.assertEqual(self.h.runner.calls.count(("reload_all",)), 1)
        self.call("PUT", "/api/settings", {"version": body["version"], "zalo_token": ZALO_TOK})  # không đổi
        self.assertEqual(self.h.runner.calls.count(("reload_all",)), 1)

    def test_bad_input(self):
        v = self.settings_version()
        for bad in ({"station_name": "A"}, {"version": v, "notify_app_state": "yes"},
                    {"version": v, "tpl_remind": 5}, {"version": v, "tpl_remind": "x" * 5001},
                    {"version": "x"}):
            status, body = self.call("PUT", "/api/settings", bad)
            self.assertEqual(status, 400, bad)
            self.assertTrue(body["error"])


class PageTests(ApiCase):
    def test_check_token_good(self):
        """S-46: token có dấu cách/xuống dòng."""
        for token in (" GOOD\n", f'"{TOK_GOOD}"'):
            status, body = self.call("POST", "/api/pages/check-token", {"token": token})
            self.assertEqual(status, 200)
            self.assertEqual((body["name"], body["fb_page_id"]), ("Shop Mẫu", "1566"))
            self.assertEqual(set(body), {"fb_page_id", "name", "can_read_inbox", "problems"})
            self.assertIs(body["can_read_inbox"], True)
            self.assertEqual(body["problems"], [])
        self.assertEqual(self.store.list_pages(), [])

    def test_check_token_bad(self):
        status, body = self.call("POST", "/api/pages/check-token", {"token": "BADTOKEN" + "q" * 20})
        self.assertEqual(status, 200)
        self.assertEqual(body["fb_page_id"], "")
        self.assertTrue(body["problems"])
        self.assertIn("Token", body["problems"][0])
        self.assertNotIn("BADTOKEN", json.dumps(body))
        status, body = self.call("POST", "/api/pages/check-token", {"token": "  "})
        self.assertEqual(status, 400)

    def test_check_token_names_missing_permission_and_logs_facebook_reason(self):
        token = "NOINBOX" + "d" * 25
        status, body = self.call("POST", "/api/pages/check-token", {"token": token})
        self.assertEqual(status, 200)
        self.assertEqual(body["fb_page_id"], "1566")
        self.assertIs(body["can_read_inbox"], False)
        self.assertTrue(any("pages_messaging" in p for p in body["problems"]), body["problems"])
        # Câu gốc của Facebook vào Nhật ký (để quản lý xem), không bao giờ kèm token.
        details = [d for _, d in self.h.log.calls if d and "pages_messaging" in d]
        self.assertTrue(details, self.h.log.dump())
        self.assertNotIn(token, self.h.log.dump())

    def test_check_token_user_token_says_use_page_token(self):
        token = "USERTOKEN" + "e" * 25
        status, body = self.call("POST", "/api/pages/check-token", {"token": token})
        self.assertEqual(status, 200)
        self.assertTrue(any("Page Token" in p for p in body["problems"]), body["problems"])
        self.assertNotIn(token, self.h.log.dump())

    def test_check_token_existing_page_is_a_problem(self):
        self.add_page()
        status, body = self.call("POST", "/api/pages/check-token", {"token": TOK_GOOD2})
        self.assertIn("Page này đã có trong danh sách", body["problems"])

    def test_add_page_twice(self):
        """S-47."""
        rid = self.store.add_recipient("chat-000001", "Sale")
        status, body = self.call("POST", "/api/pages", {"token": TOK_GOOD, "recipient_ids": [rid]})
        self.assertEqual(status, 200)
        pid = body["id"]
        self.assertEqual(body["name"], "Shop Mẫu")
        self.assertEqual(body["token"], {"set": True, "hint": "…" + TOK_GOOD[-4:]})
        self.assertEqual(body["recipient_ids"], [rid])
        self.assertIs(body["topics_enabled"], True)   # page mới thêm: "Khách hay hỏi gì" bật sẵn
        self.assertIn(("reload_page", pid), self.h.runner.calls)
        self.assertEqual(self.store.get_page(pid)["token"], TOK_GOOD)
        status, body = self.call("POST", "/api/pages", {"token": TOK_GOOD2})
        self.assertEqual((status, body["code"]), (409, "exists"))
        self.assertEqual(body["error"], "Page này đã có trong danh sách")

    def test_add_page_bad_token(self):
        status, body = self.call("POST", "/api/pages", {"token": "BADTOKEN" + "q" * 20})
        self.assertEqual((status, body["code"]), (400, "bad_token"))
        status, body = self.call("POST", "/api/pages", {"token": TOK_GOOD, "recipient_ids": [999]})
        self.assertEqual(status, 400)
        self.assertEqual(self.store.list_pages(), [])

    def test_get_put_page(self):
        pid = self.add_page()
        status, body = self.call("GET", f"/api/pages/{pid}")
        self.assertEqual(status, 200)
        v = body["version"]
        status, body = self.call("PUT", f"/api/pages/{pid}", {"version": v, "interval_min": 5, "tpl_mode": "custom",
                                                             "tpl_remind": "{page} {khach}", "work_start": "07:30",
                                                             "work_hours_only": False, "name": "Hack"})
        self.assertEqual(status, 200)
        self.assertEqual((body["interval_min"], body["tpl_mode"], body["work_start"]), (5, "custom", "07:30"))
        self.assertEqual(body["name"], "Shop Mẫu")
        self.assertIn(("reload_page", pid), self.h.runner.calls)
        status, body = self.call("PUT", f"/api/pages/{pid}", {"version": v, "work_end": "20:00"})
        self.assertEqual((status, body["code"]), (409, "stale"))
        self.assertEqual(self.store.get_page(pid)["work_end"], "18:00")
        self.assertEqual(self.call("GET", "/api/pages/999")[0], 404)

    def test_put_page_validation(self):
        pid = self.add_page()
        v = self.store.get_page(pid)["version"]
        for bad in ({"interval_min": 0}, {"interval_min": "5"}, {"gop_phut": 500}, {"work_start": "25:00"},
                    {"tpl_mode": "x"}, {"notify_when_cleared": 1}, {"recipient_ids": ["a"]},
                    {"recipient_ids": [999]}, {"token": ""}):
            status, body = self.call("PUT", f"/api/pages/{pid}", dict(bad, version=v))
            self.assertEqual(status, 400, bad)
        self.assertEqual(self.store.get_page(pid)["version"], v)

    def test_token_of_other_page_rejected(self):
        """S-75."""
        pid = self.add_page(fb_page_id="2000", token=TOK_OTHER, name="Page khác")
        v = self.store.get_page(pid)["version"]
        status, body = self.call("PUT", f"/api/pages/{pid}", {"version": v, "token": TOK_GOOD})
        self.assertEqual((status, body["code"], body["error"]), (400, "token_other_page", "Token này thuộc page khác"))
        self.assertEqual(self.store.get_page(pid)["token"], TOK_OTHER)

    def test_token_change_same_page(self):
        pid = self.add_page()
        v = self.store.get_page(pid)["version"]
        status, body = self.call("PUT", f"/api/pages/{pid}", {"version": v, "token": " " + TOK_GOOD2 + "\n"})
        self.assertEqual(status, 200)
        self.assertEqual(body["token"]["hint"], "…" + TOK_GOOD2[-4:])
        self.assertEqual(self.store.get_page(pid)["token"], TOK_GOOD2)

    def test_recipients_of_page(self):
        r1 = self.store.add_recipient("chat-000001", "A")
        r2 = self.store.add_recipient("chat-000002", "B")
        pid = self.add_page(recipient_ids=[r1])
        v = self.store.get_page(pid)["version"]
        status, body = self.call("PUT", f"/api/pages/{pid}", {"version": v, "recipient_ids": [r2, r1]})
        self.assertEqual(sorted(body["recipient_ids"]), [r1, r2])

    def test_enabled_is_idempotent(self):
        """S-30."""
        pid = self.add_page()
        a = self.call("POST", f"/api/pages/{pid}/enabled", {"enabled": False})
        b = self.call("POST", f"/api/pages/{pid}/enabled", {"enabled": False})
        self.assertEqual(a[0], 200)
        self.assertEqual(a[1]["enabled"], b[1]["enabled"])
        self.assertIs(a[1]["enabled"], False)
        self.assertEqual(self.h.runner.calls.count(("set_enabled", pid, False)), 2)
        self.assertEqual(self.h.notified, [("off", [pid])])
        self.call("POST", f"/api/pages/{pid}/enabled", {"enabled": True})
        self.call("POST", f"/api/pages/{pid}/enabled", {"enabled": True})
        self.assertEqual(self.h.notified, [("off", [pid]), ("on", [pid])])
        self.assertEqual(self.call("POST", f"/api/pages/{pid}/enabled", {"enabled": "yes"})[0], 400)
        self.assertEqual(self.call("POST", "/api/pages/999/enabled", {"enabled": True})[0], 404)

    def test_enabled_page_that_cannot_run_gets_no_start_notice(self):
        pid = self.add_page()
        self.call("POST", f"/api/pages/{pid}/enabled", {"enabled": False})
        self.h.runner.cannot_start = "Chưa nhập Token bot Zalo."
        status, body = self.call("POST", f"/api/pages/{pid}/enabled", {"enabled": True})
        self.assertEqual(status, 200)
        self.assertIs(body["enabled"], True)
        self.assertIs(body["running"], False)
        self.assertEqual(body["status_text"], "Chưa nhập Token bot Zalo.")
        self.assertEqual(self.h.notified, [("off", [pid])])  # không có tin BẮT ĐẦU giả
        self.h.runner.cannot_start = ""
        status, body = self.call("POST", f"/api/pages/{pid}/enabled", {"enabled": True})
        self.assertIs(body["running"], True)
        self.assertEqual(self.h.notified, [("off", [pid]), ("on", [pid])])

    def test_enabled_answers_before_the_notice_is_sent(self):
        """The switch must not wait for a slow Zalo send; one notice per real change, in order."""
        default_bg = web_api.Services(
            store=None, runner=None, jobs=None, zalo_listener=None, log=None, auth=None, version="", open_url=None,
            notify=None, set_autostart=None, request_quit=None, banners=[]).background
        release, sent, done = threading.Event(), [], threading.Event()

        def slow_notify(kind, page_ids, **kw):
            release.wait(5)
            sent.append((kind, list(page_ids), threading.current_thread().name))
            if len(sent) == 2:
                done.set()
            return []
        self.h.services.notify, self.h.services.background = slow_notify, default_bg
        pid = self.add_page()
        started = time.monotonic()
        self.assertEqual(self.call("POST", f"/api/pages/{pid}/enabled", {"enabled": False})[0], 200)
        self.assertEqual(self.call("POST", f"/api/pages/{pid}/enabled", {"enabled": False})[0], 200)
        self.assertEqual(self.call("POST", f"/api/pages/{pid}/enabled", {"enabled": True})[0], 200)
        self.assertLess(time.monotonic() - started, 4)  # did not wait for release (5 s)
        self.assertEqual(sent, [])
        release.set()
        self.assertTrue(done.wait(5))
        self.assertEqual([s[:2] for s in sent], [("off", [pid]), ("on", [pid])])
        self.assertTrue(all(s[2] != threading.current_thread().name for s in sent))

    def test_delete_page(self):
        pid = self.add_page()
        status, body = self.call("DELETE", f"/api/pages/{pid}")
        self.assertEqual((status, body), (200, {"ok": True}))
        self.assertIsNone(self.store.get_page(pid))
        self.assertIn(("reload_page", pid), self.h.runner.calls)
        self.assertEqual(self.call("DELETE", f"/api/pages/{pid}")[0], 404)

    def test_check_now_and_topics_run(self):
        pid = self.add_page()
        self.assertEqual(self.call("POST", f"/api/pages/{pid}/check-now"), (200, {"queued": True}))
        self.assertIn(("check_now", pid), self.h.runner.calls)
        self.assertEqual(self.call("POST", f"/api/pages/{pid}/topics/run"), (200, {"queued": True}))
        self.assertIn(("run_topics_now", pid), self.h.jobs.calls)
        self.assertEqual(self.call("GET", f"/api/pages/{pid}/stats")[0], 404)  # "Khách mới" đã bỏ


class RecipientTests(ApiCase):
    def test_list_add_rename_delete(self):
        status, body = self.call("POST", "/api/recipients", {"chat_id": " chat-000001 ", "label": "Sale",
                                                             "is_group": True})
        self.assertEqual(status, 200)
        rid = body[0]["id"]
        self.assertEqual((body[0]["chat_id"], body[0]["is_group"], body[0]["pages"]), ("chat-000001", True, []))
        status, body = self.call("POST", "/api/recipients", {"chat_id": "chat-000001", "label": "x"})
        self.assertEqual((status, body["code"]), (409, "exists"))
        pid = self.add_page(recipient_ids=[rid])
        status, body = self.call("GET", "/api/recipients")
        self.assertEqual(body[0]["pages"], [{"id": pid, "name": "Shop Mẫu", "enabled": True,
                                             "notify_when_cleared": True, "topics_enabled": False}])
        v = body[0]["version"]
        status, body = self.call("PUT", f"/api/recipients/{rid}", {"version": v, "label": "Nhóm Sale"})
        self.assertEqual((status, body["label"]), (200, "Nhóm Sale"))
        status, body = self.call("PUT", f"/api/recipients/{rid}", {"version": v, "label": "Tab 2"})
        self.assertEqual((status, body["code"]), (409, "stale"))
        self.assertEqual(self.call("PUT", "/api/recipients/999", {"version": 1, "label": "x"})[0], 404)
        status, body = self.call("DELETE", f"/api/recipients/{rid}")
        self.assertEqual(status, 200)
        self.assertEqual(self.store.list_recipients(), [])
        self.assertIn(("reload_page", pid), self.h.runner.calls)

    def test_send_test_message(self):
        rid = self.store.add_recipient("chat-000001", "Sale")
        status, body = self.call("POST", f"/api/recipients/{rid}/test")
        self.assertEqual(body["ok"], False)
        self.assertTrue(body["error"])
        self.store.update_settings({"zalo_token": ZALO_TOK}, 1)
        status, body = self.call("POST", f"/api/recipients/{rid}/test")
        self.assertEqual((status, body), (200, {"ok": True}))
        path, data = fake_servers.Handler.posts[-1]
        self.assertTrue(path.endswith("/sendMessage"))
        self.assertEqual(data["chat_id"], "chat-000001")
        self.store.update_settings({"zalo_token": "BAD"}, 2)
        status, body = self.call("POST", f"/api/recipients/{rid}/test")
        self.assertEqual(body["ok"], False)
        self.assertIn("Zalo", body["error"])

    def test_zalo_listen(self):
        status, body = self.call("POST", "/api/zalo/listen")
        self.assertEqual(status, 400)
        self.store.update_settings({"zalo_token": ZALO_TOK}, 1)
        status, body = self.call("POST", "/api/zalo/listen")
        self.assertEqual(status, 200)
        self.assertIs(body["listening"], True)
        status, body = self.call("GET", "/api/zalo/listen")
        self.assertEqual(body["found"], [])


class TemplateTopicLogTests(ApiCase):
    def test_preview(self):
        status, body = self.call("POST", "/api/templates/preview", {"tpl": "{page} {tram} {abc}"})
        self.assertEqual(status, 200)
        self.assertEqual(body["unknown_vars"], ["abc"])
        self.assertIn("Quầy 1", body["text"])
        self.assertIn("{abc}", body["text"])
        status, body = self.call("POST", "/api/templates/preview", {"tpl": "", "key": "tpl_cleared"})
        self.assertIn("Đã đọc hết", body["text"])
        self.assertEqual(self.call("POST", "/api/templates/preview", {"tpl": 5})[0], 400)

    def test_topics_summary_passthrough(self):
        pid = self.add_page()
        status, body = self.call("GET", f"/api/pages/{pid}/topics?kind=week")
        self.assertEqual((status, body), (200, TOPICS_SUMMARY))
        fname, args, _ = self.topic_jobs.calls[-1]
        self.assertEqual((fname, args[0], args[1], args[2]), ("topics_summary", self.store, pid, "week"))
        self.assertEqual(self.call("GET", f"/api/pages/{pid}/topics?kind=year")[0], 400)

    def test_assign_term(self):
        """S-63."""
        pid = self.add_page()
        self.store.bump_unclassified(pid, ["bãi đỗ", "ô tô"], "2026-12-15")
        status, body = self.call("POST", "/api/topics/assign", {"term": "bãi đỗ", "topic": "Địa chỉ gửi xe"})
        self.assertEqual(status, 200)
        self.assertIn("bãi đỗ", self.store.topic_dictionary()["Địa chỉ gửi xe"])
        self.assertNotIn("bãi đỗ", [u["term"] for u in self.store.unclassified()])
        self.assertIn({"topic": "Địa chỉ gửi xe", "phrases": ["bãi đỗ"]}, body["topics"])
        status, body = self.call("GET", f"/api/topics/unclassified?page_id={pid}&limit=10")
        self.assertEqual([u["term"] for u in body], ["ô tô"])

    def test_keywords_add_remove_ignore(self):
        status, body = self.call("POST", "/api/topics/keywords", {"topic": "Khẩu vị", "phrase": " Hoà  Vị "})
        self.assertEqual(body["topics"], [{"topic": "Khẩu vị", "phrases": ["hòa vị"]}])
        status, body = self.call("DELETE", "/api/topics/keywords", {"topic": "Khẩu vị", "phrase": "hòa vị"})
        self.assertEqual(body["topics"], [])
        self.assertEqual(self.call("POST", "/api/topics/keywords", {"topic": "", "phrase": "x"})[0], 400)
        pid = self.add_page()
        self.store.bump_unclassified(pid, ["ô tô"], "2026-12-15")
        self.assertEqual(self.call("POST", "/api/topics/ignore", {"phrase": "ô tô"}), (200, {"ok": True}))
        self.assertEqual(self.store.unclassified(), [])

    def test_unaccented_twin_is_hidden_refused_and_removed_with_its_accented_phrase(self):
        # "khau phan" thừa: bộ lọc đã khớp khách gõ không dấu với "khẩu phần"
        for phrase in ("khẩu phần", "khau phan", "gia"):
            self.store.add_keyword("Combo", phrase)
        self.store.add_keyword("Giá", "giá")
        status, body = self.call("GET", "/api/topics/keywords")
        self.assertIn({"topic": "Combo", "phrases": ["khẩu phần", "gia"]}, body["topics"])
        status, body = self.call("POST", "/api/topics/keywords", {"topic": "Combo", "phrase": "Khau  Phan"})
        self.assertEqual(status, 400)
        self.assertIn("đã có “khẩu phần”", body["error"])
        status, body = self.call("DELETE", "/api/topics/keywords", {"topic": "Combo", "phrase": "khẩu phần"})
        self.assertEqual(self.store.topic_dictionary()["Combo"], ["gia"])

    def test_keywords_without_classifier_module(self):
        with mock.patch.dict(sys.modules, {"topic_classifier": None}):
            status, body = self.call("POST", "/api/topics/keywords", {"topic": "Giá", "phrase": "Bao Nhiêu Tiền"})
        self.assertEqual(body["topics"], [{"topic": "Giá", "phrases": ["bao nhiêu tiền"]}])

    def test_export_import_csv(self):
        status, headers, body = self.h.call("GET", "/api/topics/export.csv")
        self.assertEqual(status, 200)
        self.assertEqual(headers["content-type"], "text/csv; charset=utf-8")
        self.assertEqual(headers["content-disposition"], 'attachment; filename="tu-khoa.csv"')
        self.assertEqual(body, CSV_BYTES)
        self.assertEqual(self.topic_jobs.calls[-1][1][1], "keywords")
        self.assertEqual(self.call("GET", "/api/topics/export.csv?what=bad")[0], 400)
        status, body = self.call("POST", "/api/topics/import", raw_body=CSV_BYTES, headers={"Content-Type": "text/csv"})
        self.assertEqual((status, body), (200, {"added": 1, "skipped": 2, "errors": [3]}))
        self.assertEqual(self.topic_jobs.calls[-1][1][1], CSV_BYTES)

    def test_log(self):
        pid = self.add_page()
        self.h.log("Dòng chung")
        self.h.log("Dòng của page", page_id=pid)
        status, body = self.call("GET", "/api/log")
        self.assertEqual([r["text"] for r in body][-2:], ["Dòng chung", "Dòng của page"])
        last = body[-1]["id"]
        status, body = self.call("GET", f"/api/log?page_id={pid}")
        self.assertEqual([r["text"] for r in body], ["Dòng của page"])
        self.assertEqual(self.call("GET", f"/api/log?after={last}")[1], [])
        self.assertEqual(self.call("GET", "/api/log?after=x")[0], 400)


class ZaloBotTests(ApiCase):
    def getme_calls(self):
        return [p for p, _ in fake_servers.Handler.posts if p.endswith("/getMe")]

    def test_settings_show_bot_identity_without_secret(self):
        status, body = self.call("GET", "/api/settings")
        self.assertEqual(body["zalo_bot"], NO_BOT)
        status, body = self.call("PUT", "/api/settings", {"version": self.settings_version(), "zalo_token": BOT_TOK})
        self.assertEqual(status, 200)
        self.assertEqual(body["zalo_bot"], {"set": True, "id_hint": "…6789", "name": "bot.ShopMau"})
        self.assertEqual(self.store.get_settings()["zalo_bot_name"], "bot.ShopMau")
        self.assertEqual(len(self.getme_calls()), 1)
        self.assertEqual(self.call("GET", "/api/settings")[1]["zalo_bot"]["name"], "bot.ShopMau")
        # same token again: no new getMe call
        status, body = self.call("PUT", "/api/settings", {"version": body["version"], "zalo_token": BOT_TOK})
        self.assertEqual(len(self.getme_calls()), 1)
        status, body = self.call("PUT", "/api/settings", {"version": body["version"], "zalo_token": ""})
        self.assertEqual(body["zalo_bot"], NO_BOT)
        self.assertEqual(self.store.get_settings()["zalo_bot_name"], "")

    def test_bad_bot_token_saves_and_clears_old_name(self):
        status, body = self.call("PUT", "/api/settings", {"version": self.settings_version(), "zalo_token": BOT_TOK})
        self.assertEqual(body["zalo_bot"]["name"], "bot.ShopMau")
        status, body = self.call("PUT", "/api/settings", {"version": body["version"], "zalo_token": "BAD"})
        self.assertEqual(status, 200)
        self.assertEqual(self.store.get_settings()["zalo_token"], "BAD")
        self.assertEqual(body["zalo_bot"], {"set": True, "id_hint": "", "name": ""})

    def test_id_hint_only_from_numeric_prefix(self):
        for token, hint in ((BOT_TOK, "…6789"), ("42:" + BOT_SECRET, "…42"), (ZALO_TOK, ""),
                            ("abc1234:" + BOT_SECRET, ""), (":" + BOT_SECRET, ""), ("١٢٣٤٥:" + BOT_SECRET, "")):
            out = web_api.public_settings({"zalo_token": token, "zalo_bot_name": "Bot"})
            self.assertEqual(out["zalo_bot"], {"set": True, "id_hint": hint, "name": "Bot"}, token)
            self.assertNotIn(BOT_SECRET, json.dumps(out, ensure_ascii=False))
        self.assertEqual(web_api.public_settings({"zalo_bot_name": "Old"})["zalo_bot"], NO_BOT)

    def test_check_route(self):
        status, body = self.call("POST", "/api/zalo/check")
        self.assertEqual((status, body), (200, {"ok": False, "name": "", "id_hint": "",
                                                "error": web_api.NO_ZALO_TOKEN}))
        self.store.update_settings({"zalo_token": BOT_DISPLAY_TOK}, 1)
        status, body = self.call("POST", "/api/zalo/check")
        self.assertEqual((status, body), (200, {"ok": True, "name": "Bot Shop Mẫu", "id_hint": "…4321"}))
        self.assertEqual(self.store.get_settings()["zalo_bot_name"], "Bot Shop Mẫu")
        self.assertEqual(self.store.get_settings()["settings_version"], "2")  # internal write: tabs never go stale
        self.store.update_settings({"zalo_token": "BAD"}, 2)
        status, body = self.call("POST", "/api/zalo/check")
        self.assertEqual(status, 200)
        self.assertIs(body["ok"], False)
        self.assertEqual((body["name"], body["id_hint"]), ("", ""))
        self.assertIn("Token bot Zalo", body["error"])
        self.assertEqual(self.store.get_settings()["zalo_bot_name"], "Bot Shop Mẫu")  # a failed check keeps the cache

    def test_check_route_needs_write_headers(self):
        self.h.login()
        status, _, _ = self.h.raw("POST", "/api/zalo/check", b"", {"Cookie": self.h.cookie})
        self.assertEqual(status, 403)
        self.assertEqual(self.getme_calls(), [])
        self.assertEqual(self.call("GET", "/api/zalo/check")[0], 405)

    def test_get_me_parsing(self):
        self.assertEqual(core.zalo_get_me(BOT_TOK), {"id": "1459232241454765289", "name": "bot.ShopMau"})
        self.assertEqual(core.zalo_get_me(BOT_DISPLAY_TOK)["name"], "Bot Shop Mẫu")
        self.assertEqual(core.zalo_get_me("555:ODD" + "o" * 20), {"id": "", "name": ""})
        with self.assertRaises(core.ZaloError) as ctx:
            core.zalo_get_me("BAD")
        self.assertNotIn("BAD/", str(ctx.exception))


class SampleMessageTests(ApiCase):
    def setUp(self):
        super().setUp()
        self.station = "Quầy 7"
        self.store.update_settings({"station_name": self.station}, self.settings_version())

    def test_preview_with_page(self):
        pid = self.add_page(name="Quán Hai")
        status, body = self.call("POST", "/api/templates/preview", {"tpl": "{page}|{tram}|{may}|{khach}",
                                                                     "page_id": pid})
        self.assertEqual(status, 200)
        self.assertEqual(body["text"], f"Quán Hai|{self.station}|{core.pc_name()}|2")
        status, body = self.call("POST", "/api/templates/preview", {"tpl": "", "key": "tpl_remind", "page_id": pid})
        self.assertIn("Quán Hai", body["text"])
        status, body = self.call("POST", "/api/templates/preview", {"tpl": "{page}|{tram}"})
        self.assertEqual(body["text"], "Shop ABC|Quầy 1")  # no page_id: old sample behaviour
        status, body = self.call("POST", "/api/templates/preview", {"tpl": "{page}", "page_id": 999})
        self.assertEqual((status, body["code"]), (404, "not_found"))
        for bad in ("1", True, 1.5):
            self.assertEqual(self.call("POST", "/api/templates/preview", {"tpl": "x", "page_id": bad})[0], 400, bad)
        self.assertEqual(self.call("POST", "/api/templates/preview", {"tpl": "{page}", "page_id": None})[1]["text"],
                         "Shop ABC")

    def test_samples_without_pages(self):
        status, body = self.call("GET", "/api/messages/samples")
        self.assertEqual(status, 200)
        self.assertEqual(set(body), {"on", "off", "exit", "update", "newver", "error", "rate_limited"})
        for key in ("on", "off", "exit"):
            self.assertIn("Shop ABC", body[key])
            self.assertIn(f"— {self.station}", body[key])
        self.assertIn("1.0.1 → 2.0.0", body["update"])
        self.assertIn("🆕 CÓ BẢN MỚI 2.1.0", body["newver"])
        self.assertIn(f"— {self.station}", body["newver"])
        self.assertIn("Shop ABC", body["error"])
        self.assertIn("Token Facebook không còn dùng được", body["error"])
        self.assertIn("30 phút", body["rate_limited"])

    def test_samples_use_enabled_pages_then_all(self):
        a = self.add_page(name="Shop A")
        b = self.add_page(fb_page_id="2002", token=TOK_GOOD2, name="Shop B")
        self.store.set_page_enabled(b, False)
        body = self.call("GET", "/api/messages/samples")[1]
        self.assertIn("Shop A (mỗi 10 phút)", body["on"])
        self.assertNotIn("Shop B", body["on"])
        self.store.set_page_enabled(a, False)
        body = self.call("GET", "/api/messages/samples")[1]
        self.assertIn("Shop A", body["off"])
        self.assertIn("Shop B", body["off"])
        self.assertNotIn("report", body)

    def test_samples_for_one_page_include_report(self):
        pid = self.add_page(name="Shop A")
        self.add_page(fb_page_id="2002", token=TOK_GOOD2, name="Shop B")
        self.topic_jobs.weekly_report_text = lambda store, page, week: f"📊 {page['name']} | {week}"
        status, body = self.call("GET", f"/api/messages/samples?page_id={pid}")
        self.assertEqual(status, 200)
        self.assertEqual(set(body), {"on", "off", "exit", "update", "newver", "error", "rate_limited", "report"})
        self.assertNotIn("Shop B", body["on"])
        today = web_api._today()
        last_monday = today - web_api.timedelta(days=today.weekday() + 7)
        self.assertEqual(body["report"], f"📊 Shop A | {last_monday.isoformat()}")
        self.assertEqual(self.call("GET", "/api/messages/samples?page_id=999")[0], 404)
        self.assertEqual(self.call("GET", "/api/messages/samples?page_id=x")[0], 400)
        self.assertEqual(self.call("POST", "/api/messages/samples")[0], 405)


class SerializerTests(unittest.TestCase):
    def test_public_page_and_settings(self):
        page = {"id": 1, "fb_page_id": "1566", "name": "A", "token": TOK_GOOD, "enabled": True, "version": 3,
                "secret_new_column": "s"}
        out = web_api.public_page(page)
        self.assertEqual(out["token"], {"set": True, "hint": "…" + TOK_GOOD[-4:]})
        self.assertNotIn("secret_new_column", out)
        self.assertEqual(web_api.public_page(dict(page, token=""))["token"], {"set": False, "hint": ""})
        s = web_api.public_settings({"zalo_token": ZALO_TOK, "start_monitoring_on_open": "1", "settings_version": "4",
                                     "station_name": "Q", "notify_app_state": "0", "other_secret": "s"})
        self.assertEqual(s["zalo_token"], {"set": True, "hint": "…" + ZALO_TOK[-4:]})
        self.assertNotIn("start_monitoring_on_open", s)
        self.assertNotIn("other_secret", s)
        self.assertEqual((s["version"], s["notify_app_state"]), (4, False))


if __name__ == "__main__":
    unittest.main()
