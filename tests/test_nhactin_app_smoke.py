"""Cờ --smoke của nhactin_app.pyw: chỉ chạy trong thư mục dữ liệu cách ly và không làm gì ra ngoài.

Không bao giờ chạy app thật: try_lock/build_services/web_server/serve_lock/run_exit_sequence đều được thay.
"""
import importlib.machinery
import importlib.util
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_servers  # noqa: E402

fake_servers.isolate_env()
SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")
sys.path.insert(0, SRC)


def load_app():
    path = os.path.join(SRC, "nhactin_app.pyw")
    loader = importlib.machinery.SourceFileLoader("nhactin_app_under_test", path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class SmokeGuardTests(unittest.TestCase):
    def setUp(self):
        self.app = load_app()

    def test_smoke_refuses_without_isolated_data_dir(self):
        env = {k: v for k, v in os.environ.items() if k != "NHACTIN_DATA_DIR"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(sys, "argv", ["nhactin_app.pyw", "--smoke"]), \
                mock.patch.object(self.app, "try_lock", side_effect=AssertionError("không được mở khoá")), \
                mock.patch.object(self.app, "run_app", side_effect=AssertionError("không được chạy app")), \
                mock.patch("builtins.print") as printed:
            self.assertEqual(self.app.main(), 2)
        self.assertIn("NHACTIN_DATA_DIR", " ".join(str(a) for c in printed.call_args_list for a in c.args))

    def test_smoke_skips_pages_notices_migration_and_runner_tick(self):
        runner, jobs, store, log, services = (mock.MagicMock(name=n) for n in
                                              ("runner", "jobs", "store", "log", "services"))
        store.get_settings.return_value = {"last_version": "1.0.1", "autostart_windows": "0"}
        build = mock.MagicMock(return_value=(services, runner, jobs, store, log))
        web_server = types.ModuleType("web_server")
        web_server.make_server = mock.MagicMock(return_value=(mock.MagicMock(), 47999))
        every = []
        with mock.patch.object(self.app.shell, "build_services", build), \
                mock.patch.dict(sys.modules, {"web_server": web_server}), \
                mock.patch.object(self.app, "_every", lambda s, fn, stop, lg, name: every.append(name)), \
                mock.patch.object(self.app, "serve_lock", lambda *a: None), \
                mock.patch.object(self.app.shell, "run_exit_sequence") as exit_seq:
            self.assertEqual(self.app.run_app(mock.MagicMock(), False, True), 0)
        self.assertIs(build.call_args.kwargs.get("migrate"), False)
        runner.start_all.assert_not_called()
        services.notify.assert_not_called()
        store.set_internal_setting.assert_not_called()
        self.assertNotIn("runner-tick", every)
        exit_seq.assert_called_once()
        self.assertTrue(any("SMOKE OK port=47999" in str(c.args[0]) for c in log.call_args_list))


if __name__ == "__main__":
    unittest.main()
