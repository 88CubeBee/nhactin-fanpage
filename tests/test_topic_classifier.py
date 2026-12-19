"""Bộ phân loại "Khách hay hỏi gì" (không AI): chuẩn hoá, so khớp cụm dài nhất, từ chưa phân loại an toàn."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_servers  # noqa: E402

fake_servers.isolate_env()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import topic_classifier as tc  # noqa: E402

TOPICS = ["Đặt bàn", "Thực đơn", "Combo", "Giá", "Khuyến mãi", "Giao hàng", "Giờ mở cửa", "Địa chỉ gửi xe",
          "Trẻ em", "Khẩu vị", "Tiệc sự kiện", "Thanh toán", "Phàn nàn", "Khen", "Tuyển dụng",
          "Tin tự động quảng cáo"]


class DefaultFileTests(unittest.TestCase):
    def test_default_path_points_to_shipped_file(self):
        self.assertEqual(os.path.basename(tc.DEFAULT_WORDS), "topic_words_fnb.txt")
        self.assertTrue(os.path.isfile(tc.DEFAULT_WORDS))

    def test_sections_in_order_with_enough_phrases(self):
        d = tc.load_words_file(tc.DEFAULT_WORDS)
        self.assertEqual(list(d), TOPICS + ["_bỏ qua"])
        for topic in TOPICS:
            self.assertGreaterEqual(len(d[topic]), 8, topic)
            self.assertNotIn("-", topic)
            self.assertNotIn(",", topic)

    def test_required_phrases_present_and_bare_words_absent(self):
        d = tc.load_words_file(tc.DEFAULT_WORDS)
        for topic, phrases in {
            "Đặt bàn": ["đặt bàn", "đặt chỗ", "giữ bàn", "book bàn", "dat ban", "con ban"],
            "Trẻ em": ["trẻ em", "em bé", "ghế em bé", "tre em", "ghe em be"],
            "Khẩu vị": ["cay", "không cay", "chay", "ăn chay", "dị ứng", "khong cay", "di ung"],
            "Giá": ["bảng giá", "giá bao nhiêu", "bao nhiêu tiền", "bnhiu tien"],
            "Phàn nàn": ["không ngon", "ko ngon", "chưa ngon", "chờ lâu", "chưa tới", "khong ngon"],
            "Thanh toán": ["ck", "chuyển khoản", "stk", "cọc", "đặt cọc", "hoá đơn", "xuất hoá đơn"],
            "Giao hàng": ["freeship", "ship", "giao hàng", "phí ship"],
            "Tin tự động quảng cáo": ["tôi muốn biết thêm thông tin", "toi muon biet them"],
            "_bỏ qua": ["xin chào", "chào shop", "cảm ơn", "cám ơn", "thank you", "ok shop"],
        }.items():
            for p in phrases:
                self.assertIn(p, d[topic], f"{topic}: {p}")
        self.assertNotIn("bao nhiêu", d["Giá"])
        self.assertNotIn("gia", d["Giá"])
        every = {p for ps in d.values() for p in ps}
        for absent in ("bãi đỗ", "ô tô", "parking"):
            self.assertNotIn(absent, every)

    def test_load_normalizes_and_skips_comments(self):
        path = os.path.join(fake_servers.isolate_env(), "words-test.txt")
        with open(path, "w", encoding="utf-8-sig") as f:
            f.write("# ghi chú\nmồ côi trước nhóm\n[A]\nHòa  Bình\nhoà bình\n\n[_bỏ qua]\nxin chào\n")
        self.assertEqual(tc.load_words_file(path), {"A": ["hoà bình"], "_bỏ qua": ["xin chào"]})


class NormalizeTests(unittest.TestCase):
    def test_tone_placement_canonical(self):
        self.assertEqual(tc.normalize_words("hòa"), tc.normalize_words("hoà"))
        self.assertEqual(tc.normalize_words("thúy"), tc.normalize_words("thuý"))
        self.assertEqual(tc.normalize_words("HÓA ĐƠN"), ["hoá", "đơn"])

    def test_repeats_digits_and_email(self):
        self.assertEqual(tc.normalize_words("ngonnnn"), ["ngon"])
        self.assertEqual(tc.normalize_words("7h tối 350k nhé"), ["tối", "nhé"])
        self.assertEqual(tc.normalize_words("mail lan.nguyen@example.com nhé"), ["mail", "nhé"])

    def test_diacritics_helpers(self):
        self.assertTrue(tc.has_diacritics("bé"))
        self.assertTrue(tc.has_diacritics("đi"))
        self.assertFalse(tc.has_diacritics("be"))
        self.assertEqual(tc.strip_diacritics("đặt bàn"), "dat ban")
        self.assertEqual(tc.strip_diacritics("Đồng"), "Dong")

    def test_unaccented_twin_of_multiword_phrase_is_redundant(self):
        phrases = ["khẩu phần", "khau phan", "gia", "giá", "dat truoc"]
        self.assertEqual(tc.covering_phrase("khau phan", phrases), "khẩu phần")
        self.assertIsNone(tc.covering_phrase("gia", phrases))        # 1 chữ: "gia" ≠ "giá"
        self.assertIsNone(tc.covering_phrase("khẩu phần", phrases))  # cụm có dấu không bao giờ thừa
        self.assertIsNone(tc.covering_phrase("dat truoc", phrases))  # chưa có bản có dấu
        self.assertEqual(tc.without_unaccented_twins(phrases), ["khẩu phần", "gia", "giá", "dat truoc"])
        # bản bỏ đi vẫn được khớp nhờ cụm có dấu
        self.assertEqual(tc.classify("khau phan bao nhieu", {"Combo": ["khẩu phần"]}, [])[0], {"Combo"})


class ClassifyDefaultDictTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tc.load_words_file(tc.DEFAULT_WORDS)

    def run_(self, text, ignored=()):
        return tc.classify(text, self.d, set(ignored))

    def test_booking_with_baby_chair(self):  # S-08
        self.assertEqual(self.run_("cho mình đặt bàn 6 người tối nay, có ghế em bé không"),
                         ({"Đặt bàn", "Trẻ em"}, []))

    def test_no_diacritics_text(self):  # S-09
        topics, _ = self.run_("dat ban 7h toi nay co mon cay ko")
        self.assertTrue({"Đặt bàn", "Khẩu vị"} <= topics, topics)

    def test_single_words_match_only_exactly(self):  # S-10
        self.assertNotIn("Khẩu vị", self.run_("cây xanh đẹp quá")[0])
        self.assertNotIn("Trẻ em", self.run_("be oi")[0])

    def test_unmatched_message_gives_terms_without_stopwords(self):  # S-11
        topics, terms = self.run_("shop ơi cho hỏi bãi đỗ ô tô")
        self.assertEqual(topics, set())
        self.assertIn("bãi đỗ", terms)
        self.assertIn("ô tô", terms)
        for stop in ("shop", "ơi", "cho", "hỏi"):
            self.assertFalse(any(stop in t.split() for t in terms), (stop, terms))

    def test_empty_and_emoji_only(self):  # S-68
        for text in ("", "👍", "   ", None):
            self.assertEqual(self.run_(text), (set(), []))
        has_words, _, _ = tc.compile_dictionary(self.d).classify("👍👍", set())
        self.assertFalse(has_words)

    def test_teen_code_forms(self):  # S-68
        self.assertIn("Phàn nàn", self.run_("mon nay ko ngon")[0])
        self.assertIn("Thanh toán", self.run_("ck truoc dc ko shop")[0])

    def test_longest_phrase_wins(self):
        self.assertEqual(self.run_("ghế em bé")[0], {"Trẻ em"})
        self.assertEqual(self.run_("món này không ngon")[0], {"Phàn nàn"})
        self.assertEqual(self.run_("ngon quá")[0], {"Khen"})

    def test_ignore_section_consumes_words_but_never_counts(self):
        self.assertEqual(self.run_("thank you"), (set(), []))
        self.assertEqual(self.run_("thank you bãi đỗ"), (set(), ["bãi đỗ"]))
        self.assertEqual(self.run_("xin chào shop ơi"), (set(), []))

    def test_ignored_terms_removed(self):
        self.assertEqual(self.run_("bãi đỗ", ignored={"bãi đỗ"}), (set(), []))
        # tập bỏ qua lưu dạng cũ (hòa) vẫn khớp từ đã chuẩn hoá (hoà)
        self.assertEqual(self.run_("hòa bình", ignored={"hòa bình"}), (set(), []))

    def test_phone_numbers_never_terms(self):  # S-13
        for text in ("gọi em 0912 345 678 nhé", "+84 912.345.678", "0912345678", "đơn 123456789 giá 350000",
                     "350k nhé"):
            _, terms = self.run_(text)
            self.assertFalse(any(any(c.isdigit() for c in t) for t in terms), (text, terms))

    def test_email_never_terms(self):  # S-13
        for text in ("mail lan.nguyen@example.com nhé", "gửi qua lan.nguyen@gmail.com giúp em", "lan@x.vn"):
            _, terms = self.run_(text)
            joined = " ".join(terms)
            for bad in ("example", "gmail", "lan.nguyen", "lan", "nguyen", "com"):
                self.assertNotIn(bad, joined, (text, terms))

    def test_names_after_trigger_never_terms(self):  # S-14
        _, terms = self.run_("em tên Lan Anh hỏi bãi đỗ")
        self.assertIn("bãi đỗ", terms)
        self.assertFalse(any("lan" in t or "anh" in t for t in terms), terms)
        _, terms = self.run_("anh Minh Tuấn hỏi bãi đỗ")
        self.assertIn("bãi đỗ", terms)
        self.assertFalse(any("minh" in t or "tuấn" in t for t in terms), terms)

    def test_numbers_dropped_but_words_still_classify(self):  # S-15
        self.assertIn("Đặt bàn", self.run_("đặt bàn 7h 350k")[0])

    def test_bigram_rule(self):
        self.assertEqual(self.run_("bãi đỗ"), (set(), ["bãi đỗ"]))
        self.assertEqual(self.run_("shop ơi ô tô nhé"), (set(), ["ô tô"]))
        self.assertEqual(self.run_("cho hỏi parking nhé"), (set(), ["parking"]))

    def test_at_most_six_terms(self):
        _, terms = self.run_("aa1 xa ba ca da2 xe ga ha ia ka la2 ma2 na pa qa ra sa ta ua va")
        self.assertLessEqual(len(terms), 6)
        self.assertEqual(len(set(terms)), len(terms))


class ClassifyCustomDictTests(unittest.TestCase):
    def test_word_in_matched_phrase_never_starts_another(self):
        d = {"A": ["x y"], "B": ["y z"]}
        self.assertEqual(tc.classify("x y z", d, set()), ({"A"}, []))

    def test_message_can_match_several_topics(self):
        d = {"A": ["xin việc"], "B": ["lương"]}
        self.assertEqual(tc.classify("xin việc lương sao", d, set())[0], {"A", "B"})

    def test_stripped_match_only_in_multiword_phrases(self):
        d = {"A": ["bé"], "B": ["ghế bé"]}
        self.assertEqual(tc.classify("be", d, set())[0], set())
        self.assertEqual(tc.classify("ghe be", d, set())[0], {"B"})
        # chữ có dấu khác chữ trong cụm → không khớp dù bỏ dấu giống nhau
        self.assertEqual(tc.classify("ghé bé", d, set())[0], {"A"})

    def test_dictionary_phrases_normalized_at_compile(self):
        d = {"A": ["Hòa  Bình"]}
        self.assertEqual(tc.classify("hoà bình", d, set())[0], {"A"})
        self.assertEqual(tc.normalize_phrase("  Thúy   Kiều "), "thuý kiều")

    def test_lowercase_name_after_trigger_never_terms(self):
        d = {}
        _, terms = tc.classify("em tên lan anh hỏi bãi đỗ", d, set())
        self.assertIn("bãi đỗ", terms)
        self.assertFalse(any("lan" in t.split() for t in terms), terms)
        for text in ("em là thảo nguyên", "mình là thảo nguyên nhé", "tôi tên ngọc lan", "e thảo nguyên đây",
                     "c thảo nguyên", "a thảo nguyên"):
            _, terms = tc.classify(text, d, set())
            self.assertFalse(any(w in t.split() for t in terms for w in ("thảo", "nguyên", "ngọc", "lan")),
                             (text, terms))

    def test_ten_is_a_stopword(self):
        self.assertEqual(tc.classify("tên", {}, set()), (set(), []))

    def test_greeting_after_trigger_keeps_question_terms(self):
        _, terms = tc.classify("chị ơi cho em hỏi bãi đỗ", {}, set())
        self.assertIn("bãi đỗ", terms)


if __name__ == "__main__":
    unittest.main()
