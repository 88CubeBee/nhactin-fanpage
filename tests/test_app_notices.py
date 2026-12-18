"""Tin bật/tắt/thoát/cập nhật của bản 2.0: gộp theo nơi nhận, dòng 🏠 Trạm, không có Máy/phiên bản."""
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_servers  # noqa: E402

fake_servers.isolate_env()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import core  # noqa: E402
from app_notices import send_grouped, status_message, update_message  # noqa: E402
from store import Store  # noqa: E402

ZALO = "z" * 25
T0910 = datetime(2026, 12, 18, 9, 10, tzinfo=core.VN_TZ)


class MessageTextTests(unittest.TestCase):
    def test_on_lists_each_page_with_its_interval_and_station(self):
        self.assertEqual(status_message("on", [("A", 10), ("B", 5)], "Quầy 1"),
                         "▶️ BẮT ĐẦU theo dõi\n🔹 A (mỗi 10 phút)\n🔹 B (mỗi 5 phút)\n🏠 Trạm: Quầy 1")

    def test_off_and_exit(self):
        self.assertEqual(status_message("off", [("A", 10)], "Quầy 1"),
                         "⏸️ ĐÃ TẮT theo dõi\n🔹 A\n⚠️ Sẽ KHÔNG còn nhắc tin chưa đọc\n🏠 Trạm: Quầy 1")
        self.assertEqual(status_message("exit", [("A", 10)], "Quầy 1"),
                         "⏹️ APP ĐÃ THOÁT\n🔹 A\n⚠️ Sẽ KHÔNG còn nhắc tin chưa đọc\n🏠 Trạm: Quầy 1")

    def test_empty_station_has_no_station_line(self):
        for kind in ("on", "off", "exit"):
            self.assertNotIn("Trạm", status_message(kind, [("A", 10)], ""))
            self.assertNotIn("Trạm", status_message(kind, [("A", 10)], "   "))

    def test_no_machine_or_version_text(self):
        for kind in ("on", "off", "exit"):
            text = status_message(kind, [("A", 10)], "Quầy 1")
            self.assertNotIn("Máy", text)
            self.assertNotIn(core.APP_VERSION, text)
            self.assertNotIn("bản", text.lower())

    def test_resumed_line_follows_the_page_line(self):
        text = status_message("on", [("A", 10), ("B", 5)], "Quầy 1", resumed={"A": (3, T0910)})
        self.assertEqual(text, "▶️ BẮT ĐẦU theo dõi\n🔹 A (mỗi 10 phút)\n"
                               "🔸 A: đã nhắc 3 lần (từ 09:10), nhắc tiếp từ lần 4\n"
                               "🔹 B (mỗi 5 phút)\n🏠 Trạm: Quầy 1")

    def test_resumed_accepts_iso_text_or_no_time_and_ignores_zero(self):
        self.assertIn("🔸 A: đã nhắc 2 lần (từ 09:10), nhắc tiếp từ lần 3",
                      status_message("on", [("A", 10)], "", resumed={"A": (2, T0910.isoformat())}))
        self.assertIn("🔸 A: đã nhắc 2 lần, nhắc tiếp từ lần 3",
                      status_message("on", [("A", 10)], "", resumed={"A": (2, None)}))
        self.assertNotIn("🔸", status_message("on", [("A", 10)], "", resumed={"A": (0, None)}))

    def test_update_message(self):
        text = update_message(["A"], "1.0.1", "2.0.0")
        self.assertEqual(text, "🔄 CẬP NHẬT\n🔹 A\n🔹 Bản 1.0.1 → 2.0.0, cài đặt giữ nguyên")
        self.assertNotIn("Trạm", text)

    def test_unknown_kind_rejected(self):
        with self.assertRaises(ValueError):
            status_message("update", [("A", 10)], "Quầy 1")


class SendGroupedTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nhactin-notices-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.store = Store(os.path.join(self.dir, "nhactin.db"))
        self.addCleanup(self.store.close)
        st = self.store
        st.update_settings({"zalo_token": ZALO}, int(st.get_settings()["settings_version"]))
        self.r1 = st.add_recipient("chat-r1", "Nhóm Sale")
        self.r2 = st.add_recipient("chat-r2", "Chủ")
        self.a = st.add_page({"fb_page_id": "1001", "name": "A", "token": "x" * 30, "interval_min": 10},
                             [self.r1, self.r2])
        self.b = st.add_page({"fb_page_id": "1002", "name": "B", "token": "y" * 30, "interval_min": 5}, [self.r2])
        self.c = st.add_page({"fb_page_id": "1003", "name": "C", "token": "w" * 30, "interval_min": 10}, [self.r2])
        self.sent = []

    def send_one(self, token, chat_id, text):
        self.sent.append((token, chat_id, text))

    def texts(self):
        return {chat_id: text for _, chat_id, text in self.sent}

    def test_exit_one_message_per_recipient(self):
        errs = send_grouped(self.store, self.send_one, "exit", [self.a, self.b, self.c], "Quầy 1")
        self.assertEqual(errs, [])
        self.assertEqual(len(self.sent), 2)
        self.assertTrue(all(tok == ZALO for tok, _, _ in self.sent))
        t = self.texts()
        self.assertEqual(t["chat-r1"],
                         "⏹️ APP ĐÃ THOÁT\n🔹 A\n⚠️ Sẽ KHÔNG còn nhắc tin chưa đọc\n🏠 Trạm: Quầy 1")
        self.assertEqual(t["chat-r2"],
                         "⏹️ APP ĐÃ THOÁT\n🔹 A\n🔹 B\n🔹 C\n⚠️ Sẽ KHÔNG còn nhắc tin chưa đọc\n🏠 Trạm: Quầy 1")

    def test_on_with_resumed_page(self):
        send_grouped(self.store, self.send_one, "on", [self.a, self.b], "Quầy 1", resumed={self.a: (3, T0910)})
        t = self.texts()
        self.assertEqual(len(self.sent), 2)
        self.assertIn("(mỗi 5 phút)", t["chat-r2"])
        self.assertIn("🔸 A: đã nhắc 3 lần (từ 09:10), nhắc tiếp từ lần 4", t["chat-r2"])
        self.assertNotIn("B", t["chat-r1"].replace("BẮT", ""))

    def test_update_grouped(self):
        send_grouped(self.store, self.send_one, "update", [self.a, self.b, self.c], "Quầy 1",
                     old="1.0.1", new="2.0.0")
        self.assertEqual(len(self.sent), 2)
        for _, _, text in self.sent:
            self.assertIn("1.0.1 → 2.0.0", text)
            self.assertNotIn("Trạm", text)

    def test_update_same_version_sends_nothing(self):
        errs = send_grouped(self.store, self.send_one, "update", [self.a], "Quầy 1", old="2.0.0", new="2.0.0")
        self.assertEqual((errs, self.sent), ([], []))

    def test_failure_reported_by_label_and_others_still_sent(self):
        def send_one(token, chat_id, text):
            if chat_id == "chat-r1":
                raise core.ZaloError("bot bị chặn (mã 403)")
            self.sent.append((token, chat_id, text))

        errs = send_grouped(self.store, send_one, "off", [self.a, self.b], "Quầy 1")
        self.assertEqual(errs, ["Nhóm Sale: bot bị chặn (mã 403)"])
        self.assertEqual([c for _, c, _ in self.sent], ["chat-r2"])

    def test_network_error_and_unnamed_recipient(self):
        rid = self.store.add_recipient("chat-0123456789", "")
        self.store.update_page(self.b, {}, self.store.get_page(self.b)["version"], recipient_ids=[rid])

        def send_one(token, chat_id, text):
            raise core.NetError("mất mạng")

        errs = send_grouped(self.store, send_one, "off", [self.b], "Quầy 1")
        self.assertEqual(errs, ["(chưa đặt tên) …456789: mất mạng"])

    def test_notify_app_state_off_sends_nothing(self):
        st = self.store
        st.update_settings({"notify_app_state": False}, int(st.get_settings()["settings_version"]))
        self.assertEqual(send_grouped(st, self.send_one, "on", [self.a, self.b], "Quầy 1"), [])
        self.assertEqual(self.sent, [])

    def test_missing_or_deleted_pages_are_skipped(self):
        self.store.delete_page(self.c)
        send_grouped(self.store, self.send_one, "exit", [self.c, 9999], "Quầy 1")
        self.assertEqual(self.sent, [])

    def test_no_zalo_token_reports_each_recipient_without_sending(self):
        st = self.store
        st.update_settings({"zalo_token": ""}, int(st.get_settings()["settings_version"]))
        errs = send_grouped(st, self.send_one, "exit", [self.a], "Quầy 1")
        self.assertEqual(self.sent, [])
        self.assertEqual(len(errs), 2)
        self.assertTrue(errs[0].startswith("Nhóm Sale: "))

    def test_unknown_kind_rejected(self):
        with self.assertRaises(ValueError):
            send_grouped(self.store, self.send_one, "bogus", [self.a], "Quầy 1")


if __name__ == "__main__":
    unittest.main()
