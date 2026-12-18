"""Đăng nhập giao diện web: link dùng 1 lần, cookie phiên theo cổng, kiểm tra Host/Origin/X-Requested-With."""
import os
import sys
import unittest
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_servers  # noqa: E402

fake_servers.isolate_env()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from web_auth import WebAuth  # noqa: E402

HOST = "127.0.0.1:47812"


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def nonce_of(url):
    return urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["k"][0]


class WebAuthTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.auth = WebAuth(clock=self.clock)
        self.auth.set_port(47812)

    def login(self):
        return self.auth.redeem(nonce_of(self.auth.new_login_url()))

    def headers(self, session, host=HOST, cookie_name=None, **extra):
        h = {"Host": host}
        if session is not None:
            h["Cookie"] = f"other=1; {cookie_name or self.auth.cookie_name}={session}"
        h.update(extra)
        return h

    def test_cookie_name_and_login_url(self):
        self.assertEqual(self.auth.cookie_name, "nt_session_47812")
        url = self.auth.new_login_url()
        self.assertTrue(url.startswith("http://127.0.0.1:47812/login?k="))
        self.assertGreaterEqual(len(nonce_of(url)), 43)

    def test_nonce_is_one_time(self):
        k = nonce_of(self.auth.new_login_url())
        first = self.auth.redeem(k)
        self.assertTrue(first)
        self.assertIsNone(self.auth.redeem(k))

    def test_nonce_expires_after_two_minutes(self):
        k = nonce_of(self.auth.new_login_url())
        self.clock.t += 121
        self.assertIsNone(self.auth.redeem(k))

    def test_unknown_or_bad_nonce(self):
        self.assertIsNone(self.auth.redeem("nope"))
        self.assertIsNone(self.auth.redeem(None))
        self.assertIsNone(self.auth.redeem(""))

    def test_many_sessions_stay_valid(self):
        s1, s2 = self.login(), self.login()
        self.assertNotEqual(s1, s2)
        self.login()
        self.assertIsNone(self.auth.check(self.headers(s1), "GET"))
        self.assertIsNone(self.auth.check(self.headers(s2), "GET"))

    def test_idle_expiry(self):
        idle = self.login()
        busy = self.login()
        for _ in range(12):
            self.clock.t += 3600
            self.assertIsNone(self.auth.check(self.headers(busy), "GET"))
        self.clock.t += 1
        self.assertEqual(self.auth.check(self.headers(idle), "GET"), 401)
        self.assertIsNone(self.auth.check(self.headers(busy), "GET"))

    def test_host_and_cookie_rules(self):
        s = self.login()
        self.assertIsNone(self.auth.check(self.headers(s), "GET"))
        self.assertIsNone(self.auth.check(self.headers(s, host="localhost:47812"), "GET"))
        self.assertEqual(self.auth.check(self.headers(None), "GET"), 401)
        self.assertEqual(self.auth.check(self.headers(s, cookie_name="nt_session_47813"), "GET"), 401)
        self.assertEqual(self.auth.check(self.headers("forged"), "GET"), 401)
        for host in ("evil.com:47812", "127.0.0.1:9999", "127.0.0.1", "", "127.0.0.1:47812.evil.com"):
            self.assertEqual(self.auth.check(self.headers(s, host=host), "GET"), 403, host)
        self.assertEqual(self.auth.check({"Cookie": f"{self.auth.cookie_name}={s}"}, "GET"), 403)

    def test_non_get_needs_requested_with(self):
        s = self.login()
        for method in ("POST", "PUT", "DELETE"):
            self.assertEqual(self.auth.check(self.headers(s), method), 403, method)
            self.assertIsNone(self.auth.check(self.headers(s, **{"X-Requested-With": "nhactin"}), method))
        self.assertEqual(self.auth.check(self.headers(s, **{"X-Requested-With": "XMLHttpRequest"}), "POST"), 403)
        self.assertIsNone(self.auth.check(self.headers(s), "HEAD"))

    def test_origin_rules(self):
        s = self.login()
        xr = {"X-Requested-With": "nhactin"}
        self.assertEqual(self.auth.check(self.headers(s, Origin="http://evil.com", **xr), "POST"), 403)
        self.assertIsNone(self.auth.check(self.headers(s, Origin="http://127.0.0.1:47812", **xr), "POST"))
        self.assertIsNone(self.auth.check(self.headers(s, Origin="http://localhost:47812", **xr), "POST"))
        self.assertEqual(self.auth.check(self.headers(s, Origin="http://127.0.0.1:47813", **xr), "POST"), 403)
        self.assertEqual(self.auth.check(self.headers(s, Origin="null", **xr), "POST"), 403)
        self.assertEqual(self.auth.check(self.headers(s, Origin="http://evil.com"), "GET"), 403)

    def test_without_session_requirement(self):
        """Trang tĩnh/đăng nhập: vẫn kiểm tra Host/Origin nhưng không cần phiên."""
        self.assertIsNone(self.auth.check({"Host": HOST}, "GET", session=False))
        self.assertEqual(self.auth.check({"Host": "evil.com:47812"}, "GET", session=False), 403)

    def test_fallback_port(self):
        """S-74: server chuyển sang 47813 → link, tên cookie, Host, Origin đều theo 47813."""
        old = self.login()
        self.auth.set_port(47813)
        self.assertEqual(self.auth.cookie_name, "nt_session_47813")
        self.assertTrue(self.auth.new_login_url().startswith("http://127.0.0.1:47813/login?k="))
        s = self.login()
        self.assertIsNone(self.auth.check(self.headers(s, host="127.0.0.1:47813"), "GET"))
        self.assertEqual(self.auth.check(self.headers(s, host=HOST), "GET"), 403)
        self.assertEqual(self.auth.check(
            self.headers(old, host="127.0.0.1:47813", cookie_name="nt_session_47812"), "GET"), 401)
        self.assertEqual(self.auth.check(self.headers(
            s, host="127.0.0.1:47813", Origin="http://127.0.0.1:47812", **{"X-Requested-With": "nhactin"}),
            "POST"), 403)

    def test_no_port_rejects_everything(self):
        auth = WebAuth(clock=self.clock)
        self.assertEqual(auth.check({"Host": HOST}, "GET", session=False), 403)


if __name__ == "__main__":
    unittest.main()
