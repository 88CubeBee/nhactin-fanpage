"""Máy chủ web cục bộ của giao diện: chỉ nghe 127.0.0.1, không bao giờ dùng lại cổng đang bị chiếm.

Đường dẫn:
- `/`, `/app.js`, `/style.css`, `/favicon*.svg`: file tĩnh theo danh sách cho phép (so khớp nguyên văn, không giải mã, không
  ghép đường dẫn) → không thể đọc file nào khác. Không cần phiên (trang tự hỏi /api/state và báo khi hết phiên).
- `/login?k=<nonce>`: đổi link dùng 1 lần lấy cookie phiên rồi chuyển về `/`.
- `/huong-dan`: trang hướng dẫn (help_page.HELP_HTML) với CSP riêng theo mã băm của khối style/script nội tuyến.
- `/api/*`: cần phiên → web_api.dispatch. OPTIONS luôn 405 (không bao giờ trả lời preflight CORS).
Mọi đường dẫn đều kiểm tra Host/Origin (chống DNS rebinding). Mọi phản hồi có nosniff, no-referrer, no-store, CSP.

Ghi log kín: không bao giờ ghi query (nonce đăng nhập nằm ở đó), không bao giờ ghi ra sys.stderr (exe chạy
pythonw không có stderr), lỗi trong handler không làm chết server.
"""
import base64
import hashlib
import os
import re
import socketserver
import sys
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import help_page
import web_api

MAX_BODY = 1024 * 1024
DRAIN_LIMIT = 16 * MAX_BODY   # thân quá lớn nhưng dưới mức này thì đọc bỏ để trình duyệt nhận được lỗi 413
STATIC = {"/": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/style.css": ("style.css", "text/css; charset=utf-8"),
          # icon lá cờ trên tab trình duyệt, cùng màu với icon khay (cam / đỏ / xám)
          "/favicon.svg": ("favicon.svg", "image/svg+xml"),
          "/favicon-unread.svg": ("favicon-unread.svg", "image/svg+xml"),
          "/favicon-off.svg": ("favicon-off.svg", "image/svg+xml")}
APP_CSP = "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; frame-ancestors 'none'"

AUTH_TEXT = "Phiên đã hết. Mở lại từ icon lá cờ ở khay."
FORBIDDEN_TEXT = "Yêu cầu bị chặn."
LOGIN_FAILED_HTML = (
    '<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8"><title>Nhắc tin Fanpage</title>'
    '<link rel="icon" href="/favicon.svg" type="image/svg+xml">'
    '<link rel="stylesheet" href="/style.css"></head><body><main class="gone"><h1>Link đã hết hạn</h1>'
    "<p>Mở lại từ icon lá cờ ở khay (góc phải dưới màn hình), chọn “Mở giao diện”.</p></main></body></html>"
).encode("utf-8")


def _hash_sources(tag):
    """'sha256-…' của từng khối <tag>…</tag> nội tuyến trong trang hướng dẫn; không có khối nào → 'none'."""
    blocks = re.findall(rf"<{tag}\b[^>]*>(.*?)</{tag}>", help_page.HELP_HTML, re.S)
    return " ".join("'sha256-" + base64.b64encode(hashlib.sha256(b.encode("utf-8")).digest()).decode() + "'"
                    for b in blocks) or "'none'"


HELP_CSP = (f"default-src 'none'; style-src {_hash_sources('style')}; script-src {_hash_sources('script')}; "
            "img-src 'self' data:; frame-ancestors 'none'")

_QUERY_RE = re.compile(r"\?[^\s'\"]*")


def _strip_query(text):
    """Bỏ mọi chuỗi query (?k=…) khỏi dòng nhật ký."""
    return _QUERY_RE.sub("?…", str(text))


def static_dir():
    """Thư mục web/ cạnh file này; trong exe PyInstaller là <_MEIPASS>/web."""
    return os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "web")


class _Handler(BaseHTTPRequestHandler):
    server_version = "NhacTinFanpage"
    sys_version = ""
    timeout = 30   # client treo không giữ luồng mãi
    _csp = APP_CSP

    # ---------------------------------------------------------- nhật ký kín
    def _log(self, text, detail, level="warn"):
        try:
            self.server.services.log(text, detail=detail, level=level)
        except Exception:  # noqa: BLE001 – nhật ký không bao giờ được làm hỏng phản hồi
            pass

    def log_request(self, code="-", size="-"):
        pass   # yêu cầu bình thường không ghi (giao diện hỏi trạng thái mỗi 3 giây)

    def log_message(self, format, *args):  # noqa: A002 – giữ đúng tên tham số của lớp gốc
        try:
            message = format % args
        except (TypeError, ValueError):
            message = format
        where = f"{getattr(self, 'command', None) or '-'} {(getattr(self, 'path', '') or '').split('?')[0]}"
        self._log("Giao diện web nhận một yêu cầu lỗi.", _strip_query(f"{where}: {message}"))

    def log_error(self, format, *args):  # noqa: A002
        self.log_message(format, *args)

    # ---------------------------------------------------------- phản hồi
    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", self._csp)
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _send(self, status, headers, body, head=False):
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def _send_error(self, status, code, text, head=False):
        self._send(*web_api.error_response(status, code, text), head=head)

    def _read_body(self):
        """(body, None) hoặc (None, phản hồi lỗi). Giới hạn 1 MB."""
        if self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            return None, web_api.error_response(411, "bad_request", "Yêu cầu không hợp lệ.")
        raw = self.headers.get("Content-Length")
        if raw is None:
            return b"", None
        try:
            length = int(raw)
            if length < 0:
                raise ValueError(raw)
        except ValueError:
            self.close_connection = True
            return None, web_api.error_response(400, "bad_request", "Yêu cầu không hợp lệ.")
        if length > MAX_BODY:
            self.close_connection = True
            if length <= DRAIN_LIMIT:
                left = length
                while left > 0:
                    chunk = self.rfile.read(min(65536, left))
                    if not chunk:
                        break
                    left -= len(chunk)
            return None, web_api.error_response(413, "too_large", "Dữ liệu gửi lên quá lớn (tối đa 1 MB).")
        return self.rfile.read(length), None

    # ---------------------------------------------------------- định tuyến
    def _route(self):
        method = self.command
        head = method == "HEAD"
        path, _, query = self.path.partition("?")
        self._csp = HELP_CSP if path == "/huong-dan" else APP_CSP
        try:
            if method == "OPTIONS":
                return self._send_error(405, "method", "Không hỗ trợ thao tác này.")
            services = self.server.services
            is_api = path.startswith("/api/")
            denied = services.auth.check(self.headers, method, session=is_api)
            if denied == 401:
                return self._send_error(401, "auth", AUTH_TEXT, head)
            if denied is not None:
                return self._send_error(403, "forbidden", FORBIDDEN_TEXT, head)
            if is_api:
                if head:
                    return self._send_error(405, "method", "Không hỗ trợ thao tác này.", head)
                body, error = self._read_body()
                if error:
                    return self._send(*error)
                return self._send(*web_api.dispatch(services, method, path, query, body))
            if method not in ("GET", "HEAD"):
                return self._send_error(405, "method", "Không hỗ trợ thao tác này.", head)
            if path == "/login":
                return self._login(services.auth, query, head)
            if path == "/huong-dan":
                return self._send(200, {"Content-Type": "text/html; charset=utf-8"},
                                  help_page.HELP_HTML.encode("utf-8"), head)
            if path in STATIC:
                return self._static(*STATIC[path], head)
            return self._send(404, {"Content-Type": "text/plain; charset=utf-8"}, "Không tìm thấy.".encode(), head)
        except Exception as e:  # noqa: BLE001 – lỗi trong handler: ghi nhật ký, trả 500, server vẫn chạy
            if isinstance(e, (ConnectionError, TimeoutError)):
                return None
            self._log("Giao diện web gặp lỗi khi xử lý yêu cầu.",
                      f"{method} {path}: {type(e).__name__}: {_strip_query(e)}", level="error")
            try:
                self._send_error(500, "internal", web_api.INTERNAL_TEXT)
            except OSError:
                pass
            return None

    def _login(self, auth, query, head):
        nonce = urllib.parse.parse_qs(query).get("k", [""])[-1]
        session = auth.redeem(nonce)
        if not session:
            return self._send(401, {"Content-Type": "text/html; charset=utf-8"}, LOGIN_FAILED_HTML, head)
        return self._send(302, {"Location": "/", "Set-Cookie":
                                f"{auth.cookie_name}={session}; HttpOnly; SameSite=Strict; Path=/"}, b"", head)

    def _static(self, name, content_type, head):
        try:
            with open(os.path.join(static_dir(), name), "rb") as f:
                data = f.read()
        except OSError as e:
            self._log("Thiếu file giao diện. Cài lại app.", f"{name}: {e}", level="error")
            return self._send(404, {"Content-Type": "text/plain; charset=utf-8"}, "Không tìm thấy.".encode(), head)
        return self._send(200, {"Content-Type": content_type}, data, head)

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = do_OPTIONS = do_PATCH = _route


class _Server(ThreadingHTTPServer):
    allow_reuse_address = False   # cổng đang có chương trình khác dùng → lỗi → thử cổng sau
    daemon_threads = True

    def __init__(self, address, services):
        self.services = services
        super().__init__(address, _Handler)

    def server_bind(self):
        # Bỏ socket.getfqdn() của HTTPServer (có máy Windows mất vài giây vì tra DNS).
        socketserver.TCPServer.server_bind(self)
        self.server_name = "127.0.0.1"
        self.server_port = self.server_address[1]

    def handle_error(self, request, client_address):
        """Lỗi lọt ra ngoài handler: ghi nhật ký (không query, không stderr); trình duyệt tự ngắt thì bỏ qua."""
        exc = sys.exc_info()[1]
        if exc is None or isinstance(exc, (ConnectionError, TimeoutError)):
            return
        try:
            detail = _strip_query("".join(traceback.format_exception(exc))[-2000:])
            self.services.log("Giao diện web gặp lỗi khi xử lý yêu cầu.", detail=detail, level="error")
        except Exception:  # noqa: BLE001 – không bao giờ để lỗi nhật ký làm chết luồng phục vụ
            pass


def make_server(services, port_range=range(47812, 47822)):
    """Mở server trên 127.0.0.1 ở cổng trống đầu tiên của port_range; báo cổng cho services.auth.

    Trả về (server, port); người gọi tự chạy server.serve_forever() trong luồng nền.
    Mọi cổng đều bận → OSError (Windows báo 10013 hoặc 10048, không nhất thiết EADDRINUSE).
    """
    ports = list(port_range)
    last_error = None
    for port in ports:
        try:
            server = _Server(("127.0.0.1", port), services)
        except OSError as e:
            last_error = e
            continue
        services.auth.set_port(port)
        return server, port
    raise OSError(f"Không mở được cổng giao diện ({ports[0] if ports else '-'}–{ports[-1] if ports else '-'}).") \
        from last_error
