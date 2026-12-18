"""Máy chủ Facebook Graph + Zalo giả dùng chung cho mọi test, và hàm cách ly môi trường.

- `isolate_env()`: mọi module test mới gọi NGAY khi import (trước khi import module nào trong src/) để app
  không bao giờ đụng tới %APPDATA%\\NhacTinFanpage thật hay cổng khoá 47811 của app đang chạy.
- `start_fake_server()`: bật `Handler` trên 127.0.0.1 (cổng ngẫu nhiên), trả về (server, base_url).
Chỉ dùng giá trị giả (GOOD, BADTOKEN, 1566…), không bao giờ có token thật.
"""
import json
import os
import tempfile
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

os.environ.setdefault("NO_PROXY", "127.0.0.1")
os.environ.setdefault("no_proxy", "127.0.0.1")

TEST_LOCK_PORT = "47911"
_isolated_dir = None


def isolate_env():
    """Đặt NHACTIN_DATA_DIR vào một thư mục tạm và NHACTIN_LOCK_PORT=47911. Gọi lại → cùng thư mục."""
    global _isolated_dir
    if _isolated_dir is None:
        _isolated_dir = tempfile.mkdtemp(prefix="nhactin-test-")
    os.environ["NHACTIN_DATA_DIR"] = _isolated_dir
    os.environ["NHACTIN_LOCK_PORT"] = TEST_LOCK_PORT
    return _isolated_dir


# Tin mẫu của hội thoại (khách 999 nhắn, page 1566 trả lời – tin của page phải bị lọc bỏ).
CUSTOMER_TEXT = "cho mình đặt bàn 4 người, sđt 0912345678"
CONTENT_TIME = "2026-12-05T03:54:00+0000"


def _content_conversation(conv_id):
    return {"id": conv_id, "updated_time": CONTENT_TIME, "messages": {"data": [
        {"id": f"m_{conv_id}_page", "message": "Dạ shop nhận ạ", "from": {"id": "1566", "name": "Shop Mẫu"},
         "created_time": CONTENT_TIME},
        {"id": f"m_{conv_id}_khach", "message": CUSTOMER_TEXT, "from": {"id": "999", "name": "Khách A"},
         "created_time": CONTENT_TIME},
    ]}}


class Handler(BaseHTTPRequestHandler):
    posts = []
    last_insights_query = None

    def log_message(self, *a):
        pass

    def reply(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = self.path
        if "NOREAD" in p:
            if p.startswith("/1566/conversations") and "participants" in p:
                return self.reply(200, {"data": [{"participants": {"data": [
                    {"id": "999", "name": "Khách A"}, {"id": "1566", "name": "Shop Mẫu"}]}}]})
            if p.startswith("/1566/conversations"):  # đọc hộp thư chỉ cần pages_messaging
                return self.reply(200, {"data": [
                    {"unread_count": 1, "updated_time": "2026-12-05T02:26:49+0000", "id": "t_1"}]})
            if p.startswith("/me?") and "name" not in p.split("fields=")[1].split("&")[0]:
                return self.reply(200, {"id": "1566"})
            return self.reply(400, {"error": {"code": 100, "message": "requires the 'pages_read_engagement' permission"}})
        # Page token thiếu quyền hộp thư: biết mình là page nào nhưng không đọc được hội thoại.
        if "NOINBOX" in p:
            if p.startswith("/me?"):
                return self.reply(200, {"name": "Shop Mẫu", "id": "1566"})
            if p.startswith("/1566/conversations"):
                return self.reply(403, {"error": {"code": 200, "message":
                                                  "(#200) Requires pages_messaging permission to manage the object"}})
        # User token (token cá nhân) dán nhầm chỗ Page token: /me là một người, không có hộp thư.
        if "USERTOKEN" in p:
            if p.startswith("/me?"):
                return self.reply(200, {"name": "Nguyễn Văn A", "id": "7777"})
            if p.startswith("/7777/conversations"):
                return self.reply(400, {"error": {"code": 100, "message":
                                                  "(#100) Tried accessing nonexisting field (conversations) on node type (User)"}})
        if "TRANSIENT" in p:
            return self.reply(500, {"error": {"code": 2, "message": "Service temporarily unavailable"}})
        if "BADTOKEN" in p:
            return self.reply(400, {"error": {"code": 190, "message": "Invalid token BADTOKEN"}})
        # Page thứ hai (id 2002, token chứa PAGE2): hộp thư không có tin chưa đọc, chưa có số liệu.
        if p.startswith("/me?") and "PAGE2" in p:
            return self.reply(200, {"name": "Quán Hai", "id": "2002"})
        if p.startswith("/2002?"):
            return self.reply(200, {"name": "Quán Hai", "id": "2002"})
        if p.startswith("/2002/"):
            return self.reply(200, {"data": []})
        # Nội dung tin khách: PHẢI đứng trước nhánh `messages.limit` bên dưới vì trường mới cũng chứa chữ đó.
        if p.startswith("/1566/conversations") and "NOCONTENT" in p:
            return self.reply(400, {"error": {"code": 10, "message": "(#10) Requires pages_messaging"}})
        if p.startswith("/1566/conversations") and "message," in urllib.parse.unquote(p):
            out = {"data": [_content_conversation("t_1"), _content_conversation("t_2")]}
            if "MANY" in p:  # phân trang không bao giờ tự hết
                out["paging"] = {"next": f"http://127.0.0.1:{self.server.server_port}{p}"}
            return self.reply(200, out)
        if p.startswith("/1566/conversations") and "messages.limit" in urllib.parse.unquote(p):
            if "NOEXPAND" in p:
                return self.reply(400, {"error": {"code": 100, "message": "(#100) Tried accessing nonexisting field (messages)"}})
            return self.reply(200, {"data": [
                {"unread_count": 2, "updated_time": "2026-12-05T03:54:00+0000", "id": "t_1",
                 "messages": {"data": [{"created_time": "2026-12-05T03:54:00+0000"},
                                       {"created_time": "2026-12-05T03:53:00+0000"}]}}]})
        if "NOEXPAND" in p and p.startswith("/1566/conversations"):
            return self.reply(200, {"data": [
                {"unread_count": 2, "updated_time": "2026-12-05T03:54:00+0000", "id": "t_1"}]})
        if p.startswith("/1566/conversations"):
            if "after=2" in p:
                return self.reply(200, {"data": [
                    {"unread_count": 4, "updated_time": "2026-12-04T10:00:00+0000", "id": "t_3"}]})
            nxt = f"http://127.0.0.1:{self.server.server_port}/1566/conversations?after=2&access_token=GOOD"
            return self.reply(200, {"data": [
                {"unread_count": 1, "updated_time": "2026-12-05T02:26:49+0000", "id": "t_1"},
                {"unread_count": 0, "updated_time": "2026-12-05T01:00:00+0000", "id": "t_2"}],
                "paging": {"next": nxt}})
        if p.startswith("/me?"):
            return self.reply(200, {"name": "Shop Mẫu", "id": "1566"})
        if p.startswith("/1566?"):
            return self.reply(200, {"name": "Shop Mẫu", "id": "1566"})
        if p.startswith("/1566/insights") and "metric=page_messages_new_conversations_unique" in p:
            Handler.last_insights_query = urllib.parse.parse_qs(urllib.parse.urlsplit(p).query)
            if "NOINSIGHTS" in p:
                return self.reply(400, {"error": {"code": 10, "message": "(#10) Requires read_insights"}})
            return self.reply(200, {"data": [{
                "name": "page_messages_new_conversations_unique", "period": "day",
                "values": [{"value": 3, "end_time": "2026-12-05T08:00:00+0000"},
                           {"value": 5, "end_time": "2026-12-06T08:00:00+0000"}]}]})
        self.reply(404, {})

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Handler.posts.append((self.path, data))
        if "/botBAD/" in self.path:
            return self.reply(401, {"ok": False, "error_code": 401, "description": "Unauthorized"})
        if self.path.endswith("/getMe"):
            # Shape of the official sample (bot.zaloplatforms.com/docs/apis/getMe); DISPLAY adds display_name,
            # ODD returns a result that is not an object.
            if "ODD" in self.path:
                return self.reply(200, {"ok": True, "result": "?"})
            me = {"id": "1459232241454765289", "account_name": "bot.ShopMau", "account_type": "BASIC",
                  "can_join_groups": False}
            if "DISPLAY" in self.path:
                me["display_name"] = "Bot Shop Mẫu"
            return self.reply(200, {"ok": True, "result": me})
        if "/botMULTI/" in self.path and self.path.endswith("/getUpdates"):
            Handler.multi = getattr(Handler, "multi", 0) + 1
            seq = [
                {"message": {"text": "toi", "chat": {"id": "u-me-000001", "chat_type": "PRIVATE"},
                             "from": {"display_name": "Lan"}}},
                {"message": {"text": "@Bot nhom A", "chat": {"id": "g-AAA-000002", "chat_type": "GROUP"},
                             "from": {"display_name": "Lan"}}},
            ]
            if Handler.multi <= len(seq):
                return self.reply(200, {"ok": True, "result": seq[Handler.multi - 1]})
            return self.reply(200, {"ok": False, "error_code": 408, "description": "Request timeout"})
        if self.path.endswith("/getUpdates"):
            return self.reply(200, {"ok": True, "result": {"message": {
                "text": "hi bot", "chat": {"id": "chat-xyz-123456", "chat_type": "GROUP"},
                "from": {"display_name": "Lan"}}}})
        self.reply(200, {"ok": True, "result": {"message_id": "m1"}})


def start_fake_server():
    """Bật máy chủ giả trong luồng nền. Trả về (server, "http://127.0.0.1:<cổng>"); nhớ gọi server.shutdown()."""
    srv = HTTPServer(("127.0.0.1", 0), Handler)
    Handler.posts = []
    Handler.last_insights_query = None
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_port}"
