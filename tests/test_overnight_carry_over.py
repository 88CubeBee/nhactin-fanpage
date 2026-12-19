"""Nhắc tin tồn qua đêm: tin chưa đọc buổi tối vẫn được nhắc sáng hôm sau tới giờ đã đặt; tắt thì giống bản 2.0."""
import os
import sys
import unittest
from datetime import datetime, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_servers  # noqa: E402

fake_servers.isolate_env()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import core  # noqa: E402
import test_web_api as twa  # noqa: E402
from test_page_runner import RunnerCase  # noqa: E402

VN = core.VN_TZ


def vn(*args):
    return datetime(*args, tzinfo=VN)


def fb_time(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000")


def conversation(conv_id, at, unread=1):
    return {"id": conv_id, "unread_count": unread, "updated_time": fb_time(at),
            "messages": {"data": [{"created_time": fb_time(at)}] * unread}}


class SinceTests(unittest.TestCase):
    def test_since_moves_to_yesterday_only_before_carry_time(self):
        def local(dt):
            return core.since_for(dt, "10:00").astimezone(VN)
        self.assertEqual(local(vn(2026, 12, 16, 8, 0)), vn(2026, 12, 15))
        self.assertEqual(local(vn(2026, 12, 16, 0, 5)), vn(2026, 12, 15))
        self.assertEqual(local(vn(2026, 12, 16, 9, 59)), vn(2026, 12, 15))
        self.assertEqual(local(vn(2026, 12, 16, 10, 0)), vn(2026, 12, 16))
        self.assertEqual(local(vn(2026, 12, 15, 23, 30)), vn(2026, 12, 15))
        for off in ("", None, "xx"):
            self.assertEqual(core.since_for(vn(2026, 12, 16, 8), off), core.start_of_today_utc(vn(2026, 12, 16, 8)))

    def test_summary_counts_customers_waiting_since_yesterday(self):
        now = vn(2026, 12, 16, 8, 0)
        convs = [conversation("t_new", vn(2026, 12, 16, 7, 50)), conversation("t_old", vn(2026, 12, 15, 23, 30), 2),
                 conversation("t_older", vn(2026, 12, 14, 22, 0))]
        with mock.patch.object(core, "_iter_conversation_pages", lambda *a, **k: iter([convs])):
            r = core.fetch_summary("1566", "tok", now=now, carry_over_until="10:00")
            self.assertEqual((r["khach"], r["tin"], r["tu_hom_qua"]), (2, 3, 1))
            self.assertEqual(r["conv_ids"], ["t_new"])  # khách mới chỉ đếm hội thoại của hôm nay
            off = core.fetch_summary("1566", "tok", now=now)
            self.assertEqual((off["khach"], off["tu_hom_qua"], off["conv_ids"]), (1, 0, ["t_new"]))

    def test_default_reminder_mentions_last_night_only_when_needed(self):
        cfg = dict(core.DEFAULT_CONFIG)
        self.assertNotIn("tối qua", core.remind_template(cfg, 0))
        text = core.render(core.remind_template(cfg, 2), dict(core.SAMPLE_VALUES, khach="3", tu_hom_qua="2"))
        self.assertIn("Khách chờ trả lời: 3 (2 khách từ tối qua)", text)
        custom = dict(cfg, tpl_remind="{khach} khách")
        self.assertEqual(core.remind_template(custom, 2), "{khach} khách")
        self.assertIn("tu_hom_qua", core.TEMPLATE_VARS)
        self.assertEqual(core.unknown_vars("{tu_hom_qua}"), [])


class CarryOverRunnerTests(RunnerCase):
    """Bộ chạy thật + core.fetch_summary thật; chỉ hộp thư Facebook là giả (một khách nhắn 23:30 chưa đọc)."""

    def setUp(self):
        super().setUp()
        self.inbox = [conversation("t_1", vn(2026, 12, 15, 23, 30))]
        p = mock.patch.object(core, "_iter_conversation_pages", lambda *a, **k: iter([list(self.inbox)]))
        p.start()
        self.addCleanup(p.stop)
        self.fetch = core.fetch_summary

    def texts(self):
        return [text for _, _, text in self.send.sent]

    def test_evening_message_reminded_next_morning_until_carry_time(self):
        self.clock.t = vn(2026, 12, 15, 23, 31)
        pid = self.add_page("1566", interval_min=10, carry_over_until="10:00")
        r = self.runner()
        r.start_all()
        self.run_tick(r)
        self.assertEqual(len(self.texts()), 1)
        self.clock.t = vn(2026, 12, 16, 0, 5)       # qua 0 giờ: vẫn chưa đọc, nhắc tiếp, không "đã đọc hết" giả
        self.run_tick(r)
        self.assertEqual(len(self.texts()), 2)
        self.assertIn("Nhắc lần 2", self.texts()[1])
        self.assertNotIn("Đã đọc hết", self.texts()[1])
        self.clock.t = vn(2026, 12, 16, 8, 0)
        self.run_tick(r)
        self.assertEqual(len(self.texts()), 3)
        self.assertIn("Khách chờ trả lời: 1 (1 khách từ tối qua)", self.texts()[2])
        self.assertIn("Nhắc lần 3", self.texts()[2])
        self.clock.t = vn(2026, 12, 16, 10, 1)      # qua giờ tồn: tin hôm qua thôi nhắc, không báo "đã đọc hết"
        self.run_tick(r)
        self.assertEqual(len(self.texts()), 3, self.texts())
        self.assertEqual(self.state_of(r, pid)["status"], "ok")
        rt = self.store.get_runtime(pid)
        self.assertEqual((rt["streak_count"], rt["day"]), (0, "2026-12-16"))

    def test_turned_off_behaves_like_before(self):
        self.clock.t = vn(2026, 12, 15, 23, 31)
        self.add_page("1566", interval_min=10, carry_over_until="")
        r = self.runner()
        r.start_all()
        self.run_tick(r)
        self.assertEqual(len(self.texts()), 1)
        self.clock.t = vn(2026, 12, 16, 0, 5)
        self.run_tick(r)
        self.assertEqual(len(self.texts()), 1, self.texts())  # qua 0 giờ: không nhắc, không "đã đọc hết"

    def test_work_hours_start_before_carry_time(self):
        self.clock.t = vn(2026, 12, 16, 7, 0)
        self.add_page("1566", interval_min=10, carry_over_until="10:00", work_hours_only=True,
                      work_start="08:00", work_end="17:00")
        r = self.runner()
        r.start_all()
        self.run_tick(r)
        self.assertEqual(self.texts(), [])           # trước giờ làm: không đọc, không nhắc
        self.clock.t = vn(2026, 12, 16, 8, 0)
        self.run_tick(r)
        self.assertEqual(len(self.texts()), 1)
        self.assertIn("1 khách từ tối qua", self.texts()[0])
        self.clock.t = vn(2026, 12, 16, 10, 5)
        self.run_tick(r)
        self.assertEqual(len(self.texts()), 1)

    def test_restart_before_carry_time_keeps_streak(self):
        self.clock.t = vn(2026, 12, 15, 23, 31)
        pid = self.add_page("1566", interval_min=10, carry_over_until="10:00")
        r = self.runner()
        r.start_all()
        self.run_tick(r)
        r.stop_all()
        self.clock.t = vn(2026, 12, 16, 8, 0)        # mở lại app sáng hôm sau: đợt nhắc của "hôm qua" còn hiệu lực
        r2 = self.runner()
        r2.start_all()
        self.assertEqual(r2.resumed()[pid][0], 1)
        self.run_tick(r2)
        self.assertIn("Nhắc lần 2", self.texts()[-1])

    def test_run_crossing_carry_time_never_reports_cleared(self):
        """Lượt bắt đầu 09:59:59 nhưng tới lúc đọc Facebook đã qua 10:00: vẫn đọc theo ngày nhắc lúc bắt đầu lượt,
        không được thấy 0 tin rồi báo "đã đọc hết" giả cho khách tối qua vẫn chưa được trả lời."""
        self.clock.t = vn(2026, 12, 15, 23, 31)
        pid = self.add_page("1566", interval_min=10, carry_over_until="10:00", notify_when_cleared=True)
        r = self.runner()
        r.start_all()
        self.run_tick(r)
        self.assertEqual(len(self.texts()), 1)
        self.clock.t = vn(2026, 12, 16, 9, 59, 59)
        real = core.in_work_hours

        def slow_run(cfg, now=None):  # gọi giữa lúc tính ngày nhắc và lúc đọc Facebook
            self.clock.t = vn(2026, 12, 16, 10, 0, 5)
            return real(cfg, now)
        with mock.patch.object(core, "in_work_hours", slow_run):
            self.run_tick(r)
        self.assertFalse([t for t in self.texts() if "Đã đọc hết" in t], self.texts())
        self.assertIn("Nhắc lần 2", self.texts()[-1])
        self.assertEqual(self.store.get_runtime(pid)["day"], "2026-12-15")

    def test_fetch_gets_page_setting(self):
        calls = []

        def fetch(page_id, token, now=None, carry_over_until=""):
            calls.append(carry_over_until)
            return {"khach": 0, "tin": 0, "times": None, "conv_ids": []}
        self.fetch = fetch
        self.add_page("1566", carry_over_until="09:30")
        r = self.runner()
        r.start_all()
        self.run_tick(r)
        self.assertEqual(calls, ["09:30"])


class CarryOverApiTests(twa.ApiCase):
    def test_page_setting_round_trip_and_validation(self):
        pid = self.add_page()
        status, page = self.call("GET", f"/api/pages/{pid}")
        self.assertEqual(page["carry_over_until"], "10:00")   # page mới mặc định bật tới 10:00
        status, page = self.call("PUT", f"/api/pages/{pid}", {"version": page["version"], "carry_over_until": "9:30"})
        self.assertEqual((status, page["carry_over_until"]), (200, "09:30"))
        status, page = self.call("PUT", f"/api/pages/{pid}", {"version": page["version"], "carry_over_until": ""})
        self.assertEqual((status, page["carry_over_until"]), (200, ""))
        status, body = self.call("PUT", f"/api/pages/{pid}", {"version": page["version"], "carry_over_until": "25:00"})
        self.assertEqual((status, body["code"]), (400, "bad_input"))
        status, body = self.call("PUT", f"/api/pages/{pid}", {"version": page["version"], "carry_over_until": 10})
        self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
