"""Thống kê khách mới: gieo hội thoại cũ, tự đếm lần đầu thấy, số Facebook (insights), đọc bù hằng ngày, tóm tắt."""
import os
import shutil
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_servers  # noqa: E402

fake_servers.isolate_env()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import core  # noqa: E402
import new_customer_stats as ncs  # noqa: E402
from store import Store  # noqa: E402

VN = core.VN_TZ
NOW = datetime(2026, 12, 15, 10, 0, tzinfo=VN)


def vn(y, m, d, hh=0, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=VN)


class StatsCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nhactin-stats-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.store = Store(os.path.join(self.dir, "nhactin.db"))
        self.addCleanup(self.store.close)
        self.pid = self.store.add_page({"fb_page_id": "1566", "name": "A", "token": "x" * 30}, [])
        self.page = self.store.get_page(self.pid)

    def self_count(self, day, pid=None):
        return self.store.daily_new(pid or self.pid, day, day).get((day, "self"), 0)

    def seed(self, ids=("old1", "old2"), now=NOW):
        return ncs.seed_page(self.store, self.pid, "1566", "x" * 30, now,
                             fetch_ids=lambda *a, **k: [(i, now) for i in ids])


class SeedAndSeenTests(StatsCase):
    def test_seed_marks_existing_and_sets_seeded_at(self):
        calls = []

        def fetch_ids(page_id, token, since_utc, max_pages=40):
            calls.append((page_id, token, since_utc, max_pages))
            return [("old1", NOW), ("old2", NOW - timedelta(days=200))]

        n = ncs.seed_page(self.store, self.pid, "1566", "x" * 30, NOW, fetch_ids=fetch_ids)
        self.assertEqual(n, 2)
        self.assertEqual(calls[0][:2], ("1566", "x" * 30))
        self.assertEqual(calls[0][3], 40)
        self.assertLess(calls[0][2], NOW - timedelta(days=365))
        self.assertEqual(self.store.get_runtime(self.pid)["seeded_at"], NOW.isoformat())
        self.assertEqual(ncs.record_seen(self.store, self.pid, ["old1", "old2"], NOW), 0)
        self.assertEqual(self.store.daily_new(self.pid, "2026-01-01", "2026-12-31"), {})

    def test_record_seen_noop_before_seeding(self):
        self.assertEqual(ncs.record_seen(self.store, self.pid, ["n1"], NOW), 0)
        self.assertEqual(self.store.daily_new(self.pid, "2026-01-01", "2026-12-31"), {})
        self.seed(ids=())
        self.assertEqual(ncs.record_seen(self.store, self.pid, ["n1"], NOW), 1)  # chưa bị lưu trước đó

    def test_first_sighting_counts_once(self):
        self.seed()
        self.assertEqual(ncs.record_seen(self.store, self.pid, ["n1", "old1"], NOW), 1)
        self.assertEqual(self.self_count("2026-12-15"), 1)
        self.assertEqual(ncs.record_seen(self.store, self.pid, ["n1"], NOW + timedelta(hours=1)), 0)
        self.assertEqual(ncs.record_seen(self.store, self.pid, ["n2", "n3"], NOW), 2)
        self.assertEqual(self.self_count("2026-12-15"), 3)

    def test_conversation_outside_seed_window_counts_on_first_sighting(self):  # S-53
        self.seed(ids=[f"old{i}" for i in range(1000)])
        self.assertEqual(ncs.record_seen(self.store, self.pid, ["very-old-returning"], NOW), 1)
        self.assertEqual(self.self_count("2026-12-15"), 1)

    def test_explicit_day(self):
        self.seed()
        ncs.record_seen(self.store, self.pid, ["n1"], NOW, day="2026-12-14")
        self.assertEqual(self.self_count("2026-12-14"), 1)
        self.assertEqual(self.self_count("2026-12-15"), 0)


class DailyJobTests(StatsCase):
    def setUp(self):
        super().setUp()
        self.seed()
        self.insight_calls = []
        self.id_calls = []
        self.insights = {}
        self.ids = []

    def fake_insights(self, page_id, token, since_day, until_day):
        self.insight_calls.append((page_id, since_day, until_day))
        if isinstance(self.insights, BaseException):
            raise self.insights
        return dict(self.insights)

    def fake_ids(self, page_id, token, since_utc, max_pages=40):
        self.id_calls.append((page_id, since_utc))
        if isinstance(self.ids, BaseException):
            raise self.ids
        return list(self.ids)

    def run_job(self, now, page=None):
        return ncs.daily_job(self.store, page or self.page, now, fetch_insights=self.fake_insights,
                             fetch_ids=self.fake_ids)

    def test_insights_fill_missing_days(self):
        self.store.upsert_daily_new(self.pid, "2026-12-10", "api", 9)
        self.insights = {"2026-12-10": 1, "2026-12-11": 4, "2026-12-14": 2}
        self.assertEqual(self.run_job(NOW), {"ok": True, "rate_limited": False})
        self.assertEqual(self.insight_calls, [("1566", "2026-09-16", "2026-12-14")])
        got = self.store.daily_new(self.pid, "2026-09-01", "2026-12-31")
        self.assertEqual(got[("2026-12-10", "api")], 9)  # đã có → giữ nguyên
        self.assertEqual(got[("2026-12-11", "api")], 4)
        self.assertEqual(got[("2026-12-14", "api")], 2)
        self.assertEqual(self.store.get_runtime(self.pid)["insights_ok"], 1)

    def test_insights_refused_keeps_self_count(self):  # S-59
        ncs.record_seen(self.store, self.pid, ["n1"], NOW - timedelta(days=1))
        self.insights = core.FbError(10, "(#10) Requires read_insights")
        self.assertEqual(self.run_job(NOW), {"ok": True, "rate_limited": False})
        self.assertEqual(self.store.get_runtime(self.pid)["insights_ok"], 0)
        self.assertEqual(self.self_count("2026-12-14"), 1)

    def test_insights_empty_marks_not_ok(self):
        self.insights = {}
        self.assertTrue(self.run_job(NOW)["ok"])
        self.assertEqual(self.store.get_runtime(self.pid)["insights_ok"], 0)

    def test_catch_up_counts_by_updated_day(self):
        now = vn(2026, 12, 17, 0, 5)
        self.ids = [("n1", vn(2026, 12, 16, 23, 30).astimezone(timezone.utc)),
                    ("n2", vn(2026, 12, 17, 0, 2).astimezone(timezone.utc)), ("old1", now)]
        self.assertTrue(self.run_job(now)["ok"])
        self.assertEqual(self.id_calls, [("1566", vn(2026, 12, 16))])
        self.assertEqual(self.self_count("2026-12-16"), 1)
        self.assertEqual(self.self_count("2026-12-17"), 1)

    def test_catch_up_on_disabled_page(self):
        self.store.set_page_enabled(self.pid, False)
        now = vn(2026, 12, 17, 0, 5)
        self.ids = [("n1", vn(2026, 12, 16, 22, 0))]
        self.assertTrue(self.run_job(now, page=self.store.get_page(self.pid))["ok"])
        self.assertEqual(self.self_count("2026-12-16"), 1)

    def test_monitor_and_catch_up_count_once(self):  # S-54
        ncs.record_seen(self.store, self.pid, ["n1"], vn(2026, 12, 16, 15, 0))
        now = vn(2026, 12, 17, 0, 5)
        self.ids = [("n1", vn(2026, 12, 16, 15, 0))]
        self.run_job(now)
        self.assertEqual(self.self_count("2026-12-16"), 1)

    def test_network_error_not_ok(self):  # S-24
        self.ids = core.NetError("Lỗi mạng")
        self.assertEqual(self.run_job(NOW), {"ok": False, "rate_limited": False})
        self.ids = []
        self.insights = core.NetError("Lỗi mạng")
        self.assertEqual(self.run_job(NOW), {"ok": False, "rate_limited": False})

    def test_rate_limit(self):
        self.ids = core.FbError(4, "Application request limit reached")
        self.assertEqual(self.run_job(NOW), {"ok": False, "rate_limited": True})
        self.ids = []
        self.insights = core.FbError(17, "User request limit reached")
        self.assertEqual(self.run_job(NOW), {"ok": False, "rate_limited": True})

    def test_token_error_not_ok(self):
        self.ids = core.FbError(190, "bad")
        self.assertEqual(self.run_job(NOW), {"ok": False, "rate_limited": False})


class SummaryTests(StatsCase):
    TODAY = "2026-12-17"  # thứ Năm; tuần bắt đầu thứ Hai 2026-12-14

    def fill_self(self, start, end, value=1):
        d = date.fromisoformat(start)
        while d <= date.fromisoformat(end):
            self.store.upsert_daily_new(self.pid, d.isoformat(), "self", value)
            d += timedelta(days=1)

    def fill_api(self, start, end, value=2):
        d = date.fromisoformat(start)
        while d <= date.fromisoformat(end):
            self.store.upsert_daily_new(self.pid, d.isoformat(), "api", value)
            d += timedelta(days=1)

    def test_numbers_and_shape(self):
        self.fill_self("2026-09-01", self.TODAY)
        self.store.upsert_daily_new(self.pid, "2026-12-15", "api", 5)  # api được ưu tiên trong ngày đó
        s = ncs.summary(self.store, self.pid, self.TODAY)
        self.assertEqual(s["this_week"], 1 + 5 + 1 + 1)
        self.assertEqual(s["this_month"], 17 - 1 + 5)
        self.assertEqual(s["avg_4w"], 7)
        self.assertEqual(s["avg_3m"], round((30 + 31 + 30) / 3, 1))
        self.assertEqual(len(s["weeks"]), 12)
        self.assertEqual(s["weeks"][0], {"start": "2026-09-28", "value": 7})
        self.assertEqual(s["weeks"][-1], {"start": "2026-12-14", "value": 8})
        self.assertEqual([m["start"] for m in s["months"]],
                         ["2026-07-01", "2026-08-01", "2026-09-01", "2026-10-01", "2026-11-01", "2026-12-01"])
        self.assertEqual([m["value"] for m in s["months"]], [0, 0, 30, 31, 30, 21])
        self.assertEqual(s["source"], "mixed")

    def test_source_self_and_api(self):
        self.fill_self("2026-09-01", self.TODAY)
        self.assertEqual(ncs.summary(self.store, self.pid, self.TODAY)["source"], "self")
        self.fill_api("2026-09-17", "2026-12-16")  # 90 ngày đã trọn
        s = ncs.summary(self.store, self.pid, self.TODAY)
        self.assertEqual(s["source"], "api")
        self.assertEqual(s["this_week"], 2 * 3 + 1)  # hôm nay chưa có số Facebook → tự đếm

    def test_gap_shows_zero(self):  # S-56
        self.fill_self("2026-11-09", "2026-11-15", 3)
        self.fill_self("2026-12-07", "2026-12-13", 2)
        s = ncs.summary(self.store, self.pid, self.TODAY)
        values = {w["start"]: w["value"] for w in s["weeks"]}
        self.assertEqual(values["2026-11-09"], 21)
        self.assertEqual(values["2026-11-16"], 0)
        self.assertEqual(values["2026-11-23"], 0)
        self.assertEqual(values["2026-11-30"], 0)
        self.assertEqual(values["2026-12-07"], 14)
        self.assertEqual(s["avg_4w"], round((0 + 0 + 0 + 14) / 4, 1))

    def test_empty_page(self):
        s = ncs.summary(self.store, self.pid, self.TODAY)
        self.assertEqual((s["this_week"], s["this_month"], s["avg_4w"], s["avg_3m"], s["source"]), (0, 0, 0, 0, "self"))


if __name__ == "__main__":
    unittest.main()
