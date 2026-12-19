"""Chạy nhiều fanpage cùng lúc trên nền `core.Monitor` (mỗi page một Monitor, giữ nguyên logic nhắc của 1.x).

Rào chắn (không bao giờ nhắc trùng hay mất nhắc vì lỗi phụ):
- Mỗi lượt của một page chạy trên executor; page đang chạy nằm trong tập "in flight" → không bao giờ chạy 2 lượt
  cùng lúc cho một page. Lỗi bất ngờ của một lượt bị bắt: trạng thái `warn`, thử lại sau 2 phút.
- Ghi CSDL lỗi (save_state / trạng thái) chỉ ghi nhật ký, không bao giờ làm hỏng lượt → `next_run` luôn được đặt,
  nên tin đã gửi không bị gửi lại ở tick sau.
- Sửa page giữa lượt: không thay Monitor; cấu hình đọc mới ở lượt sau, chu kỳ mới áp dụng ngay sau lượt đang chạy.
- Tắt/xoá page giữa lượt: bộ đếm thế hệ tăng → Monitor cũ không gửi Zalo nữa (dừng lượt trước khi gửi), trạng thái
  của nó bị bỏ. Nếu nó ĐÃ gửi thì đợt nhắc sau lần gửi vẫn được lưu (page còn) và Monitor mới (bật lại nhanh) nhận
  đợt nhắc đó + chờ đủ một chu kỳ → không nhắc trùng.
- Page bật nhưng chưa chạy được (chưa có token bot Zalo, chưa có nơi nhận, lỗi đọc CSDL): tick thử lại sau mỗi
  RETRY_START; đổi token bot Zalo → reload_all.
- Sang ngày nhắc mới: đặt lại đợt nhắc mà KHÔNG gửi tin "đã đọc hết" (hội thoại hôm qua tự rơi khỏi "hôm nay").
  Ngày nhắc đổi lúc 0 giờ; page bật "nhắc cả tin tồn từ hôm qua tới HH:MM" thì đổi lúc HH:MM (core.reminder_day),
  nên tin chưa đọc buổi tối vẫn được nhắc tới sáng hôm sau và không có tin "đã đọc hết" giả lúc 0 giờ.
- Mỗi nơi nhận được gửi bằng token bot của chính nơi đó (zalo_bots.send_cfg).

Cột page_runtime do module này ghi: day, streak_count, streak_start, last_msgs, status, status_text, khach, luot,
checked_at, next_run. Không đụng cột của việc nền (jobs_*, seeded_at, insights_ok, collect_cursor, topics_note).
"""
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import core
import zalo_bots

STATUSES = ("off", "idle", "ok", "unread", "warn", "error", "no_recipient")
CRASH_RETRY = timedelta(minutes=2)
INVALID_RETRY = timedelta(minutes=1)
RETRY_START = timedelta(seconds=60)
RECIPIENT_ERROR = "Chưa có nơi nhận Zalo nào (bấm Lấy ID…)."
TEXT_WAITING = "Đang chờ lần kiểm tra đầu tiên."
TEXT_OFF = "Đang tắt theo dõi."
TEXT_NO_RECIPIENT = "Page chưa có nơi nhận. Chọn nơi nhận Zalo cho page này."
TEXT_CRASH = "Có lỗi không lường trước. App sẽ tự thử lại sau 2 phút."


def _vn_day(dt, carry_over_until=""):
    """Ngày nhắc dạng yyyy-mm-dd (xem core.reminder_day)."""
    return core.reminder_day(dt, carry_over_until).isoformat()


def _iso(dt):
    return dt.isoformat() if dt else None


class StaleMonitor(Exception):
    """Page bị tắt/xoá/thay Monitor giữa lượt: dừng lượt, không gửi gì."""


class PageMonitor(core.Monitor):
    """core.Monitor của một page: đợt nhắc lưu trong page_runtime thay cho state.json."""

    def __init__(self, runner, page_id, gen):
        self.runner = runner
        self.page_id = page_id
        self.gen = gen
        self.last_cfg = None
        self.day = None
        self._run_now = None  # giờ bắt đầu lượt đang chạy (xem run_instant)
        self.sent_at = None  # giờ gửi Zalo gần nhất của lượt đang chạy (None = lượt này chưa gửi)
        super().__init__(get_cfg=self._read_cfg, log=self._log, on_status=self._on_status,
                         fetch=runner.fetch, get_name=runner.get_name, send=self._send, clock=runner.clock)

    @property
    def stale(self):
        return self.runner.gen_of(self.page_id) != self.gen

    def _send(self, cfg, text):
        """Mọi tin Zalo của Monitor đi qua đây: Monitor cũ không bao giờ gửi."""
        if self.stale:
            raise StaleMonitor(self.page_id)
        errors = self.runner.send(cfg, text)
        self.sent_at = self.clock()
        return errors

    def _read_cfg(self):
        cfg = self.runner.page_cfg(self.page_id)
        self.last_cfg = cfg
        return cfg

    def _log(self, text, detail=None, section=None):
        self.runner.log(text, detail=detail, section=section, page_id=self.page_id)

    def _on_status(self, state, text):
        self.runner._on_status(self, state, text)

    def run_instant(self):
        """Giờ dùng cho ngày nhắc và mốc đọc tin: trong một lượt là giờ lúc lượt bắt đầu, để lượt chạy vắt qua giờ tồn
        (hay 0 giờ) không đọc tin theo ngày mới rồi so với đợt nhắc của ngày cũ (sẽ thành "đã đọc hết" giả)."""
        return self._run_now or self.clock()

    def _day(self):
        """Ngày nhắc hiện tại theo cài đặt nhắc tin tồn của page (cfg đọc gần nhất)."""
        return _vn_day(self.run_instant(), (self.last_cfg or {}).get("carry_over_until", ""))

    def start(self):
        try:
            self._read_cfg()  # cần giờ nhắc tin tồn của page để biết đợt nhắc đã lưu còn thuộc ngày nhắc này không
        except (KeyError, sqlite3.Error):
            pass  # lượt đầu đọc lại; tạm coi như tắt nhắc tin tồn
        super().start()
        self.day = self._day()

    def load_state(self):
        try:
            rt = self.runner.store.get_runtime(self.page_id)
        except sqlite3.Error as e:
            self._log("Không đọc được đợt nhắc đã lưu, đếm lại từ đầu.", detail=repr(e))
            return
        if not rt or rt.get("day") != self._day():
            return  # sang ngày nhắc mới hoặc chưa có: đếm lại (quy tắc 1.x)
        try:
            count = int(rt.get("streak_count") or 0)
            last = rt.get("last_msgs")
            last = None if last is None else int(last)
            start = rt.get("streak_start")
            start = datetime.fromisoformat(start) if start else None
        except (TypeError, ValueError):
            return
        self.streak_count, self.last_msgs, self.streak_start = count, last, start

    def save_state(self):
        self.runner._save(self, day=self._day(), streak_count=self.streak_count,
                          streak_start=_iso(self.streak_start), last_msgs=self.last_msgs)

    def run_once(self):
        self._run_now = self.clock()
        try:
            cfg = self._read_cfg()
            today = self._day()
            if self.day is not None and self.day != today:
                # Sang ngày nhắc mới: hội thoại hôm qua rơi khỏi mốc đọc → không được coi là "đã đọc hết".
                self.last_msgs = None
                self.streak_start = None
                self.streak_count = 0
                self.save_state()
            self.day = today
            name = (cfg.get("page_name_cache") or "").strip()
            if name:  # tên page lưu trong CSDL (người dùng thấy) → không tốn thêm một lần gọi Facebook
                self.page_name, self._page_name_for = name, cfg["page_id"]
            super().run_once()
        finally:
            self._run_now = None


class PageRunner:
    def __init__(self, store, log, send=core.zalo_send_all, fetch=core.fetch_summary,
                 get_name=core.fetch_page_name, clock=None, max_workers=4, on_seen=None):
        self.store = store
        self.log = log
        self.send = send
        self._fetch = fetch
        self.get_name = get_name
        self.clock = clock or (lambda: datetime.now(core.VN_TZ))
        self.on_seen = on_seen
        self._lock = threading.RLock()
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="page")
        self._monitors = {}        # page_id → PageMonitor đang chạy
        self._gen = {}             # page_id → thế hệ hiện tại
        self._in_flight = set()
        self._pending_now = set()  # check_now trong lúc page đang chạy
        self._pending_reload = set()
        self._captured = {}        # page_id → summary của lượt đang chạy
        self._last_run = {}        # page_id → giờ bắt đầu lượt gần nhất
        self._view = {}            # page_id → {status, status_text, khach, luot, checked_at}
        self._resumed = {}
        self._retry = {}           # page_id → giờ thử bật lại (page bật nhưng _start chưa được)

    # ------------------------------------------------------------ cấu hình

    def gen_of(self, page_id):
        return self._gen.get(page_id, 0)

    def page_cfg(self, page_id):
        """cfg phẳng kiểu 1.x cho core.Monitor, đọc mới từ CSDL mỗi lần. Page không còn → KeyError."""
        page = self.store.get_page(page_id)
        if page is None:
            raise KeyError(page_id)
        settings = self.store.get_settings()
        recipients = self.store.page_recipients(page_id)
        custom = page["tpl_mode"] == "custom"
        src = page if custom else settings
        return {
            "page_id": page["fb_page_id"],
            "page_token": page["token"],
            **zalo_bots.send_cfg(self.store, recipients),
            "interval_min": page["interval_min"],
            "gop_phut": page["gop_phut"],
            "work_hours_only": page["work_hours_only"],
            "work_start": page["work_start"],
            "work_end": page["work_end"],
            "carry_over_until": page.get("carry_over_until") or "",
            "notify_when_cleared": page["notify_when_cleared"],
            "tpl_remind": src.get("tpl_remind", "") or "",
            "tpl_cleared": src.get("tpl_cleared", "") or "",
            "station_name": settings.get("station_name", ""),
            "page_name_cache": page["name"],
        }

    def _cfg_problem(self, page_id):
        """None nếu cfg hợp lệ, ngược lại (trạng thái, câu báo)."""
        errors = core.validate_config(self.page_cfg(page_id))
        if not errors:
            return None
        if RECIPIENT_ERROR in errors:
            return "no_recipient", TEXT_NO_RECIPIENT
        return "warn", " ".join(errors)

    # ------------------------------------------------------------ ghi CSDL an toàn

    def _write(self, page_id, **fields):
        try:
            self.store.save_runtime(page_id, **fields)
        except sqlite3.Error as e:
            self.log("Không lưu được trạng thái page vào CSDL, sẽ lưu ở lần sau.", detail=repr(e),
                     page_id=page_id, level="warn")

    def _save(self, monitor, **fields):
        """Ghi đợt nhắc của một Monitor. Monitor đã cũ (page bị tắt/xoá giữa lượt) chỉ được ghi khi lượt này ĐÃ gửi
        Zalo và page vẫn còn: đợt nhắc sau lần gửi là sự thật, bật lại page phải tiếp tục từ đó (không nhắc trùng)."""
        if monitor.stale:
            if monitor.sent_at is None:
                return
            try:
                if self.store.get_page(monitor.page_id) is None:
                    return
            except sqlite3.Error:
                return
        self._write(monitor.page_id, **fields)

    def _set_view(self, page_id, status, text, khach=None, luot=None, **extra):
        """Trạng thái hiện trên giao diện (bộ nhớ) + ghi vào page_runtime (lỗi ghi chỉ vào nhật ký)."""
        now = _iso(self.clock())
        self._view[page_id] = {"status": status, "status_text": text, "khach": khach, "luot": luot,
                               "checked_at": now}
        self._write(page_id, status=status, status_text=text, khach=khach, luot=luot, checked_at=now, **extra)

    def _on_status(self, monitor, state, text):
        if monitor.stale:
            return
        if state not in STATUSES:
            state = "warn"
        khach = luot = None
        summary = self._captured.get(monitor.page_id)
        if isinstance(summary, dict) and state in ("ok", "unread"):
            khach = summary.get("khach")
            try:
                luot = core.luot_of(summary, int((monitor.last_cfg or {}).get("gop_phut", 15)))
            except (KeyError, TypeError, ValueError):
                luot = None
        self._set_view(monitor.page_id, state, text, khach, luot)

    # ------------------------------------------------------------ bật / tắt

    def _start(self, page_id):
        """Bắt đầu theo dõi một page (đã giữ khoá). True nếu page đang chạy sau lời gọi.

        Chưa chạy được (cfg chưa hợp lệ, lỗi đọc CSDL) → tick thử lại sau RETRY_START.
        """
        if page_id in self._monitors:
            return True
        try:
            problem = self._cfg_problem(page_id)
        except KeyError:
            self._retry.pop(page_id, None)
            return False
        except sqlite3.Error as e:
            self.log("Không đọc được cài đặt page.", detail=repr(e), page_id=page_id, level="warn")
            self._retry[page_id] = self.clock() + RETRY_START
            return False
        if problem:
            self._retry[page_id] = self.clock() + RETRY_START
            self._set_view(page_id, *problem)
            return False
        self._retry.pop(page_id, None)
        monitor = PageMonitor(self, page_id, self.gen_of(page_id))
        monitor.start()
        self._monitors[page_id] = monitor
        if monitor.streak_count > 0:
            self._resumed[page_id] = (monitor.streak_count, monitor.streak_start)
        self._set_view(page_id, "idle", TEXT_WAITING)
        return True

    def _drop(self, page_id):
        """Bỏ Monitor + tăng thế hệ (đã giữ khoá). Lượt đang chạy của Monitor cũ không gửi/ghi gì được nữa."""
        self._gen[page_id] = self.gen_of(page_id) + 1
        monitor = self._monitors.pop(page_id, None)
        if monitor:
            monitor.stop()
        self._pending_now.discard(page_id)
        self._pending_reload.discard(page_id)
        self._resumed.pop(page_id, None)
        self._retry.pop(page_id, None)
        return monitor is not None

    def _stop(self, page_id):
        was_running = self._drop(page_id)
        self._set_view(page_id, "off", TEXT_OFF, next_run=None)
        return was_running

    def start_all(self):
        """Bật mọi page có pages.enabled = 1 và cfg hợp lệ. Trả về id các page vừa được bật."""
        started = []
        with self._lock:
            for page in self.store.list_pages():
                if page["enabled"] and page["id"] not in self._monitors and self._start(page["id"]):
                    started.append(page["id"])
        return started

    def stop_all(self):
        """Dừng mọi Monitor; không bao giờ đổi pages.enabled."""
        with self._lock:
            return [pid for pid in list(self._monitors) if self._stop(pid)]

    def set_enabled(self, page_id, on):
        """Lưu công tắc + bật/tắt theo dõi.

        Trả về {"changed": công tắc trong CSDL vừa đổi, "started": page vừa bắt đầu chạy,
        "running": page đang chạy, "status_text": vì sao chưa chạy (rỗng nếu đang chạy hoặc đã tắt)}.
        """
        changed = self.store.set_page_enabled(page_id, on)
        with self._lock:
            was = page_id in self._monitors
            if on:
                self._start(page_id)
            else:
                self._stop(page_id)
            running = page_id in self._monitors
            text = ((self._view.get(page_id) or {}).get("status_text") or "") if on and not running else ""
        return {"changed": bool(changed), "started": running and not was, "running": running, "status_text": text}

    def reload_all(self):
        """Nạp lại mọi page (vd. sau khi đổi token bot Zalo): page bật mà chưa chạy được sẽ được bật ngay."""
        for page in self.store.list_pages():
            self.reload_page(page["id"])

    def reload_page(self, page_id):
        """Sau khi sửa/xoá page. Không bao giờ thay Monitor đang chạy dở lượt."""
        page = self.store.get_page(page_id)
        with self._lock:
            if page is None:
                self._drop(page_id)
                self._view.pop(page_id, None)
                self._last_run.pop(page_id, None)
                return
            if not page["enabled"]:
                if page_id in self._monitors:
                    self._stop(page_id)
                return
            if page_id not in self._monitors:
                self._start(page_id)
                return
            if page_id in self._in_flight:
                self._pending_reload.add(page_id)
            else:
                self._apply_interval(page_id)

    def _apply_interval(self, page_id):
        """Chu kỳ mới tính từ lượt gần nhất (chỉ khi page đang theo nhịp thường, không đụng giãn cách lỗi)."""
        monitor = self._monitors.get(page_id)
        last = self._last_run.get(page_id)
        view = self._view.get(page_id) or {}
        if not monitor or not last or view.get("status") not in ("ok", "unread"):
            return
        try:
            monitor.next_run = last + timedelta(minutes=int(self.page_cfg(page_id)["interval_min"]))
        except (KeyError, TypeError, ValueError, sqlite3.Error):
            return
        self._write(page_id, next_run=_iso(monitor.next_run))

    def check_now(self, page_id):
        with self._lock:
            monitor = self._monitors.get(page_id)
            if monitor is None:
                return False
            if page_id in self._in_flight:
                self._pending_now.add(page_id)
            else:
                monitor.request_now()
            return True

    # ------------------------------------------------------------ lập lịch

    def fetch(self, page_id, token):
        """Hàm `fetch` mặc định của PageMonitor; lượt thật dùng closure ghi lại summary (xem _run)."""
        return self._fetch(page_id, token, now=self.clock())

    def _fetch_capture(self, monitor, fb_page_id, token):
        carry = (monitor.last_cfg or {}).get("carry_over_until", "")
        summary = self._fetch(fb_page_id, token, now=monitor.run_instant(), carry_over_until=carry)
        self._captured[monitor.page_id] = summary
        return summary

    def _retry_due_starts(self):
        """Thử bật lại các page bật mà chưa chạy được, mỗi page tối đa một lần mỗi RETRY_START (đã giữ khoá)."""
        now = self.clock()
        for page_id, at in list(self._retry.items()):
            if now < at or page_id in self._monitors:
                continue
            try:
                page = self.store.get_page(page_id)
            except sqlite3.Error as e:
                self.log("Không đọc được cài đặt page.", detail=repr(e), page_id=page_id, level="warn")
                self._retry[page_id] = now + RETRY_START
                continue
            if page is None or not page["enabled"]:
                self._retry.pop(page_id, None)
            else:
                self._start(page_id)

    def tick(self):
        """Đưa các page đến hạn vào executor. Không bao giờ ném lỗi."""
        try:
            with self._lock:
                self._retry_due_starts()
                for page_id, monitor in list(self._monitors.items()):
                    if page_id in self._in_flight or not monitor.due():
                        continue
                    self._in_flight.add(page_id)
                    try:
                        self._executor.submit(self._run, page_id, monitor)
                    except RuntimeError:  # executor đã tắt (đang thoát app)
                        self._in_flight.discard(page_id)
                        return
        except Exception as e:  # noqa: BLE001 – vòng lập lịch không bao giờ được chết
            self.log("Lỗi bộ lập lịch.", detail=repr(e), level="warn")

    def _run(self, page_id, monitor):
        self._captured.pop(page_id, None)
        monitor.fetch = lambda pid, tok: self._fetch_capture(monitor, pid, tok)
        monitor.sent_at = None
        started = self.clock()
        try:
            problem = self._cfg_problem(page_id)
            if problem:
                monitor.next_run = started + INVALID_RETRY
                if not monitor.stale:
                    self._set_view(page_id, *problem)
            else:
                self._last_run[page_id] = started
                monitor.run_once()
        except StaleMonitor:
            pass  # page đã tắt/xoá giữa lượt: không gửi, không ghi gì
        except Exception as e:  # noqa: BLE001 – một lượt lỗi không được kéo theo page khác / gửi trùng
            monitor.next_run = self.clock() + CRASH_RETRY
            try:
                self.log(TEXT_CRASH, detail=repr(e), page_id=page_id, level="warn")
                if not monitor.stale:
                    self._set_view(page_id, "warn", TEXT_CRASH)
            except Exception:  # noqa: BLE001
                pass
        finally:
            self._after_run(page_id, monitor)

    def _is_current(self, page_id, monitor):
        return not monitor.stale and self._monitors.get(page_id) is monitor

    def _hand_over(self, page_id, old):
        """Monitor cũ vừa gửi Zalo mà page đã được bật lại (Monitor mới): Monitor mới nhận đợt nhắc vừa lưu và chờ
        đủ một chu kỳ tính từ lần gửi → bật/tắt nhanh không làm nhắc trùng (đã giữ khoá)."""
        new = self._monitors.get(page_id)
        if old.sent_at is None or new is None or new is old:
            return
        new.load_state()
        try:
            interval = timedelta(minutes=int((old.last_cfg or {})["interval_min"]))
        except (KeyError, TypeError, ValueError):
            interval = INVALID_RETRY
        wait_until = old.sent_at + interval
        if new.next_run is None or new.next_run < wait_until:
            new.next_run = wait_until

    def _after_run(self, page_id, monitor):
        """Việc sau mỗi lượt; page vẫn "in flight" tới cuối hàm nên wait_idle bao gồm cả on_seen."""
        summary = self._captured.pop(page_id, None)
        try:
            with self._lock:
                current = self._is_current(page_id, monitor)
                if current and page_id in self._pending_reload:
                    self._pending_reload.discard(page_id)
                    self._apply_interval(page_id)
                if not current:
                    self._hand_over(page_id, monitor)
                next_run = _iso(monitor.next_run)
            if current:
                self._write(page_id, next_run=next_run)
                if self.on_seen and isinstance(summary, dict):
                    try:
                        self.on_seen(page_id, list(summary.get("conv_ids") or []))
                    except Exception as e:  # noqa: BLE001 – tự đếm khách lỗi không ảnh hưởng việc nhắc
                        self.log("Không ghi được số khách mới.", detail=repr(e), page_id=page_id, level="warn")
        finally:
            with self._lock:
                self._in_flight.discard(page_id)
                if page_id in self._pending_now:
                    self._pending_now.discard(page_id)
                    if self._is_current(page_id, monitor):
                        monitor.request_now()

    def resumed(self):
        """{page_id: (số lần đã nhắc, giờ bắt đầu)} cho các page bật lại khi đang dở đợt nhắc hôm nay."""
        with self._lock:
            return {pid: v for pid, v in self._resumed.items() if pid in self._monitors}

    def wait_idle(self, timeout):
        end = time.monotonic() + timeout
        while True:
            with self._lock:
                if not self._in_flight:
                    return True
            if time.monotonic() >= end:
                return False
            time.sleep(0.005)

    def shutdown(self):
        self._executor.shutdown(wait=False, cancel_futures=True)

    # ------------------------------------------------------------ trạng thái cho giao diện

    def states(self):
        rows = []
        pages = self.store.list_pages()
        with self._lock:
            for page in pages:
                pid = page["id"]
                monitor = self._monitors.get(pid)
                view = self._view.get(pid) or {}
                status = view.get("status")
                if status not in STATUSES:
                    status = "off"
                rows.append({
                    "id": pid, "name": page["name"], "enabled": page["enabled"], "status": status,
                    "status_text": view.get("status_text") or (TEXT_OFF if status == "off" else ""),
                    "khach": view.get("khach"), "luot": view.get("luot"),
                    "next_run": _iso(monitor.next_run) if monitor else None,
                    "checked_at": view.get("checked_at"),
                })
        return rows

    def tray_state(self):
        rows = self.states()
        with self._lock:
            running = set(self._monitors)
        statuses = {r["status"] for r in rows}
        if "error" in statuses:
            return "error"
        if "unread" in statuses:
            return "unread"
        if any(r["id"] in running for r in rows):
            return "ok"
        return "off"
