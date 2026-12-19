"""Cả app ghép lại (trừ khay/Tk) chạy với Facebook + Zalo giả và thư mục dữ liệu tạm.

Dựng đúng như nhactin_app.main: app_shell_helpers.build_services (cách ly CSDL hỏng → chuyển từ 1.x → mọi phần)
→ web_server.make_server → runner / jobs chạy thật với đồng hồ giả. Chỉ dùng giá trị giả.
"""
import http.client
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import unittest
import urllib.parse
from datetime import datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_servers  # noqa: E402

fake_servers.isolate_env()
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))

import app_shell_helpers  # noqa: E402
import core  # noqa: E402
import migrate_v1  # noqa: E402
import update_check  # noqa: E402
import web_api  # noqa: E402
import web_server  # noqa: E402

PAGE1_TOKEN = "x" * 30
PAGE2_TOKEN = "PAGE2" + "y" * 30
BAD_TOKEN = "BADTOKEN" + "y" * 30
ZALO_TOKEN = "z" * 25
FAKE_SECRETS = (PAGE1_TOKEN, PAGE2_TOKEN, BAD_TOKEN, ZALO_TOKEN)
FAKE_PHONE = "0912345678"
CUSTOMER_PRIVATE = (FAKE_PHONE, fake_servers.CUSTOMER_TEXT, "Khách A")
START = datetime(2026, 12, 5, 10, 0, tzinfo=core.VN_TZ)


class Clock:
    """Đồng hồ giả dùng chung cho runner, jobs và lần chuyển 1.x (giờ VN có múi giờ)."""

    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


def v1_config():
    cfg = dict(core.DEFAULT_CONFIG)
    cfg.update({"page_id": "1566", "page_token": PAGE1_TOKEN, "page_name_cache": "Shop Mẫu",
                "zalo_token": ZALO_TOKEN, "zalo_chat_ids": "c1,c2\nc3", "zalo_labels": {"c1": "Nhóm Sale"},
                "interval_min": 7, "work_start": "08:00", "work_end": "21:00", "tpl_remind": "",
                "last_version": "1.0.1"})
    return cfg


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class App:
    """build_services + server thật trên cổng trống; client HTTP giống trình duyệt (cookie + header)."""

    def __init__(self, data_dir, clock):
        self.data_dir = data_dir
        self.services, self.runner, self.jobs, self.store, self.log = app_shell_helpers.build_services(
            data_dir, clock, request_quit=lambda: None, open_url=lambda url: None)
        port = free_port()
        self.server, self.port = web_server.make_server(self.services, port_range=range(port, port + 1))
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.cookie = None
        self.bodies = []

    def close(self):
        self.jobs.stop()
        self.runner.stop_all()
        self.runner.shutdown()
        self.services.zalo_listener.stop()
        self.server.shutdown()
        self.server.server_close()
        self.log.close()
        self.store.close()

    def raw(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        try:
            conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            hdrs = {"Host": f"127.0.0.1:{self.port}"}
            hdrs.update(headers or {})
            if body is not None:
                hdrs["Content-Length"] = str(len(body))
            for k, v in hdrs.items():
                conn.putheader(k, v)
            conn.endheaders(body)
            resp = conn.getresponse()
            data = resp.read()
            self.bodies.append(data)
            return resp.status, {k.lower(): v for k, v in resp.getheaders()}, data
        finally:
            conn.close()

    def login(self):
        url = urllib.parse.urlsplit(self.services.auth.new_login_url())
        status, headers, _ = self.raw("GET", f"{url.path}?{url.query}")
        assert status == 302, status
        self.cookie = headers["set-cookie"].split(";")[0]
        return self.cookie

    def api(self, method, path, obj=None):
        h = {"Cookie": self.cookie, "X-Requested-With": "nhactin", "Content-Type": "application/json"}
        body = json.dumps(obj).encode() if obj is not None else (b"{}" if method != "GET" else None)
        status, _, data = self.raw(method, path, body, h)
        return status, json.loads(data.decode("utf-8")) if data else None


def zalo_posts():
    """[(chat_id, text)] gửi tới Zalo giả (bỏ các lệnh khác sendMessage)."""
    return [(d["chat_id"], d["text"]) for p, d in fake_servers.Handler.posts if p.endswith("/sendMessage")]


class FakeServerCase(unittest.TestCase):
    def setUp(self):
        self.fake, base = fake_servers.start_fake_server()
        self.addCleanup(self.fake.server_close)
        self.addCleanup(self.fake.shutdown)
        for name, value in (("GRAPH_BASE", base), ("ZALO_BASE", base)):
            p = mock.patch.object(core, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(update_check, "API_BASE", base)  # không bao giờ hỏi GitHub thật trong test
        p.start()
        self.addCleanup(p.stop)
        self.dir = tempfile.mkdtemp(prefix="nhactin-e2e-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        p = mock.patch.dict(os.environ, {"NHACTIN_DATA_DIR": self.dir})
        p.start()
        self.addCleanup(p.stop)

    def start_app(self, clock):
        app = App(self.dir, clock)
        self.addCleanup(app.close)
        return app


class EndToEndTests(FakeServerCase):
    def test_full_flow_with_fake_servers(self):
        write_json(os.path.join(self.dir, "config.json"), v1_config())
        write_json(os.path.join(self.dir, "state.json"),
                   {"date": "2026-12-05", "streak_count": 3, "streak_start": "2026-12-05T09:10:00+07:00",
                    "last_msgs": 2})
        clock = Clock(START)
        app = self.start_app(clock)
        p = mock.patch.object(web_api, "_today", lambda: clock().date())
        p.start()
        self.addCleanup(p.stop)
        app.jobs.start()

        # 1) đăng nhập bằng link dùng 1 lần; page 1.x đã được chuyển sang
        self.assertTrue(app.login().startswith(f"nt_session_{app.port}="))
        status, state = app.api("GET", "/api/state")
        self.assertEqual(status, 200)
        self.assertEqual([p["name"] for p in state["pages"]], ["Shop Mẫu"])
        self.assertEqual(state["app"]["version"], "2.1.0")
        self.assertEqual(state["app"]["banners"], [])
        self.assertTrue(os.path.exists(os.path.join(self.dir, migrate_v1.MARKER)))
        pid1 = state["pages"][0]["id"]

        # 2) thêm page thứ hai bằng token giả (page 2002) với một nơi nhận riêng
        rid9 = app.store.add_recipient("c9", "Bếp")
        status, page2 = app.api("POST", "/api/pages", {"token": PAGE2_TOKEN, "recipient_ids": [rid9]})
        self.assertEqual(status, 200, page2)
        self.assertEqual((page2["fb_page_id"], page2["name"]), ("2002", "Quán Hai"))
        pid2 = page2["id"]
        self.assertTrue(app.jobs.wait_idle(10))

        # 3) một lượt nhắc: page 1 tiếp tục "Nhắc lần 4", page 2 không có tin → không gửi gì
        app.runner.start_all()
        app.runner.tick()
        self.assertTrue(app.runner.wait_idle(5))
        posts = zalo_posts()
        self.assertEqual(sorted(c for c, _ in posts), ["c1", "c2", "c3"])
        self.assertTrue(all("Nhắc lần 4" in t for _, t in posts), posts)
        rows = {r["id"]: r for r in app.runner.states()}
        self.assertEqual((rows[pid1]["status"], rows[pid2]["status"]), ("unread", "ok"))

        # 4) token page 2 hỏng → page 1 vẫn được nhắc đúng hạn (S-01)
        v = app.store.get_page(pid2)["version"]
        app.store.update_page(pid2, {"token": BAD_TOKEN}, v)
        app.runner.reload_page(pid2)
        fake_servers.Handler.posts.clear()
        clock.now = START + timedelta(minutes=11)
        app.runner.tick()
        self.assertTrue(app.runner.wait_idle(5))
        by_chat = {}
        for chat, text in zalo_posts():
            by_chat.setdefault(chat, []).append(text)
        for chat in ("c1", "c2", "c3"):
            self.assertTrue(any("Nhắc lần 5" in t for t in by_chat.get(chat, [])), by_chat)
        rows = {r["id"]: r for r in app.runner.states()}
        self.assertEqual((rows[pid1]["status"], rows[pid2]["status"]), ("unread", "error"))

        # 5) việc nền: gieo page 1 (chuyển từ 1.x nên chưa gieo), thống kê đúng dạng hợp đồng
        app.jobs.tick()
        self.assertTrue(app.jobs.wait_idle(10))
        self.assertTrue(app.store.get_runtime(pid1)["seeded_at"])
        status, stats = app.api("GET", f"/api/pages/{pid1}/stats")
        self.assertEqual(status, 200)
        self.assertEqual(set(stats), {"this_week", "this_month", "avg_4w", "avg_3m", "source", "weeks", "months"})
        self.assertEqual((len(stats["weeks"]), len(stats["months"])), (12, 6))
        self.assertIn(stats["source"], ("api", "self", "mixed"))

        #    bật "khách hay hỏi gì" → 00:05 hôm sau đọc tin khách ngày 05/12. Fake trả 2 hội thoại (t_1, t_2),
        #    mỗi hội thoại một câu "đặt bàn" → 2 (đếm theo hội thoại mỗi ngày, D71); không lưu câu nào của khách.
        v = app.store.get_page(pid1)["version"]
        status, body = app.api("PUT", f"/api/pages/{pid1}", {"version": v, "topics_enabled": True})
        self.assertEqual(status, 200, body)
        clock.now = datetime(2026, 12, 6, 0, 5, tzinfo=core.VN_TZ)
        app.jobs.tick()
        self.assertTrue(app.jobs.wait_idle(10))
        status, topics = app.api("GET", f"/api/pages/{pid1}/topics?kind=week")
        self.assertEqual(status, 200)
        week = next(p for p in topics["periods"] if p["start"] == "2026-11-30")
        self.assertIn({"topic": "Đặt bàn", "count": 2}, week["topics"])

        # 6) tin thoát: một tin cho mỗi nơi nhận, dòng cuối là tên trạm
        fake_servers.Handler.posts.clear()
        self.assertEqual(app.services.notify("exit", [pid1, pid2]), [])
        posts = zalo_posts()
        self.assertEqual(sorted(c for c, _ in posts), ["c1", "c2", "c3", "c9"])
        for _, text in posts:
            self.assertTrue(text.splitlines()[-1].startswith("— "), text)
            self.assertNotIn("Máy:", text)

        # 7) không lộ: token không có trong nhật ký / phản hồi HTTP; câu, SĐT, tên khách không có ở file nào
        status, log_rows = app.api("GET", "/api/log")
        self.assertEqual(status, 200)
        self.assertTrue(log_rows)
        for body in app.bodies:  # quét cả nhactin.db, -wal, -shm và nhat_ky.txt bên dưới
            text = body.decode("utf-8", "replace")
            for s in FAKE_SECRETS + CUSTOMER_PRIVATE:
                self.assertNotIn(s, text)
        for root, _, files in os.walk(self.dir):
            for name in files:
                with open(os.path.join(root, name), "rb") as f:
                    data = f.read()
                for s in CUSTOMER_PRIVATE:
                    self.assertNotIn(s.encode("utf-8"), data, name)
                if name.startswith("nhat_ky"):
                    for s in FAKE_SECRETS:
                        self.assertNotIn(s.encode("utf-8"), data, name)


class BuildServicesWiringTests(FakeServerCase):
    def test_corrupt_db_with_marker_is_quarantined_and_not_remigrated(self):
        """S-72."""
        write_json(os.path.join(self.dir, "config.json"), v1_config())
        with open(os.path.join(self.dir, migrate_v1.MARKER), "w", encoding="utf-8") as f:
            f.write("2026-12-01T00:00:00+07:00")
        with open(os.path.join(self.dir, "nhactin.db"), "wb") as f:
            f.write(os.urandom(4096))
        app = self.start_app(Clock(START))
        broken = [n for n in os.listdir(self.dir) if n.startswith("nhactin.db.broken-")]
        self.assertEqual(len(broken), 1)
        self.assertTrue(any(broken[0] in b for b in app.services.banners), app.services.banners)
        self.assertEqual(app.store.list_pages(), [])

    def test_migration_error_shows_banner_and_app_still_builds(self):
        """D80: the app has no Store open while migrate runs; MigrationError → banner + log, app runs."""
        write_json(os.path.join(self.dir, "config.json"), v1_config())
        db = os.path.join(self.dir, "nhactin.db")
        seen = {}

        def failing_migrate(store_path, v1_dir, now=None):
            # Windows không cho đổi tên file SQLite đang mở → đổi tên được = app không giữ CSDL lúc này.
            os.replace(store_path, store_path + ".probe")
            os.replace(store_path + ".probe", store_path)
            seen["now"] = now
            raise migrate_v1.MigrationError("Không chuyển được cài đặt cũ: OSError: giả")

        with mock.patch.object(migrate_v1, "migrate", failing_migrate):
            app = self.start_app(Clock(START))
        self.assertEqual(seen["now"], START)
        self.assertIn(app_shell_helpers.BANNER_MIGRATION_FAILED, app.services.banners)
        self.assertEqual(app.store.list_pages(), [])
        self.assertTrue(any(app_shell_helpers.BANNER_MIGRATION_FAILED in r["text"] for r in app.store.logs()))
        self.assertTrue(os.path.exists(db))
        self.assertFalse(os.path.exists(os.path.join(self.dir, migrate_v1.MARKER)))

    def test_set_autostart_writes_only_inside_the_isolated_data_dir(self):
        app = self.start_app(Clock(START))
        target = os.path.join(self.dir, "startup", app_shell_helpers.STARTUP_FILE_NAME)
        app.services.set_autostart(True)
        self.assertTrue(os.path.isfile(target))
        app.services.set_autostart(False)
        self.assertFalse(os.path.exists(target))

    def test_zalo_listener_gets_the_app_log(self):
        app = self.start_app(Clock(START))
        self.assertIs(app.services.zalo_listener._log, app.log)

    def test_build_without_migration_leaves_v1_data_alone(self):
        """--smoke dựng app mà không chuyển dữ liệu 1.x."""
        write_json(os.path.join(self.dir, "config.json"), v1_config())
        services, runner, jobs, store, log = app_shell_helpers.build_services(
            self.dir, Clock(START), request_quit=lambda: None, open_url=lambda url: None, migrate=False)
        try:
            self.assertEqual(store.list_pages(), [])
            self.assertFalse(os.path.exists(os.path.join(self.dir, migrate_v1.MARKER)))
        finally:
            runner.shutdown()
            log.close()
            store.close()

    def test_services_has_every_field_the_api_uses(self):
        app = self.start_app(Clock(START))
        for name in ("store", "runner", "jobs", "zalo_listener", "log", "auth", "version", "open_url", "notify",
                     "set_autostart", "request_quit", "banners", "background"):
            self.assertTrue(hasattr(app.services, name), name)
        self.assertEqual(app.services.auth.cookie_name, f"nt_session_{app.port}")


class ScriptIsolationTests(unittest.TestCase):
    """Chạy thử từ mã nguồn không bao giờ đụng dữ liệu thật; exe mang theo giao diện web + bộ từ khoá."""

    def read(self, rel):
        with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
            return f.read()

    def test_dev_run_sets_its_own_data_dir_and_lock_port(self):
        text = self.read("scripts/chay_thu.bat")
        self.assertIn('set "NHACTIN_DATA_DIR=%TEMP%\\nhactin-dev"', text)
        self.assertIn('set "NHACTIN_LOCK_PORT=47911"', text)
        self.assertLess(text.index("NHACTIN_LOCK_PORT=47911"), text.index("nhactin_app.pyw"))

    def test_exe_builds_bundle_web_and_dictionary(self):
        for rel in ("scripts/build_exe.bat", ".github/workflows/release.yml"):
            text = self.read(rel)
            self.assertIn('--add-data "src\\web;web"', text, rel)
            self.assertIn('--add-data "src\\topic_words_fnb.txt;."', text, rel)
            self.assertIn("src\\nhactin_app.pyw", text, rel)


if __name__ == "__main__":
    unittest.main()
