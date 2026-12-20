"""Tải và cài bản mới (self_update): tải từ máy chủ giả, kiểm kích thước + SHA-256, chặn địa chỉ lạ, zip-slip,
thay exe tại chỗ và đổi ngược khi lỗi, dọn file cũ, điều kiện bắt đầu cài.

Không bao giờ chạy exe thật hay đụng thư mục app thật: mọi file nằm trong thư mục tạm, exe là file giả.
"""
import hashlib
import io
import os
import shutil
import sys
import tempfile
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_servers  # noqa: E402

fake_servers.isolate_env()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import self_update  # noqa: E402
import update_check  # noqa: E402

OLD_EXE = b"MZ" + b"old-build" * 100
NEW_EXE = b"MZ" + b"new-build" * 200
NEW_HELP = "<html>Hướng dẫn mới</html>".encode("utf-8")


def make_zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries:
            z.writestr(name, data)
    return buf.getvalue()


GOOD_ZIP = make_zip([("NhacTinFanpage/NhacTinFanpage.exe", NEW_EXE), ("NhacTinFanpage/HUONG_DAN.html", NEW_HELP)])


class ZipHandler(BaseHTTPRequestHandler):
    body = GOOD_ZIP

    def log_message(self, *a):
        pass

    def do_GET(self):
        port = self.server.server_port
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{port}/cdn/file.zip")
            self.end_headers()
            return
        if self.path == "/evil-redirect":   # cùng máy nhưng tên khác → không nằm trong danh sách cho phép
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{port}/cdn/file.zip")
            self.end_headers()
            return
        if self.path == "/truncated":       # máy chủ đóng kết nối giữa chừng
            self.send_response(200)
            self.send_header("Content-Length", str(len(self.body)))
            self.end_headers()
            self.wfile.write(self.body[: len(self.body) // 2])
            self.wfile.flush()
            self.close_connection = True
            return
        if self.path in ("/file.zip", "/cdn/file.zip"):
            self.send_response(200)
            self.send_header("Content-Length", str(len(self.body)))
            self.end_headers()
            self.wfile.write(self.body)
            return
        self.send_response(404)
        self.end_headers()


def asset_for(url, data=GOOD_ZIP, size=None, sha=None):
    return {"name": "NhacTinFanpage-v2.2.0-windows.zip", "url": url, "size": len(data) if size is None else size,
            "sha256": sha or hashlib.sha256(data).hexdigest()}


class TempDirCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nhactin-selfupdate-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.exe = os.path.join(self.dir, "NhacTinFanpage.exe")
        with open(self.exe, "wb") as f:
            f.write(OLD_EXE)
        p = mock.patch.object(self_update, "RENAME_WAIT", 0)   # thử lại đổi tên không cần chờ trong test
        p.start()
        self.addCleanup(p.stop)

    def read(self, name):
        with open(os.path.join(self.dir, name), "rb") as f:
            return f.read()

    def files(self):
        return sorted(os.listdir(self.dir))


class DownloadTests(TempDirCase):
    def setUp(self):
        super().setUp()
        self.srv = HTTPServer(("127.0.0.1", 0), ZipHandler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.base = f"http://127.0.0.1:{self.srv.server_port}"
        p = mock.patch.object(self_update, "ALLOWED_ORIGINS",
                              frozenset({("http", "127.0.0.1", self.srv.server_port)}))
        p.start()
        self.addCleanup(p.stop)

    def test_download_ok_verifies_and_reports_progress(self):
        seen = []
        path = self_update.download(asset_for(self.base + "/file.zip"), self.dir, "2.2.0",
                                    progress=lambda done, total: seen.append((done, total)))
        self.assertEqual(os.path.basename(path), ".nhactin-update-2.2.0.zip.part")
        with open(path, "rb") as f:
            self.assertEqual(f.read(), GOOD_ZIP)
        self.assertEqual(seen[-1], (len(GOOD_ZIP), len(GOOD_ZIP)))

    def test_redirect_to_allowed_host_is_followed(self):
        path = self_update.download(asset_for(self.base + "/redirect"), self.dir, "2.2.0")
        with open(path, "rb") as f:
            self.assertEqual(f.read(), GOOD_ZIP)

    def test_wrong_size_deletes_temp_and_keeps_exe(self):
        with self.assertRaises(self_update.UpdateError) as cm:
            self_update.download(asset_for(self.base + "/file.zip", size=len(GOOD_ZIP) + 1), self.dir, "2.2.0")
        self.assertEqual(cm.exception.code, "bad_file")
        self.assertEqual(self.files(), ["NhacTinFanpage.exe"])
        self.assertEqual(self.read("NhacTinFanpage.exe"), OLD_EXE)

    def test_bigger_than_announced_stops_early(self):
        with self.assertRaises(self_update.UpdateError) as cm:
            self_update.download(asset_for(self.base + "/file.zip", size=10), self.dir, "2.2.0")
        self.assertEqual(cm.exception.code, "bad_file")
        self.assertEqual(self.files(), ["NhacTinFanpage.exe"])

    def test_wrong_hash_deletes_temp_and_keeps_exe(self):
        with self.assertRaises(self_update.UpdateError) as cm:
            self_update.download(asset_for(self.base + "/file.zip", sha="0" * 64), self.dir, "2.2.0")
        self.assertEqual(cm.exception.code, "bad_file")
        self.assertEqual(self.files(), ["NhacTinFanpage.exe"])
        self.assertEqual(self.read("NhacTinFanpage.exe"), OLD_EXE)

    def test_disallowed_url_is_refused_without_download(self):
        for url in ("https://example.com/file.zip", "ftp://127.0.0.1/file.zip",
                    f"http://localhost:{self.srv.server_port}/file.zip", "file:///C:/Windows/notepad.exe"):
            with self.assertRaises(self_update.UpdateError, msg=url) as cm:
                self_update.download(asset_for(url), self.dir, "2.2.0")
            self.assertEqual(cm.exception.code, "bad_host", url)
        self.assertEqual(self.files(), ["NhacTinFanpage.exe"])

    def test_redirect_to_disallowed_host_is_refused(self):
        with self.assertRaises(self_update.UpdateError) as cm:
            self_update.download(asset_for(self.base + "/evil-redirect"), self.dir, "2.2.0")
        self.assertEqual(cm.exception.code, "bad_host")
        self.assertEqual(self.files(), ["NhacTinFanpage.exe"])

    def test_bad_asset_or_version_refused(self):
        for asset in (None, {}, asset_for(self.base + "/file.zip", size=0), dict(asset_for(self.base), sha256="xyz")):
            with self.assertRaises(self_update.UpdateError, msg=repr(asset)) as cm:
                self_update.download(asset, self.dir, "2.2.0")
            self.assertEqual(cm.exception.code, "bad_asset")
        with self.assertRaises(self_update.UpdateError):
            self_update.download(asset_for(self.base + "/file.zip"), self.dir, "../2.2.0")

    def test_network_error_is_friendly(self):
        self.srv.shutdown()
        self.srv.server_close()
        with self.assertRaises(self_update.UpdateError) as cm:
            self_update.download(asset_for(self.base + "/file.zip"), self.dir, "2.2.0", timeout=2)
        self.assertEqual(cm.exception.code, "net")
        self.assertEqual(self.files(), ["NhacTinFanpage.exe"])

    def test_connection_dropped_mid_download_is_network_error(self):
        with self.assertRaises(self_update.UpdateError) as cm:
            self_update.download(asset_for(self.base + "/truncated"), self.dir, "2.2.0")
        self.assertEqual(cm.exception.code, "net")
        self.assertEqual(self.files(), ["NhacTinFanpage.exe"])

    def test_http_protocol_errors_are_network_errors(self):
        import http.client
        for exc in (http.client.BadStatusLine("garbage"), http.client.IncompleteRead(b"x", 10)):
            with mock.patch.object(self_update.urllib.request.OpenerDirector, "open", side_effect=exc):
                with self.assertRaises(self_update.UpdateError) as cm:
                    self_update.download(asset_for(self.base + "/file.zip"), self.dir, "2.2.0")
            self.assertEqual(cm.exception.code, "net", repr(exc))

    def test_overall_download_deadline(self):
        with self.assertRaises(self_update.UpdateError) as cm:
            self_update.download(asset_for(self.base + "/file.zip"), self.dir, "2.2.0", deadline=-1)
        self.assertEqual(cm.exception.code, "net")
        self.assertEqual(self.files(), ["NhacTinFanpage.exe"])

    def test_production_allows_only_github_https(self):
        self.assertEqual(self_update.DEFAULT_ORIGINS, frozenset({
            ("https", "github.com", 443), ("https", "objects.githubusercontent.com", 443),
            ("https", "release-assets.githubusercontent.com", 443)}))


class InstallTests(TempDirCase):
    def write_zip(self, data):
        path = os.path.join(self.dir, ".nhactin-update-2.2.0.zip.part")
        with open(path, "wb") as f:
            f.write(data)
        return path

    def test_install_replaces_exe_and_help_keeps_old_copy(self):
        self_update.install(self.write_zip(GOOD_ZIP), self.exe)
        self.assertEqual(self.read("NhacTinFanpage.exe"), NEW_EXE)
        self.assertEqual(self.read("NhacTinFanpage.old.exe"), OLD_EXE)
        self.assertEqual(self.read("HUONG_DAN.html"), NEW_HELP)
        self.assertNotIn("NhacTinFanpage.exe.new", self.files())

    def test_install_accepts_flat_zip_without_help(self):
        self_update.install(self.write_zip(make_zip([("NhacTinFanpage.exe", NEW_EXE)])), self.exe)
        self.assertEqual(self.read("NhacTinFanpage.exe"), NEW_EXE)
        self.assertNotIn("HUONG_DAN.html", self.files())

    def test_zip_slip_entry_refuses_whole_zip(self):
        for bad in ("../evil.exe", "/abs/evil.exe", "C:/evil.exe", "a/../../evil.exe", "a\\..\\..\\evil.exe"):
            zip_path = self.write_zip(make_zip([("NhacTinFanpage/NhacTinFanpage.exe", NEW_EXE), (bad, b"x")]))
            with self.assertRaises(self_update.UpdateError, msg=bad) as cm:
                self_update.install(zip_path, self.exe)
            self.assertEqual(cm.exception.code, "bad_zip", bad)
            self.assertEqual(self.read("NhacTinFanpage.exe"), OLD_EXE)
            self.assertNotIn("evil.exe", os.listdir(os.path.dirname(self.dir)))
            self.assertNotIn("NhacTinFanpage.old.exe", self.files())

    def test_zip_without_exe_or_not_an_exe_or_not_a_zip(self):
        for data in (make_zip([("NhacTinFanpage/HUONG_DAN.html", NEW_HELP)]),
                     make_zip([("NhacTinFanpage/NhacTinFanpage.exe", b"not a windows program")]),
                     make_zip([("a/NhacTinFanpage.exe", NEW_EXE), ("b/NhacTinFanpage.exe", NEW_EXE)]),
                     make_zip([("a/b/NhacTinFanpage.exe", NEW_EXE)]),
                     b"this is not a zip"):
            with self.assertRaises(self_update.UpdateError) as cm:
                self_update.install(self.write_zip(data), self.exe)
            self.assertEqual(cm.exception.code, "bad_zip")
            self.assertEqual(self.read("NhacTinFanpage.exe"), OLD_EXE)
            self.assertNotIn("NhacTinFanpage.exe.new", self.files())

    def test_failed_swap_rolls_back_to_old_exe(self):
        real_replace = os.replace
        calls = []

        def flaky(src, dst):
            calls.append((os.path.basename(src), os.path.basename(dst)))
            if os.path.basename(src) == "NhacTinFanpage.exe.new":
                raise PermissionError(13, "Access is denied (antivirus)")
            return real_replace(src, dst)

        with mock.patch.object(self_update.os, "replace", flaky):
            with self.assertRaises(self_update.UpdateError) as cm:
                self_update.install(self.write_zip(GOOD_ZIP), self.exe)
        self.assertEqual(cm.exception.code, "swap")
        self.assertEqual(calls[0], ("NhacTinFanpage.exe", "NhacTinFanpage.old.exe"))
        self.assertEqual(self.read("NhacTinFanpage.exe"), OLD_EXE)
        self.assertNotIn("NhacTinFanpage.old.exe", self.files())
        self.assertNotIn("NhacTinFanpage.exe.new", self.files())

    def test_running_exe_cannot_be_renamed_keeps_everything(self):
        with mock.patch.object(self_update.os, "replace", side_effect=PermissionError(13, "in use")):
            with self.assertRaises(self_update.UpdateError) as cm:
                self_update.install(self.write_zip(GOOD_ZIP), self.exe)
        self.assertEqual(cm.exception.code, "swap")
        self.assertEqual(self.read("NhacTinFanpage.exe"), OLD_EXE)
        self.assertNotIn("NhacTinFanpage.exe.new", self.files())

    def test_rename_blocked_briefly_by_antivirus_is_retried(self):
        real_replace = os.replace
        fails = {"n": 0}

        def scanning(src, dst):
            if os.path.basename(src) == "NhacTinFanpage.exe.new" and fails["n"] < 3:
                fails["n"] += 1
                raise PermissionError(32, "being used by another process (scanner)")
            return real_replace(src, dst)

        with mock.patch.object(self_update.os, "replace", scanning):
            self_update.install(self.write_zip(GOOD_ZIP), self.exe)
        self.assertEqual(fails["n"], 3)
        self.assertEqual(self.read("NhacTinFanpage.exe"), NEW_EXE)

    def test_rollback_failure_falls_back_to_copy(self):
        real_replace = os.replace

        def flaky(src, dst):
            if os.path.basename(src) in ("NhacTinFanpage.exe.new", "NhacTinFanpage.old.exe"):
                raise PermissionError(13, "denied")
            return real_replace(src, dst)

        with mock.patch.object(self_update.os, "replace", flaky):
            with self.assertRaises(self_update.UpdateError) as cm:
                self_update.install(self.write_zip(GOOD_ZIP), self.exe)
        self.assertEqual(cm.exception.code, "swap")
        self.assertEqual(self.read("NhacTinFanpage.exe"), OLD_EXE)   # chép lại bản cũ về đúng chỗ

    def test_leftover_old_copy_is_replaced(self):
        with open(os.path.join(self.dir, "NhacTinFanpage.old.exe"), "wb") as f:
            f.write(b"MZ very old")
        self_update.install(self.write_zip(GOOD_ZIP), self.exe)
        self.assertEqual(self.read("NhacTinFanpage.old.exe"), OLD_EXE)


class RollbackSwapTests(TempDirCase):
    """Sau khi đã thay file mà bản mới không lên: trả bản cũ về đúng đường dẫn (tiến trình cũ và lối tắt tự mở cùng
    Windows vẫn dùng được), bản mới để sang một bên."""

    def swapped(self):
        os.replace(self.exe, os.path.join(self.dir, "NhacTinFanpage.old.exe"))
        with open(self.exe, "wb") as f:
            f.write(NEW_EXE)

    def test_restores_old_exe_and_moves_new_aside(self):
        self.swapped()
        self.assertEqual(self_update.rollback_swap(self.exe), "restored")
        self.assertEqual(self.read("NhacTinFanpage.exe"), OLD_EXE)
        self.assertEqual(self.read("NhacTinFanpage.exe.failed"), NEW_EXE)
        self.assertNotIn("NhacTinFanpage.old.exe", self.files())

    def test_new_exe_quarantined_restores_old(self):
        self.swapped()
        os.remove(self.exe)                       # phần mềm diệt virus xoá mất bản mới
        self.assertEqual(self_update.rollback_swap(self.exe), "restored")
        self.assertEqual(self.read("NhacTinFanpage.exe"), OLD_EXE)

    def test_new_exe_locked_keeps_new_in_place(self):
        self.swapped()
        real_replace = os.replace

        def locked(src, dst):
            if os.path.basename(src) == "NhacTinFanpage.exe":
                raise PermissionError(32, "in use")
            return real_replace(src, dst)

        with mock.patch.object(self_update.os, "replace", locked):
            self.assertEqual(self_update.rollback_swap(self.exe), "kept_new")
        self.assertEqual(self.read("NhacTinFanpage.exe"), NEW_EXE)   # đường dẫn vẫn có exe chạy được

    def test_nothing_runnable_left_is_swap_broken(self):
        os.remove(self.exe)
        with self.assertRaises(self_update.UpdateError) as cm:
            self_update.rollback_swap(self.exe)
        self.assertEqual(cm.exception.code, "swap_broken")


class CleanupAndLaunchTests(TempDirCase):
    def test_cleanup_old_removes_leftovers_only(self):
        for name in ("NhacTinFanpage.old.exe", "NhacTinFanpage.exe.new", ".nhactin-update-2.2.0.zip.part",
                     "NhacTinFanpage.exe.failed",
                     "HUONG_DAN.html.new", "nhactin.db", "other.exe"):
            with open(os.path.join(self.dir, name), "wb") as f:
                f.write(b"x")
        self.assertEqual(self_update.cleanup_old(self.exe), [])
        self.assertEqual(self.files(), ["NhacTinFanpage.exe", "nhactin.db", "other.exe"])
        self.assertEqual(self.read("NhacTinFanpage.exe"), OLD_EXE)

    def test_cleanup_old_failure_is_quiet_and_reported(self):
        with open(os.path.join(self.dir, "NhacTinFanpage.old.exe"), "wb") as f:
            f.write(b"x")
        with mock.patch.object(self_update.os, "remove", side_effect=PermissionError(13, "in use")):
            left = self_update.cleanup_old(self.exe)
        self.assertEqual([os.path.basename(p) for p in left], ["NhacTinFanpage.old.exe"])

    def test_cleanup_never_removes_running_exe_named_old(self):
        exe = os.path.join(self.dir, "NhacTinFanpage.old.exe")
        shutil.copy(self.exe, exe)
        self_update.cleanup_old(exe)
        self.assertTrue(os.path.exists(exe))

    def test_launch_detached_with_after_update_and_clean_env(self):
        mei = os.path.join(self.dir, "_MEI1")   # đường dẫn theo hệ đang chạy test (CI chạy trên Linux)
        env = {"PATH": os.path.join(self.dir, "Windows"), "_MEIPASS2": "x", "TCL_LIBRARY": os.path.join(mei, "tcl")}
        with mock.patch.object(self_update.subprocess, "Popen") as popen, \
                mock.patch.dict(os.environ, env, clear=True), mock.patch.object(sys, "_MEIPASS", mei, create=True):
            self_update.launch(self.exe)
        args, kwargs = popen.call_args
        self.assertEqual(args[0], [self.exe, "--after-update"])
        self.assertEqual(kwargs["env"]["PYINSTALLER_RESET_ENVIRONMENT"], "1")
        self.assertNotIn("_MEIPASS2", kwargs["env"])
        self.assertNotIn("TCL_LIBRARY", kwargs["env"])
        self.assertEqual(kwargs["cwd"], self.dir)


class TestOverrideTests(unittest.TestCase):
    def setUp(self):
        for mod, name in ((update_check, "API_BASE"), (update_check, "DOWNLOAD_PREFIX"),
                          (self_update, "ALLOWED_ORIGINS")):
            p = mock.patch.object(mod, name, getattr(mod, name))
            p.start()
            self.addCleanup(p.stop)

    def test_override_needs_isolated_data_dir_and_loopback(self):
        self.assertIsNone(self_update.apply_test_override({"NHACTIN_UPDATE_API": "http://127.0.0.1:5000"}))
        self.assertIsNone(self_update.apply_test_override({"NHACTIN_DATA_DIR": "x",
                                                           "NHACTIN_UPDATE_API": "https://evil.example:443"}))
        self.assertIsNone(self_update.apply_test_override({"NHACTIN_DATA_DIR": "x",
                                                           "NHACTIN_UPDATE_API": "http://127.0.0.1"}))
        self.assertEqual(update_check.API_BASE, "https://api.github.com")
        self.assertEqual(self_update.ALLOWED_ORIGINS, self_update.DEFAULT_ORIGINS)

    def test_override_points_checks_and_downloads_at_local_server(self):
        origin = self_update.apply_test_override({"NHACTIN_DATA_DIR": "x",
                                                  "NHACTIN_UPDATE_API": "http://127.0.0.1:5000/"})
        self.assertEqual(origin, "http://127.0.0.1:5000")
        self.assertEqual(update_check.API_BASE, origin)
        self.assertEqual(update_check.DOWNLOAD_PREFIX, origin + "/")
        self.assertIn(("http", "127.0.0.1", 5000), self_update.ALLOWED_ORIGINS)


def release(version="2.2.0", asset=True):
    return {"version": version, "url": f"https://github.com/{update_check.REPO}/releases/tag/v{version}",
            "notes": {"summary": "", "items": []},
            "asset": asset_for("https://github.com/x/file.zip") if asset else None}


class InstallerTests(TempDirCase):
    def setUp(self):
        super().setUp()
        self.logs = []
        self.calls = []

    def log(self, text, detail=None, level="info", **kw):
        self.logs.append((level, text, detail))

    def installer(self, frozen=True, **steps):
        def download(asset, dest_dir, version, progress=None):
            self.calls.append(("download", version))
            progress(asset["size"] // 2, asset["size"])
            progress(asset["size"], asset["size"])
            return os.path.join(dest_dir, f".nhactin-update-{version}.zip.part")
        defaults = {"download": download,
                    "install": lambda zip_path, exe: self.calls.append(("install", os.path.basename(exe))),
                    "launch": lambda exe: self.calls.append(("launch", os.path.basename(exe))),
                    "rollback": lambda exe: self.calls.append(("rollback", os.path.basename(exe))) or "restored"}
        defaults.update(steps)
        self.banners = []
        inst = self_update.Installer(self.log, frozen=frozen, exe_path=self.exe, spawn=lambda fn: fn(),
                                     launch_timeout=0, sleep=lambda s: None, banners=self.banners, **defaults)
        return inst

    def test_refuses_when_not_frozen(self):
        inst = self.installer(frozen=False)
        self.assertFalse(inst.supported)
        with self.assertRaises(self_update.UpdateError) as cm:
            inst.start([release()], "2.2.0")
        self.assertEqual(cm.exception.code, "not_frozen")
        self.assertEqual(self.calls, [])

    def test_refuses_without_release_asset_or_with_other_version(self):
        inst = self.installer()
        for releases, version, code in (([], "2.2.0", "no_asset"), ([release(asset=False)], "2.2.0", "no_asset"),
                                        ([release("2.3.0"), release()], "2.2.0", "release_changed")):
            with self.assertRaises(self_update.UpdateError) as cm:
                inst.start(releases, version)
            self.assertEqual(cm.exception.code, code)
        self.assertEqual(self.calls, [])

    def test_refuses_when_folder_not_writable(self):
        inst = self.installer()
        with mock.patch.object(self_update.tempfile, "TemporaryFile", side_effect=PermissionError(13, "denied")):
            with self.assertRaises(self_update.UpdateError) as cm:
                inst.start([release()], "2.2.0")
        self.assertEqual(cm.exception.code, "no_write")
        self.assertEqual(self.calls, [])

    def test_refuses_while_running(self):
        gate = threading.Event()
        inst = self.installer(download=lambda *a, **k: gate.wait(5) or "x")
        inst.spawn = lambda fn: threading.Thread(target=fn, daemon=True).start()
        inst.start([release()], "2.2.0")
        try:
            with self.assertRaises(self_update.UpdateError) as cm:
                inst.start([release()], "2.2.0")
            self.assertEqual(cm.exception.code, "busy")
            self.assertEqual(inst.status()["state"], "downloading")
        finally:
            gate.set()

    def test_happy_path_runs_steps_in_order_and_logs(self):
        states = []
        inst = self.installer(install=lambda z, e: states.append(inst.status()["state"]),
                              launch=lambda e: states.append(inst.status()["state"]))
        inst.start([release()], "2.2.0")
        self.assertEqual(states, ["installing", "restarting"])
        st = inst.status()
        # bản mới không mở lên trong thời gian chờ → báo lỗi dễ hiểu, bản đang chạy vẫn chạy
        self.assertEqual((st["state"], st["version"], st["code"]), ("error", "2.2.0", "no_restart"))
        self.assertEqual(st["manual_url"], release()["url"])
        text = " ".join(t for _, t, _ in self.logs)
        for word in ("Tải bản mới 2.2.0", "Đã tải và kiểm tra", "Đã thay file app", "Mở bản 2.2.0",
                     "đã trả lại bản đang dùng"):
            self.assertIn(word, text)
        # đã trả bản cũ về chỗ → bấm cài lại được, không có dải báo lỗi
        self.assertEqual(self.calls[-1], ("rollback", "NhacTinFanpage.exe"))
        self.assertEqual(self.banners, [])
        self.assertNotIn("mở lại file", st["error"])

    def test_launch_failure_rolls_back_and_kills_nothing_extra(self):
        def launch(exe):
            raise self_update.UpdateError("launch", "WinError 2")
        inst = self.installer(launch=launch)
        inst.start([release()], "2.2.0")
        st = inst.status()
        self.assertEqual((st["state"], st["code"]), ("error", "launch"))
        self.assertIn(("rollback", "NhacTinFanpage.exe"), self.calls)
        inst.start([release()], "2.2.0")                 # bản cũ đã về chỗ → thử lại được
        self.assertEqual(self.calls.count(("download", "2.2.0")), 2)

    def test_no_restart_stops_the_new_process_before_rollback(self):
        proc = mock.MagicMock()
        proc.poll.return_value = None
        inst = self.installer(launch=lambda exe: proc)
        inst.start([release()], "2.2.0")
        proc.kill.assert_called_once()
        self.assertEqual(inst.status()["code"], "no_restart")

    def test_new_process_exiting_early_rolls_back_without_full_wait(self):
        proc = mock.MagicMock()
        proc.poll.side_effect = [None, None, 3, 3, 3, 3]   # bản mới thoát (mã 3) sau ~1 giây
        slept = []
        inst = self.installer(launch=lambda exe: proc)
        inst.launch_timeout, inst.sleep = 90, slept.append
        inst.start([release()], "2.2.0")
        self.assertEqual(len(slept), 2)                      # không chờ đủ 90 giây
        proc.kill.assert_not_called()
        st = inst.status()
        self.assertEqual(st["code"], "no_restart")
        self.assertIn(("rollback", "NhacTinFanpage.exe"), self.calls)
        self.assertTrue(any("mã thoát 3" in str(d) for _, _, d in self.logs))

    def test_new_exe_kept_in_place_is_persistent_banner_and_no_reinstall(self):
        inst = self.installer(launch=mock.MagicMock(side_effect=self_update.UpdateError("launch")),
                              rollback=lambda exe: "kept_new")
        inst.start([release()], "2.2.0")
        st = inst.status()
        self.assertEqual(st["code"], "kept_new")
        self.assertEqual(self.banners, [self_update.TEXTS["kept_new"]])
        with self.assertRaises(self_update.UpdateError) as cm:
            inst.start([release()], "2.2.0")
        self.assertEqual(cm.exception.code, "installed")

    def test_rollback_impossible_is_persistent_banner(self):
        def rollback(exe):
            raise self_update.UpdateError("swap_broken", "mất cả hai")
        inst = self.installer(launch=mock.MagicMock(side_effect=self_update.UpdateError("launch")), rollback=rollback)
        inst.start([release()], "2.2.0")
        self.assertEqual(inst.status()["code"], "swap_broken")
        self.assertEqual(self.banners, [self_update.TEXTS["swap_broken"]])
        self.assertTrue(any(level == "error" for level, _, _ in self.logs))

    def test_download_failure_never_rolls_back(self):
        def download(*a, **k):
            raise self_update.UpdateError("net")
        inst = self.installer(download=download)
        inst.start([release()], "2.2.0")
        self.assertNotIn("rollback", [c[0] for c in self.calls])

    def test_thread_dying_never_leaves_a_busy_state(self):
        def download(*a, **k):
            raise SystemExit("luồng bị dừng")
        inst = self.installer(download=download)
        with self.assertRaises(SystemExit):
            inst.start([release()], "2.2.0")
        self.assertEqual((inst.status()["state"], inst.status()["code"]), ("error", "internal"))

    def test_progress_and_verifying_state(self):
        seen = []

        def download(asset, dest_dir, version, progress=None):
            progress(50, 100)
            seen.append((inst.status()["state"], inst.status()["percent"]))
            progress(100, 100)
            seen.append((inst.status()["state"], inst.status()["percent"]))
            raise self_update.UpdateError("bad_file", self_update.TEXTS["bad_file"])
        inst = self.installer(download=download)
        inst.start([release()], "2.2.0")
        self.assertEqual(seen, [("downloading", 50), ("verifying", 100)])
        st = inst.status()
        self.assertEqual((st["state"], st["code"], st["error"]), ("error", "bad_file", self_update.TEXTS["bad_file"]))
        self.assertTrue(any(level == "warn" for level, _, _ in self.logs))

    def test_unexpected_error_becomes_friendly_and_retry_allowed(self):
        inst = self.installer(install=mock.MagicMock(side_effect=RuntimeError("boom")))
        inst.start([release()], "2.2.0")
        self.assertEqual((inst.status()["state"], inst.status()["code"]), ("error", "internal"))
        inst.install = lambda z, e: None
        inst.start([release()], "2.2.0")   # lỗi rồi thì bấm lại được
        self.assertEqual(self.calls.count(("download", "2.2.0")), 2)

    def test_status_idle_is_none(self):
        self.assertIsNone(self.installer().status())


if __name__ == "__main__":
    unittest.main()
