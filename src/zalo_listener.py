"""Nút "Lấy ID": nghe bot Zalo trong nền (mặc định 2 phút) và gom các nơi vừa nhắn cho bot.

Zalo chỉ cho biết Chat ID khi nơi đó nhắn cho bot, nên người dùng bấm "Lấy ID" rồi nhắn một tin bất kỳ
cho bot từ điện thoại hoặc từ nhóm. Giao diện hỏi `status()` vài giây một lần để hiện các nơi tìm thấy.
Mỗi lúc chỉ có MỘT luồng nghe; bấm lại khi đang nghe chỉ kéo dài thời gian nghe.
"""
import threading
import time

import core

POLL_MAX_WAIT = 10   # giây mỗi lần hỏi Zalo (long-poll)
NO_TOKEN = "Chưa có token bot Zalo. Nhập ở mục Cài đặt trước."
BOT_ERROR = "Không nghe được bot Zalo. Kiểm tra token bot Zalo ở mục Cài đặt."
NET_ERROR = "Không có mạng hoặc không vào được Zalo. Thử lại sau."
OTHER_ERROR = "Có lỗi khi nghe bot Zalo. Thử lại sau."


class ZaloListener:
    def __init__(self, store, poll=core.zalo_poll_chats, log=None):
        """poll(token, wait) → [{"chat_id","group","sender","text"}]; log: AppLog (tuỳ chọn) để ghi chi tiết lỗi."""
        self._store = store
        self._poll = poll
        self._log = log
        self._lock = threading.Lock()
        self._thread = None
        self._deadline = 0.0
        self._found = {}      # chat_id -> {"chat_id","group","sender","text"} theo thứ tự tìm thấy
        self._error = None

    def _listening_locked(self):
        return self._thread is not None and self._error is None and time.monotonic() < self._deadline

    def start(self, seconds=120):
        """Bắt đầu (hoặc kéo dài) lượt nghe `seconds` giây. Không có token bot → ghi lỗi, không nghe."""
        token = (self._store.get_settings().get("zalo_token") or "").strip()
        with self._lock:
            if not self._listening_locked():
                self._found = {}
            self._error = None
            if not token:
                self._error = NO_TOKEN
                return
            self._deadline = time.monotonic() + float(seconds)
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, args=(token,), name="zalo-listener", daemon=True)
                self._thread.start()

    def stop(self):
        """Dừng nghe (thoát app / dọn test). Luồng nền tự kết thúc sau lần hỏi Zalo đang dở."""
        with self._lock:
            self._deadline = 0.0

    def _run(self, token):
        while True:
            with self._lock:
                remaining = self._deadline - time.monotonic()
                if remaining <= 0 or self._error is not None:
                    self._thread = None
                    return
            wait = max(1, min(POLL_MAX_WAIT, int(remaining + 0.999)))
            try:
                chats = self._poll(token, wait=wait)
            except Exception as e:  # noqa: BLE001 – lỗi gì cũng phải dừng nghe và báo, không chết im lặng
                text = BOT_ERROR if isinstance(e, core.ZaloError) else (
                    NET_ERROR if isinstance(e, core.NetError) else OTHER_ERROR)
                if self._log:
                    self._log(text, detail=f"Lấy ID: {type(e).__name__}: {e}", level="warn")
                with self._lock:
                    self._error = text
                    self._thread = None
                return
            with self._lock:
                for c in chats or []:
                    cid = str((c or {}).get("chat_id") or "").strip()
                    if cid and cid not in self._found:
                        self._found[cid] = {"chat_id": cid, "group": bool(c.get("group")),
                                            "sender": str(c.get("sender") or ""), "text": str(c.get("text") or "")}

    def status(self):
        """{"listening", "found": [{chat_id, group, sender, text, known}], "error", "seconds_left"}."""
        with self._lock:
            listening = self._listening_locked()
            found = [dict(f) for f in self._found.values()]
            error = self._error
            left = max(0, int(self._deadline - time.monotonic())) if listening else 0
        known = {r["chat_id"] for r in self._store.list_recipients()} if found else set()
        for f in found:
            f["known"] = f["chat_id"] in known
        return {"listening": listening, "found": found, "error": error, "seconds_left": left}
