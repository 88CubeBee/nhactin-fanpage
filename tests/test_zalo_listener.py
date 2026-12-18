"""Nút "Lấy ID": nghe bot Zalo trong nền vài phút, gom các nơi vừa nhắn cho bot."""
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_servers  # noqa: E402

fake_servers.isolate_env()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import core  # noqa: E402
from store import Store  # noqa: E402
from zalo_listener import ZaloListener  # noqa: E402

ZALO = "z" * 25


def chat(cid, group=False, sender="Lan", text="hi"):
    return {"chat_id": cid, "group": group, "sender": sender, "text": text}


class ScriptedPoll:
    """Lần gọi thứ i trả về batches[i]; hết kịch bản → [] (như Zalo hết giờ chờ). Phần tử là Exception → ném."""

    def __init__(self, batches):
        self.batches = list(batches)
        self.calls = []
        self.lock = threading.Lock()

    def __call__(self, token, wait=10):
        with self.lock:
            self.calls.append((token, wait))
            item = self.batches.pop(0) if self.batches else []
        time.sleep(0.05)
        if isinstance(item, Exception):
            raise item
        return item


class ZaloListenerTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nhactin-zl-")
        self.store = Store(os.path.join(self.dir, "nhactin.db"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.addCleanup(self.store.close)
        self.store.update_settings({"zalo_token": ZALO}, 1)

    def wait_done(self, listener, timeout=5):
        end = time.monotonic() + timeout
        while listener.status()["listening"] and time.monotonic() < end:
            time.sleep(0.05)

    def test_collects_dedups_and_marks_known(self):
        self.store.add_recipient("known-000001", "Cũ")
        poll = ScriptedPoll([[chat("new-000002", sender="Lan")],
                             [chat("new-000002", sender="Lan"), chat("known-000001")],
                             [chat("grp-000003", group=True, sender="Nhóm")]])
        zl = ZaloListener(self.store, poll=poll)
        zl.start(seconds=1)
        self.assertTrue(zl.status()["listening"])
        self.wait_done(zl)
        st = zl.status()
        self.assertFalse(st["listening"])
        ids = [f["chat_id"] for f in st["found"]]
        self.assertEqual(ids, ["new-000002", "known-000001", "grp-000003"])
        known = {f["chat_id"]: f["known"] for f in st["found"]}
        self.assertEqual(known, {"new-000002": False, "known-000001": True, "grp-000003": False})
        self.assertTrue(st["found"][2]["group"])
        self.assertIsNone(st["error"])
        self.assertTrue(all(tok == ZALO for tok, _ in poll.calls))
        self.assertNotIn(ZALO, repr(st))

    def test_known_reflects_recipients_added_later(self):
        zl = ZaloListener(self.store, poll=ScriptedPoll([[chat("later-000009")]]))
        zl.start(seconds=0.3)
        self.wait_done(zl)
        self.assertFalse(zl.status()["found"][0]["known"])
        self.store.add_recipient("later-000009", "Mới")
        self.assertTrue(zl.status()["found"][0]["known"])

    def test_zalo_error_stops_and_records_error(self):
        poll = ScriptedPoll([[chat("a-000001")], core.ZaloError("Unauthorized " + ZALO, code=401), [chat("b-000002")]])
        zl = ZaloListener(self.store, poll=poll)
        zl.start(seconds=3)
        self.wait_done(zl)
        st = zl.status()
        self.assertFalse(st["listening"])
        self.assertTrue(st["error"])
        self.assertNotIn(ZALO, st["error"])
        self.assertEqual([f["chat_id"] for f in st["found"]], ["a-000001"])
        self.assertEqual(len(poll.calls), 2)

    def test_network_error_stops(self):
        zl = ZaloListener(self.store, poll=ScriptedPoll([core.NetError("down")]))
        zl.start(seconds=3)
        self.wait_done(zl)
        self.assertFalse(zl.status()["listening"])
        self.assertTrue(zl.status()["error"])

    def test_no_token(self):
        self.store.update_settings({"zalo_token": ""}, 2)
        poll = ScriptedPoll([])
        zl = ZaloListener(self.store, poll=poll)
        zl.start(seconds=1)
        st = zl.status()
        self.assertFalse(st["listening"])
        self.assertTrue(st["error"])
        self.assertEqual(poll.calls, [])

    def test_start_while_listening_keeps_one_thread_and_restart_clears(self):
        poll = ScriptedPoll([[chat("a-000001")]])
        zl = ZaloListener(self.store, poll=poll)
        zl.start(seconds=0.5)
        first = zl._thread
        zl.start(seconds=0.5)
        self.assertIs(zl._thread, first)
        self.wait_done(zl)
        self.assertEqual(len(zl.status()["found"]), 1)
        zl.start(seconds=0.2)
        self.assertEqual(zl.status()["found"], [])
        self.wait_done(zl)

    def test_stop_ends_listening(self):
        zl = ZaloListener(self.store, poll=ScriptedPoll([]))
        zl.start(seconds=30)
        zl.stop()
        self.assertFalse(zl.status()["listening"])
        self.wait_done(zl)
        end = time.monotonic() + 3
        while zl._thread is not None and time.monotonic() < end:
            time.sleep(0.05)
        self.assertIsNone(zl._thread)

    def test_status_before_start(self):
        st = ZaloListener(self.store, poll=ScriptedPoll([])).status()
        self.assertEqual((st["listening"], st["found"], st["error"]), (False, [], None))


if __name__ == "__main__":
    unittest.main()
