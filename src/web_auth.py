"""Đăng nhập giao diện web cục bộ (chỉ file này biết kiểu "link dùng 1 lần" – sau này thay bằng mật khẩu được).

- App mở trình duyệt bằng link `http://127.0.0.1:<cổng>/login?k=<nonce>`; nonce dùng đúng 1 lần, sống 2 phút.
- Đổi nonce lấy cookie phiên `nt_session_<cổng>` (tên theo cổng chỉ để tránh trùng giữa các cổng; trình duyệt
  không tách cookie theo cổng). Nhiều phiên cùng sống (nhiều tab/trình duyệt); phiên bỏ không quá 12 giờ thì hết.
- Mọi yêu cầu: Host phải đúng `127.0.0.1:<cổng>` hoặc `localhost:<cổng>` (chống DNS rebinding); có Origin thì
  Origin cũng phải đúng như vậy; mọi lệnh khác GET/HEAD phải có `X-Requested-With: nhactin` (trang web lạ không
  gửi được header này mà không qua preflight, và server không bao giờ trả lời preflight).
- Phiên chỉ nằm trong bộ nhớ: thoát app = mọi phiên hết.
"""
import hmac
import secrets
import threading
import time

NONCE_TTL = 120            # giây
SESSION_IDLE = 12 * 3600   # giây không dùng thì phiên hết
REQUESTED_WITH = "nhactin"
SAFE_METHODS = ("GET", "HEAD")


def _header(headers, name):
    """Đọc header không phân biệt hoa thường (dict thường trong test, HTTPMessage khi chạy thật)."""
    value = headers.get(name)
    if value is None:
        for key in headers.keys():
            if key.lower() == name.lower():
                return headers[key]
    return value


def _cookie_value(cookie_header, name):
    """Giá trị cookie `name` trong header Cookie, không có → None. Tự tách, không ném lỗi với cookie lạ."""
    for part in (cookie_header or "").split(";"):
        key, sep, value = part.strip().partition("=")
        if sep and key.strip() == name:
            return value.strip()
    return None


class WebAuth:
    def __init__(self, clock=None):
        """clock() → số giây (mặc định time.monotonic); test truyền đồng hồ giả."""
        self._clock = clock or time.monotonic
        self._lock = threading.Lock()
        self._nonces = {}     # nonce -> lúc tạo
        self._sessions = {}   # giá trị phiên -> lần dùng gần nhất
        self.port = None
        self.cookie_name = ""

    def set_port(self, port):
        """Gọi sau khi server mở được cổng: link, tên cookie, Host và Origin đều theo cổng này."""
        self.port = int(port)
        self.cookie_name = f"nt_session_{self.port}"

    def _allowed_hosts(self):
        return {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}

    def new_login_url(self):
        nonce = secrets.token_urlsafe(32)
        with self._lock:
            now = self._clock()
            self._nonces = {k: t for k, t in self._nonces.items() if now - t <= NONCE_TTL}
            self._nonces[nonce] = now
        return f"http://127.0.0.1:{self.port}/login?k={nonce}"

    def redeem(self, nonce):
        """Đổi nonce (1 lần, ≤ 2 phút) lấy giá trị phiên mới; sai/hết hạn/dùng rồi → None."""
        if not isinstance(nonce, str) or not nonce:
            return None
        with self._lock:
            now = self._clock()
            match = None
            for known in list(self._nonces):
                if hmac.compare_digest(known.encode(), nonce.encode()):
                    match = known
            if match is None:
                return None
            created = self._nonces.pop(match)
            if now - created > NONCE_TTL:
                return None
            session = secrets.token_urlsafe(32)
            self._sessions[session] = now
            return session

    def _session_ok(self, value):
        if not value:
            return False
        with self._lock:
            now = self._clock()
            self._sessions = {k: t for k, t in self._sessions.items() if now - t <= SESSION_IDLE}
            for known in list(self._sessions):
                if hmac.compare_digest(known.encode(), value.encode()):
                    self._sessions[known] = now
                    return True
        return False

    def check(self, headers, method, session=True):
        """None = cho qua; 403 = Host/Origin/header sai; 401 = thiếu hoặc hết phiên.

        session=False: chỉ kiểm tra Host/Origin/X-Requested-With (trang tĩnh, /login, /huong-dan).
        """
        if self.port is None:
            return 403
        hosts = self._allowed_hosts()
        if (_header(headers, "Host") or "").strip() not in hosts:
            return 403
        origin = _header(headers, "Origin")
        if origin is not None and origin.strip() not in {f"http://{h}" for h in hosts}:
            return 403
        if method.upper() not in SAFE_METHODS and _header(headers, "X-Requested-With") != REQUESTED_WITH:
            return 403
        if not session:
            return None
        value = _cookie_value(_header(headers, "Cookie"), self.cookie_name)
        return None if self._session_ok(value) else 401
