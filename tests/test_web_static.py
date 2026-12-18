"""Kiểm tra tĩnh giao diện web: không có cách chèn HTML/JS nào từ dữ liệu, không style nội tuyến, đủ màn hình."""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_servers  # noqa: E402

fake_servers.isolate_env()
WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src", "web")

BANNED_JS = [r"innerHTML", r"outerHTML", r"insertAdjacentHTML", r"document\.write", r"new Function", r"eval\(",
             r"setAttribute\(\s*['\"](on\w+|href|src|style)['\"]", r"\.on\w+\s*=",
             # thêm: không đụng style nội tuyến bằng JS, không nạp gì từ ngoài
             r"\.style\b", r"cssText", r"https?://(?!www\.w3\.org/2000/svg\b)"]
ROUTES = ["#/", "#/them-page", "#/page/", "#/noi-nhan", "#/tu-khoa", "#/cai-dat", "#/nhat-ky", "/huong-dan"]


def read(name):
    with open(os.path.join(WEB, name), encoding="utf-8") as f:
        return f.read()


class StaticUiTests(unittest.TestCase):
    def test_app_js_has_no_injection_sinks(self):
        js = read("app.js")
        for pattern in BANNED_JS:
            self.assertIsNone(re.search(pattern, js), pattern)

    def test_index_html_has_no_inline_code_or_style(self):
        html = read("index.html")
        self.assertIsNone(re.search(r"\son\w+\s*=", html, re.I))
        self.assertIsNone(re.search(r"style\s*=", html, re.I))
        self.assertIsNone(re.search(r"<style", html, re.I))
        self.assertIsNone(re.search(r"https?://", html))
        scripts = re.findall(r"<script\b([^>]*)>(.*?)</script>", html, re.S | re.I)
        self.assertEqual(len(scripts), 1)
        self.assertIn('src="/app.js"', scripts[0][0])
        self.assertEqual(scripts[0][1].strip(), "")
        self.assertIn('href="/style.css"', html)
        self.assertEqual(len(re.findall(r'<main id="app"', html)), 1)

    def test_css_loads_nothing_external(self):
        css = read("style.css")
        self.assertIsNone(re.search(r"@import|url\(", css))

    def test_every_route_is_handled(self):
        js = read("app.js")
        for route in ROUTES:
            self.assertIn(route, js, route)

    def test_requests_carry_custom_header(self):
        js = read("app.js")
        self.assertIn('"X-Requested-With": "nhactin"', js)
        self.assertEqual(len(re.findall(r"\bfetch\(", js)), 1, "chỉ gọi fetch trong một hàm bọc duy nhất")
        self.assertIn("Đã có thay đổi ở tab khác. Bấm Tải lại.", js)
        self.assertIn("Mở lại từ icon lá cờ ở khay", js)
        self.assertIn("createElementNS", js)


if __name__ == "__main__":
    unittest.main()
