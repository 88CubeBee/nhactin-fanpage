"""Thay đổi của core.py cho bản 2.0: thư mục dữ liệu cách ly, bỏ dòng "Máy:", biến {tram},
_expanded_ok theo từng page, conv_ids, và 3 hàm đọc Facebook mới (thống kê, nội dung tin khách, danh sách hội thoại)."""
import inspect
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_servers  # noqa: E402

fake_servers.isolate_env()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import core  # noqa: E402
from fake_servers import Handler, start_fake_server  # noqa: E402

VN = core.VN_TZ


def t(s):
    return datetime.fromisoformat(s).replace(tzinfo=VN)


def day_start_utc(day):
    return t(f"{day}T00:00").astimezone(timezone.utc)


class VersionAndDirTests(unittest.TestCase):
    def test_app_version(self):
        self.assertEqual(core.APP_VERSION, "2.0.0")

    def test_config_dir_honours_env(self):
        self.assertEqual(core.config_dir(), os.environ["NHACTIN_DATA_DIR"])
        self.assertTrue(os.path.isdir(core.config_dir()))

    def test_config_dir_creates_missing_env_dir(self):
        import tempfile
        target = os.path.join(tempfile.mkdtemp(), "con", "chau")
        with mock.patch.dict(os.environ, {"NHACTIN_DATA_DIR": target}, clear=False):
            self.assertEqual(core.config_dir(), target)
            self.assertTrue(os.path.isdir(target))

    def test_config_dir_without_env_is_1x_path(self):
        import tempfile
        with mock.patch.dict(os.environ, {"APPDATA": tempfile.mkdtemp()}, clear=False):
            os.environ.pop("NHACTIN_DATA_DIR", None)
            self.assertTrue(core.config_dir().endswith("NhacTinFanpage"))
        self.assertEqual(core.config_dir(), fake_servers.isolate_env())   # biến được trả lại sau patch

    def test_empty_env_falls_back_to_1x_path(self):
        import tempfile
        with mock.patch.dict(os.environ, {"APPDATA": tempfile.mkdtemp(), "NHACTIN_DATA_DIR": ""}, clear=False):
            self.assertTrue(core.config_dir().endswith("NhacTinFanpage"))


class MessageTests(unittest.TestCase):
    def all_messages(self):
        now = t("2026-12-05T11:00")
        return [
            core.msg_token_bad("P", "Token hỏng"),
            core.msg_rate_limited("P", 20),
            core.msg_app_on("P", 10, "2.0.0"),
            core.msg_app_on("P", 10, "2.0.0", (3, now)),
            core.msg_app_off("P"),
            core.msg_app_exit("P"),
            core.msg_app_updated("P", "1.0.1", "2.0.0"),
            core.msg_test(now),
            core.msg_test(now, "Nhóm Sale"),
        ]

    def test_no_machine_line(self):
        for text in self.all_messages():
            self.assertNotIn("Máy:", text)

    def test_update_message_keeps_versions(self):
        self.assertIn("1.0.1 → 2.0.0", core.msg_app_updated("P", "1.0.1", "2.0.0"))

    def test_app_on_keeps_1x_signature_and_no_station(self):
        params = list(inspect.signature(core.msg_app_on).parameters)
        self.assertEqual(params, ["page_name", "remind_min", "version", "resumed"])
        text = core.msg_app_on("P", 10, "2.0.0")
        self.assertNotIn("Trạm", text)
        self.assertNotIn("2.0.0", text)          # bản chỉ hiện trong tin cập nhật
        self.assertIn("mỗi 10 phút", text)

    def test_status_messages_keep_1x_signatures(self):
        self.assertEqual(list(inspect.signature(core.msg_app_off).parameters), ["page_name"])
        self.assertEqual(list(inspect.signature(core.msg_app_exit).parameters), ["page_name"])
        self.assertEqual(list(inspect.signature(core.msg_app_updated).parameters), ["page_name", "old", "new"])


class TemplateVarTests(unittest.TestCase):
    def test_tram_var(self):
        self.assertIn("tram", core.TEMPLATE_VARS)
        self.assertIn("may", core.TEMPLATE_VARS)              # mẫu tự viết cũ vẫn chạy
        self.assertEqual(core.SAMPLE_VALUES["tram"], "Quầy 1")
        self.assertEqual(core.render("{tram}", {"tram": "Quầy 1"}), "Quầy 1")
        self.assertEqual(core.unknown_vars("{tram} {may} {abc}"), ["abc"])

    def test_long_template_cut_and_unknown_kept(self):    # S-48
        out = core.render("🏠 {tram} {abc} " + "x" * 5000, {"tram": "Quầy 1"})
        self.assertEqual(len(out), 2000)
        self.assertTrue(out.startswith("🏠 Quầy 1 {abc} "))

    def test_monitor_values_has_station(self):
        m = core.Monitor(lambda: {}, None, None)
        m.page_name = "P"
        summary = {"khach": 1, "tin": 1, "times": None}
        cfg = dict(core.DEFAULT_CONFIG, page_id="1", station_name="Quầy 1")
        v = m.values(cfg, t("2026-12-05T11:00"), summary)
        self.assertEqual(v["tram"], "Quầy 1")
        self.assertIn("may", v)
        self.assertEqual(m.values(dict(core.DEFAULT_CONFIG, page_id="1"), t("2026-12-05T11:00"), summary)["tram"], "")


class SummarizeTests(unittest.TestCase):
    def test_conv_ids_lists_every_conversation_updated_today(self):
        since = core.start_of_today_utc(t("2026-12-05T11:00"))
        page = [
            {"id": "t_1", "unread_count": 2, "updated_time": "2026-12-05T03:54:00+0000"},
            {"id": "t_2", "unread_count": 0, "updated_time": "2026-12-05T03:00:00+0000"},
            {"id": "t_3", "unread_count": 1, "updated_time": "2026-12-04T10:00:00+0000"},   # hôm qua → dừng
        ]
        r = core.summarize_today([page], since)
        self.assertEqual(r["conv_ids"], ["t_1", "t_2"])
        self.assertEqual((r["khach"], r["tin"]), (1, 2))


class FakeGraphTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv, base = start_fake_server()
        cls.old = core.GRAPH_BASE, core.ZALO_BASE
        core.GRAPH_BASE = core.ZALO_BASE = base

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        core.GRAPH_BASE, core.ZALO_BASE = cls.old

    def setUp(self):
        core._expanded_ok.clear()

    def test_expanded_ok_is_per_page(self):
        r = core.fetch_summary("1566", "NOEXPAND", now=t("2026-12-05T11:00"))
        self.assertIsNone(r["times"])
        self.assertFalse(core._expanded_ok["1566"])
        self.assertTrue(core._expanded_ok.get("other", True))

    def test_fetch_summary_returns_conv_ids(self):
        r = core.fetch_summary("1566", "GOOD", now=t("2026-12-05T11:00"))
        self.assertEqual(r["conv_ids"], ["t_1"])

    def test_insights_days_and_unix_params(self):
        got = core.fetch_insights_new_conversations("1566", "GOOD", "2026-12-04", "2026-12-05")
        self.assertEqual(got, {"2026-12-04": 3, "2026-12-05": 5})
        q = Handler.last_insights_query
        since, until = int(q["since"][0]), int(q["until"][0])
        self.assertEqual(since, int(t("2026-12-04T00:00").timestamp()))
        self.assertEqual(until, int(t("2026-12-06T00:00").timestamp()))
        self.assertEqual(q["metric"], ["page_messages_new_conversations_unique"])

    def test_insights_refused(self):
        with self.assertRaises(core.FbError) as cm:
            core.fetch_insights_new_conversations("1566", "NOINSIGHTS", "2026-12-04", "2026-12-05")
        self.assertEqual(cm.exception.code, 10)

    def test_customer_messages_only_customer_text(self):
        msgs, truncated = core.fetch_customer_messages(
            "1566", "GOOD", day_start_utc("2026-12-05"), day_start_utc("2026-12-06"))
        self.assertFalse(truncated)
        self.assertEqual(len(msgs), 2)
        self.assertEqual({m["conv_id"] for m in msgs}, {"t_1", "t_2"})
        for m in msgs:
            self.assertEqual(set(m), {"id", "conv_id", "text", "created"})
            self.assertEqual(m["text"], fake_servers.CUSTOMER_TEXT)
            self.assertEqual(m["created"], core.parse_fb_time(fake_servers.CONTENT_TIME))

    def test_customer_messages_outside_window_skipped(self):
        msgs, truncated = core.fetch_customer_messages(
            "1566", "GOOD", day_start_utc("2026-12-04"), day_start_utc("2026-12-05"))
        self.assertEqual((msgs, truncated), ([], False))

    def test_customer_messages_refused(self):
        with self.assertRaises(core.FbError) as cm:
            core.fetch_customer_messages("1566", "NOCONTENT", day_start_utc("2026-12-05"), day_start_utc("2026-12-06"))
        self.assertEqual(cm.exception.code, 10)

    def test_customer_messages_truncated_at_max_pages(self):
        calls = []
        real = core.fb_get

        def counting(url, token):
            calls.append(url)
            return real(url, token)
        with mock.patch.object(core, "MAX_PAGES", 2), mock.patch.object(core, "fb_get", counting):
            msgs, truncated = core.fetch_customer_messages(
                "1566", "GOODMANY", day_start_utc("2026-12-05"), day_start_utc("2026-12-06"))
        self.assertTrue(truncated)
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(msgs), 4)

    def test_conversation_ids(self):
        got = core.fetch_conversation_ids("1566", "GOOD", day_start_utc("2026-12-05"))
        self.assertEqual([c for c, _ in got], ["t_1", "t_2"])
        self.assertTrue(all(isinstance(ts, datetime) and ts.tzinfo for _, ts in got))
        got = core.fetch_conversation_ids("1566", "GOOD", day_start_utc("2026-12-04"))
        self.assertEqual([c for c, _ in got], ["t_1", "t_2", "t_3"])     # đi qua trang thứ 2

    def test_conversation_ids_max_pages(self):
        got = core.fetch_conversation_ids("1566", "GOOD", day_start_utc("2026-12-04"), max_pages=1)
        self.assertEqual([c for c, _ in got], ["t_1", "t_2"])

    def test_token_never_in_error(self):
        for call in (
            lambda: core.fetch_insights_new_conversations("1566", "BADTOKEN", "2026-12-04", "2026-12-05"),
            lambda: core.fetch_customer_messages("1566", "BADTOKEN", day_start_utc("2026-12-05"),
                                                 day_start_utc("2026-12-06")),
            lambda: core.fetch_conversation_ids("1566", "BADTOKEN", day_start_utc("2026-12-05")),
        ):
            with self.assertRaises(core.FbError) as cm:
                call()
            self.assertTrue(cm.exception.is_token_error)
            self.assertNotIn("BADTOKEN", str(cm.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)
