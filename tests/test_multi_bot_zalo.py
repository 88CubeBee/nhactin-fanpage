"""Nhiều bot Zalo: chuyển CSDL một-bot sang bảng bots, nơi nhận thuộc bot, gửi bằng đúng bot, tìm bằng một bot,
API bot không bao giờ trả token."""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_servers  # noqa: E402

fake_servers.isolate_env()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import app_notices  # noqa: E402
import core  # noqa: E402
import migrate_v1  # noqa: E402
import store_schema  # noqa: E402
import test_web_api as twa  # noqa: E402
import topic_jobs  # noqa: E402
import zalo_bots  # noqa: E402
from page_runner import PageRunner  # noqa: E402
from store import BotInUseError, ExistsError, Store  # noqa: E402
from test_zalo_listener import ScriptedPoll, chat  # noqa: E402
from zalo_listener import ListenerBusy, ZaloListener  # noqa: E402

TOKEN_A = "111111111:" + "a" * 30
TOKEN_B = "222222222:" + "b" * 30
PAGE_TOKEN = "p" * 30
LATEST = len(store_schema.MIGRATIONS)


class TempStoreCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nhactin-bots-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.path = os.path.join(self.dir, "nhactin.db")

    def open_store(self):
        store = Store(self.path)
        self.addCleanup(store.close)
        return store


def build_v20_db(path, zalo_token="", bot_name="", chat_ids=(), link_page=True):
    """CSDL đúng dạng bản 2.0 (lược đồ bản 1, một bot trong settings) có một page gửi tới mọi nơi nhận."""
    conn = sqlite3.connect(path, isolation_level=None)
    try:
        conn.executescript(f"BEGIN;\n{store_schema.SCHEMA_V1}\nPRAGMA user_version = 1;\nCOMMIT;")
        now = "2026-12-01T08:00:00+07:00"
        settings = {"settings_version": "3", "station_name": "Quầy 1", "zalo_token": zalo_token,
                    "zalo_bot_name": bot_name, "tpl_remind": "", "tpl_cleared": ""}
        conn.executemany("INSERT INTO settings(key, value) VALUES (?, ?)", settings.items())
        conn.execute("INSERT INTO pages(id, fb_page_id, name, token, created_at, updated_at) "
                     "VALUES (1, '1566', 'Shop Mẫu', ?, ?, ?)", (PAGE_TOKEN, now, now))
        for i, cid in enumerate(chat_ids, start=1):
            conn.execute("INSERT INTO recipients(id, chat_id, label, created_at) VALUES (?, ?, ?, ?)",
                         (i, cid, f"Nơi {i}", now))
            if link_page:
                conn.execute("INSERT INTO page_recipients(page_id, recipient_id) VALUES (1, ?)", (i,))
    finally:
        conn.close()


class MigrationFromSingleBotTests(TempStoreCase):
    def test_token_and_recipients_become_bot_1(self):
        build_v20_db(self.path, zalo_token=TOKEN_A, bot_name="bot.ShopMau", chat_ids=("c1", "c2", "c3"))
        store = self.open_store()
        bots = store.list_bots()
        self.assertEqual([(b["id"], b["token"], b["name"], b["recipients"]) for b in bots],
                         [(1, TOKEN_A, "bot.ShopMau", 3)])
        recs = store.list_recipients()
        self.assertEqual([(r["id"], r["chat_id"], r["label"], r["bot_id"]) for r in recs],
                         [(1, "c1", "Nơi 1", 1), (2, "c2", "Nơi 2", 1), (3, "c3", "Nơi 3", 1)])
        self.assertEqual([r["id"] for r in store.page_recipients(1)], [1, 2, 3])
        self.assertEqual(store.get_page(1)["carry_over_until"], "10:00")
        # settings sạch: không còn dòng token bot; khoá cũ vẫn đọc được qua bot đầu tiên
        raw = sqlite3.connect(self.path)
        self.addCleanup(raw.close)
        keys = {r[0] for r in raw.execute("SELECT key FROM settings")}
        self.assertFalse({"zalo_token", "zalo_bot_name"} & keys)
        self.assertEqual(raw.execute("PRAGMA user_version").fetchone()[0], LATEST)
        self.assertEqual(store.get_settings()["zalo_token"], TOKEN_A)
        self.assertEqual(store.get_settings()["settings_version"], "3")

    def test_backup_of_single_bot_db_is_kept(self):
        build_v20_db(self.path, zalo_token=TOKEN_A, chat_ids=("c1",))
        self.open_store()
        baks = [f for f in os.listdir(self.dir) if f.startswith("nhactin.db.bak-v1-")]
        self.assertEqual(len(baks), 1)
        bak = sqlite3.connect(os.path.join(self.dir, baks[0]))
        self.addCleanup(bak.close)
        self.assertEqual(bak.execute("SELECT value FROM settings WHERE key='zalo_token'").fetchone()[0], TOKEN_A)
        self.assertEqual(bak.execute("PRAGMA user_version").fetchone()[0], 1)

    def test_no_token_and_no_recipient_creates_no_bot(self):
        build_v20_db(self.path)
        store = self.open_store()
        self.assertEqual(store.list_bots(), [])
        self.assertEqual(store.get_settings()["zalo_token"], "")

    def test_recipients_without_token_get_an_empty_bot(self):
        build_v20_db(self.path, chat_ids=("c1", "c2"), link_page=False)
        store = self.open_store()
        self.assertEqual([(b["id"], b["token"], b["recipients"]) for b in store.list_bots()], [(1, "", 2)])

    def test_failed_step_keeps_single_bot_db(self):
        build_v20_db(self.path, zalo_token=TOKEN_A, chat_ids=("c1",))
        broken = store_schema.SCHEMA_V2 + "\nCREATE TABLE bots(x);"
        with mock.patch.object(store_schema, "MIGRATIONS", [store_schema.SCHEMA_V1, broken]):
            with self.assertRaises(sqlite3.OperationalError):
                Store(self.path)
        raw = sqlite3.connect(self.path)
        self.addCleanup(raw.close)
        self.assertEqual(raw.execute("PRAGMA user_version").fetchone()[0], 1)
        self.assertEqual(raw.execute("SELECT value FROM settings WHERE key='zalo_token'").fetchone()[0], TOKEN_A)
        self.assertEqual(raw.execute("SELECT count(*) FROM page_recipients").fetchone()[0], 1)

    def test_v1_import_lands_in_bot_1(self):
        v1 = os.path.join(self.dir, "v1")
        os.makedirs(v1)
        with open(os.path.join(v1, "config.json"), "w", encoding="utf-8") as f:
            json.dump({"page_id": "1566", "page_token": PAGE_TOKEN, "zalo_token": TOKEN_A,
                       "zalo_chat_ids": "c1,c2"}, f)
        migrate_v1.migrate(self.path, v1, now=datetime(2026, 12, 18, 9, tzinfo=core.VN_TZ))
        store = self.open_store()
        self.assertEqual([(b["id"], b["token"], b["recipients"]) for b in store.list_bots()], [(1, TOKEN_A, 2)])
        self.assertEqual({r["bot_id"] for r in store.list_recipients()}, {1})


class StoreBotTests(TempStoreCase):
    def setUp(self):
        super().setUp()
        self.s = self.open_store()
        self.a = self.s.add_bot(TOKEN_A, "Chi nhánh A")
        self.b = self.s.add_bot(TOKEN_B)

    def test_same_chat_id_in_two_bots_is_two_recipients(self):
        ra = self.s.add_recipient("chat-1", "Ở A", bot_id=self.a)
        rb = self.s.add_recipient("chat-1", "Ở B", bot_id=self.b)
        self.assertNotEqual(ra, rb)
        with self.assertRaises(ExistsError):
            self.s.add_recipient("chat-1", "Trùng", bot_id=self.a)
        with self.assertRaises(ValueError):
            self.s.add_recipient("chat-2", "Bot lạ", bot_id=999)
        self.assertEqual(self.s.add_recipient("chat-3", "Mặc định"), ra + 2)  # bot_id None → bot đầu tiên
        self.assertEqual({r["id"]: r["bot_id"] for r in self.s.list_recipients()},
                         {ra: self.a, rb: self.b, ra + 2: self.a})

    def test_delete_bot_only_when_empty(self):
        self.s.add_recipient("chat-1", "", bot_id=self.b)
        with self.assertRaises(BotInUseError) as ctx:
            self.s.delete_bot(self.b)
        self.assertEqual(ctx.exception.count, 1)
        self.s.delete_bot(self.a)
        self.assertEqual([b["id"] for b in self.s.list_bots()], [self.b])
        with self.assertRaises(KeyError):
            self.s.delete_bot(self.a)

    def test_update_bot_token_clears_old_name(self):
        self.assertEqual(self.s.update_bot(self.a, name="Mới")["name"], "Mới")
        self.assertEqual(self.s.update_bot(self.a, token=TOKEN_A)["name"], "Mới")   # cùng token: giữ tên
        bot = self.s.update_bot(self.a, token="333:" + "c" * 30)
        self.assertEqual((bot["token"], bot["name"]), ("333:" + "c" * 30, ""))
        with self.assertRaises(KeyError):
            self.s.update_bot(999, name="x")

    def test_secret_values_cover_every_bot(self):
        self.assertEqual(sorted(self.s.secret_values()), sorted([TOKEN_A, TOKEN_B]))

    def test_legacy_settings_view_is_first_bot(self):
        st = self.s.get_settings()
        self.assertEqual((st["zalo_token"], st["zalo_bot_name"]), (TOKEN_A, "Chi nhánh A"))
        self.s.update_settings({"zalo_token": "444:" + "d" * 30}, int(st["settings_version"]))
        self.assertEqual(self.s.get_bot(self.a)["token"], "444:" + "d" * 30)
        self.assertEqual(self.s.get_bot(self.b)["token"], TOKEN_B)
        with self.assertRaises(ValueError):
            self.s.update_settings({"zalo_bot_name": "x"}, int(self.s.get_settings()["settings_version"]))

    def test_public_bot_has_no_token(self):
        out = zalo_bots.public_bot(self.s.get_bot(self.a))
        self.assertEqual(out, {"id": self.a, "name": "Chi nhánh A", "id_hint": "…1111", "set": True, "recipients": 0})
        self.assertNotIn("a" * 30, json.dumps(out))


class SendWithRecipientBotTests(TempStoreCase):
    """Page có nơi nhận thuộc 2 bot: mỗi lần gửi dùng đúng token bot của nơi nhận."""

    def setUp(self):
        super().setUp()
        self.fake, base = fake_servers.start_fake_server()
        self.addCleanup(self.fake.server_close)
        self.addCleanup(self.fake.shutdown)
        p = mock.patch.object(core, "ZALO_BASE", base)
        p.start()
        self.addCleanup(p.stop)
        self.s = self.open_store()
        self.a = self.s.add_bot(TOKEN_A)
        self.b = self.s.add_bot(TOKEN_B)
        self.ra = self.s.add_recipient("chat-a", "Sale A", bot_id=self.a)
        self.rb = self.s.add_recipient("chat-b", "Sale B", bot_id=self.b)
        self.pid = self.s.add_page({"fb_page_id": "1566", "name": "Shop Mẫu", "token": PAGE_TOKEN},
                                   [self.ra, self.rb])

    def sent(self):
        return [(path.split("/")[1], data["chat_id"]) for path, data in fake_servers.Handler.posts
                if path.endswith("/sendMessage")]

    def test_reminder_goes_through_each_recipients_bot(self):
        runner = PageRunner(self.s, lambda *a, **k: None)
        self.addCleanup(runner.shutdown)
        cfg = runner.page_cfg(self.pid)
        self.assertEqual(core.validate_config(cfg), [])
        self.assertEqual(core.zalo_send_all(cfg, "nhắc"), [])
        self.assertEqual(self.sent(), [("bot" + TOKEN_A, "chat-a"), ("bot" + TOKEN_B, "chat-b")])

    def test_bot_without_token_reports_only_its_recipients(self):
        self.s.update_bot(self.b, token="")
        runner = PageRunner(self.s, lambda *a, **k: None)
        self.addCleanup(runner.shutdown)
        errors = core.zalo_send_all(runner.page_cfg(self.pid), "nhắc")
        self.assertEqual(errors, ["Sale B: chưa có Token bot Zalo"])
        self.assertEqual(self.sent(), [("bot" + TOKEN_A, "chat-a")])

    def test_no_token_anywhere_blocks_page(self):
        self.s.update_bot(self.a, token="")
        self.s.update_bot(self.b, token="")
        runner = PageRunner(self.s, lambda *a, **k: None)
        self.addCleanup(runner.shutdown)
        self.assertIn("Chưa có Token bot Zalo.", core.validate_config(runner.page_cfg(self.pid)))

    def test_app_notice_and_weekly_report_use_recipient_bot(self):
        calls = []
        errors = app_notices.send_grouped(self.s, send_one=lambda tok, cid, text: calls.append((tok, cid)),
                                          kind="on", page_ids=[self.pid], station="Quầy 1")
        self.assertEqual(errors, [])
        self.assertEqual(calls, [(TOKEN_A, "chat-a"), (TOKEN_B, "chat-b")])
        page = self.s.get_page(self.pid)
        self.assertTrue(topic_jobs.send_weekly_if_due(self.s, page, datetime(2026, 12, 14, 9, tzinfo=core.VN_TZ),
                                                      core.zalo_send_all))
        self.assertEqual(self.sent(), [("bot" + TOKEN_A, "chat-a"), ("bot" + TOKEN_B, "chat-b")])


class ListenWithOneBotTests(TempStoreCase):
    def setUp(self):
        super().setUp()
        self.s = self.open_store()
        self.a = self.s.add_bot(TOKEN_A)
        self.b = self.s.add_bot(TOKEN_B)

    def wait_done(self, zl, timeout=5):
        end = time.monotonic() + timeout
        while zl.status()["listening"] and time.monotonic() < end:
            time.sleep(0.05)

    def test_listen_with_bot_b_never_calls_bot_a(self):
        self.s.add_recipient("chat-1", "Đã có ở A", bot_id=self.a)
        poll = ScriptedPoll([[chat("chat-1"), chat("chat-2")]])
        zl = ZaloListener(self.s, poll=poll)
        self.addCleanup(zl.stop)
        zl.start(seconds=0.5, bot_id=self.b)
        with self.assertRaises(ListenerBusy):
            zl.start(seconds=0.5, bot_id=self.a)
        self.wait_done(zl)
        st = zl.status()
        self.assertEqual(st["bot_id"], self.b)
        self.assertTrue(poll.calls)
        self.assertTrue(all(tok == TOKEN_B for tok, _ in poll.calls))
        # chat-1 là nơi nhận của bot A, chưa phải của bot B → vẫn thêm được vào B
        self.assertEqual({f["chat_id"]: f["known"] for f in st["found"]}, {"chat-1": False, "chat-2": False})
        self.assertNotIn(TOKEN_B, repr(st))

    def test_token_change_drops_chats_found_with_old_token(self):
        """Đổi token bot đang tìm: nơi nhắn cho bot cũ (kể cả kết quả lần hỏi Zalo đang dở) không được hiện ra để
        "Thêm" vào bot mang token mới."""
        gate, calls = threading.Event(), []
        token_c = "333333333:" + "c" * 30

        def poll(token, wait=10):
            calls.append(token)
            if len(calls) == 1:
                gate.wait(5)
                return [chat("chat-of-old-bot")]
            time.sleep(0.05)
            return []
        zl = ZaloListener(self.s, poll=poll)
        self.addCleanup(zl.stop)
        self.addCleanup(gate.set)
        zl.start(seconds=5, bot_id=self.a)
        end = time.monotonic() + 5
        while not calls and time.monotonic() < end:
            time.sleep(0.01)
        zl.forget_bot(self.b)                      # bot khác: không ảnh hưởng
        self.assertTrue(zl.status()["listening"])
        self.s.update_bot(self.a, token=token_c)
        zl.forget_bot(self.a)
        self.assertFalse(zl.status()["listening"])
        zl.start(seconds=5, bot_id=self.a)
        gate.set()
        while len(calls) < 2 and time.monotonic() < end:
            time.sleep(0.01)
        st = zl.status()
        self.assertEqual((st["bot_id"], st["found"]), (self.a, []))
        self.assertEqual(calls[1:2], [token_c])


class BotApiTests(twa.ApiCase):
    def test_bot_crud_never_returns_token(self):
        status, body = self.call("POST", "/api/bots", {"token": " " + twa.BOT_TOK + "\n"})
        self.assertEqual(status, 200)
        self.assertEqual(body, {"id": body["id"], "name": "bot.ShopMau", "id_hint": "…6789", "set": True,
                                "recipients": 0})
        first = body["id"]
        self.assertEqual(self.call("POST", "/api/bots", {"token": twa.BOT_TOK})[0], 409)
        status, body = self.call("POST", "/api/bots", {"token": twa.BOT_DISPLAY_TOK, "name": "Chi nhánh 2"})
        second = body["id"]
        self.assertEqual(body["name"], "Chi nhánh 2")
        status, body = self.call("GET", "/api/bots")
        self.assertEqual([b["id"] for b in body], [first, second])
        status, body = self.call("PUT", f"/api/bots/{second}", {"name": "CN 2"})
        self.assertEqual(body["name"], "CN 2")
        status, body = self.call("PUT", f"/api/bots/{second}", {"token": "BAD"})
        self.assertEqual((status, body["name"], body["set"]), (200, "", True))
        self.assertIn("Token bot Zalo", body["warning"])
        self.assertIn(("reload_all",), [c[:1] for c in self.h.runner.calls])
        status, body = self.call("POST", f"/api/bots/{first}/check")
        self.assertEqual((status, body["ok"], body["name"]), (200, True, "bot.ShopMau"))
        self.assertEqual(self.call("PUT", "/api/bots/999", {"name": "x"})[0], 404)
        self.assertEqual(self.call("POST", "/api/bots", {"token": ""})[0], 400)

    def test_delete_bot_with_recipients_is_refused(self):
        bot = self.store.add_bot(twa.BOT_TOK)
        other = self.store.add_bot(twa.BOT_DISPLAY_TOK)
        self.store.add_recipient("chat-000001", "Sale", bot_id=bot)
        status, body = self.call("DELETE", f"/api/bots/{bot}")
        self.assertEqual((status, body["code"]), (409, "in_use"))
        self.assertIn("Bot còn 1 nơi nhận", body["error"])
        status, body = self.call("DELETE", f"/api/bots/{other}")
        self.assertEqual((status, [b["id"] for b in body]), (200, [bot]))

    def test_recipients_listen_and_test_message_follow_the_bot(self):
        bot_a = self.store.add_bot(twa.BOT_TOK)
        bot_b = self.store.add_bot(twa.BOT_DISPLAY_TOK)
        status, body = self.call("POST", "/api/zalo/listen", {"bot_id": bot_b})
        self.assertEqual((status, body["bot_id"], body["listening"]), (200, bot_b, True))
        status, body = self.call("POST", "/api/zalo/listen", {"bot_id": bot_a})
        self.assertEqual((status, body["code"]), (409, "busy"))
        self.assertEqual(self.call("POST", "/api/zalo/listen", {"bot_id": 999})[0], 404)
        status, body = self.call("POST", "/api/recipients", {"chat_id": "chat-000001", "label": "B", "bot_id": bot_b})
        self.assertEqual([(r["chat_id"], r["bot_id"]) for r in body], [("chat-000001", bot_b)])
        status, body = self.call("POST", "/api/recipients", {"chat_id": "chat-000001", "label": "A", "bot_id": bot_a})
        self.assertEqual(status, 200)
        self.assertEqual(self.call("POST", "/api/recipients", {"chat_id": "x", "bot_id": 999})[0], 404)
        rid_b = next(r["id"] for r in body if r["bot_id"] == bot_b)
        status, body = self.call("POST", f"/api/recipients/{rid_b}/test")
        self.assertEqual(body, {"ok": True})
        path, data = fake_servers.Handler.posts[-1]
        self.assertTrue(path.startswith("/bot" + twa.BOT_DISPLAY_TOK + "/"))
        self.assertEqual(data["chat_id"], "chat-000001")

    def test_changing_or_deleting_the_listening_bot_stops_the_search(self):
        bot_a = self.store.add_bot(twa.BOT_TOK)
        bot_b = self.store.add_bot(twa.BOT_DISPLAY_TOK)
        self.assertTrue(self.call("POST", "/api/zalo/listen", {"bot_id": bot_a})[1]["listening"])
        self.call("PUT", f"/api/bots/{bot_a}", {"token": "555555555:" + "e" * 30})
        self.assertFalse(self.call("GET", "/api/zalo/listen")[1]["listening"])
        self.assertTrue(self.call("POST", "/api/zalo/listen", {"bot_id": bot_b})[1]["listening"])
        self.assertEqual(self.call("DELETE", f"/api/bots/{bot_b}")[0], 200)
        self.assertFalse(self.call("GET", "/api/zalo/listen")[1]["listening"])
        self.assertTrue(self.call("POST", "/api/zalo/listen", {"bot_id": bot_a})[1]["listening"])  # không còn "busy"

    def test_settings_keep_first_bot_for_old_screens(self):
        self.store.add_bot(twa.BOT_TOK, "Bot 1")
        self.store.add_bot(twa.BOT_DISPLAY_TOK, "Bot 2")
        status, body = self.call("GET", "/api/settings")
        self.assertEqual(body["zalo_bot"], {"set": True, "id_hint": "…6789", "name": "Bot 1"})


if __name__ == "__main__":
    unittest.main()
