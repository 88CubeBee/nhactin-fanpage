"""Máy chủ web cục bộ: chỉ 127.0.0.1, chuyển cổng khi bị chiếm, file tĩnh theo danh sách, CSP, ghi log kín.

`WebHarness` (không phải TestCase) được test_web_api dùng lại: Store thật trong thư mục tạm, runner/jobs giả,
server thật trên cổng trống, đăng nhập bằng link dùng 1 lần như trình duyệt.
"""
import base64
import hashlib
import http.client
import io
import json
import os
import re
import shutil
import socket
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_servers  # noqa: E402

fake_servers.isolate_env()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import help_page  # noqa: E402
import web_api  # noqa: E402
import web_server  # noqa: E402
from app_log import AppLog  # noqa: E402
from store import Store  # noqa: E402
from web_auth import WebAuth  # noqa: E402
from zalo_listener import ZaloListener  # noqa: E402

APP_CSP = "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; frame-ancestors 'none'"


# ------------------------------------------------------------------ đồ giả dùng chung

class FakeRunner:
    """Cùng tên hàm với page_runner.PageRunner; ghi lại mọi lần gọi."""

    def __init__(self, store):
        self.store = store
        self.calls = []
        self.fail_states = False
        self.running = set()
        self.cannot_start = ""  # khác rỗng = câu báo vì sao page chưa chạy được

    def states(self):
        if self.fail_states:
            raise RuntimeError("runner hỏng")
        return [{"id": p["id"], "name": p["name"], "enabled": p["enabled"], "status": "ok", "status_text": "",
                 "khach": 0, "luot": 0, "next_run": None, "checked_at": None, "token": p["token"]}
                for p in self.store.list_pages()]

    def tray_state(self):
        return "ok"

    def set_enabled(self, page_id, on):
        """Cùng dạng kết quả với PageRunner.set_enabled; `cannot_start` giả lập page chưa chạy được."""
        self.calls.append(("set_enabled", page_id, on))
        changed = self.store.set_page_enabled(page_id, on)
        was = page_id in self.running
        if on and not self.cannot_start:
            self.running.add(page_id)
        elif not on:
            self.running.discard(page_id)
        running = page_id in self.running
        return {"changed": changed, "started": running and not was, "running": running,
                "status_text": self.cannot_start if on and not running else ""}

    def reload_page(self, page_id):
        self.calls.append(("reload_page", page_id))

    def reload_all(self):
        self.calls.append(("reload_all",))

    def check_now(self, page_id):
        self.calls.append(("check_now", page_id))
        return True


class FakeJobs:
    def __init__(self):
        self.calls = []

    def seed_page(self, page_id):
        self.calls.append(("seed_page", page_id))

    def run_topics_now(self, page_id):
        self.calls.append(("run_topics_now", page_id))


class RecordingLog:
    """Ghi lại mọi lần gọi services.log rồi chuyển cho AppLog thật."""

    def __init__(self, app_log):
        self.app_log = app_log
        self.calls = []

    def __call__(self, text, detail=None, section=None, page_id=None, level="info"):
        self.calls.append((text, detail))
        self.app_log(text, detail=detail, section=section, page_id=page_id, level=level)

    def dump(self):
        return repr(self.calls)


def make_fake_module(name, **funcs):
    """Module giả (types.ModuleType) có các hàm theo hợp đồng, ghi lại lần gọi vào mod.calls."""
    mod = types.ModuleType(name)
    mod.calls = []
    for fname, result in funcs.items():
        def fn(*args, _f=fname, _r=result, **kw):
            mod.calls.append((_f, args, kw))
            return _r(*args, **kw) if callable(_r) else _r
        setattr(mod, fname, fn)
    return mod


def free_port_pair():
    """(socket đang giữ cổng p, p) với p+1 còn trống."""
    for _ in range(50):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        p = s.getsockname()[1]
        probe = socket.socket()
        try:
            probe.bind(("127.0.0.1", p + 1))
            probe.close()
            return s, p
        except OSError:
            probe.close()
            s.close()
    raise RuntimeError("không tìm được 2 cổng liền nhau")


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class WebHarness:
    def __init__(self, banners=None):
        self.dir = tempfile.mkdtemp(prefix="nhactin-web-")
        self.store = Store(os.path.join(self.dir, "nhactin.db"))
        self.app_log = AppLog(self.store, os.path.join(self.dir, "nhat_ky.txt"), secrets=self.store.secret_values)
        self.log = RecordingLog(self.app_log)
        self.runner = FakeRunner(self.store)
        self.jobs = FakeJobs()
        self.listener = ZaloListener(self.store, poll=lambda token, wait=10: time.sleep(0.2) or [])
        self.notified, self.autostart, self.quits = [], [], []
        self.auth = WebAuth()
        self.services = web_api.Services(
            store=self.store, runner=self.runner, jobs=self.jobs, zalo_listener=self.listener, log=self.log,
            auth=self.auth, version="2.0.0", open_url=lambda url: None,
            notify=lambda kind, page_ids, **kw: self.notified.append((kind, list(page_ids))) or [],
            set_autostart=self.autostart.append, request_quit=lambda: self.quits.append(True),
            banners=list(banners or []), background=lambda fn: fn())  # tin báo chạy ngay: test xác định
        port = free_port()
        self.server, self.port = web_server.make_server(self.services, port_range=range(port, port + 1))
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()
        self.cookie = None

    def close(self):
        self.listener.stop()
        self.server.shutdown()
        self.server.server_close()
        self.app_log.close()
        self.store.close()
        shutil.rmtree(self.dir, True)

    def host(self):
        return f"127.0.0.1:{self.port}"

    def raw(self, method, path, body=None, headers=None):
        """Gửi đúng như đã cho (không tự thêm gì ngoài Host mặc định). Trả về (status, headers, body bytes)."""
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            hdrs = {"Host": self.host()}
            hdrs.update(headers or {})
            if body is not None:
                hdrs.setdefault("Content-Length", str(len(body)))
            for k, v in hdrs.items():
                if v is not None:
                    conn.putheader(k, v)
            conn.endheaders(body)
            resp = conn.getresponse()
            return resp.status, {k.lower(): v for k, v in resp.getheaders()}, resp.read()
        finally:
            conn.close()

    def login(self):
        status, headers, _ = self.raw("GET", urlpath(self.auth.new_login_url()))
        assert status == 302, status
        self.cookie = headers["set-cookie"].split(";")[0]
        return headers

    def call(self, method, path, obj=None, raw_body=None, headers=None):
        """Yêu cầu API như app.js: cookie phiên + X-Requested-With + JSON. Trả về (status, headers, json|bytes)."""
        if self.cookie is None:
            self.login()
        h = {"Cookie": self.cookie, "X-Requested-With": "nhactin", "Content-Type": "application/json"}
        h.update(headers or {})
        body = raw_body if raw_body is not None else (None if obj is None else json.dumps(obj).encode())
        if body is None and method not in ("GET", "HEAD"):
            body = b""
        status, rh, data = self.raw(method, path, body, h)
        if rh.get("content-type", "").startswith("application/json"):
            return status, rh, json.loads(data.decode("utf-8"))
        return status, rh, data


def urlpath(url):
    return url.split(f"{url.split('/')[2]}", 1)[1]


def help_hash(tag):
    blocks = re.findall(rf"<{tag}\b[^>]*>(.*?)</{tag}>", help_page.HELP_HTML, re.S)
    return " ".join("'sha256-" + base64.b64encode(hashlib.sha256(b.encode("utf-8")).digest()).decode() + "'"
                    for b in blocks)


# ------------------------------------------------------------------ test

class MakeServerTests(unittest.TestCase):
    def services(self):
        auth = WebAuth()
        return types.SimpleNamespace(auth=auth, log=lambda *a, **k: None)

    def test_binds_loopback_only_and_sets_port(self):
        svc = self.services()
        port = free_port()
        server, got = web_server.make_server(svc, port_range=range(port, port + 1))
        try:
            self.assertEqual(got, port)
            self.assertEqual(server.server_address[0], "127.0.0.1")
            self.assertFalse(server.allow_reuse_address)
            self.assertEqual(svc.auth.port, port)
            self.assertEqual(svc.auth.cookie_name, f"nt_session_{port}")
        finally:
            server.server_close()

    def test_occupied_port_falls_through_to_next(self):
        """S-57: cổng đầu bị chương trình khác chiếm → dùng cổng sau."""
        holder, p = free_port_pair()
        try:
            svc = self.services()
            server, got = web_server.make_server(svc, port_range=range(p, p + 2))
            server.server_close()
            self.assertEqual(got, p + 1)
            self.assertEqual(svc.auth.port, p + 1)
        finally:
            holder.close()

    def test_all_ports_taken_raises(self):
        holder, p = free_port_pair()
        try:
            with self.assertRaises(OSError):
                web_server.make_server(self.services(), port_range=range(p, p + 1))
        finally:
            holder.close()

    def test_static_dir_frozen(self):
        here = os.path.dirname(os.path.abspath(web_server.__file__))
        self.assertEqual(web_server.static_dir(), os.path.join(here, "web"))
        with mock.patch.object(sys, "_MEIPASS", "C:\\bundle", create=True):
            self.assertEqual(web_server.static_dir(), os.path.join("C:\\bundle", "web"))


class ServerRouteTests(unittest.TestCase):
    def setUp(self):
        self.h = WebHarness()
        self.addCleanup(self.h.close)

    def test_login_sets_cookie_and_nonce_is_single_use(self):
        url = self.h.auth.new_login_url()
        status, headers, _ = self.h.raw("GET", urlpath(url))
        self.assertEqual(status, 302)
        self.assertEqual(headers["location"], "/")
        cookie = headers["set-cookie"]
        self.assertTrue(cookie.startswith(f"nt_session_{self.h.port}="))
        for flag in ("HttpOnly", "SameSite=Strict", "Path=/"):
            self.assertIn(flag, cookie)
        status, _, body = self.h.raw("GET", urlpath(url))
        self.assertEqual(status, 401)
        self.assertIn("Mở lại từ icon lá cờ ở khay", body.decode("utf-8"))

    def test_static_allowlist(self):
        for path, ctype in (("/", "text/html"), ("/app.js", "text/javascript"), ("/style.css", "text/css")):
            status, headers, body = self.h.raw("GET", path)
            self.assertEqual(status, 200, path)
            self.assertTrue(headers["content-type"].startswith(ctype), headers["content-type"])
            self.assertTrue(body)
        status, _, body = self.h.raw("HEAD", "/app.js")
        self.assertEqual((status, body), (200, b""))

    def test_flag_favicons_match_tray_colours(self):
        # Một icon cho mỗi màu của icon khay (cam = theo dõi, đỏ = tin chưa đọc/lỗi, xám = tắt), không cần đăng nhập.
        for path, colour in (("/favicon.svg", "#f97316"), ("/favicon-unread.svg", "#dc2626"),
                             ("/favicon-off.svg", "#9ca3af")):
            status, headers, body = self.h.raw("GET", path)
            self.assertEqual(status, 200, path)
            self.assertTrue(headers["content-type"].startswith("image/svg+xml"), headers["content-type"])
            text = body.decode("utf-8")
            self.assertIn(colour, text, path)
            self.assertNotIn("<script", text)
            self.assertNotIn("href", text)

    def test_every_html_page_links_the_favicon(self):
        _, _, index = self.h.raw("GET", "/")
        _, _, guide = self.h.raw("GET", "/huong-dan")
        _, _, expired = self.h.raw("GET", "/login?k=bad")
        for name, body in (("index", index), ("huong-dan", guide), ("login hết hạn", expired)):
            self.assertIn('rel="icon" href="/favicon.svg"', body.decode("utf-8"), name)

    def test_paths_outside_allowlist_are_404(self):
        for path in ("/../core.py", "/%2e%2e/core.py", "/..%2fcore.py", "/web/..\\core.py", "/app.js%00",
                     "/index.html", "/web/app.js", "/core.py", "/favicon.ico", "//core.py", "/APP.JS"):
            # (Python ≥ 3.12 tự gộp "//" đầu đường dẫn thành "/", nên "//app.js" chính là /app.js hợp lệ.)
            status, _, _ = self.h.raw("GET", path)
            self.assertEqual(status, 404, path)

    def test_options_is_never_handled(self):
        for path in ("/", "/api/state", "/api/pages", "/login"):
            status, headers, _ = self.h.raw("OPTIONS", path, headers={"Origin": "http://evil.com"})
            self.assertEqual(status, 405, path)
            self.assertNotIn("access-control-allow-origin", headers)

    def test_security_headers_everywhere(self):
        self.h.login()
        for path in ("/", "/app.js", "/style.css", "/nope", "/api/state", "/login?k=bad"):
            status, headers, _ = self.h.raw("GET", path, headers={"Cookie": self.h.cookie})
            self.assertEqual(headers.get("x-content-type-options"), "nosniff", path)
            self.assertEqual(headers.get("referrer-policy"), "no-referrer", path)
            self.assertEqual(headers.get("content-security-policy"), APP_CSP, path)
            self.assertNotIn("unsafe-inline", headers["content-security-policy"])
        _, headers, _ = self.h.raw("GET", "/api/state", headers={"Cookie": self.h.cookie})
        self.assertIn("no-store", headers["cache-control"])

    def test_help_page_has_hash_csp(self):
        status, headers, body = self.h.raw("GET", "/huong-dan")
        self.assertEqual(status, 200)
        self.assertEqual(body.decode("utf-8"), help_page.HELP_HTML)
        expected = (f"default-src 'none'; style-src {help_hash('style') or chr(39) + 'none' + chr(39)}; "
                    f"script-src {help_hash('script') or chr(39) + 'none' + chr(39)}; "
                    "img-src 'self' data:; frame-ancestors 'none'")
        self.assertEqual(headers["content-security-policy"], expected)
        self.assertNotIn("unsafe-inline", expected)

    def test_foreign_host_is_403_everywhere(self):
        """S-41: DNS rebinding."""
        self.h.login()
        for path in ("/", "/app.js", "/huong-dan", "/api/state", "/login?k=x", "/nope"):
            for host in (f"evil.com:{self.h.port}", "127.0.0.1:1"):
                status, _, _ = self.h.raw("GET", path, headers={"Host": host, "Cookie": self.h.cookie})
                self.assertEqual(status, 403, (path, host))

    def test_api_without_session_is_401_json(self):
        status, headers, body = self.h.raw("GET", "/api/state")
        self.assertEqual(status, 401)
        self.assertTrue(headers["content-type"].startswith("application/json"))
        self.assertEqual(json.loads(body)["code"], "auth")


class QuietLoggingTests(unittest.TestCase):
    def setUp(self):
        self.h = WebHarness()
        self.addCleanup(self.h.close)
        self.old_stderr = sys.stderr
        self.addCleanup(setattr, sys, "stderr", self.old_stderr)

    def bad_request(self):
        """Dòng yêu cầu sai cú pháp → lớp gốc gọi send_error/log_error với cả dòng yêu cầu (có query)."""
        s = socket.create_connection(("127.0.0.1", self.h.port), timeout=5)
        try:
            s.sendall(b"GET /x?k=SECRETNONCE extra HTTP/1.1\r\nHost: " + self.h.host().encode() + b"\r\n\r\n")
            return s.recv(4096)
        finally:
            s.close()

    def test_query_string_never_logged(self):
        captured = io.StringIO()
        sys.stderr = captured
        status, _, _ = self.h.raw("GET", "/login?k=SECRETNONCE")
        self.assertEqual(status, 401)
        self.assertTrue(self.bad_request().startswith(b"HTTP/"))
        sys.stderr = self.old_stderr
        self.assertTrue(self.h.log.calls, "lỗi cú pháp phải được ghi qua services.log")
        self.assertNotIn("SECRETNONCE", self.h.log.dump())
        self.assertNotIn("SECRETNONCE", captured.getvalue())
        self.h.app_log.close()
        with open(os.path.join(self.h.dir, "nhat_ky.txt"), encoding="utf-8") as f:
            self.assertNotIn("SECRETNONCE", f.read())
        self.assertFalse(any("SECRETNONCE" in r["text"] for r in self.h.store.logs()))

    def test_stderr_none_handler_error_keeps_serving(self):
        """S-73: pythonw/exe không có stderr; lỗi trong handler không làm chết server."""
        self.h.login()
        sys.stderr = None
        self.h.runner.fail_states = True
        status, _, body = self.h.raw("GET", "/api/state", headers={"Cookie": self.h.cookie})
        self.assertEqual(status, 500)
        self.assertEqual(json.loads(body)["code"], "internal")
        self.assertTrue(self.bad_request().startswith(b"HTTP/"))
        self.h.runner.fail_states = False
        status, _, _ = self.h.raw("GET", "/api/state", headers={"Cookie": self.h.cookie})
        self.assertEqual(status, 200)
        self.assertTrue(any("runner hỏng" in (d or "") for _, d in self.h.log.calls))

    def test_handle_error_never_writes_stderr(self):
        sys.stderr = None
        try:
            raise ValueError("boom /login?k=SECRETNONCE x")
        except ValueError:
            self.h.server.handle_error(None, ("127.0.0.1", 1))
        self.assertTrue(self.h.log.calls)
        self.assertNotIn("SECRETNONCE", self.h.log.dump())

    def test_client_disconnect_is_not_logged(self):
        try:
            raise ConnectionResetError("closed")
        except ConnectionResetError:
            self.h.server.handle_error(None, ("127.0.0.1", 1))
        self.assertEqual(self.h.log.calls, [])


if __name__ == "__main__":
    unittest.main()
