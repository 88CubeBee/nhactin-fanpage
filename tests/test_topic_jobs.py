"""Thu thập + phân loại tin khách theo ngày, tổng hợp, báo cáo tuần qua Zalo, xuất/nhập CSV (topic_jobs)."""
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
import urllib.request
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_servers  # noqa: E402

fake_servers.isolate_env()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import core  # noqa: E402
import topic_classifier  # noqa: E402
import topic_jobs as tj  # noqa: E402
from app_log import AppLog  # noqa: E402
from store import Store  # noqa: E402

VN = core.VN_TZ
TOKEN = "x" * 30
ZALO = "z" * 25


def vn(y, m, d, h=0, mi=0, s=0):
    return datetime(y, m, d, h, mi, s, tzinfo=VN)


def msg(conv, text, when):
    return {"id": f"m_{conv}_{when.isoformat()}", "conv_id": conv, "text": text,
            "created": when.astimezone(timezone.utc)}


class FakeFetch:
    def __init__(self, messages=(), truncated=False, error=None):
        self.messages, self.truncated, self.error, self.calls = list(messages), truncated, error, []

    def __call__(self, page_id, token, since_utc, until_utc):
        self.calls.append((page_id, token, since_utc, until_utc))
        if self.error:
            raise self.error
        return [m for m in self.messages if since_utc <= m["created"] < until_utc], self.truncated


class NewestOnlyFetch(FakeFetch):
    """Giống Facebook khi chạm giới hạn trang: chỉ trả `limit` tin MỚI NHẤT trong khoảng, truncated nếu còn tin cũ hơn."""

    def __init__(self, messages, limit):
        super().__init__(messages)
        self.limit = limit

    def __call__(self, page_id, token, since_utc, until_utc):
        self.calls.append((page_id, token, since_utc, until_utc))
        found = sorted((m for m in self.messages if since_utc <= m["created"] < until_utc),
                       key=lambda m: m["created"], reverse=True)
        return found[:self.limit], len(found) > self.limit


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nhactin-topics-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.store = Store(os.path.join(self.dir, "nhactin.db"))
        self.addCleanup(self.store.close)
        self.pid = self.store.add_page({"fb_page_id": "1566", "name": "Shop Mẫu", "token": TOKEN,
                                        "topics_enabled": True}, [])
        self.page = self.store.get_page(self.pid)

    def seed(self):
        return tj.seed_default_dictionary(self.store)

    def counts(self, since="2026-01-01", until="2026-12-31"):
        return self.store.topic_counts(self.pid, since, until)


# ------------------------------------------------------------------ từ điển mặc định

class SeedTests(StoreCase):
    def test_seed_only_when_empty(self):
        d = topic_classifier.load_words_file(topic_classifier.DEFAULT_WORDS)
        n = self.seed()
        self.assertEqual(n, sum(len(v) for v in d.values()))
        stored = self.store.topic_dictionary()
        self.assertIn("_bỏ qua", stored)
        self.assertIn("xin chào", stored["_bỏ qua"])
        self.assertIn("đặt bàn", stored["Đặt bàn"])
        self.assertEqual(self.seed(), 0)

    def test_no_seed_when_user_has_a_dictionary(self):
        self.store.add_keyword("Riêng", "món lạ")
        self.assertEqual(self.seed(), 0)
        self.assertEqual(self.store.topic_dictionary(), {"Riêng": ["món lạ"]})


# ------------------------------------------------------------------ thu thập + phân loại

class CollectTests(StoreCase):
    def setUp(self):
        super().setUp()
        self.seed()

    def test_default_window_is_yesterday_and_cursor_moves_to_today(self):
        now = vn(2026, 12, 18, 9)
        fetch = FakeFetch([msg("c1", "cho mình đặt bàn", vn(2026, 12, 17, 20))])
        self.assertEqual(tj.collect_and_classify(self.store, self.page, now, fetch=fetch),
                         {"ok": True, "conversations": 1})
        page_id, token, since, until = fetch.calls[0]
        self.assertEqual((page_id, token), ("1566", TOKEN))
        self.assertEqual(since, vn(2026, 12, 17))
        self.assertEqual(until, vn(2026, 12, 18))
        rt = self.store.get_runtime(self.pid)
        self.assertEqual(datetime.fromisoformat(rt["collect_cursor"]), vn(2026, 12, 18))
        self.assertEqual(rt["topics_note"], "")
        self.assertEqual(self.counts()["2026-12-17"], {"Đặt bàn": 1, "_tong": 1})
        # đã đọc hết các ngày trọn vẹn → không gọi Facebook nữa
        self.assertEqual(tj.collect_and_classify(self.store, self.page, vn(2026, 12, 18, 23), fetch=fetch),
                         {"ok": True, "conversations": 0})
        self.assertEqual(len(fetch.calls), 1)

    def test_counts_per_conversation_per_day(self):
        self.store.save_runtime(self.pid, collect_cursor=vn(2026, 12, 16).isoformat())
        fetch = FakeFetch([
            msg("c1", "dat ban toi nay", vn(2026, 12, 16, 10)),
            msg("c1", "cho mình đặt bàn 4 người", vn(2026, 12, 17, 9)),
            msg("c1", "đặt bàn lúc 7h nhé", vn(2026, 12, 17, 9, 5)),
            msg("c2", "bãi đỗ", vn(2026, 12, 17, 11)),
            msg("c2", "bãi đỗ nhé", vn(2026, 12, 17, 11, 1)),
            msg("c3", "👍", vn(2026, 12, 17, 12)),
        ])
        res = tj.collect_and_classify(self.store, self.page, vn(2026, 12, 18, 9), fetch=fetch)
        self.assertEqual(res, {"ok": True, "conversations": 2})
        self.assertEqual(self.counts(), {
            "2026-12-16": {"Đặt bàn": 1, "_tong": 1},
            "2026-12-17": {"Đặt bàn": 1, "_tong": 2, "_khac": 1},
        })
        self.assertEqual(self.store.unclassified(self.pid), [{"term": "bãi đỗ", "count": 1, "last_day": "2026-12-17"}])

    def test_union_of_topics_in_one_conversation_day(self):
        self.store.save_runtime(self.pid, collect_cursor=vn(2026, 12, 17).isoformat())
        fetch = FakeFetch([msg("c1", "đặt bàn", vn(2026, 12, 17, 9)),
                           msg("c1", "có ghế em bé không", vn(2026, 12, 17, 9, 1)),
                           msg("c1", "bãi đỗ", vn(2026, 12, 17, 9, 2))])
        tj.collect_and_classify(self.store, self.page, vn(2026, 12, 18, 9), fetch=fetch)
        self.assertEqual(self.counts()["2026-12-17"], {"Đặt bàn": 1, "Trẻ em": 1, "_tong": 1})
        # tin không khớp của hội thoại vẫn góp từ chưa phân loại
        self.assertEqual([u["term"] for u in self.store.unclassified(self.pid)], ["bãi đỗ"])

    def test_network_error_keeps_cursor_and_stores_nothing(self):  # S-23
        fetch = FakeFetch(error=core.NetError("Lỗi mạng"))
        self.assertEqual(tj.collect_and_classify(self.store, self.page, vn(2026, 12, 18, 9), fetch=fetch),
                         {"ok": False})
        self.assertIsNone(self.store.get_runtime(self.pid)["collect_cursor"])
        self.assertEqual(self.counts(), {})

    def test_rate_limit(self):
        fetch = FakeFetch(error=core.FbError(4, "Application request limit reached"))
        self.assertEqual(tj.collect_and_classify(self.store, self.page, vn(2026, 12, 18, 9), fetch=fetch),
                         {"ok": False, "rate_limited": True})
        self.assertIsNone(self.store.get_runtime(self.pid)["collect_cursor"])

    def test_other_facebook_error(self):
        fetch = FakeFetch(error=core.FbError(190, "Invalid token"))
        self.assertEqual(tj.collect_and_classify(self.store, self.page, vn(2026, 12, 18, 9), fetch=fetch),
                         {"ok": False})

    def test_content_permission_refused(self):  # S-60
        fetch = FakeFetch(error=core.FbError(10, "(#10) Requires pages_messaging"))
        self.assertEqual(tj.collect_and_classify(self.store, self.page, vn(2026, 12, 18, 9), fetch=fetch),
                         {"ok": False, "reason": "no_content_permission"})
        rt = self.store.get_runtime(self.pid)
        self.assertEqual(rt["topics_note"], "Facebook không cho đọc nội dung tin của page này")
        self.assertIsNone(rt["collect_cursor"])
        self.assertEqual(tj.topics_summary(self.store, self.pid, "week", "2026-12-18")["note"],
                         "Facebook không cho đọc nội dung tin của page này")
        # đọc được lại → ghi chú được xoá
        tj.collect_and_classify(self.store, self.page, vn(2026, 12, 18, 9), fetch=FakeFetch())
        self.assertEqual(self.store.get_runtime(self.pid)["topics_note"], "")

    def test_reading_limit_never_skips_older_days(self):
        """Facebook trả tin mới trước; bị cắt ở giới hạn trang thì các ngày cũ hơn vẫn phải được đọc."""
        self.store.save_runtime(self.pid, collect_cursor=vn(2026, 12, 15).isoformat())
        fetch = NewestOnlyFetch([msg("c1", "đặt bàn", vn(2026, 12, 15, 10)),
                                 msg("c2", "đặt bàn", vn(2026, 12, 16, 10)),
                                 msg("c3", "đặt bàn", vn(2026, 12, 17, 10))], limit=1)
        res = tj.collect_and_classify(self.store, self.page, vn(2026, 12, 18, 9), fetch=fetch)
        self.assertEqual(res, {"ok": True, "conversations": 3})
        self.assertEqual([(c[2], c[3]) for c in fetch.calls],
                         [(vn(2026, 12, d), vn(2026, 12, d + 1)) for d in (15, 16, 17)])
        self.assertEqual({d: c.get("Đặt bàn") for d, c in self.counts().items()},
                         {"2026-12-15": 1, "2026-12-16": 1, "2026-12-17": 1})
        cursor = datetime.fromisoformat(self.store.get_runtime(self.pid)["collect_cursor"])
        self.assertEqual(cursor, vn(2026, 12, 18))

    def test_truncated_day_counts_what_was_read_and_logs(self):
        """Một ngày quá nhiều hội thoại: đọc lại cũng không hơn (Facebook trả mới trước) → giữ số đã đọc, ghi nhật ký,
        sang ngày sau; không bao giờ đếm trùng."""
        self.store.save_runtime(self.pid, collect_cursor=vn(2026, 12, 16).isoformat())
        fetch = NewestOnlyFetch([msg("c1", "đặt bàn", vn(2026, 12, 16, 8)),
                                 msg("c2", "đặt bàn", vn(2026, 12, 16, 20)),
                                 msg("c3", "đặt bàn", vn(2026, 12, 17, 10))], limit=1)
        self.assertTrue(tj.collect_and_classify(self.store, self.page, vn(2026, 12, 18, 9), fetch=fetch)["ok"])
        self.assertEqual({d: c.get("Đặt bàn") for d, c in self.counts().items()},
                         {"2026-12-16": 1, "2026-12-17": 1})
        self.assertTrue(any(r["text"] == "Đọc chưa hết tin của page Shop Mẫu ngày 16/12" and r["page_id"] == self.pid
                            for r in self.store.logs()))
        tj.collect_and_classify(self.store, self.page, vn(2026, 12, 18, 10), fetch=fetch)
        self.assertEqual(self.counts()["2026-12-16"]["Đặt bàn"], 1)

    def test_error_on_a_later_day_keeps_earlier_days(self):
        self.store.save_runtime(self.pid, collect_cursor=vn(2026, 12, 16).isoformat())
        ok = FakeFetch([msg("c1", "đặt bàn", vn(2026, 12, 16, 8))])

        def fetch(page_id, token, since_utc, until_utc):
            if since_utc >= vn(2026, 12, 17):
                raise core.NetError("Lỗi mạng")
            return ok(page_id, token, since_utc, until_utc)

        self.assertEqual(tj.collect_and_classify(self.store, self.page, vn(2026, 12, 18, 9), fetch=fetch),
                         {"ok": False})
        self.assertEqual(datetime.fromisoformat(self.store.get_runtime(self.pid)["collect_cursor"]), vn(2026, 12, 17))
        self.assertEqual(self.counts()["2026-12-16"]["Đặt bàn"], 1)

    def test_privacy_scan_nothing_personal_stored(self):  # S-65
        text = "em tên Xuyến, mail xuyen.test@example.com, sđt 0912345678, hỏi bãi đỗ"
        log_path = os.path.join(self.dir, "nhat_ky.txt")
        applog = AppLog(self.store, log_path, secrets=self.store.secret_values)
        self.addCleanup(applog.close)
        applog("Thu thập chủ đề xong", page_id=self.pid)
        fetch = FakeFetch([msg("c9", text, vn(2026, 12, 17, 15))], truncated=True)
        tj.collect_and_classify(self.store, self.page, vn(2026, 12, 18, 9), fetch=fetch)
        self.assertIn("bãi đỗ", [u["term"] for u in self.store.unclassified(self.pid)])

        needles = ["0912345678", "xuyến", "xuyen", "example", "sđt 09", text.lower()]
        conn = sqlite3.connect(os.path.join(self.dir, "nhactin.db"))
        self.addCleanup(conn.close)
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        scanned = 0
        for table in tables:
            cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})") if r[2].upper() == "TEXT"]
            for col in cols:
                for (value,) in conn.execute(f"SELECT {col} FROM {table}"):
                    scanned += 1
                    for n in needles:
                        self.assertNotIn(n, (value or "").lower(), f"{table}.{col}")
        self.assertGreater(scanned, 0)
        with open(log_path, encoding="utf-8") as f:
            lines = f.readlines()
        self.assertTrue(lines)
        for line in lines:
            for n in needles:
                self.assertNotIn(n, line.lower())

    def test_only_graph_host_is_contacted(self):  # AC-6
        srv, base = fake_servers.start_fake_server()
        self.addCleanup(srv.shutdown)
        self.addCleanup(srv.server_close)
        seen = []
        real = urllib.request.urlopen

        def recorder(req, *a, **kw):
            seen.append(req.full_url if isinstance(req, urllib.request.Request) else str(req))
            return real(req, *a, **kw)

        page = dict(self.page, token="GOOD")
        with mock.patch.object(core, "GRAPH_BASE", base), mock.patch("urllib.request.urlopen", recorder):
            res = tj.collect_and_classify(self.store, page, vn(2026, 12, 6, 9))
            graph = core.GRAPH_BASE
        self.assertTrue(res["ok"], res)
        self.assertTrue(seen)
        for url in seen:
            self.assertTrue(url.startswith(graph), url)
        # tin mẫu "cho mình đặt bàn 4 người, sđt …" của 2 hội thoại ngày 05/12
        self.assertEqual(self.counts()["2026-12-05"].get("Đặt bàn"), 2)

    def test_assigned_term_classified_next_time(self):  # S-63
        self.store.save_runtime(self.pid, collect_cursor=vn(2026, 12, 16).isoformat())
        fetch = FakeFetch([msg("c1", "hỏi bãi đỗ", vn(2026, 12, 16, 9)), msg("c2", "hỏi bãi đỗ", vn(2026, 12, 17, 9))])
        tj.collect_and_classify(self.store, self.page, vn(2026, 12, 17, 9), fetch=fetch)
        self.assertEqual([u["term"] for u in self.store.unclassified(self.pid)], ["bãi đỗ"])
        res = tj.import_csv(self.store, "tu,so_lan,lan_cuoi,nhom\r\nbãi đỗ,1,2026-12-16,Địa chỉ gửi xe\r\n"
                            .encode("utf-8-sig"))
        self.assertEqual(res, {"added": 1, "skipped": 0, "errors": []})
        self.assertEqual(self.store.unclassified(self.pid), [])
        tj.collect_and_classify(self.store, self.page, vn(2026, 12, 18, 9), fetch=fetch)
        self.assertEqual(self.counts()["2026-12-17"], {"Địa chỉ gửi xe": 1, "_tong": 1})
        self.assertEqual(self.counts()["2026-12-16"], {"_khac": 1, "_tong": 1})  # số cũ giữ nguyên


# ------------------------------------------------------------------ tổng hợp

class SummaryTests(StoreCase):
    def test_week_summary(self):
        self.store.add_topic_counts(self.pid, "2026-12-14", {"Đặt bàn": 3, "Giá": 1, "_tong": 5, "_khac": 1})
        self.store.add_topic_counts(self.pid, "2026-12-17", {"Giá": 4, "_bỏ qua": 9, "_tong": 4})
        self.store.add_topic_counts(self.pid, "2026-10-26", {"Khen": 1, "_tong": 1})  # tuần cũ ngoài 8 tuần
        self.store.add_topic_counts(self.pid, "2026-11-02", {"Khen": 2, "_tong": 2})
        s = tj.topics_summary(self.store, self.pid, "week", "2026-12-17")
        self.assertEqual(s["note"], "")
        starts = [p["start"] for p in s["periods"]]
        self.assertEqual(starts, ["2026-10-26", "2026-11-02", "2026-11-09", "2026-11-16", "2026-11-23",
                                  "2026-11-30", "2026-12-07", "2026-12-14"])
        self.assertEqual(s["periods"][-1], {"start": "2026-12-14", "total": 9, "khac": 1,
                                            "topics": [{"topic": "Giá", "count": 5}, {"topic": "Đặt bàn", "count": 3}]})
        self.assertEqual(s["periods"][1], {"start": "2026-11-02", "total": 2, "khac": 0,
                                           "topics": [{"topic": "Khen", "count": 2}]})
        self.assertEqual(s["periods"][2], {"start": "2026-11-09", "total": 0, "khac": 0, "topics": []})

    def test_month_summary(self):
        self.store.add_topic_counts(self.pid, "2026-07-31", {"Giá": 1, "_tong": 1})
        self.store.add_topic_counts(self.pid, "2026-12-01", {"Giá": 1, "_tong": 1})
        self.store.add_topic_counts(self.pid, "2026-12-17", {"Giá": 1, "_tong": 2, "_khac": 1})
        s = tj.topics_summary(self.store, self.pid, "month", "2026-12-17")
        self.assertEqual([p["start"] for p in s["periods"]],
                         ["2026-07-01", "2026-08-01", "2026-09-01", "2026-10-01", "2026-11-01", "2026-12-01"])
        self.assertEqual(s["periods"][0]["total"], 1)
        self.assertEqual(s["periods"][-1], {"start": "2026-12-01", "total": 3, "khac": 1,
                                            "topics": [{"topic": "Giá", "count": 2}]})

    def test_month_summary_crosses_year(self):
        s = tj.topics_summary(self.store, self.pid, "month", "2026-03-05")
        self.assertEqual([p["start"] for p in s["periods"]],
                         ["2025-10-01", "2025-11-01", "2025-12-01", "2026-01-01", "2026-02-01", "2026-03-01"])

    def test_bad_kind(self):
        with self.assertRaises(ValueError):
            tj.topics_summary(self.store, self.pid, "year", "2026-12-17")


# ------------------------------------------------------------------ báo cáo tuần

class WeeklyReportTests(StoreCase):
    def setUp(self):
        super().setUp()
        self.store.update_settings({"zalo_token": ZALO}, 1)
        r1 = self.store.add_recipient("chat-aaaaaa-1", "Chủ quán")
        r2 = self.store.add_recipient("chat-bbbbbb-2", "Quản lý")
        self.page = self.store.update_page(self.pid, {}, self.page["version"], recipient_ids=[r1, r2])
        self.sent = []

    def send(self, cfg, text):
        self.sent.append((cfg, text))
        return []

    def test_report_text(self):
        for day, counts in (("2026-12-07", {"Đặt bàn": 7, "Giá": 3, "_tong": 20, "_khac": 2}),
                            ("2026-12-13", {"Đặt bàn": 5, "Khen": 1, "Combo": 2, "Trẻ em": 2, "Giờ mở cửa": 4,
                                            "_bỏ qua": 3, "_tong": 20, "_khac": 2}),
                            ("2026-12-14", {"Đặt bàn": 50, "_tong": 50})):
            self.store.add_topic_counts(self.pid, day, counts)
        self.assertEqual(tj.weekly_report_text(self.store, self.page, "2026-12-07"),
                         "📊 Shop Mẫu | Tuần 07/12–13/12\n"
                         "🔹 Đặt bàn: 12 khách hỏi\n"
                         "🔹 Giờ mở cửa: 4 khách hỏi\n"
                         "🔹 Giá: 3 khách hỏi\n"
                         "🔹 Combo: 2 khách hỏi\n"
                         "🔹 Trẻ em: 2 khách hỏi\n"
                         "🔸 Chưa phân loại: 4 / 40 khách")

    def test_empty_week(self):
        self.assertEqual(tj.weekly_report_text(self.store, self.page, "2026-12-07"),
                         "📊 Shop Mẫu | Tuần 07/12–13/12\nTuần này chưa có tin khách")

    def test_sends_once_on_monday(self):
        self.assertTrue(tj.send_weekly_if_due(self.store, self.page, vn(2026, 12, 14, 0, 1), self.send))
        self.assertFalse(tj.send_weekly_if_due(self.store, self.page, vn(2026, 12, 14, 9), self.send))
        self.assertEqual(len(self.sent), 1)
        cfg, text = self.sent[0]
        self.assertEqual(cfg["zalo_token"], ZALO)
        self.assertEqual(core.chat_id_list(cfg), ["chat-aaaaaa-1", "chat-bbbbbb-2"])
        self.assertEqual(cfg["zalo_labels"], {"chat-aaaaaa-1": "Chủ quán", "chat-bbbbbb-2": "Quản lý"})
        self.assertIn("Tuần 07/12–13/12", text)
        self.assertTrue(self.store.report_sent(self.pid, "2026-12-07"))

    def test_catch_up_on_tuesday(self):  # S-27
        self.assertTrue(tj.send_weekly_if_due(self.store, self.page, vn(2026, 12, 15, 8), self.send))
        self.assertFalse(tj.send_weekly_if_due(self.store, self.page, vn(2026, 12, 16, 8), self.send))
        self.assertEqual(len(self.sent), 1)
        self.assertTrue(self.store.report_sent(self.pid, "2026-12-07"))

    def test_all_recipients_failed_not_marked(self):
        def fail_all(cfg, text):
            return ["Chủ quán: lỗi", "Quản lý: lỗi"]
        self.assertFalse(tj.send_weekly_if_due(self.store, self.page, vn(2026, 12, 14, 1), fail_all))
        self.assertFalse(self.store.report_sent(self.pid, "2026-12-07"))
        self.assertTrue(tj.send_weekly_if_due(self.store, self.page, vn(2026, 12, 14, 2), self.send))
        self.assertTrue(self.store.report_sent(self.pid, "2026-12-07"))

    def test_send_raises_not_marked(self):
        def boom(cfg, text):
            raise core.NetError("Lỗi mạng")
        self.assertFalse(tj.send_weekly_if_due(self.store, self.page, vn(2026, 12, 14, 1), boom))
        self.assertFalse(self.store.report_sent(self.pid, "2026-12-07"))

    def test_partial_failure_is_marked(self):
        def fail_one(cfg, text):
            return ["Quản lý: lỗi"]
        self.assertTrue(tj.send_weekly_if_due(self.store, self.page, vn(2026, 12, 14, 1), fail_one))
        self.assertTrue(self.store.report_sent(self.pid, "2026-12-07"))

    def test_no_recipient_or_no_zalo_token(self):
        self.store.update_page(self.pid, {}, self.page["version"], recipient_ids=[])
        self.assertFalse(tj.send_weekly_if_due(self.store, self.page, vn(2026, 12, 14, 1), self.send))
        self.assertEqual(self.sent, [])
        self.assertFalse(self.store.report_sent(self.pid, "2026-12-07"))

    def test_sunday_night_message_in_monday_report(self):  # S-76
        tj.seed_default_dictionary(self.store)
        now = vn(2026, 12, 14, 0, 0, 30)
        fetch = FakeFetch([msg("c1", "cho mình đặt bàn tối mai", vn(2026, 12, 13, 23, 59))])
        self.assertTrue(tj.collect_and_classify(self.store, self.page, now, fetch=fetch)["ok"])
        self.assertTrue(tj.send_weekly_if_due(self.store, self.page, now, self.send))
        text = self.sent[0][1]
        self.assertIn("Tuần 07/12–13/12", text)
        self.assertIn("Đặt bàn: 1", text)
        self.assertNotIn("đặt bàn tối mai", text)


# ------------------------------------------------------------------ CSV

class CsvTests(StoreCase):
    def test_export_keywords(self):
        self.store.add_keyword("Đặt bàn", "đặt bàn")
        self.store.add_keyword("Giá", "bảng giá")
        data = tj.export_csv(self.store, "keywords")
        self.assertTrue(data.startswith("\ufeff".encode("utf-8")))
        text = data.decode("utf-8-sig")
        self.assertEqual(text, "nhom,tu_khoa\r\nĐặt bàn,đặt bàn\r\nGiá,bảng giá\r\n")

    def test_export_unclassified(self):  # S-67
        other = self.store.add_page({"fb_page_id": "2000", "name": "Khác", "token": "y" * 30}, [])
        self.store.bump_unclassified(self.pid, ["bãi đỗ", "ô tô"], "2026-12-16")
        self.store.bump_unclassified(self.pid, ["bãi đỗ"], "2026-12-17")
        self.store.bump_unclassified(other, ["wifi"], "2026-12-17")
        text = tj.export_csv(self.store, "unclassified", self.pid).decode("utf-8-sig")
        self.assertEqual(text, "tu,so_lan,lan_cuoi,nhom\r\nbãi đỗ,2,2026-12-17,\r\nô tô,1,2026-12-16,\r\n")
        self.assertIn("wifi", tj.export_csv(self.store, "unclassified").decode("utf-8-sig"))

    def test_export_bad_kind(self):
        with self.assertRaises(ValueError):
            tj.export_csv(self.store, "messages")

    def test_round_trip(self):
        self.store.add_keyword("Đặt bàn", "đặt bàn")
        self.store.add_keyword("_bỏ qua", "xin chào")
        data = tj.export_csv(self.store, "keywords")
        self.store.remove_keyword("Đặt bàn", "đặt bàn")
        self.store.remove_keyword("_bỏ qua", "xin chào")
        self.assertEqual(tj.import_csv(self.store, data), {"added": 2, "skipped": 0, "errors": []})
        self.assertEqual(self.store.topic_dictionary(), {"Đặt bàn": ["đặt bàn"], "_bỏ qua": ["xin chào"]})

    def test_import_semicolon_bom_blank_duplicate(self):  # S-66
        self.store.add_keyword("Giá", "bảng giá")
        data = ("\ufeffnhom;tu_khoa\r\n\r\nĐịa chỉ gửi xe;Bãi  Đỗ\r\nGiá;bảng giá\r\n;\r\n"
                "Khen;hòa nhã\r\nKhen;hoà nhã\r\n").encode("utf-8")
        res = tj.import_csv(self.store, data)
        self.assertEqual(res, {"added": 2, "skipped": 2, "errors": []})
        d = self.store.topic_dictionary()
        self.assertEqual(d["Địa chỉ gửi xe"], ["bãi đỗ"])
        self.assertEqual(d["Khen"], ["hoà nhã"])

    def test_import_unknown_header(self):
        res = tj.import_csv(self.store, b"a,b\r\nx,y\r\n")
        self.assertEqual(res, {"added": 0, "skipped": 0, "errors": ["Dòng 1: không nhận ra cột"]})
        self.assertEqual(tj.import_csv(self.store, b"")["errors"], ["Dòng 1: không nhận ra cột"])

    def test_import_unclassified_file_assigns_only_rows_with_group(self):
        self.store.bump_unclassified(self.pid, ["bãi đỗ", "ô tô", "wifi"], "2026-12-17")
        data = ("tu;so_lan;lan_cuoi;nhom\r\nbãi đỗ;1;2026-12-17;Địa chỉ gửi xe\r\nô tô;1;2026-12-17;\r\n"
                "wifi;1;2026-12-17;Tiện ích\r\n").encode("utf-8-sig")
        self.assertEqual(tj.import_csv(self.store, data), {"added": 2, "skipped": 0, "errors": []})
        self.assertEqual([u["term"] for u in self.store.unclassified(self.pid)], ["ô tô"])
        self.assertEqual(self.store.topic_dictionary()["Tiện ích"], ["wifi"])

    def test_import_bad_rows_reported_by_line(self):
        data = "nhom,tu_khoa\r\nGiá,\r\n,bảng giá\r\n_tong,abc\r\nGiá,350000\r\nGiá,giá nhiêu\r\n".encode()
        res = tj.import_csv(self.store, data)
        self.assertEqual(res["added"], 1)
        self.assertEqual([e.split(":")[0] for e in res["errors"]], ["Dòng 2", "Dòng 3", "Dòng 4", "Dòng 5"])

    def test_import_windows_1258_fallback(self):
        # Excel "CSV (Comma delimited)" trên máy tiếng Việt: Windows-1258, dấu thanh là ký tự tổ hợp riêng
        data = "nhom,tu_khoa\r\nGia\u0301,gia\u0301 ca\u0309\r\n".encode("cp1258")
        res = tj.import_csv(self.store, data)
        self.assertEqual(res, {"added": 1, "skipped": 0, "errors": []})
        self.assertEqual(self.store.topic_dictionary(), {"Giá": ["giá cả"]})


if __name__ == "__main__":
    unittest.main()
