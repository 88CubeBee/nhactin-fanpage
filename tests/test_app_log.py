"""Nhật ký: câu ngắn vào CSDL (giao diện), chi tiết kỹ thuật vào nhat_ky.txt; token không bao giờ bị ghi ra."""
import glob
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_servers  # noqa: E402

fake_servers.isolate_env()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from app_log import AppLog  # noqa: E402
from store import Store  # noqa: E402

SECRET = "GOODTOKEN123456789012345"


class FakeStore:
    def __init__(self, fail=False):
        self.rows, self.fail = [], fail

    def add_log(self, level, text, page_id=None):
        if self.fail:
            raise sqlite3.OperationalError("database is locked")
        self.rows.append((level, text, page_id))
        return len(self.rows)


class AppLogTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nhactin-log-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.file = os.path.join(self.dir, "nhat_ky.txt")

    def make(self, store, secrets=lambda: []):
        log = AppLog(store, self.file, secrets=secrets)
        self.addCleanup(log.close)
        return log

    def read_file(self):
        with open(self.file, encoding="utf-8") as f:
            return f.read()

    def test_secret_redacted_in_db_and_file(self):
        st = FakeStore()
        log = self.make(st, secrets=lambda: [SECRET])
        log(f"lỗi token {SECRET}", detail=f"url ...access_token={SECRET}&x=1")
        self.assertNotIn(SECRET, st.rows[0][1])
        self.assertIn("***", st.rows[0][1])
        text = self.read_file()
        self.assertNotIn(SECRET, text)
        self.assertIn("***", text)

    def test_secrets_read_on_every_call(self):
        st, secrets = FakeStore(), []
        log = self.make(st, secrets=lambda: list(secrets))
        log("trước", detail="không có gì")
        secrets.append("NEWTOKEN_abcdefghijklmnop")
        log("token mới NEWTOKEN_abcdefghijklmnop")
        self.assertNotIn("NEWTOKEN_abcdefghijklmnop", st.rows[1][1])
        self.assertNotIn("NEWTOKEN_abcdefghijklmnop", self.read_file())

    def test_url_encoded_secret_redacted(self):
        st = FakeStore()
        log = self.make(st, secrets=lambda: ["123456:abc def+ghi/jkl"])
        log("x", detail="/bot123456%3Aabc%20def%2Bghi%2Fjkl/sendMessage")
        self.assertNotIn("abc%20def", self.read_file())

    def test_detail_only_in_file_and_format(self):
        st = FakeStore()
        log = self.make(st)
        log("Không gửi được Zalo.", detail="Nhóm Sale: Unauthorized (mã 401)", section="Mục 4",
            page_id=7, level="error")
        level, text, page_id = st.rows[0]
        self.assertEqual((level, page_id), ("error", 7))
        self.assertNotIn("Unauthorized", text)
        self.assertIn("Mục 4", text)
        line = self.read_file().strip()
        self.assertRegex(line, r"^\d\d/\d\d \d\d:\d\d:\d\d  Không gửi được Zalo\..*  \| Nhóm Sale: Unauthorized")

    def test_no_detail_no_separator(self):
        log = self.make(FakeStore())
        log("Bắt đầu theo dõi.")
        self.assertNotIn("|", self.read_file())

    def test_rotates_at_1mb_keeping_two(self):
        log = self.make(FakeStore())
        chunk = "a" * 100_000
        for _ in range(40):
            log("dòng dài", detail=chunk)
        files = sorted(os.path.basename(p) for p in glob.glob(self.file + "*"))
        self.assertEqual(files, ["nhat_ky.txt", "nhat_ky.txt.1", "nhat_ky.txt.2"])
        for p in glob.glob(self.file + "*"):
            self.assertLessEqual(os.path.getsize(p), 1_000_000 + 200_000)

    def test_db_error_never_raises_and_file_still_written(self):
        log = self.make(FakeStore(fail=True))
        log("vẫn ghi file", detail="chi tiết")
        self.assertIn("vẫn ghi file", self.read_file())

    def test_secrets_callable_error_never_raises(self):
        st = FakeStore()

        def broken():
            raise sqlite3.ProgrammingError("closed")
        log = self.make(st, secrets=broken)
        log("vẫn chạy")
        self.assertEqual(st.rows[0][1], "vẫn chạy")

    def test_with_real_store(self):
        s = Store(os.path.join(self.dir, "nhactin.db"))
        self.addCleanup(s.close)
        pid = s.add_page({"fb_page_id": "1566", "name": "Shop Mẫu", "token": SECRET}, [])
        log = self.make(s, secrets=s.secret_values)
        log(f"token {SECRET} hỏng", page_id=pid, level="warn")
        row = s.logs()[-1]
        self.assertEqual((row["page_id"], row["level"]), (pid, "warn"))
        self.assertEqual(row["text"], "token *** hỏng")


if __name__ == "__main__":
    unittest.main(verbosity=2)
