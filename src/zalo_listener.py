"""Nút "Bắt đầu tìm": nghe MỘT bot Zalo trong nền (mặc định 2 phút) và gom các nơi vừa nhắn cho bot đó.

Zalo chỉ cho biết Chat ID khi nơi đó nhắn cho bot, nên người dùng bấm "Bắt đầu tìm" ở nhóm của một bot rồi nhắn một
tin bất kỳ cho bot đó từ điện thoại hoặc từ nhóm. Giao diện hỏi `status()` vài giây một lần để hiện các nơi tìm thấy;
nơi nào được "Thêm" thì thuộc về bot đang nghe (`status()["bot_id"]`).
Mỗi lúc chỉ có MỘT phiên nghe: bấm lại cùng bot khi đang nghe chỉ kéo dài thời gian; bot khác → ListenerBusy.
Mỗi phiên có số thứ tự: kết quả của lần hỏi Zalo thuộc phiên cũ (bot cũ) bị bỏ, không bao giờ gắn nhầm bot.
"""
import threading
import time

import core

POLL_MAX_WAIT = 10   # giây mỗi lần hỏi Zalo (long-poll)
NO_TOKEN = "Chưa có token bot Zalo. Nhập ở mục Cài đặt trước."
NO_BOT = "Chưa có bot Zalo. Thêm bot ở mục Cài đặt trước."
BOT_ERROR = "Không nghe được bot Zalo. Kiểm tra token bot Zalo ở mục Cài đặt."
NET_ERROR = "Không có mạng hoặc không vào được Zalo. Thử lại sau."
OTHER_ERROR = "Có lỗi khi nghe bot Zalo. Thử lại sau."


class ListenerBusy(Exception):
    """Đang tìm bằng một bot khác."""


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
        self._bot_id = None
        self._token = ""
        self._session = 0

    def _listening_locked(self):
        return self._thread is not None and self._error is None and time.monotonic() < self._deadline

    def _resolve_bot(self, bot_id):
        if bot_id is None:
            bots = self._store.list_bots()
            return bots[0] if bots else None
        return self._store.get_bot(bot_id)

    def start(self, seconds=120, bot_id=None):
        """Bắt đầu (hoặc kéo dài) lượt nghe `seconds` giây bằng bot `bot_id` (None = bot đầu tiên).

        Không có bot / bot chưa có token → ghi lỗi, không nghe. Đang nghe bằng bot khác → ListenerBusy.
        """
        bot = self._resolve_bot(bot_id)
        token = ((bot or {}).get("token") or "").strip()
        with self._lock:
            listening = self._listening_locked()
            if listening and bot is not None and bot["id"] != self._bot_id:
                raise ListenerBusy(self._bot_id)
            if not listening:
                self._found = {}
                self._session += 1
            self._error = None
            self._bot_id = bot["id"] if bot else None
            if not token:
                self._error = NO_BOT if bot is None else NO_TOKEN
                return
            self._token = token
            self._deadline = time.monotonic() + float(seconds)
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="zalo-listener", daemon=True)
                self._thread.start()

    def stop(self):
        """Dừng nghe (thoát app / dọn test). Luồng nền tự kết thúc sau lần hỏi Zalo đang dở."""
        with self._lock:
            self._deadline = 0.0

    def forget_bot(self, bot_id):
        """Bot `bot_id` vừa đổi token hoặc bị xoá: nếu đang/vừa tìm bằng bot đó thì dừng và bỏ các nơi đã tìm thấy.

        Chat ID tìm bằng token cũ thuộc về bot Zalo cũ; để lại thì "Thêm" sẽ gắn nó vào bot mang token mới (gửi không
        tới). Lần hỏi Zalo đang dở (token cũ) thuộc phiên cũ nên kết quả của nó cũng bị bỏ.
        """
        with self._lock:
            if self._bot_id != bot_id:
                return
            self._session += 1
            self._found = {}
            self._deadline = 0.0
            self._token = ""

    def _run(self):
        while True:
            with self._lock:
                remaining = self._deadline - time.monotonic()
                if remaining <= 0 or self._error is not None:
                    self._thread = None
                    return
                session, token = self._session, self._token
            wait = max(1, min(POLL_MAX_WAIT, int(remaining + 0.999)))
            try:
                chats = self._poll(token, wait=wait)
            except Exception as e:  # noqa: BLE001 – lỗi gì cũng phải dừng nghe và báo, không chết im lặng
                with self._lock:
                    if session != self._session:
                        continue  # lỗi của phiên cũ (bot cũ): phiên mới tự hỏi lại bằng token của nó
                text = BOT_ERROR if isinstance(e, core.ZaloError) else (
                    NET_ERROR if isinstance(e, core.NetError) else OTHER_ERROR)
                if self._log:
                    self._log(text, detail=f"Tìm nơi nhận: {type(e).__name__}: {e}", level="warn")
                with self._lock:
                    self._error = text
                    self._thread = None
                return
            with self._lock:
                if session != self._session:
                    continue  # tin nhắn tới bot của phiên cũ: không gắn sang bot đang nghe
                for c in chats or []:
                    cid = str((c or {}).get("chat_id") or "").strip()
                    if cid and cid not in self._found:
                        self._found[cid] = {"chat_id": cid, "group": bool(c.get("group")),
                                            "sender": str(c.get("sender") or ""), "text": str(c.get("text") or "")}

    def status(self):
        """{"listening", "bot_id", "found": [{chat_id, group, sender, text, known}], "error", "seconds_left"}.

        known = Chat ID đã là nơi nhận của CHÍNH bot đang nghe (cùng Chat ID ở bot khác vẫn thêm được).
        """
        with self._lock:
            listening = self._listening_locked()
            found = [dict(f) for f in self._found.values()]
            error = self._error
            bot_id = self._bot_id
            left = max(0, int(self._deadline - time.monotonic())) if listening else 0
        known = {r["chat_id"] for r in self._store.list_recipients() if r.get("bot_id") == bot_id} if found else set()
        for f in found:
            f["known"] = f["chat_id"] in known
        return {"listening": listening, "bot_id": bot_id, "found": found, "error": error, "seconds_left": left}
