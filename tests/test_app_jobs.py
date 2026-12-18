"""Việc nền (app_jobs): một luồng + hàng đợi, gieo trước khi đếm, chạy một lần mỗi ngày, thử lại 10/20/40/60 phút,
bị giới hạn thì chờ sang ngày, báo cáo tuần sau khi đọc tin, topic_jobs chỉ nạp khi cần."""
import os
import shutil
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_servers  # noqa: E402

fake_servers.isolate_env()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import core  # noqa: E402
from app_jobs import Jobs  # noqa: E402
from store import Store  # noqa: E402

VN = core.VN_TZ
T0 = datetime(2026, 12, 15, 0, 5, tzinfo=VN)
OK = {"ok": True, "rate_limited": False}
FAIL = {"ok": False, "rate_limited": False}


class FakeClock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


class FakeLog:
    def __init__(self):
        self.lines = []

    def __call__(self, text, detail=None, section=None, page_id=None, level="info"):
        self.lines.append((page_id, str(text), detail))


class FakeStats:
    def __init__(self):
        self.calls = []
        self.results = []
        self._lock = threading.Lock()

    def seed_page(self, store, page_id, fb_page_id, token, now):
        self.calls.append(("seed", page_id))
        store.save_runtime(page_id, seeded_at=now.isoformat())
        return 0

    def daily_job(self, store, page, now):
        self.calls.append(("daily", page["id"]))
        r = self.results.pop(0) if self.results else OK
        if isinstance(r, BaseException):
            raise r
        return r


class FakeTopics:
    def __init__(self, calls=None):
        self.calls = calls if calls is not None else []
        self.raise_for = set()
        self.result = {"ok": True, "conversations": 0}

    def collect_and_classify(self, store, page, now):
        self.calls.append(("collect", page["id"]))
        if page["id"] in self.raise_for:
            raise RuntimeError("topic boom")
        return dict(self.result)

    def send_weekly_if_due(self, store, page, now, send):
        self.calls.append(("weekly", page["id"]))
        return False


class JobsCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nhactin-jobs-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.store = Store(os.path.join(self.dir, "nhactin.db"))
        self.addCleanup(self.store.close)
        self.clock = FakeClock()
        self.log = FakeLog()
        self.stats = FakeStats()
        self.topics = FakeTopics(self.stats.calls)  # chung một danh sách → kiểm tra thứ tự

    def add_page(self, fb_id, seeded=True, **fields):
        f = {"fb_page_id": fb_id, "name": f"Page {fb_id}", "token": "x" * 30}
        f.update(fields)
        pid = self.store.add_page(f, [])
        if seeded:
            self.store.save_runtime(pid, seeded_at=(T0 - timedelta(days=3)).isoformat())
        return pid

    def jobs(self, topics="fake"):
        j = Jobs(self.store, self.log, send=lambda cfg, text: [], clock=self.clock, stats=self.stats,
                 topics=self.topics if topics == "fake" else topics)
        j.start()
        self.addCleanup(j.stop)
        return j

    def tick(self, j):
        j.tick()
        self.assertTrue(j.wait_idle(5))

    def calls(self, kind=None):
        return [c for c in self.stats.calls if kind is None or c[0] == kind]


class DailyTests(JobsCase):
    def test_once_per_day_and_topic_isolation(self):  # S-12
        a = self.add_page("1001", topics_enabled=True)
        b = self.add_page("1002", topics_enabled=True)
        c = self.add_page("1003")  # tắt chủ đề
        self.topics.raise_for.add(a)
        j = self.jobs()
        self.tick(j)
        self.assertEqual(self.calls("daily"), [("daily", a), ("daily", b), ("daily", c)])
        self.assertEqual(self.calls("collect"), [("collect", a), ("collect", b)])
        self.assertEqual(self.calls("weekly"), [("weekly", b)])
        self.assertEqual(self.store.get_runtime(b)["jobs_day"], "2026-12-15")
        self.assertEqual(self.store.get_runtime(c)["jobs_day"], "2026-12-15")
        self.assertIsNone(self.store.get_runtime(a)["jobs_day"])  # chủ đề lỗi → chưa xong
        self.assertTrue(any(line[0] == a for line in self.log.lines))
        self.stats.calls.clear()
        self.clock.t = T0 + timedelta(hours=1)
        self.tick(j)
        self.assertEqual(self.calls("daily"), [("daily", a)])  # a thử lại sau backoff 10 phút
        self.stats.calls.clear()
        self.topics.raise_for.clear()
        self.clock.t = T0 + timedelta(days=1)
        self.tick(j)
        self.assertEqual(self.calls("daily"), [("daily", a), ("daily", b), ("daily", c)])

    def test_disabled_page_still_counted_tokenless_skipped(self):
        a = self.add_page("1001", enabled=False)
        self.add_page("1002", token="")
        self.tick(self.jobs())
        self.assertEqual(self.calls("daily"), [("daily", a)])

    def test_unseeded_page_seeded_before_daily(self):
        a = self.add_page("1001", seeded=False)
        self.tick(self.jobs())
        self.assertEqual(self.calls(), [("seed", a), ("daily", a)])

    def test_failure_backoff_then_success(self):  # S-24
        a = self.add_page("1001")
        self.stats.results = [FAIL, FAIL, FAIL]
        j = self.jobs()
        t = T0
        for minutes in (10, 20, 40):
            self.clock.t = t
            self.tick(j)
            rt = self.store.get_runtime(a)
            self.assertEqual(rt["jobs_retry_at"], (t + timedelta(minutes=minutes)).isoformat())
            self.assertIsNone(rt["jobs_day"])
            self.clock.t = t + timedelta(minutes=minutes - 1)
            n = len(self.calls("daily"))
            self.tick(j)
            self.assertEqual(len(self.calls("daily")), n)  # chưa tới giờ thử lại
            t = t + timedelta(minutes=minutes, seconds=1)
        self.clock.t = t
        self.tick(j)
        rt = self.store.get_runtime(a)
        self.assertEqual((rt["jobs_day"], rt["jobs_retry_at"]), ("2026-12-15", None))
        self.assertEqual(len(self.calls("daily")), 4)

    def test_backoff_caps_at_sixty(self):
        a = self.add_page("1001")
        self.stats.results = [FAIL] * 5
        j = self.jobs()
        t = T0
        for minutes in (10, 20, 40, 60, 60):
            self.clock.t = t
            self.tick(j)
            self.assertEqual(self.store.get_runtime(a)["jobs_retry_at"], (t + timedelta(minutes=minutes)).isoformat())
            t = t + timedelta(minutes=minutes)

    def test_exception_counts_as_failure(self):
        a = self.add_page("1001")
        self.stats.results = [core.NetError("down")]
        self.tick(self.jobs())
        self.assertEqual(self.store.get_runtime(a)["jobs_retry_at"], (T0 + timedelta(minutes=10)).isoformat())

    def test_rate_limit_waits_until_next_day(self):
        a = self.add_page("1001")
        self.stats.results = [{"ok": False, "rate_limited": True}]
        j = self.jobs()
        self.tick(j)
        self.assertEqual(self.store.get_runtime(a)["jobs_retry_at"],
                         datetime(2026, 12, 16, 0, 0, tzinfo=VN).isoformat())
        self.clock.t = datetime(2026, 12, 15, 23, 59, tzinfo=VN)
        self.tick(j)
        self.assertEqual(len(self.calls("daily")), 1)
        self.clock.t = datetime(2026, 12, 16, 0, 0, 30, tzinfo=VN)
        self.tick(j)
        self.assertEqual(len(self.calls("daily")), 2)

    def test_rate_limit_exception_from_seed(self):
        a = self.add_page("1001", seeded=False)
        self.stats.seed_page = mock.Mock(side_effect=core.FbError(4, "limit"))
        self.tick(self.jobs())
        self.assertEqual(self.store.get_runtime(a)["jobs_retry_at"],
                         datetime(2026, 12, 16, 0, 0, tzinfo=VN).isoformat())
        self.assertEqual(self.calls("daily"), [])

    def test_restart_same_day_no_repeat(self):
        self.add_page("1001", topics_enabled=True)
        self.tick(self.jobs())
        self.stats.calls.clear()
        self.tick(self.jobs())
        self.assertEqual(self.stats.calls, [])

    def test_monday_collect_before_weekly(self):  # S-76
        self.clock.t = datetime(2026, 12, 14, 0, 0, 30, tzinfo=VN)
        a = self.add_page("1001", topics_enabled=True)
        self.tick(self.jobs())
        self.assertEqual(self.calls(), [("daily", a), ("collect", a), ("weekly", a)])

    def test_no_content_permission_counts_as_done(self):  # S-60
        a = self.add_page("1001", topics_enabled=True)
        self.topics.result = {"ok": False, "conversations": 0, "reason": "no_content_permission"}
        self.tick(self.jobs())
        self.assertEqual(self.store.get_runtime(a)["jobs_day"], "2026-12-15")

    def test_topic_failure_no_weekly_and_backoff(self):
        a = self.add_page("1001", topics_enabled=True)
        self.topics.result = {"ok": False, "conversations": 0}
        self.tick(self.jobs())
        self.assertEqual(self.calls("weekly"), [])
        rt = self.store.get_runtime(a)
        self.assertIsNone(rt["jobs_day"])
        self.assertEqual(rt["jobs_retry_at"], (T0 + timedelta(minutes=10)).isoformat())

    def test_purge_once_per_day(self):
        self.add_page("1001")
        with mock.patch.object(self.store, "purge_old", wraps=self.store.purge_old) as purge:
            j = self.jobs()
            self.tick(j)
            self.tick(j)
            self.assertEqual(purge.call_args_list, [mock.call("2026-12-15")])
            self.clock.t = T0 + timedelta(days=1)
            self.tick(j)
            self.assertEqual(purge.call_count, 2)

    def test_tick_coalesces(self):
        self.add_page("1001")
        j = Jobs(self.store, self.log, clock=self.clock, stats=self.stats, topics=self.topics)
        for _ in range(5):
            j.tick()  # chưa start: chỉ một việc "daily" nằm trong hàng đợi
        self.assertEqual(j._queue.qsize(), 1)
        j.start()
        self.addCleanup(j.stop)
        self.assertTrue(j.wait_idle(5))
        self.assertEqual(len(self.calls("daily")), 1)


class OnDemandTests(JobsCase):
    def test_run_topics_now_and_seed_page_enqueue_only(self):
        a = self.add_page("1001", topics_enabled=True)
        gate = threading.Event()
        orig = self.topics.collect_and_classify

        def slow(store, page, now):
            gate.wait(5)
            return orig(store, page, now)

        self.topics.collect_and_classify = slow
        j = self.jobs()
        j.run_topics_now(a)   # trả về ngay dù việc đang bị chặn
        j.seed_page(a)
        gate.set()
        self.assertTrue(j.wait_idle(5))
        self.assertEqual(self.calls(), [("collect", a), ("seed", a)])
        self.assertIsNone(self.store.get_runtime(a)["jobs_day"])

    def test_on_demand_errors_are_logged(self):
        a = self.add_page("1001", topics_enabled=True)
        self.topics.raise_for.add(a)
        j = self.jobs()
        j.run_topics_now(a)
        j.run_topics_now(9999)  # page không tồn tại
        self.assertTrue(j.wait_idle(5))
        self.assertTrue(any(line[0] == a for line in self.log.lines))


class LazyTopicsTests(JobsCase):
    def test_topic_jobs_not_imported_at_construction(self):
        if "topic_jobs" in sys.modules:
            self.skipTest("topic_jobs đã được nạp bởi test khác")
        Jobs(self.store, self.log)
        self.assertNotIn("topic_jobs", sys.modules)

    def test_lazy_import_used_on_first_topic_page(self):
        a = self.add_page("1001", topics_enabled=True)
        fake = FakeTopics(self.stats.calls)
        with mock.patch.dict(sys.modules, {"topic_jobs": fake}):
            self.tick(self.jobs(topics=None))
        self.assertEqual(self.calls(), [("daily", a), ("collect", a), ("weekly", a)])

    def test_missing_topic_jobs_logged_once_stats_still_done(self):
        a = self.add_page("1001", topics_enabled=True)
        b = self.add_page("1002", topics_enabled=True)
        with mock.patch.dict(sys.modules, {"topic_jobs": None}):  # import → ImportError
            j = self.jobs(topics=None)
            self.tick(j)
        self.assertEqual(self.calls("daily"), [("daily", a), ("daily", b)])
        self.assertEqual(self.store.get_runtime(a)["jobs_day"], "2026-12-15")
        self.assertEqual(sum(1 for line in self.log.lines if "chủ đề" in line[1].lower()), 1)


if __name__ == "__main__":
    unittest.main()
