"""Khung app (phần không cần tkinter/pystray): khoá 1 bản, khởi động cùng Windows, giới hạn SHOW,
thứ tự thoát, trang hướng dẫn hợp CSP chặt. Không import module của lane khác."""
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_servers  # noqa: E402

fake_servers.isolate_env()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import app_shell_helpers as h  # noqa: E402
import core  # noqa: E402
from help_page import HELP_HTML  # noqa: E402


class DecideOnExistingTests(unittest.TestCase):
    def test_no_reply_means_very_old_version(self):
        self.assertEqual(h.decide_on_existing("2.0.0", None), "too_old_unknown")

    def test_same_version_shows_running_one(self):
        self.assertEqual(h.decide_on_existing("2.0.0", "2.0.0"), "show_and_exit")

    def test_older_running_asks_before_replacing(self):
        self.assertEqual(h.decide_on_existing("2.0.0", "1.0.1"), "ask_replace")

    def test_newer_running_is_kept(self):
        self.assertEqual(h.decide_on_existing("2.0.0", "2.1.0"), "show_and_exit")


class LockPortTests(unittest.TestCase):
    def test_isolated_port_from_env(self):
        self.assertEqual(h.lock_port(), 47911)

    def test_default_port_without_env(self):
        saved = os.environ.pop("NHACTIN_LOCK_PORT")
        try:
            self.assertEqual(h.lock_port(), 47811)
        finally:
            os.environ["NHACTIN_LOCK_PORT"] = saved


class TrayTextTests(unittest.TestCase):
    def test_tray_colours(self):
        self.assertEqual(h.tray_rgb("off"), (156, 163, 175))
        self.assertEqual(h.tray_rgb("unread"), (220, 38, 38))
        self.assertEqual(h.tray_rgb("error"), (220, 38, 38))
        self.assertEqual(h.tray_rgb("ok"), (249, 115, 22))
        self.assertEqual(h.tray_rgb("something-new"), (249, 115, 22))

    def test_tooltip_counts_monitored_pages(self):
        states = [{"status": "ok"}, {"status": "unread"}, {"status": "off"}, {"status": "error"}]
        self.assertEqual(h.tooltip(states), "Nhắc tin Fanpage – 3 page đang theo dõi")
        self.assertEqual(h.tooltip([]), "Nhắc tin Fanpage – 0 page đang theo dõi")
        self.assertLessEqual(len(h.tooltip(states)), 120)


class AutostartTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="nhactin-autostart-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_cmd_text_frozen_exe(self):
        text = h.startup_cmd_text(True, r"C:\App\NhacTinFanpage.exe", r"C:\ignored.pyw")
        self.assertTrue(text.startswith("@echo off\r\nchcp 65001 >nul\r\n"))
        self.assertIn('start "" "C:\\App\\NhacTinFanpage.exe" --minimized\r\n', text)
        self.assertNotIn("ignored", text)

    def test_cmd_text_from_source_uses_pythonw(self):
        text = h.startup_cmd_text(False, r"C:\Py\python.exe", r"C:\src\nhactin_app.pyw")
        self.assertIn('start "" "C:\\Py\\pythonw.exe" "C:\\src\\nhactin_app.pyw" --minimized', text)

    def test_isolated_writer_never_touches_real_startup(self):
        with mock.patch.object(core, "set_autostart") as real:
            write = h.autostart_writer(self.tmp)
            path = os.path.join(self.tmp, "startup", "NhacTinFanpage.cmd")
            write(True)
            self.assertTrue(os.path.isfile(path))
            with open(path, encoding="utf-8") as f:
                self.assertIn("--minimized", f.read())
            write(False)
            self.assertFalse(os.path.exists(path))
            write(False)  # gỡ khi chưa có file: không lỗi
            real.assert_not_called()

    def test_without_env_uses_core(self):
        with mock.patch.object(core, "set_autostart") as real:
            h.autostart_writer(None)(True)
            h.autostart_writer("")(False)
        self.assertEqual(real.call_args_list, [mock.call(True), mock.call(False)])


class ShowLimiterTests(unittest.TestCase):
    def test_once_per_five_seconds(self):
        now = [100.0]
        lim = h.ShowLimiter(seconds=5, clock=lambda: now[0])
        self.assertTrue(lim.allow())
        now[0] = 104.0
        self.assertFalse(lim.allow())
        now[0] = 105.0
        self.assertTrue(lim.allow())
        self.assertFalse(lim.allow())


class Recorder:
    """Giả runner/lock/store: ghi lại thứ tự gọi."""

    def __init__(self, calls, stopped=(3, 5)):
        self.calls, self.stopped = calls, list(stopped)

    def stop_all(self):
        self.calls.append("stop_all")
        return self.stopped

    def shutdown(self):
        self.calls.append("shutdown")

    def close(self):
        self.calls.append(self.name)


def fakes(calls, stopped=(3, 5)):
    runner = Recorder(calls, stopped)
    lock, store = Recorder(calls), Recorder(calls)
    lock.name, store.name = "lock.close", "store.close"
    return runner, lock, store


class ExitSequenceTests(unittest.TestCase):
    def test_exact_order(self):
        calls = []
        runner, lock, store = fakes(calls)

        def notify(kind, ids):
            calls.append(("notify", kind, ids))
        h.run_exit_sequence(runner, notify, lock, store, exit_fn=lambda code: calls.append(("exit", code)))
        self.assertEqual(calls, ["stop_all", ("notify", "exit", [3, 5]), "shutdown",
                                 "lock.close", "store.close", ("exit", 0)])

    def test_slow_notice_does_not_block_exit(self):
        calls = []
        runner, lock, store = fakes(calls)
        release = threading.Event()

        def slow_notify(kind, ids):
            release.wait(20)
        started = time.monotonic()
        h.run_exit_sequence(runner, slow_notify, lock, store, notify_timeout=0.2,
                            exit_fn=lambda code: calls.append(("exit", code)))
        release.set()
        self.assertLess(time.monotonic() - started, 5)
        self.assertEqual(calls[-1], ("exit", 0))

    def test_without_notice(self):
        calls = []
        runner, lock, store = fakes(calls)
        h.run_exit_sequence(runner, lambda *a, **k: calls.append("notify"), lock, store,
                            exit_fn=lambda code: calls.append(("exit", code)), send_notice=False)
        self.assertEqual(calls, ["stop_all", "shutdown", "lock.close", "store.close", ("exit", 0)])

    def test_failing_steps_still_exit(self):
        calls = []

        class Broken:
            def stop_all(self):
                raise RuntimeError("x")

            def shutdown(self):
                raise RuntimeError("x")

            def close(self):
                raise OSError("x")

        def notify(kind, ids):
            raise RuntimeError("x")
        h.run_exit_sequence(Broken(), notify, Broken(), Broken(), exit_fn=lambda code: calls.append(code))
        self.assertEqual(calls, [0])

    def test_no_lock_socket(self):
        calls = []
        runner, _, store = fakes(calls)
        h.run_exit_sequence(runner, lambda k, i: None, None, store, exit_fn=lambda code: calls.append(("exit", code)))
        self.assertEqual(calls[-2:], ["store.close", ("exit", 0)])


class StartupNoticeTests(unittest.TestCase):
    def setUp(self):
        from store import Store
        self.tmp = tempfile.mkdtemp(prefix="nhactin-startup-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.store = Store(os.path.join(self.tmp, "nhactin.db"))
        self.addCleanup(self.store.close)
        self.pid = self.store.add_page({"fb_page_id": "1566", "name": "A", "token": "x" * 30}, [])
        self.lines = []

    def log(self, text, detail=None, level="info", **kw):
        self.lines.append((level, text, detail))

    def test_update_notice_once_even_if_settings_saved_meanwhile(self):
        sent = []

        def notify(kind, ids, **kw):
            sent.append(kind)
            # giao diện lưu cài đặt đúng lúc tin cập nhật đang gửi → settings_version đổi
            self.store.update_settings({"station_name": "Quầy 2"}, int(self.store.get_settings()["settings_version"]))
            return []

        runner = mock.MagicMock()
        h.startup_notices(notify, runner, self.store, self.log, started=[], prev="1.0.1", me="2.0.0")
        self.assertEqual(sent, ["update"])
        self.assertEqual(self.store.get_settings()["last_version"], "2.0.0")
        self.assertFalse(any(level == "warn" for level, _, _ in self.lines), self.lines)
        h.startup_notices(notify, runner, self.store, self.log, started=[],
                          prev=self.store.get_settings()["last_version"], me="2.0.0")
        self.assertEqual(sent, ["update"])

    def test_start_notice_for_started_pages(self):
        sent = []
        runner = mock.MagicMock()
        runner.resumed.return_value = {}
        h.startup_notices(lambda kind, ids, **kw: sent.append((kind, ids)), runner, self.store, self.log,
                          started=[self.pid], prev="2.0.0", me="2.0.0")
        self.assertEqual(sent, [("on", [self.pid])])


class HelpPageTests(unittest.TestCase):
    def test_no_inline_handlers_or_style_attributes(self):
        self.assertIsNone(re.search(r"\son\w+\s*=", HELP_HTML))
        self.assertIsNone(re.search(r"style\s*=", HELP_HTML))

    def test_one_style_and_one_script_block(self):
        self.assertEqual(HELP_HTML.count("<script"), 1)
        self.assertEqual(HELP_HTML.count("<style"), 1)

    def test_anchors_kept(self):
        for i in range(1, 7):
            self.assertIn(f'id="muc-{i}"', HELP_HTML)
        for i in range(1, 8):
            self.assertIn(f'id="b{i}"', HELP_HTML)

    def test_describes_version_2(self):
        for words in ("Mở giao diện", "Thoát hẳn", "Thêm page", "Tên hiển thị", "Tải và cài",
                      "Kiểm tra bản mới", "Khách hay hỏi gì", "0 giờ", "1.x", 'id="len-2"'):
            self.assertIn(words, HELP_HTML)
        # "Khách mới" đã bỏ: hướng dẫn không còn mục đó hay quyền read_insights
        for words in ("khach-moi", "khách mới", "read_insights"):
            self.assertNotIn(words, HELP_HTML)


if __name__ == "__main__":
    unittest.main()
