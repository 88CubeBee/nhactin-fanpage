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

    def test_page_tabs_have_deep_links_and_labels(self):
        js = read("app.js")
        for suffix in ("/khach-moi", "/chu-de", "/cai-dat"):
            self.assertIn(suffix, js.replace('"khach-moi"', '"/khach-moi"').replace('"chu-de"', '"/chu-de"')
                          .replace('"cai-dat"', '"/cai-dat"'), suffix)
        self.assertRegex(js, r"#\\/page\\/\(\\d\+\)\(\?:\\/\(khach-moi\|chu-de\|cai-dat\)\)")
        for text in ("Tổng quan", "Khách mới", "Khách hay hỏi gì", "Cài đặt page", "Kiểm tra ngay", "Bật đếm chủ đề"):
            self.assertIn(f'"{text}"', js, text)
        self.assertIn('"progress"', js)
        self.assertIn('role: "tab"', js)
        self.assertIn('"aria-selected"', js)
        self.assertNotIn("hbarChart", js)
        self.assertNotIn("pageTab =", js)

    def test_css_has_component_layer_and_accessible_colours(self):
        css = read("style.css")
        self.assertIn("--primary:", css)
        self.assertIn(":focus-visible", css)
        self.assertIn("prefers-reduced-motion", css)
        self.assertIn("pointer: coarse", css)
        primary = re.search(r"button\.primary[^{]*\{([^}]*)\}", css).group(1)
        self.assertIn("var(--primary)", primary)
        self.assertNotIn("var(--brand)", primary)
        for cls in (".toolbar", ".seg", ".empty-state", ".save-bar", ".zalo-preview", ".bubble", ".rank-list",
                    ".pick-list", ".cards", ".ov-grid", ".note", ".page-card", ".danger-zone", ".term-row",
                    ".var-table", ".tpl-grid", ".kpi", ".status-pill"):
            self.assertRegex(css, re.escape(cls) + r"[\s,.:{\[>]", cls)
        for dead in (".split", ".list-item", ".hbar", ".var {"):
            self.assertNotIn(dead, css, dead)

    def test_templates_show_real_preview_and_insertable_vars(self):
        js = read("app.js")
        for text in ("Dùng lại mẫu mặc định", "Biến dùng được – bấm để chèn", "/api/messages/samples", "setRangeText",
                     "Tin Zalo sẽ gửi (giờ và số là ví dụ)", "Sửa mẫu chung →", "page_id"):
            self.assertIn(text, js, text)
        self.assertNotIn("Rê chuột lên biến", js)
        self.assertNotIn("Xem trước (số liệu mẫu)", js)

    def test_recipients_show_bot_pages_and_message_kinds(self):
        js = read("app.js")
        for text in ("Bot gửi tin", "Nhận tin của", "Nhắc tin chưa đọc", "Báo cáo tuần", "Bật/tắt/thoát app",
                     "Mã chat", "Bắt đầu tìm", "đang nhận", "+ Thêm nơi nhận mới"):
            self.assertIn(text, js, text)
        self.assertNotIn("Chat ID", js)
        self.assertNotIn("selectedRecipient", js)

    def test_many_bots_each_listen_and_send_with_their_own_bot(self):
        js = read("app.js")
        for text in ('"/api/bots"', "/api/bots/${bot.id}/check", "+ Thêm bot", "Đổi token", "Đổi tên",
                     "bot_id: bot.id", "bot_id: b.id", "groupByBot", "previewBot", "carry_over_until",
                     "Nhắc cả tin chưa đọc từ hôm qua"):
            self.assertIn(text, js, text)
        # màn hình mới không còn ghi token bot qua cài đặt chung một-bot
        self.assertNotIn("zalo_token", js)
        self.assertNotIn("botOf(", js)

    def test_renamed_labels_and_safe_quit(self):
        js = read("app.js")
        html = read("index.html")
        self.assertNotIn("Đếm tin ngay", js)
        self.assertNotIn("Lấy ID", js)
        for text in ("Thêm page này", "Có thay đổi chưa lưu", "Thoát app", "Gộp tin nhắn liền nhau", "Excel (file CSV)"):
            self.assertIn(text, js, text)
        self.assertIn("Nơi nhận Zalo</a>", html)
        # "Thoát" chỉ còn ở Cài đặt chung (vùng nguy hiểm), không nằm cạnh danh sách page ở Tổng quan
        overview = js[js.index("function overviewList"):js.index("async function quitApp")]
        self.assertNotIn("quitApp", overview)

    def test_tab_icon_follows_tray_state(self):
        js = read("app.js")
        for name in ("/favicon.svg", "/favicon-unread.svg", "/favicon-off.svg", "tray_state", 'link[rel="icon"]'):
            self.assertIn(name, js, name)

    def test_every_css_class_used_in_js_exists(self):
        js = read("app.js")
        css = read("style.css")
        used = set()
        for m in re.finditer(r'class: [`"]([^`"]+)[`"]', js):
            for name in m.group(1).split():
                if re.fullmatch(r"[a-z][a-z0-9_-]*", name):
                    used.add(name)
        # class chỉ dùng làm móc JS / ngữ nghĩa, không cần quy tắc CSS
        exempt = {"stale", "form", "gone", "others", "vars", "tpl-editor", "picker", "pc-status", "recipient-card",
                  "topic-group", "term-main", "chart-box", "hide-sm", "single", "inline", "four", "warn", "center",
                  "indent", "kinds", "compact", "value", "name", "rank", "count", "icon", "title", "text", "label",
                  "small", "muted", "ok", "error", "dirty-text", "spacer"}
        missing = sorted(c for c in used - exempt if not re.search(r"\." + re.escape(c) + r"\b", css))
        self.assertEqual(missing, [])

    def test_confirmations_use_in_page_dialog_not_browser_confirm(self):
        js = read("app.js")
        code = re.sub(r"/\*.*?\*/|//[^\n]*", "", js, flags=re.S)  # bỏ chú thích
        self.assertIsNone(re.search(r"\b(confirm|alert|prompt)\(", code))
        self.assertIn("showModal()", js)
        for needle in ("Xoá hẳn", "Thoát hẳn app?", "Tắt theo dõi"):
            self.assertIn(needle, js)

    def test_page_form_warns_when_work_start_hides_overnight_reminders(self):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src", "web", "app.js")
        with open(path, encoding="utf-8") as f:
            js = f.read()
        self.assertIn("start.value >= carryAt.value", js)
        self.assertIn("tin tối qua sẽ không được nhắc", js)
        self.assertIn("Chọn giờ cho mục “Tin chưa đọc từ tối qua”", js)


if __name__ == "__main__":
    unittest.main()
