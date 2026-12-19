"""Bộ chạy nhiều page (page_runner): cfg phẳng cho core.Monitor, lưu đợt nhắc trong CSDL, cô lập lỗi từng page,
chống gửi trùng (lỗi ghi CSDL, sửa page giữa lượt, xoá page giữa lượt), qua 0 giờ không báo "đã đọc hết" giả."""
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_servers  # noqa: E402

fake_servers.isolate_env()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import core  # noqa: E402
import page_runner  # noqa: E402
from page_runner import PageRunner  # noqa: E402
from store import Store  # noqa: E402

VN = core.VN_TZ
T0 = datetime(2026, 12, 15, 9, 0, tzinfo=VN)
ZALO = "z" * 25
UNREAD = {"khach": 1, "tin": 2, "times": None, "conv_ids": ["c1", "c2"]}
ZERO = {"khach": 0, "tin": 0, "times": None, "conv_ids": ["c1"]}


def wait_for(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.005)
    return cond()


class FakeClock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t

    def advance(self, **kw):
        self.t = self.t + timedelta(**kw)


class FakeLog:
    def __init__(self):
        self.lines = []

    def __call__(self, text, detail=None, section=None, page_id=None, level="info"):
        self.lines.append((page_id, str(text), detail))


class FakeFetch:
    """fetch(fb_page_id, token, now=…): theo fb_page_id trả về summary, ném lỗi, hoặc chờ một Event."""

    def __init__(self):
        self.result = {}
        self.calls = []
        self.carry = []
        self.blockers = {}
        self.entered = {}
        self._lock = threading.Lock()

    def block(self, fb_id):
        self.blockers[fb_id] = threading.Event()
        self.entered[fb_id] = threading.Event()
        return self.blockers[fb_id]

    def count(self, fb_id):
        with self._lock:
            return sum(1 for c in self.calls if c[0] == fb_id)

    def __call__(self, page_id, token, now=None, carry_over_until=""):
        with self._lock:
            self.calls.append((page_id, token, now))
            self.carry.append(carry_over_until)
        if page_id in self.entered:
            self.entered[page_id].set()
        if page_id in self.blockers:
            self.blockers[page_id].wait(10)
        r = self.result.get(page_id, ZERO)
        if isinstance(r, BaseException):
            raise r
        return dict(r)


class FakeSend:
    def __init__(self):
        self.sent = []
        self._lock = threading.Lock()

    def __call__(self, cfg, text):
        with self._lock:
            self.sent.append((cfg["page_id"], cfg["zalo_chat_ids"], text))
        return []

    def of(self, fb_id):
        with self._lock:
            return [s for s in self.sent if s[0] == fb_id]


class RunnerCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nhactin-runner-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.store = Store(os.path.join(self.dir, "nhactin.db"))
        self.addCleanup(self.store.close)
        self.store.update_settings({"zalo_token": ZALO, "station_name": "Quầy 1",
                                    "tpl_remind": "", "tpl_cleared": ""}, 1)
        self.clock = FakeClock()
        self.log = FakeLog()
        self.fetch = FakeFetch()
        self.send = FakeSend()
        self.seen = []
        self._n = 0

    def add_page(self, fb_id, name=None, recipients=None, **fields):
        self._n += 1
        if recipients is None:
            recipients = [self.store.add_recipient(f"chat-{fb_id}", f"Nhận {fb_id}")]
        # carry_over_until "" = tắt nhắc tin tồn qua đêm → các test cũ giữ đúng hành vi bản 2.0
        f = {"fb_page_id": fb_id, "name": name or f"Page {fb_id}", "token": "x" * 30,
             "work_hours_only": False, "interval_min": 10, "carry_over_until": ""}
        f.update(fields)
        return self.store.add_page(f, recipients)

    def runner(self, on_seen=None, max_workers=4, store=None):
        r = PageRunner(store or self.store, self.log, send=self.send, fetch=self.fetch,
                       get_name=lambda pid, tok: "Tên từ Facebook", clock=self.clock,
                       max_workers=max_workers, on_seen=on_seen)
        self.addCleanup(r.shutdown)
        self.addCleanup(r.wait_idle, 5)
        return r

    def run_tick(self, r):
        r.tick()
        self.assertTrue(r.wait_idle(5))

    def state_of(self, r, page_id):
        return next(s for s in r.states() if s["id"] == page_id)


# ------------------------------------------------------------------ cfg phẳng

class PageCfgTests(RunnerCase):
    def test_flat_cfg_shared_template(self):
        r1 = self.store.add_recipient("c1", "Sale")
        r2 = self.store.add_recipient("c2", "")
        pid = self.add_page("1566", name="Shop Mẫu", recipients=[r1, r2], interval_min=7, gop_phut=20,
                            work_hours_only=True, work_start="08:30", work_end="17:00",
                            notify_when_cleared=False, tpl_remind="RIENG {page}")
        self.store.update_settings({"tpl_remind": "CHUNG {page}", "tpl_cleared": "HET {page}"}, 2)
        cfg = self.runner().page_cfg(pid)
        self.assertEqual(cfg["page_id"], "1566")
        self.assertEqual(cfg["page_token"], "x" * 30)
        self.assertEqual(cfg["zalo_token"], ZALO)
        self.assertEqual(cfg["zalo_chat_ids"], "c1,c2")
        self.assertEqual(cfg["zalo_labels"], {"c1": "Sale"})
        self.assertEqual((cfg["interval_min"], cfg["gop_phut"]), (7, 20))
        self.assertEqual((cfg["work_hours_only"], cfg["work_start"], cfg["work_end"]), (True, "08:30", "17:00"))
        self.assertIs(cfg["notify_when_cleared"], False)
        self.assertEqual((cfg["tpl_remind"], cfg["tpl_cleared"]), ("CHUNG {page}", "HET {page}"))
        self.assertEqual(cfg["station_name"], "Quầy 1")
        self.assertEqual(cfg["page_name_cache"], "Shop Mẫu")
        self.assertEqual(core.validate_config(cfg), [])

    def test_custom_template_and_fresh_read(self):
        pid = self.add_page("1566", tpl_mode="custom", tpl_remind="RIENG", tpl_cleared="HET RIENG")
        r = self.runner()
        cfg = r.page_cfg(pid)
        self.assertEqual((cfg["tpl_remind"], cfg["tpl_cleared"]), ("RIENG", "HET RIENG"))
        self.store.update_page(pid, {"interval_min": 3}, self.store.get_page(pid)["version"])
        self.assertEqual(r.page_cfg(pid)["interval_min"], 3)

    def test_zero_recipients_not_started(self):
        lonely = self.add_page("1001", recipients=[])
        ok = self.add_page("1002")
        r = self.runner()
        self.assertIn("Chưa có nơi nhận Zalo nào (bấm Lấy ID…).", core.validate_config(r.page_cfg(lonely)))
        self.assertEqual(r.start_all(), [ok])
        self.assertEqual(self.state_of(r, lonely)["status"], "no_recipient")
        self.run_tick(r)
        self.assertEqual(self.fetch.count("1001"), 0)
        self.assertEqual(self.fetch.count("1002"), 1)

    def test_recipient_added_later_reload_starts_page(self):
        pid = self.add_page("1001", recipients=[])
        r = self.runner()
        r.start_all()
        rid = self.store.add_recipient("c9", "Mới")
        self.store.update_page(pid, {}, self.store.get_page(pid)["version"], recipient_ids=[rid])
        r.reload_page(pid)
        self.run_tick(r)
        self.assertEqual(self.fetch.count("1001"), 1)


# ------------------------------------------------------------------ lưu đợt nhắc, lỗi CSDL, qua ngày

class PersistenceTests(RunnerCase):
    def test_restart_mid_streak_continues_count(self):
        pid = self.add_page("1566")
        self.fetch.result["1566"] = UNREAD
        r1 = self.runner()
        r1.start_all()
        self.run_tick(r1)
        self.assertIn("Nhắc lần 1", self.send.sent[-1][2])
        r1.stop_all()
        self.clock.advance(minutes=3)
        r2 = self.runner()
        r2.start_all()
        self.assertEqual(r2.resumed(), {pid: (1, T0)})
        self.run_tick(r2)
        self.assertIn("Nhắc lần 2", self.send.sent[-1][2])
        self.assertEqual(self.store.get_runtime(pid)["streak_count"], 2)

    def test_runtime_from_yesterday_ignored(self):
        pid = self.add_page("1566")
        self.store.save_runtime(pid, day="2026-12-14", streak_count=3, streak_start=T0 - timedelta(days=1),
                                last_msgs=4)
        self.fetch.result["1566"] = UNREAD
        r = self.runner()
        r.start_all()
        self.assertEqual(r.resumed(), {})
        self.run_tick(r)
        self.assertIn("Nhắc lần 1", self.send.sent[-1][2])

    def test_reset_after_read_persisted(self):
        pid = self.add_page("1566")
        self.fetch.result["1566"] = UNREAD
        r = self.runner()
        r.start_all()
        self.run_tick(r)
        self.fetch.result["1566"] = ZERO
        self.clock.advance(minutes=10)
        self.run_tick(r)
        rt = self.store.get_runtime(pid)
        self.assertEqual((rt["streak_count"], rt["streak_start"], rt["last_msgs"], rt["day"]),
                         (0, None, 0, "2026-12-15"))
        self.assertEqual(len(self.send.sent), 2)  # nhắc + đã đọc hết
        self.assertIn("Đã đọc hết", self.send.sent[-1][2])

    def test_db_error_never_escapes_and_next_run_set(self):
        pid = self.add_page("1566")
        self.fetch.result["1566"] = UNREAD
        r = self.runner()
        r.start_all()
        with mock.patch.object(self.store, "save_runtime", side_effect=sqlite3.OperationalError("database is locked")):
            self.run_tick(r)
            self.assertEqual(len(self.send.sent), 1)
            self.assertEqual(r._monitors[pid].next_run, T0 + timedelta(minutes=10))
            self.assertEqual(self.state_of(r, pid)["status"], "unread")

    def test_midnight_no_false_cleared_notice(self):
        self.clock.t = datetime(2026, 12, 15, 23, 58, tzinfo=VN)
        pid = self.add_page("1566", interval_min=3)
        self.fetch.result["1566"] = UNREAD
        r = self.runner()
        r.start_all()
        self.run_tick(r)
        self.assertEqual(len(self.send.sent), 1)
        self.clock.t = datetime(2026, 12, 16, 0, 1, tzinfo=VN)
        self.fetch.result["1566"] = {"khach": 0, "tin": 0, "times": None, "conv_ids": []}
        self.run_tick(r)
        self.assertEqual(self.fetch.count("1566"), 2)
        self.assertEqual(len(self.send.sent), 1, self.send.sent)
        rt = self.store.get_runtime(pid)
        self.assertEqual((rt["streak_count"], rt["day"]), (0, "2026-12-16"))
        self.assertEqual(self.state_of(r, pid)["status"], "ok")

    def test_overnight_shift_runs_both_sides_of_midnight(self):
        self.clock.t = datetime(2026, 12, 15, 23, 0, tzinfo=VN)
        self.add_page("1566", interval_min=60, work_hours_only=True, work_start="22:00", work_end="06:00")
        self.fetch.result["1566"] = UNREAD
        r = self.runner()
        r.start_all()
        self.run_tick(r)
        self.assertEqual(self.fetch.count("1566"), 1)
        self.clock.t = datetime(2026, 12, 16, 1, 0, tzinfo=VN)
        self.fetch.result["1566"] = {"khach": 0, "tin": 0, "times": None, "conv_ids": []}
        self.run_tick(r)
        self.assertEqual(self.fetch.count("1566"), 2)  # 01:00 vẫn trong ca
        self.assertEqual(len(self.send.sent), 1)       # không có tin "đã đọc hết" giả sau 0 giờ


# ------------------------------------------------------------------ cô lập + chống trùng

class SchedulerTests(RunnerCase):
    def test_token_error_on_one_page_does_not_stop_others(self):  # S-01, S-06
        a, b, c = self.add_page("1001"), self.add_page("1002"), self.add_page("1003")
        self.fetch.result.update({"1001": core.FbError(190, "bad"), "1002": UNREAD, "1003": UNREAD})
        r = self.runner()
        r.start_all()
        self.run_tick(r)
        self.assertEqual(len(self.send.of("1002")), 1)
        self.assertEqual(len(self.send.of("1003")), 1)
        alerts = self.send.of("1001")
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0][1], "chat-1001")
        self.assertIn("LỖI", alerts[0][2])
        self.assertEqual(self.state_of(r, a)["status"], "error")
        self.assertEqual(self.state_of(r, b)["status"], "unread")
        self.assertEqual(r.tray_state(), "error")
        self.assertEqual(self.store.get_runtime(a)["status"], "error")
        self.assertEqual(self.store.get_runtime(c)["khach"], 1)

    def test_hanging_page_does_not_block_others_nor_run_twice(self):  # S-02
        self.add_page("1001")
        self.add_page("1002")
        gate = self.fetch.block("1001")
        self.fetch.result["1002"] = UNREAD
        r = self.runner()
        r.start_all()
        r.tick()
        self.assertTrue(wait_for(lambda: len(self.send.of("1002")) == 1))
        self.assertTrue(self.fetch.entered["1001"].wait(5))
        r.tick()
        r.tick()
        self.assertEqual(self.fetch.count("1001"), 1)
        gate.set()
        self.assertTrue(r.wait_idle(5))
        self.assertEqual(self.fetch.count("1001"), 1)

    def test_fixed_token_clears_error_and_resets_alert_timer(self):  # S-03
        a = self.add_page("1001")
        self.fetch.result["1001"] = core.FbError(190, "bad")
        r = self.runner()
        r.start_all()
        self.run_tick(r)
        self.assertEqual(len(self.send.of("1001")), 1)
        self.fetch.result["1001"] = ZERO
        self.clock.advance(minutes=10)
        self.run_tick(r)
        self.assertEqual(self.state_of(r, a)["status"], "ok")
        self.fetch.result["1001"] = core.FbError(190, "bad")
        self.clock.advance(minutes=10)
        self.run_tick(r)
        self.assertEqual(len(self.send.of("1001")), 2)  # cảnh báo lại ngay, không chờ 1 giờ

    def test_network_down_every_page_warn_retry_two_minutes(self):  # S-22
        ids = [self.add_page(f"10{i:02d}") for i in range(3)]
        for i in range(3):
            self.fetch.result[f"10{i:02d}"] = core.NetError("Lỗi mạng: down")
        r = self.runner()
        r.start_all()
        self.run_tick(r)
        self.assertEqual(self.send.sent, [])
        for pid in ids:
            self.assertEqual(self.state_of(r, pid)["status"], "warn")
            self.assertEqual(r._monitors[pid].next_run, T0 + timedelta(minutes=2))
        self.assertEqual(self.store.get_runtime(ids[0])["next_run"], (T0 + timedelta(minutes=2)).isoformat())

    def test_fifteen_pages_keep_up(self):  # S-52
        for i in range(15):
            self.add_page(f"20{i:02d}", interval_min=1)
        r = self.runner()
        self.assertEqual(len(r.start_all()), 15)
        self.run_tick(r)
        self.clock.advance(minutes=1)
        self.run_tick(r)
        for i in range(15):
            self.assertEqual(self.fetch.count(f"20{i:02d}"), 2)

    def test_save_failure_after_send_no_resend(self):  # S-69
        self.add_page("1566")
        self.fetch.result["1566"] = UNREAD
        r = self.runner()
        r.start_all()
        with mock.patch.object(self.store, "save_runtime", side_effect=sqlite3.OperationalError("disk I/O error")):
            self.run_tick(r)
            self.clock.advance(seconds=1)
            self.run_tick(r)
        self.assertEqual(len(self.send.sent), 1)
        self.assertTrue(any("CSDL" in line[1] or "lưu" in line[1] for line in self.log.lines), self.log.lines)

    def test_reload_during_fetch_no_duplicate_no_swap(self):  # S-70
        a = self.add_page("1001")
        gate = self.fetch.block("1001")
        self.fetch.result["1001"] = UNREAD
        r = self.runner()
        r.start_all()
        m0 = r._monitors[a]
        r.tick()
        self.assertTrue(self.fetch.entered["1001"].wait(5))
        self.store.update_page(a, {"interval_min": 5}, self.store.get_page(a)["version"])
        r.reload_page(a)
        r.tick()
        gate.set()
        self.assertTrue(r.wait_idle(5))
        r.tick()
        self.assertTrue(r.wait_idle(5))
        self.assertEqual(len(self.send.of("1001")), 1)
        self.assertIs(r._monitors[a], m0)
        self.assertEqual(self.fetch.count("1001"), 1)
        self.assertEqual(m0.next_run, T0 + timedelta(minutes=5))

    def test_reload_idle_page_applies_new_interval(self):
        a = self.add_page("1001")
        r = self.runner()
        r.start_all()
        self.run_tick(r)
        self.assertEqual(r._monitors[a].next_run, T0 + timedelta(minutes=10))
        self.store.update_page(a, {"interval_min": 3}, self.store.get_page(a)["version"])
        r.reload_page(a)
        self.assertEqual(r._monitors[a].next_run, T0 + timedelta(minutes=3))

    def test_unexpected_exception_is_contained(self):
        a, b = self.add_page("1001"), self.add_page("1002")
        self.fetch.result.update({"1001": RuntimeError("boom"), "1002": UNREAD})
        r = self.runner()
        r.start_all()
        self.run_tick(r)
        self.assertEqual(self.state_of(r, a)["status"], "warn")
        self.assertEqual(r._monitors[a].next_run, T0 + timedelta(minutes=2))
        self.assertEqual(len(self.send.of("1002")), 1)
        self.assertTrue(any(line[0] == a for line in self.log.lines))

    def test_delete_during_fetch_drops_stale_writes(self):
        a = self.add_page("1001")
        gate = self.fetch.block("1001")
        self.fetch.result["1001"] = UNREAD
        r = self.runner()
        r.start_all()
        r.tick()
        self.assertTrue(self.fetch.entered["1001"].wait(5))
        writes = []
        orig = self.store.save_runtime

        def spy(page_id, **fields):
            writes.append(page_id)
            return orig(page_id, **fields)

        with mock.patch.object(self.store, "save_runtime", side_effect=spy):
            self.store.delete_page(a)
            r.reload_page(a)
            gate.set()
            self.assertTrue(r.wait_idle(5))
        self.assertNotIn(a, writes)
        self.assertEqual(self.store.get_runtime(a), {})
        self.assertNotIn(a, r._monitors)
        self.assertEqual(r.states(), [])

    def test_check_now_during_run_is_replayed(self):
        a = self.add_page("1001")
        gate = self.fetch.block("1001")
        r = self.runner()
        r.start_all()
        r.tick()
        self.assertTrue(self.fetch.entered["1001"].wait(5))
        self.assertTrue(r.check_now(a))
        gate.set()
        self.assertTrue(r.wait_idle(5))
        self.run_tick(r)  # đồng hồ không đổi: chạy lại nhờ check_now
        self.assertEqual(self.fetch.count("1001"), 2)

    def test_check_now_idle_and_unknown(self):
        a = self.add_page("1001")
        r = self.runner()
        self.assertFalse(r.check_now(a))  # chưa chạy
        r.start_all()
        self.run_tick(r)
        self.assertTrue(r.check_now(a))
        self.run_tick(r)
        self.assertEqual(self.fetch.count("1001"), 2)

    def test_fetch_receives_clock_now(self):
        self.add_page("1001")
        r = self.runner()
        r.start_all()
        self.run_tick(r)
        self.assertEqual(self.fetch.calls[0], ("1001", "x" * 30, T0))


# ------------------------------------------------------------------ bật/tắt, trạng thái, tự đếm khách

class ControlTests(RunnerCase):
    def test_no_pages(self):  # S-51
        r = self.runner()
        self.assertEqual(r.start_all(), [])
        r.tick()
        self.assertTrue(r.wait_idle(1))
        self.assertEqual(r.states(), [])
        self.assertEqual(r.tray_state(), "off")

    def test_start_all_only_enabled_and_stop_all_keeps_enabled(self):
        a, b = self.add_page("1001"), self.add_page("1002", enabled=False)
        self.store.update_settings({"start_monitoring_on_open": "0"}, 2)  # không bao giờ được đọc
        r = self.runner()
        self.assertEqual(r.start_all(), [a])
        self.assertEqual(self.state_of(r, b)["status"], "off")
        self.assertEqual(r.tray_state(), "ok")
        self.assertEqual(sorted(r.stop_all()), [a])
        self.assertTrue(self.store.get_page(a)["enabled"])
        self.assertEqual(r.tray_state(), "off")
        self.assertEqual(self.state_of(r, a)["status"], "off")

    def test_set_enabled_persists_and_starts_stops(self):
        a = self.add_page("1001", enabled=False)
        r = self.runner()
        r.start_all()
        self.assertTrue(r.set_enabled(a, True)["changed"])
        self.assertTrue(self.store.get_page(a)["enabled"])
        self.assertFalse(r.set_enabled(a, True)["changed"])
        self.run_tick(r)
        self.assertEqual(self.fetch.count("1001"), 1)
        self.assertTrue(r.set_enabled(a, False)["changed"])
        self.assertFalse(self.store.get_page(a)["enabled"])
        self.clock.advance(minutes=30)
        self.run_tick(r)
        self.assertEqual(self.fetch.count("1001"), 1)
        self.assertEqual(self.state_of(r, a)["status"], "off")

    def test_states_shape_and_statuses(self):
        a = self.add_page("1001", name="Quán A")
        self.fetch.result["1001"] = UNREAD
        r = self.runner()
        r.start_all()
        self.run_tick(r)
        s = self.state_of(r, a)
        self.assertEqual(set(s), {"id", "name", "enabled", "status", "status_text", "khach", "luot",
                                  "next_run", "checked_at"})
        self.assertEqual((s["name"], s["enabled"], s["status"], s["khach"], s["luot"]), ("Quán A", True, "unread", 1, 1))
        self.assertEqual(s["next_run"], (T0 + timedelta(minutes=10)).isoformat())
        self.assertEqual(s["checked_at"], T0.isoformat())
        self.assertIn(s["status"], page_runner.STATUSES)
        self.assertEqual(r.tray_state(), "unread")

    def test_on_seen_receives_conv_ids(self):
        a = self.add_page("1001")
        self.fetch.result["1001"] = {"khach": 0, "tin": 0, "times": None, "conv_ids": ["t_1", "t_2"]}
        r = self.runner(on_seen=lambda pid, ids: self.seen.append((pid, list(ids))))
        r.start_all()
        self.run_tick(r)
        self.assertEqual(self.seen, [(a, ["t_1", "t_2"])])

    def test_on_seen_error_logged_status_unchanged(self):
        a = self.add_page("1001")

        def boom(pid, ids):
            raise sqlite3.OperationalError("locked")

        r = self.runner(on_seen=boom)
        r.start_all()
        self.run_tick(r)
        self.assertEqual(self.state_of(r, a)["status"], "ok")
        self.assertTrue(any(line[0] == a for line in self.log.lines))

    def test_on_seen_not_called_when_fetch_fails(self):
        self.add_page("1001")
        self.fetch.result["1001"] = core.NetError("down")
        r = self.runner(on_seen=lambda pid, ids: self.seen.append(pid))
        r.start_all()
        self.run_tick(r)
        self.assertEqual(self.seen, [])

    def test_shutdown_then_tick_never_raises(self):
        self.add_page("1001")
        r = self.runner()
        r.start_all()
        r.shutdown()
        r.tick()
        self.assertTrue(r.wait_idle(2))


# ------------------------------------------------------------------ page bật nhưng chưa chạy được → tự thử lại

class RetryStartTests(RunnerCase):
    def setUp(self):
        super().setUp()
        self.store.update_settings({"zalo_token": ""}, 2)  # chưa có token bot Zalo → page chưa chạy được

    def set_zalo(self, value=ZALO):
        v = int(self.store.get_settings()["settings_version"])
        self.store.update_settings({"zalo_token": value}, v)

    def test_failed_start_is_retried_by_tick_at_most_once_a_minute(self):
        a = self.add_page("1001")
        r = self.runner()
        self.assertEqual(r.start_all(), [])
        self.assertEqual(self.state_of(r, a)["status"], "warn")
        self.set_zalo()
        self.clock.advance(seconds=30)
        self.run_tick(r)
        self.run_tick(r)
        self.assertNotIn(a, r._monitors)
        self.assertEqual(self.fetch.count("1001"), 0)
        self.clock.advance(seconds=30)
        self.run_tick(r)  # đủ 60 giây: bật lại
        self.run_tick(r)  # lượt đầu tiên
        self.assertIn(a, r._monitors)
        self.assertEqual(self.fetch.count("1001"), 1)

    def test_retry_skips_page_turned_off_meanwhile(self):
        a = self.add_page("1001")
        r = self.runner()
        r.start_all()
        self.store.set_page_enabled(a, False)
        self.set_zalo()
        self.clock.advance(minutes=5)
        self.run_tick(r)
        self.run_tick(r)
        self.assertNotIn(a, r._monitors)
        self.assertEqual(self.fetch.count("1001"), 0)

    def test_set_enabled_reports_whether_page_runs(self):
        a = self.add_page("1001", enabled=False)
        r = self.runner()
        res = r.set_enabled(a, True)
        self.assertEqual((res["changed"], res["started"], res["running"]), (True, False, False))
        self.assertIn("Zalo", res["status_text"])
        self.set_zalo()
        res = r.set_enabled(a, True)  # đã bật sẵn trong CSDL, giờ mới chạy được
        self.assertEqual((res["changed"], res["started"], res["running"]), (False, True, True))
        res = r.set_enabled(a, True)
        self.assertEqual((res["changed"], res["started"], res["running"]), (False, False, True))
        res = r.set_enabled(a, False)
        self.assertEqual((res["changed"], res["started"], res["running"]), (True, False, False))

    def test_reload_all_starts_waiting_pages_after_zalo_token_saved(self):
        a, b = self.add_page("1001"), self.add_page("1002", enabled=False)
        r = self.runner()
        r.start_all()
        self.set_zalo()
        r.reload_all()
        self.assertIn(a, r._monitors)
        self.assertNotIn(b, r._monitors)
        self.run_tick(r)
        self.assertEqual(self.fetch.count("1001"), 1)


# ------------------------------------------------------------------ Monitor cũ không bao giờ gửi, bật lại không gửi trùng

class StaleMonitorSendTests(RunnerCase):
    def test_turned_off_during_fetch_never_sends(self):
        a = self.add_page("1001")
        gate = self.fetch.block("1001")
        self.fetch.result["1001"] = UNREAD
        r = self.runner()
        r.start_all()
        r.tick()
        self.assertTrue(self.fetch.entered["1001"].wait(5))
        r.set_enabled(a, False)
        gate.set()
        self.assertTrue(r.wait_idle(5))
        self.assertEqual(self.send.sent, [])
        self.assertEqual(self.state_of(r, a)["status"], "off")

    def test_off_then_on_while_sending_does_not_resend(self):
        a = self.add_page("1001")
        self.fetch.result["1001"] = UNREAD
        r = self.runner()
        toggled = []

        def send_and_toggle(cfg, text):
            if not toggled:  # người dùng tắt rồi bật lại trong lúc tin đang gửi
                toggled.append(True)
                r.set_enabled(a, False)
                r.set_enabled(a, True)
            return self.send(cfg, text)

        r.send = send_and_toggle
        r.start_all()
        self.run_tick(r)
        self.assertEqual(len(self.send.sent), 1)
        self.run_tick(r)
        self.clock.advance(minutes=5)
        self.run_tick(r)
        self.assertEqual(len(self.send.sent), 1, self.send.sent)
        self.clock.advance(minutes=5)  # đủ một chu kỳ từ lần gửi
        self.run_tick(r)
        self.assertEqual(len(self.send.sent), 2)
        self.assertIn("Nhắc lần 2", self.send.sent[-1][2])


if __name__ == "__main__":
    unittest.main()
