import json
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
os.environ.setdefault("NO_PROXY", "127.0.0.1")
os.environ.setdefault("no_proxy", "127.0.0.1")

import core  # noqa: E402

VN = core.VN_TZ


def t(s):
    return datetime.fromisoformat(s).replace(tzinfo=VN)


class CountTests(unittest.TestCase):
    def test_counts_only_today_and_unread(self):
        since = core.start_of_today_utc(t("2026-12-05T09:30"))
        pages = [
            [{"unread_count": 2, "updated_time": "2026-12-05T02:26:49+0000"},   # 09:26 VN
             {"unread_count": 0, "updated_time": "2026-12-05T01:00:00+0000"}],
            [{"unread_count": 1, "updated_time": "2026-12-04T17:30:00+0000"},   # 00:30 VN hôm nay
             {"unread_count": 5, "updated_time": "2026-12-04T16:59:59+0000"},   # 23:59 VN hôm qua → dừng
             {"unread_count": 9, "updated_time": "2026-12-04T10:00:00+0000"}],
        ]
        self.assertEqual(core.count_unread_today(pages, since), (2, 3))

    def test_stops_paging_once_older(self):
        since = core.start_of_today_utc(t("2026-12-05T09:30"))
        fetched = []

        def gen():
            for p in ([{"unread_count": 0, "updated_time": "2026-12-01T00:00:00+0000"}],
                      [{"unread_count": 1, "updated_time": "2026-12-05T02:00:00+0000"}]):
                fetched.append(p)
                yield p
        self.assertEqual(core.count_unread_today(gen(), since), (0, 0))
        self.assertEqual(len(fetched), 1)


class ConfigTests(unittest.TestCase):
    def test_work_hours(self):
        cfg = dict(core.DEFAULT_CONFIG, work_start="08:00", work_end="18:00")
        self.assertTrue(core.in_work_hours(cfg, t("2026-12-05T08:00")))
        self.assertFalse(core.in_work_hours(cfg, t("2026-12-05T18:00")))
        self.assertFalse(core.in_work_hours(cfg, t("2026-12-05T07:59")))
        night = dict(cfg, work_start="22:00", work_end="06:00")
        self.assertTrue(core.in_work_hours(night, t("2026-12-05T23:00")))
        self.assertTrue(core.in_work_hours(night, t("2026-12-05T05:00")))
        self.assertFalse(core.in_work_hours(night, t("2026-12-05T12:00")))
        self.assertTrue(core.in_work_hours(dict(cfg, work_hours_only=False), t("2026-12-05T03:00")))

    def test_validate(self):
        good = dict(core.DEFAULT_CONFIG, page_id="1234567890123456", page_token="x" * 40,
                    zalo_token="123:abc", zalo_chat_ids="a1, b2")
        self.assertEqual(core.validate_config(good), [])
        self.assertEqual(core.chat_id_list(good), ["a1", "b2"])
        self.assertEqual(len(core.validate_config(dict(core.DEFAULT_CONFIG))), 4)
        self.assertTrue(core.validate_config(dict(good, work_start="8h")))


class LocalFileTests(unittest.TestCase):
    """File trong %APPDATA% hỏng không được làm sập app."""

    def setUp(self):
        import tempfile
        self.old = os.environ.get("APPDATA")
        os.environ["APPDATA"] = tempfile.mkdtemp()

    def tearDown(self):
        if self.old is None:
            os.environ.pop("APPDATA", None)
        else:
            os.environ["APPDATA"] = self.old

    def test_config_not_an_object_falls_back_to_defaults(self):
        with open(core.config_path(), "w", encoding="utf-8") as f:
            f.write("[1, 2]")
        self.assertEqual(core.load_config(), core.DEFAULT_CONFIG)

    def test_corrupt_state_is_ignored(self):
        clock = FakeClock(t("2026-12-05T09:00"))
        with open(core.state_path(), "w", encoding="utf-8") as f:
            json.dump({"date": "2026-12-05", "streak_count": "abc", "streak_start": "hôm qua"}, f)
        m = core.Monitor(lambda: {}, None, None, clock=clock, state_file=core.state_path())
        m.start()   # không được ném lỗi
        self.assertEqual((m.streak_count, m.streak_start), (0, None))

    def test_instance_key_is_stable_per_user(self):
        k = core.instance_key()
        self.assertEqual(len(k), 32)
        self.assertEqual(core.instance_key(), k)


class FriendlyTests(unittest.TestCase):
    def test_messages(self):
        perm = core.FbError(100, "(#100) ... This endpoint requires the 'pages_read_engagement' permission")
        self.assertEqual(core.friendly_error(perm)[1], core.HELP_PERMISSION)
        wrong_id = core.FbError(100, "Object with ID '615' does not exist, cannot be loaded due to missing permissions")
        self.assertEqual(core.friendly_error(wrong_id)[1], core.HELP_PAGE_ID)
        self.assertEqual(core.friendly_error(core.FbError(190, "x"))[1], core.HELP_TOKEN)
        self.assertEqual(core.friendly_error(core.FbError(80006, "x"))[1], core.HELP_LIMIT)
        self.assertEqual(core.friendly_error(core.NetError("x"))[1], core.HELP_NETWORK)
        self.assertEqual(core.friendly_error(core.ZaloError("x"))[1], core.HELP_ZALO)
        for e in (perm, wrong_id):
            self.assertNotIn("http", core.friendly_error(e)[0])

    def test_help_sections_exist(self):
        for sec in (core.HELP_TOKEN, core.HELP_PERMISSION, core.HELP_PAGE_ID,
                    core.HELP_ZALO, core.HELP_NETWORK, core.HELP_LIMIT):
            self.assertIn(f">{sec}<", core.HELP_HTML)


class BurstTests(unittest.TestCase):
    def ts(self, *hhmm):
        return [t(f"2026-12-05T{x}").astimezone(timezone.utc) for x in hhmm]

    def test_clusters(self):
        self.assertEqual(core.count_clusters([], 15), 0)
        self.assertEqual(core.count_clusters(self.ts("10:53", "10:54"), 15), 1)          # 2 tin liền → 1 lượt
        self.assertEqual(core.count_clusters(self.ts(*[f"10:{m:02d}" for m in range(0, 50)]), 15), 1)  # 50 dòng
        self.assertEqual(core.count_clusters(self.ts("09:00", "09:14", "09:30", "11:00"), 15), 3)

    def test_summary_and_values(self):
        since = core.start_of_today_utc(t("2026-12-05T11:00"))
        page = [
            {"unread_count": 2, "updated_time": "2026-12-05T03:54:00+0000",   # 10:54 VN
             "messages": {"data": [{"created_time": "2026-12-05T03:54:00+0000"},
                                   {"created_time": "2026-12-05T03:53:00+0000"},
                                   {"created_time": "2026-12-05T02:00:00+0000"}]}},   # tin cũ đã đọc
            {"unread_count": 0, "updated_time": "2026-12-05T03:00:00+0000", "messages": {"data": []}},
            {"unread_count": 3, "updated_time": "2026-12-05T03:40:00+0000",
             "messages": {"data": [{"created_time": "2026-12-05T03:40:00+0000"},
                                   {"created_time": "2026-12-05T03:10:00+0000"},
                                   {"created_time": "2026-12-05T03:05:00+0000"}]}},
        ]
        r = core.summarize_today([page], since)
        self.assertEqual((r["khach"], r["tin"]), (2, 5))
        self.assertEqual(core.luot_of(r, 15), 1 + 2)
        m = core.Monitor(lambda: {}, None, None)
        m.page_name = "P"
        v = m.values(dict(core.DEFAULT_CONFIG, page_id="1"), t("2026-12-05T11:00"), r)
        self.assertEqual((v["khach"], v["luot"], v["tin_chua_doc"]), (2, 3, 5))
        self.assertEqual((v["cho_tu"], v["cho_phut"]), ("10:05", 55))   # tin chưa đọc cũ nhất

    def test_without_times_counts_customers(self):
        r = {"khach": 2, "tin": 9, "times": None}
        self.assertEqual(core.luot_of(r, 15), 2)


class TemplateTests(unittest.TestCase):
    def test_defaults_use_only_known_vars(self):
        for k, tpl in core.DEFAULT_TEMPLATES.items():
            self.assertEqual(core.unknown_vars(tpl), [], k)

    def test_render_and_custom(self):
        out = core.render("📣 {page}: {luot} lượt | {sai_ten} | {gio}", core.SAMPLE_VALUES)
        self.assertEqual(out, "📣 Shop ABC: 3 lượt | {sai_ten} | 09:26")
        self.assertEqual(core.unknown_vars("{page} {abc} {xyz}"), ["abc", "xyz"])
        cfg = dict(core.DEFAULT_CONFIG, tpl_remind="  \n ")
        self.assertEqual(core.template_of(cfg, "tpl_remind"), core.DEFAULT_TEMPLATES["tpl_remind"])
        cfg["tpl_remind"] = "Còn {tin_chua_doc} tin"
        self.assertEqual(core.template_of(cfg, "tpl_remind"), "Còn {tin_chua_doc} tin")

    def test_custom_template_used_by_monitor(self):
        cfg = dict(core.DEFAULT_CONFIG, page_id="1", page_token="x" * 30, zalo_token="z", zalo_chat_ids="c",
                   tpl_remind="R {tin_chua_doc}/{khach} lần {lan}")
        sent = []
        m = core.Monitor(lambda: cfg, lambda *a, **k: None, lambda *a: None,
                         fetch=lambda p, t: (2, 5), get_name=lambda p, t: "P",
                         send=lambda c, text: sent.append(text) or [],
                         clock=lambda: t("2026-12-05T09:00"))
        m.start(); m.run_once()
        self.assertEqual(sent, ["R 5/2 lần 1"])


class FakeClock:
    def __init__(self, start):
        self.now = start

    def __call__(self):
        return self.now


class MonitorTests(unittest.TestCase):
    def make(self, results, start="2026-12-05T09:00", **cfg_over):
        cfg = dict(core.DEFAULT_CONFIG, page_id="1", page_token="x" * 30, zalo_token="z",
                   zalo_chat_ids="c1", interval_min=10)
        cfg.update(cfg_over)
        self.sent, self.logs, self.status = [], [], []
        it = iter(results)

        def fetch(pid, tok):
            r = next(it)
            if isinstance(r, Exception):
                raise r
            return r
        self.clock = FakeClock(t(start))
        m = core.Monitor(lambda: cfg, lambda msg, **k: self.logs.append(msg), lambda s, x: self.status.append(s),
                         fetch=fetch, get_name=lambda p, tk: "Shop Mẫu",
                         send=lambda c, text: self.sent.append(text) or [], clock=self.clock)
        m.start()
        return m

    def tick(self, m, minutes):
        self.clock.now += timedelta(minutes=minutes)

    def test_reminds_every_interval_then_cleared(self):
        # nhắc mỗi 10 phút; tin tăng giữa chừng KHÔNG gây báo thêm
        m = self.make([(1, 3), (2, 4), (0, 0), (0, 0)], interval_min=10)
        m.run_once()                                   # 09:00 lần đầu
        self.assertEqual(self.sent, ["🚩 Shop Mẫu | 09:00 (Nhắc lần 1)\n🔹 Khách chờ trả lời: 1\n"
                                     "🔹 Lượt nhắn chưa đọc: 1\n🔸 Chờ từ 09:00 (0 phút)"])
        self.assertEqual(m.next_run, t("2026-12-05T09:10"))
        self.tick(m, 5); self.assertFalse(m.due())     # chưa đến hạn → không gọi gì
        self.tick(m, 5); m.run_once()                  # 09:10 nhắc lần 2
        self.assertTrue(self.sent[-1].startswith("🚩 Shop Mẫu | 09:10 (Nhắc lần 2)"))
        self.assertIn("Khách chờ trả lời: 2", self.sent[-1])
        self.assertIn("Chờ từ 09:00 (10 phút)", self.sent[-1])
        self.assertNotIn("http", self.sent[-1])
        self.tick(m, 10); m.run_once()                 # đọc hết → báo 1 lần
        self.assertIn("Đã đọc hết tin hôm nay", self.sent[-1])
        self.tick(m, 10); m.run_once()
        self.assertEqual(len(self.sent), 3)

    def test_counter_resets_after_all_read(self):
        m = self.make([(1, 1), (1, 1), (0, 0), (1, 1)], interval_min=10)
        for _ in range(4):
            m.run_once(); self.tick(m, 10)
        self.assertIn("(Nhắc lần 2)", self.sent[1])
        self.assertIn("Đã đọc hết", self.sent[2])
        self.assertIn("(Nhắc lần 1)", self.sent[3])          # đợt mới bắt đầu lại từ lần 1
        self.assertIn("Chờ từ 09:30", self.sent[3])

    def test_restart_does_not_reset_counter(self):
        import tempfile
        path = os.path.join(tempfile.mkdtemp(), "state.json")
        cfg = dict(core.DEFAULT_CONFIG, page_id="1", page_token="x" * 30, zalo_token="z",
                   zalo_chat_ids="c1", interval_min=10)
        sent = []
        clock = FakeClock(t("2026-12-05T09:00"))

        def new_monitor(results):
            it = iter(results)
            return core.Monitor(lambda: cfg, lambda *a, **k: None, lambda *a: None,
                                fetch=lambda p, tk: next(it), get_name=lambda p, tk: "P",
                                send=lambda c, text: sent.append(text) or [], clock=clock, state_file=path)

        a = new_monitor([(1, 1)] * 3)
        a.start()
        for _ in range(3):
            a.run_once(); clock.now += timedelta(minutes=10)     # nhắc lần 1, 2, 3
        a.stop()                                                  # nhân viên tắt app
        clock.now += timedelta(minutes=5)
        b = new_monitor([(1, 1)])                                 # mở lại app
        b.start()
        self.assertEqual(b.resumed_info()[0], 3)
        self.assertIn("nhắc tiếp từ lần 4", core.msg_app_on("P", 10, "1.0.0", b.resumed_info()))
        b.run_once()
        self.assertIn("(Nhắc lần 4)", sent[-1])                    # KHÔNG quay về lần 1
        self.assertIn("Chờ từ 09:00", sent[-1])
        clock.now = t("2026-12-06T09:00")                         # sang ngày mới → đếm lại
        c = new_monitor([(1, 1)])
        c.start()
        self.assertIsNone(c.resumed_info())
        c.run_once()
        self.assertIn("(Nhắc lần 1)", sent[-1])

    def test_counter_reset_after_read_is_persisted(self):
        import tempfile
        path = os.path.join(tempfile.mkdtemp(), "state.json")
        cfg = dict(core.DEFAULT_CONFIG, page_id="1", page_token="x" * 30, zalo_token="z",
                   zalo_chat_ids="c1", interval_min=10)
        clock = FakeClock(t("2026-12-05T09:00"))
        res = iter([(1, 1), (0, 0)])
        m = core.Monitor(lambda: cfg, lambda *a, **k: None, lambda *a: None, fetch=lambda p, tk: next(res),
                         get_name=lambda p, tk: "P", send=lambda c, x: [], clock=clock, state_file=path)
        m.start(); m.run_once(); clock.now += timedelta(minutes=10); m.run_once()   # đọc hết
        m2 = core.Monitor(lambda: cfg, None, None, clock=clock, state_file=path)
        m2.start()
        self.assertIsNone(m2.resumed_info())

    def test_manual_count_is_an_early_reminder(self):
        m = self.make([(1, 1), (1, 1), (1, 1)], interval_min=10)
        m.run_once()                                   # 09:00 lần 1
        self.tick(m, 3)
        m.request_now(); self.assertTrue(m.due())
        m.run_once()                                   # 09:03 bấm tay → lần 2, chu kỳ tính lại
        self.assertEqual(len(self.sent), 2)
        self.assertIn("(Nhắc lần 2)", self.sent[-1])
        self.assertEqual(m.next_run, t("2026-12-05T09:13"))
        self.assertFalse(m.force_send)

    def test_no_message_when_zero_from_start(self):
        m = self.make([(0, 0)])
        m.run_once()
        self.assertEqual(self.sent, [])

    def test_outside_hours_no_api_call(self):
        m = self.make([], start="2026-12-05T19:00")
        m.run_once()  # iterator rỗng: nếu gọi fetch sẽ lỗi StopIteration
        self.assertEqual(self.status[-1], "idle")
        self.assertEqual(m.next_run, t("2026-12-05T19:01"))

    def test_token_error_alerts_once_per_hour(self):
        err = core.FbError(190, "Error validating access token")
        m = self.make([err, err, err, (1, 1)])
        m.run_once(); self.tick(m, 10); m.run_once()
        self.assertEqual(len(self.sent), 1)
        self.assertIn("KHÔNG kiểm tra được", self.sent[0])
        self.assertTrue(self.sent[0].startswith("⚠️ LỖI | Shop Mẫu"))
        self.assertIn("Token Facebook không còn dùng được", self.sent[0])
        self.assertNotIn("Error validating", self.sent[0])  # không lộ chữ kỹ thuật
        self.tick(m, 60); m.run_once()
        self.assertEqual(len(self.sent), 2)
        self.tick(m, 10); m.run_once()
        self.assertEqual(self.status[-1], "unread")

    def test_rate_limit_backoff(self):
        rl = core.FbError(80006, "too many calls")
        m = self.make([rl, rl, rl, (0, 0)])
        m.run_once(); self.assertEqual(m.next_run - self.clock.now, timedelta(minutes=20))
        self.tick(m, 20); m.run_once(); self.assertEqual(m.next_run - self.clock.now, timedelta(minutes=40))
        self.tick(m, 40); m.run_once(); self.assertEqual(m.next_run - self.clock.now, timedelta(minutes=40))
        self.tick(m, 40); m.run_once(); self.assertEqual(m.next_run - self.clock.now, timedelta(minutes=10))
        # 3 lần bị chặn trải trên 60 phút → cảnh báo lúc 0 và lúc 60 phút (tối đa 1 lần/giờ)
        self.assertEqual(sum("giới hạn" in s for s in self.sent), 2)

    def test_network_error_retries_in_2_min(self):
        m = self.make([core.NetError("Lỗi mạng: x")])
        m.run_once()
        self.assertEqual(m.next_run - self.clock.now, timedelta(minutes=2))
        self.assertEqual(self.sent, [])


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = self.path
        if "NOREAD" in p:
            if p.startswith("/1566/conversations") and "participants" in p:
                return self.reply(200, {"data": [{"participants": {"data": [
                    {"id": "999", "name": "Khách A"}, {"id": "1566", "name": "Shop Mẫu"}]}}]})
            if p.startswith("/1566/conversations"):  # đọc hộp thư chỉ cần pages_messaging
                return self.reply(200, {"data": [
                    {"unread_count": 1, "updated_time": "2026-12-05T02:26:49+0000", "id": "t_1"}]})
            if p.startswith("/me?") and "name" not in p.split("fields=")[1].split("&")[0]:
                return self.reply(200, {"id": "1566"})
            return self.reply(400, {"error": {"code": 100, "message": "requires the 'pages_read_engagement' permission"}})
        if "TRANSIENT" in p:
            return self.reply(500, {"error": {"code": 2, "message": "Service temporarily unavailable"}})
        if "BADTOKEN" in p:
            return self.reply(400, {"error": {"code": 190, "message": "Invalid token BADTOKEN"}})
        if p.startswith("/1566/conversations") and "messages.limit" in __import__("urllib.parse").parse.unquote(p):
            if "NOEXPAND" in p:
                return self.reply(400, {"error": {"code": 100, "message": "(#100) Tried accessing nonexisting field (messages)"}})
            return self.reply(200, {"data": [
                {"unread_count": 2, "updated_time": "2026-12-05T03:54:00+0000", "id": "t_1",
                 "messages": {"data": [{"created_time": "2026-12-05T03:54:00+0000"},
                                       {"created_time": "2026-12-05T03:53:00+0000"}]}}]})
        if "NOEXPAND" in p and p.startswith("/1566/conversations"):
            return self.reply(200, {"data": [
                {"unread_count": 2, "updated_time": "2026-12-05T03:54:00+0000", "id": "t_1"}]})
        if p.startswith("/1566/conversations"):
            if "after=2" in p:
                return self.reply(200, {"data": [
                    {"unread_count": 4, "updated_time": "2026-12-04T10:00:00+0000", "id": "t_3"}]})
            nxt = f"http://127.0.0.1:{self.server.server_port}/1566/conversations?after=2&access_token=GOOD"
            return self.reply(200, {"data": [
                {"unread_count": 1, "updated_time": "2026-12-05T02:26:49+0000", "id": "t_1"},
                {"unread_count": 0, "updated_time": "2026-12-05T01:00:00+0000", "id": "t_2"}],
                "paging": {"next": nxt}})
        if p.startswith("/me?"):
            return self.reply(200, {"name": "Shop Mẫu", "id": "1566"})
        if p.startswith("/1566?"):
            return self.reply(200, {"name": "Shop Mẫu", "id": "1566"})
        self.reply(404, {})

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Handler.posts.append((self.path, data))
        if "/botBAD/" in self.path:
            return self.reply(401, {"ok": False, "error_code": 401, "description": "Unauthorized"})
        if "/botMULTI/" in self.path and self.path.endswith("/getUpdates"):
            Handler.multi = getattr(Handler, "multi", 0) + 1
            seq = [
                {"message": {"text": "toi", "chat": {"id": "u-me-000001", "chat_type": "PRIVATE"},
                             "from": {"display_name": "Lan"}}},
                {"message": {"text": "@Bot nhom A", "chat": {"id": "g-AAA-000002", "chat_type": "GROUP"},
                             "from": {"display_name": "Lan"}}},
            ]
            if Handler.multi <= len(seq):
                return self.reply(200, {"ok": True, "result": seq[Handler.multi - 1]})
            return self.reply(200, {"ok": False, "error_code": 408, "description": "Request timeout"})
        if self.path.endswith("/getUpdates"):
            return self.reply(200, {"ok": True, "result": {"message": {
                "text": "hi bot", "chat": {"id": "chat-xyz-123456", "chat_type": "GROUP"},
                "from": {"display_name": "Lan"}}}})
        self.reply(200, {"ok": True, "result": {"message_id": "m1"}})


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Handler.posts = []
        cls.srv = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{cls.srv.server_port}"
        cls.old = core.GRAPH_BASE, core.ZALO_BASE
        core.GRAPH_BASE = core.ZALO_BASE = base

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        core.GRAPH_BASE, core.ZALO_BASE = cls.old

    def setUp(self):
        core._expanded_ok["v"] = True

    def test_fetch_with_paging(self):
        core._expanded_ok["v"] = False   # đường đếm cơ bản (có phân trang)
        self.assertEqual(core.fetch_unread_today("1566", "GOOD", now=t("2026-12-05T09:30")), (1, 1))

    def test_fetch_summary_with_times_and_fallback(self):
        r = core.fetch_summary("1566", "GOOD", now=t("2026-12-05T11:00"))
        self.assertEqual((r["khach"], r["tin"], core.luot_of(r, 15)), (1, 2, 1))
        r = core.fetch_summary("1566", "NOEXPAND", now=t("2026-12-05T11:00"))   # FB không cho lấy giờ tin
        self.assertEqual((r["khach"], r["tin"], r["times"]), (1, 2, None))
        self.assertFalse(core._expanded_ok["v"])
        self.assertEqual(core.fetch_page_name("1566", "GOOD"), "Shop Mẫu")

    def test_without_read_engagement(self):
        self.assertEqual(core.fetch_page_name("1566", "NOREAD"), "Shop Mẫu")
        self.assertEqual(core.fetch_page_from_token("NOREAD"), ("1566", ""))

    def test_verify_page(self):
        self.assertEqual(core.verify_page("1566", "GOOD"), "Shop Mẫu")          # đúng cặp
        self.assertEqual(core.verify_page(" 1566 ", "NOREAD"), "Shop Mẫu")      # thiếu quyền tên page vẫn OK
        with self.assertRaises(core.FbError) as cm:                               # sai Page ID
            core.verify_page("777", "GOOD")
        self.assertEqual(core.friendly_error(cm.exception)[1], core.HELP_PAGE_ID)
        with self.assertRaises(core.FbError) as cm:                               # token hỏng
            core.verify_page("1566", "BADTOKEN")
        self.assertEqual(core.friendly_error(cm.exception)[1], core.HELP_TOKEN)

    def test_page_from_token(self):
        self.assertEqual(core.fetch_page_from_token("GOOD"), ("1566", "Shop Mẫu"))

    def test_token_error_masked(self):
        with self.assertRaises(core.FbError) as cm:
            core.fetch_unread_today("1566", "BADTOKEN")
        self.assertTrue(cm.exception.is_token_error)
        self.assertNotIn("BADTOKEN", str(cm.exception))

    def test_zalo_send_and_errors(self):
        cfg = {"zalo_token": "123:abc", "zalo_chat_ids": "c1,c2"}
        self.assertEqual(core.zalo_send_all(cfg, "xin chào"), [])
        self.assertEqual(Handler.posts[-1], ("/bot123:abc/sendMessage", {"chat_id": "c2", "text": "xin chào"}))
        errs = core.zalo_send_all({"zalo_token": "BAD", "zalo_chat_ids": "c1"}, "x")
        self.assertEqual(len(errs), 1)
        self.assertIn("Unauthorized", errs[0])
        self.assertNotIn("BAD/", errs[0])

    def test_named_recipients(self):
        cfg = {"zalo_token": "123:abc", "zalo_chat_ids": "c1, zgr-2", "zalo_labels": {"zgr-2": "Nhóm Sale"}}
        self.assertEqual(core.recipient_label(cfg, "zgr-2"), "Nhóm Sale")
        self.assertTrue(core.recipient_label(cfg, "c1").startswith("(chưa đặt tên)"))
        Handler.posts.clear()
        self.assertEqual(core.zalo_send_all(cfg, None, per_recipient=lambda n: core.msg_test(t("2026-12-05T11:10"), n)), [])
        self.assertIn("Gửi tới: Nhóm Sale", Handler.posts[-1][1]["text"])
        errs = core.zalo_send_all(dict(cfg, zalo_token="BAD"), "x")
        self.assertTrue(errs[1].startswith("Nhóm Sale:"))                # lỗi ghi TÊN nơi nhận

    def test_get_chat_ids(self):
        chats = core.zalo_recent_chats("123:abc")
        self.assertEqual(chats, [("chat-xyz-123456", "Lan (nhóm)", "hi bot")])

    def test_poll_chats_multiple_places_and_timeout(self):
        Handler.multi = 0
        a = core.zalo_poll_chats("MULTI", wait=1)
        b = core.zalo_poll_chats("MULTI", wait=1)
        c = core.zalo_poll_chats("MULTI", wait=1)      # hết giờ chờ, không có tin → rỗng, không lỗi
        self.assertEqual([x["text"] for x in a + b], ["toi", "@Bot nhom A"])
        self.assertEqual([x["group"] for x in a + b], [False, True])
        self.assertEqual(c, [])
        with self.assertRaises(core.ZaloError):
            core.zalo_poll_chats("BAD", wait=1)

    def test_transient_error_keeps_message_times(self):
        # lỗi tạm thời (mã 2) không được làm app chuyển hẳn sang đếm theo khách
        with self.assertRaises(core.FbError):
            core.fetch_summary("1566", "TRANSIENT", now=t("2026-12-05T11:00"))
        self.assertTrue(core._expanded_ok["v"])

    def test_bad_url_never_leaks_token(self):
        # URL có ký tự lạ: lỗi của http.client chứa cả đường dẫn → phải đổi thành NetError không có token
        with self.assertRaises(core.NetError) as cm:
            core._http(f"http://127.0.0.1:{self.srv.server_port}/bot12345:SECRET x/sendMessage")
        self.assertNotIn("SECRET", str(cm.exception))
        # token Zalo dán thừa dấu cách/xuống dòng ở giữa: được mã hoá trong URL, không làm hỏng yêu cầu
        Handler.posts.clear()
        core.zalo_send("123:ab c\nd", "c1", "x")
        self.assertEqual(Handler.posts[-1][0], "/bot123:ab%20c%0Ad/sendMessage")

    def test_network_error(self):
        old = core.GRAPH_BASE
        core.GRAPH_BASE = "http://127.0.0.1:1"
        try:
            with self.assertRaises(core.NetError):
                core.fetch_page_name("1566", "GOOD")
        finally:
            core.GRAPH_BASE = old


if __name__ == "__main__":
    unittest.main(verbosity=2)
