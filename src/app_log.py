"""Nhật ký của app: câu ngắn tiếng Việt vào CSDL (hiện trên giao diện) + chi tiết kỹ thuật vào nhat_ky.txt.

- Mọi token/khoá (lấy từ `secrets()` ở MỖI lần ghi, nên token vừa đổi cũng được che) được thay bằng ***
  ở cả CSDL lẫn file, kể cả dạng đã mã hoá trong URL.
- `detail` (chi tiết kỹ thuật) chỉ vào file, không vào CSDL.
- File tự xoay vòng ở 1 MB, giữ 2 bản cũ (nhat_ky.txt.1, nhat_ky.txt.2).
- Ghi nhật ký không bao giờ làm app lỗi: CSDL bận/đã đóng, ổ đĩa đầy… đều bị bỏ qua.
"""
import logging
import logging.handlers
import sqlite3
import urllib.parse
from datetime import datetime

import core

MAX_BYTES = 1_000_000
BACKUP_COUNT = 2


def redact(text, secrets):
    """Thay mọi bí mật (và dạng mã hoá URL của nó) trong `text` bằng ***. Bí mật dài được thay trước."""
    if not text:
        return text
    forms = set()
    for s in secrets:
        if not isinstance(s, str) or not s.strip():
            continue
        forms.update({s, s.strip(), urllib.parse.quote(s, safe=""), urllib.parse.quote(s, safe=":"),
                      urllib.parse.quote_plus(s)})
    for form in sorted((f for f in forms if f), key=len, reverse=True):
        text = text.replace(form, "***")
    return text


class AppLog:
    def __init__(self, store, file_path, secrets=lambda: []):
        """store: có add_log(level, text, page_id); secrets: hàm trả về danh sách bí mật (app truyền store.secret_values)."""
        self._store = store
        self._secrets = secrets
        # Logger riêng, không đăng ký vào cây logging chung (không lẫn với thư viện khác, không giữ lại sau khi bỏ).
        self._logger = logging.Logger("nhactin.app_log", logging.INFO)
        self._logger.propagate = False
        self._handler = None
        try:
            self._handler = logging.handlers.RotatingFileHandler(
                file_path, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8", delay=True)
            self._handler.setFormatter(logging.Formatter("%(message)s"))
            self._logger.addHandler(self._handler)
        except OSError:
            pass  # không mở được file nhật ký: vẫn ghi CSDL

    def _secret_list(self):
        try:
            return list(self._secrets() or [])
        except Exception:  # noqa: BLE001 – nhật ký không bao giờ được làm app lỗi
            return []

    def __call__(self, text, detail=None, section=None, page_id=None, level="info"):
        try:
            secrets = self._secret_list()
            shown = str(text) + (f" (Hướng dẫn: {section})" if section else "")
            shown = redact(shown, secrets)
            try:
                self._store.add_log(level, shown, page_id)
            except sqlite3.Error:
                pass  # CSDL bận/đã đóng: dòng vẫn vào file bên dưới
            line = f"{datetime.now(core.VN_TZ):%d/%m %H:%M:%S}  {shown}"
            if detail:
                line += f"  | {redact(str(detail), secrets)}"
            self._logger.info(line)
        except Exception:  # noqa: BLE001 – nhật ký không bao giờ được làm app lỗi
            pass

    def close(self):
        """Đóng file nhật ký (khi thoát app / cuối test)."""
        if self._handler is not None:
            self._logger.removeHandler(self._handler)
            self._handler.close()
            self._handler = None
