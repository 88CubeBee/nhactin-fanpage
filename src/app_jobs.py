"""Việc nền của app: MỘT luồng + hàng đợi, không bao giờ chặn việc nhắc tin.

Việc "daily" (mỗi `tick`, tối đa một việc chờ trong hàng đợi), cho mọi page có token (bật hay tắt):
1. bỏ qua page đang chờ thử lại (`jobs_retry_at`);
2. chưa gieo (`seeded_at` trống, ví dụ page chuyển từ 1.x) → gieo trước, rồi mới tự đếm;
3. đã xong hôm nay (`jobs_day` = hôm nay) → thôi;
4. thống kê khách mới (`stats.daily_job`); nếu bật "khách hay hỏi gì": đọc + phân loại tin, rồi gửi báo cáo tuần
   (đúng thứ tự này để tin Chủ nhật 23:59 có trong báo cáo thứ Hai);
5. mọi bước xong (hoặc Facebook không cho đọc nội dung tin) → ghi `jobs_day` = hôm nay, xoá `jobs_retry_at`.
Lỗi → thử lại sau 10, 20, 40, rồi 60 phút; Facebook giới hạn → chờ tới 0 giờ hôm sau. `jobs_day` không bao giờ
được ghi khi lỗi. Sau vòng các page: dọn dữ liệu cũ một lần mỗi ngày, rồi kiểm tra bản mới (`updates`, nếu có).

`topic_jobs` chỉ được nạp (import) trong luồng nền, ở lần đầu cần tới.
Module này chỉ ghi các cột page_runtime: jobs_day, jobs_retry_at (seeded_at/insights_ok do new_customer_stats).
"""
import importlib
import queue
import threading
from datetime import datetime, timedelta

import core
import new_customer_stats

BACKOFF_MINUTES = (10, 20, 40, 60)
NO_CONTENT = "no_content_permission"
_STOP = object()


class _Failed(Exception):
    def __init__(self, rate_limited=False):
        super().__init__("rate_limited" if rate_limited else "failed")
        self.rate_limited = rate_limited


def _vn_day(dt):
    return dt.astimezone(core.VN_TZ).date().isoformat()


def _next_vn_midnight(now):
    local = now.astimezone(core.VN_TZ)
    return (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)


class Jobs:
    def __init__(self, store, log, send=core.zalo_send_all, clock=None, stats=None, topics=None, updates=None):
        self.store = store
        self.log = log
        self.send = send
        self.clock = clock or (lambda: datetime.now(core.VN_TZ))
        self.stats = stats or new_customer_stats
        self._topics = topics
        self.updates = updates    # update_check.UpdateChecker hoặc None (test: không hỏi GitHub)
        self._topics_missing = False
        self._queue = queue.Queue()
        self._lock = threading.Lock()
        self._daily_queued = False
        self._fails = {}          # page_id → số lần lỗi liên tiếp (chỉ trong bộ nhớ)
        self._purged_day = None
        self._thread = None

    # ------------------------------------------------------------ điều khiển

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._worker, name="jobs", daemon=True)
        self._thread.start()

    def stop(self, timeout=2):
        self._queue.put(_STOP)
        if self._thread:
            self._thread.join(timeout)

    def tick(self):
        """Xếp một việc "daily" (bỏ qua nếu đã có một việc đang chờ). Không bao giờ ném lỗi."""
        try:
            with self._lock:
                if self._daily_queued:
                    return
                self._daily_queued = True
            self._queue.put(("daily",))
        except Exception as e:  # noqa: BLE001
            self._log("Không xếp được việc nền.", detail=repr(e))

    def run_topics_now(self, page_id):
        self._queue.put(("topics", page_id))

    def seed_page(self, page_id):
        self._queue.put(("seed", page_id))

    def wait_idle(self, timeout):
        """True khi hàng đợi trống và luồng nền rảnh (dùng trong test)."""
        q = self._queue
        end = threading.TIMEOUT_MAX if timeout is None else timeout
        with q.all_tasks_done:
            return q.all_tasks_done.wait_for(lambda: q.unfinished_tasks == 0, end)

    # ------------------------------------------------------------ luồng nền

    def _log(self, text, detail=None, page_id=None, level="warn"):
        try:
            self.log(text, detail=detail, page_id=page_id, level=level)
        except Exception:  # noqa: BLE001 – nhật ký không bao giờ làm chết luồng nền
            pass

    def _worker(self):
        while True:
            item = self._queue.get()
            try:
                if item is _STOP:
                    return
                if item[0] == "daily":
                    with self._lock:
                        self._daily_queued = False
                    self._daily()
                elif item[0] == "topics":
                    self._topics_now(item[1])
                elif item[0] == "seed":
                    self._seed_now(item[1])
            except Exception as e:  # noqa: BLE001 – luồng nền không bao giờ chết
                self._log("Việc nền gặp lỗi không lường trước.", detail=repr(e))
            finally:
                self._queue.task_done()

    def _topic_module(self):
        if self._topics is None and not self._topics_missing:
            try:
                self._topics = importlib.import_module("topic_jobs")
            except ImportError as e:
                self._topics_missing = True
                self._log("Chưa có phần thống kê chủ đề (khách hay hỏi gì), bỏ qua.", detail=repr(e))
        return self._topics

    def _daily(self):
        now = self.clock()
        today = _vn_day(now)
        for page in self.store.list_pages():
            if not (page.get("token") or "").strip():
                continue
            try:
                self._daily_page(page, now, today)
            except _Failed as f:
                self._failed(page["id"], now, f.rate_limited)
            except Exception as e:  # noqa: BLE001 – lỗi một page không chặn page khác
                rate = isinstance(e, core.FbError) and e.is_rate_limit
                self._log("Việc hằng ngày của page bị lỗi, sẽ thử lại.", detail=repr(e), page_id=page["id"])
                self._failed(page["id"], now, rate)
        if self._purged_day != today:
            try:
                self.store.purge_old(today)
                self._purged_day = today
            except Exception as e:  # noqa: BLE001
                self._log("Không dọn được dữ liệu cũ.", detail=repr(e))
        if self.updates is not None:
            try:
                self.updates.run(now)
            except Exception as e:  # noqa: BLE001 – kiểm tra bản mới lỗi không ảnh hưởng việc khác
                self._log("Kiểm tra bản mới gặp lỗi.", detail=repr(e))

    def _daily_page(self, page, now, today):
        pid = page["id"]
        rt = self.store.get_runtime(pid)
        retry_at = rt.get("jobs_retry_at")
        if retry_at and now < datetime.fromisoformat(retry_at):
            return
        if not rt.get("seeded_at"):
            self.stats.seed_page(self.store, pid, page["fb_page_id"], page["token"], now)
        if rt.get("jobs_day") == today:
            return
        result = self.stats.daily_job(self.store, page, now) or {}
        if not result.get("ok"):
            raise _Failed(bool(result.get("rate_limited")))
        if page.get("topics_enabled"):
            topics = self._topic_module()
            if topics is not None:
                r = topics.collect_and_classify(self.store, page, now) or {}
                if not r.get("ok") and r.get("reason") != NO_CONTENT:
                    raise _Failed(bool(r.get("rate_limited")))
                topics.send_weekly_if_due(self.store, page, now, self.send)
        self.store.save_runtime(pid, jobs_day=today, jobs_retry_at=None)
        self._fails.pop(pid, None)

    def _failed(self, page_id, now, rate_limited):
        if rate_limited:
            retry = _next_vn_midnight(now)
        else:
            n = self._fails.get(page_id, 0) + 1
            self._fails[page_id] = n
            retry = now + timedelta(minutes=BACKOFF_MINUTES[min(n, len(BACKOFF_MINUTES)) - 1])
        try:
            self.store.save_runtime(page_id, jobs_retry_at=retry.isoformat())
        except Exception as e:  # noqa: BLE001
            self._log("Không lưu được giờ thử lại việc nền.", detail=repr(e), page_id=page_id)

    def _page_with_token(self, page_id):
        page = self.store.get_page(page_id)
        if page is None or not (page.get("token") or "").strip():
            return None
        return page

    def _topics_now(self, page_id):
        """Nút "Đọc tin ngay": chỉ đọc + phân loại, không đụng jobs_day."""
        page = self._page_with_token(page_id)
        topics = self._topic_module() if page else None
        if not topics:
            return
        try:
            r = topics.collect_and_classify(self.store, page, self.clock()) or {}
            if not r.get("ok") and r.get("reason") != NO_CONTENT:
                self._log("Chưa đọc được tin khách, sẽ thử lại sau.", detail=repr(r), page_id=page_id)
        except Exception as e:  # noqa: BLE001
            self._log("Chưa đọc được tin khách, sẽ thử lại sau.", detail=repr(e), page_id=page_id)

    def _seed_now(self, page_id):
        page = self._page_with_token(page_id)
        if not page:
            return
        try:
            self.stats.seed_page(self.store, page_id, page["fb_page_id"], page["token"], self.clock())
        except Exception as e:  # noqa: BLE001
            self._log("Chưa ghi nhận được hội thoại cũ của page, sẽ thử lại sau.", detail=repr(e), page_id=page_id)
