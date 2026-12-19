"""Phân loại tin khách theo bộ từ khoá ("Khách hay hỏi gì") – chạy ngay trên máy, không dùng AI, không gửi đi đâu.

Quy tắc (contract "Topic classification rules"):
- Chuẩn hoá: NFC, chữ thường, đưa dấu thanh về một kiểu (hòa/hoà → hoà), gộp chữ lặp ≥ 3 lần (ngonnnn → ngon),
  bỏ cả cụm có "@" (email), tách chữ bằng \\w+, bỏ mọi chữ có chứa số (SĐT, giá, mã đơn, giờ).
- So khớp từ trái sang phải, cụm dài nhất thắng, mỗi chữ chỉ thuộc một cụm (cách làm của ScreenerSSI news_sentiment).
  Chữ của khách CÓ dấu chỉ khớp đúng chữ có dấu; chữ KHÔNG dấu khớp thêm dạng bỏ dấu, nhưng chỉ trong cụm ≥ 2 chữ.
- Nhóm "_bỏ qua" nuốt chữ (không thành từ chưa phân loại) nhưng không bao giờ được đếm.
- Tin không khớp nhóm nào → trả về các TỪ (1–2 chữ) chưa phân loại; không bao giờ trả về câu, số, email hay
  1–2 chữ ngay sau "tên/là/anh/chị/em/mình/tôi/e/a/c" (hoa hay thường đều bỏ – có thể là tên người).
"""
import os
import re
import sys
import unicodedata

IGNORE_TOPIC = "_bỏ qua"
MAX_TERMS = 6

# Kiểu đặt dấu cũ → kiểu mới, áp dụng sau NFC + chữ thường.
TONE_CANON = {
    "òa": "oà", "óa": "oá", "ỏa": "oả", "õa": "oã", "ọa": "oạ",
    "òe": "oè", "óe": "oé", "ỏe": "oẻ", "õe": "oẽ", "ọe": "oẹ",
    "ùy": "uỳ", "úy": "uý", "ủy": "uỷ", "ũy": "uỹ", "ụy": "uỵ",
}

STOPWORDS = frozenset((
    "shop sốp ơi ạ à a ad admin ạh dạ da vâng ok oke okay ừ uh hi hello alo chào xin page bên cho hỏi hoi mình "
    "minh em anh chị chi bạn ban có co không khong ko k là la thì thi với voi nhé nhe nha nhá vậy vay thế the và "
    "va hay hoặc của cua này nay đó do kia nào nao gì gi sao được duoc dc đc đi di rồi roi luôn luon nữa nua cũng "
    "cung đang dang sẽ se đã bị bi ra vào vao lên len xuống ở o tại khi nếu neu mà ma thôi thoi ơ hả nhỉ chứ còn "
    "cái cai các cac những nhung một mot mấy may ai giúp giup bao nhiêu nhieu muốn muon biết biet tên"
).split())

# Sau các chữ này thường là tên người: bỏ 1–2 chữ kế tiếp dù viết hoa hay thường (xem _name_skips).
NAME_TRIGGERS = frozenset(("tên", "là", "anh", "chị", "em", "mình", "tôi", "e", "a", "c"))

DEFAULT_WORDS = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))),
                             "topic_words_fnb.txt")

_REPEAT_RE = re.compile(r"(\w)\1{2,}")
_WORD_RE = re.compile(r"\w+")
_DIGIT_RE = re.compile(r"\d")


def _canon(word):
    for old, new in TONE_CANON.items():
        if old in word:
            word = word.replace(old, new)
    return word


def _tokens(text):
    """[(chữ đã chuẩn hoá, chữ gốc giữ hoa/thường)] – chữ gốc chỉ dùng cho quy tắc bỏ tên, không lưu ở đâu."""
    if not isinstance(text, str):
        return []
    out = []
    for chunk in unicodedata.normalize("NFC", text).split():
        if "@" in chunk:
            continue  # email hoặc @nhắc tên: bỏ cả cụm
        for orig in _WORD_RE.findall(chunk):
            norm = _REPEAT_RE.sub(r"\1", _canon(orig.lower()))
            norm = "".join(_WORD_RE.findall(unicodedata.normalize("NFC", norm)))
            if norm and not _DIGIT_RE.search(norm):
                out.append((norm, orig))
    return out


def normalize_words(text):
    """Các chữ đã chuẩn hoá của một câu (không còn số, email, dấu câu)."""
    return [w for w, _ in _tokens(text)]


def normalize_phrase(text):
    """Một cụm từ khoá/từ bỏ qua ở dạng chuẩn ("Hòa  Bình" → "hoà bình"); rỗng nếu không còn chữ nào."""
    return " ".join(normalize_words(text))


def has_diacritics(word):
    return "đ" in word.lower() or any(unicodedata.combining(c) for c in unicodedata.normalize("NFD", word))


def strip_diacritics(word):
    s = "".join(c for c in unicodedata.normalize("NFD", word) if not unicodedata.combining(c))
    return unicodedata.normalize("NFC", s.replace("đ", "d").replace("Đ", "D"))


def covering_phrase(phrase, phrases):
    """Cụm có dấu trong `phrases` đã tự khớp cách gõ không dấu `phrase`, hoặc None.

    Chỉ áp dụng cho `phrase` ≥ 2 chữ, hoàn toàn không dấu (cùng quy tắc so khớp ở _Matcher._topics_at): khi đó
    "khau phan" thừa vì "khẩu phần" đã khớp cả khách gõ không dấu. Cụm 1 chữ không bao giờ thừa ("gia" ≠ "giá").
    """
    words = phrase.split()
    if len(words) < 2 or any(has_diacritics(w) for w in words):
        return None
    for other in phrases:
        if other != phrase and [strip_diacritics(w) for w in other.split()] == words:
            return other
    return None


def without_unaccented_twins(phrases):
    """Bỏ các cụm không dấu đã có bản có dấu cùng nhóm (giữ thứ tự) – dùng khi hiển thị và xuất file."""
    return [p for p in phrases if not covering_phrase(p, phrases)]


def load_words_file(path):
    """Đọc file từ khoá: {tên nhóm: [cụm từ đã chuẩn hoá]} theo thứ tự trong file, gồm cả "_bỏ qua".

    Dòng "#" là ghi chú; dòng trước nhóm đầu tiên bị bỏ qua; cụm trùng trong cùng nhóm chỉ giữ một.
    """
    out = {}
    current = None
    with open(path, encoding="utf-8-sig") as f:
        for raw in f:
            line = unicodedata.normalize("NFC", raw).strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("[") and line.endswith("]"):
                name = line[1:-1].strip()
                current = out.setdefault(name, []) if name else None
                continue
            phrase = normalize_phrase(line)
            if current is not None and phrase and phrase not in current:
                current.append(phrase)
    return out


class _Matcher:
    """Bảng cụm từ đã dựng sẵn từ một từ điển {nhóm: [cụm]} để phân loại nhiều tin liên tiếp."""

    def __init__(self, dictionary):
        self.exact = {}      # tuple(chữ) → {nhóm}
        self.stripped = {}   # tuple(chữ bỏ dấu) → {tuple(chữ)} (chỉ cụm ≥ 2 chữ)
        self.longest = 0
        for topic, phrases in (dictionary or {}).items():
            topic = unicodedata.normalize("NFC", str(topic)).strip()
            for phrase in phrases or []:
                key = tuple(normalize_words(phrase))
                if not key:
                    continue
                self.exact.setdefault(key, set()).add(topic)
                if len(key) >= 2:
                    self.stripped.setdefault(tuple(strip_diacritics(w) for w in key), set()).add(key)
                self.longest = max(self.longest, len(key))

    def _topics_at(self, words):
        """Các nhóm của những cụm khớp đúng `words` (tuple), rỗng nếu không cụm nào khớp."""
        found = set(self.exact.get(words, ()))
        if len(words) >= 2:
            for phrase in self.stripped.get(tuple(strip_diacritics(w) for w in words), ()):
                if all(m == p or (not has_diacritics(m) and strip_diacritics(p) == m) for m, p in zip(words, phrase)):
                    found |= self.exact[phrase]
        return found

    def classify(self, text, ignored):
        """(có chữ nào không, {nhóm}, [từ chưa phân loại])."""
        toks = _tokens(text)
        words = [w for w, _ in toks]
        consumed = [False] * len(words)
        topics = set()
        at = 0
        while at < len(words):
            for size in range(min(self.longest, len(words) - at), 0, -1):
                found = self._topics_at(tuple(words[at:at + size]))
                if found:
                    topics |= found
                    consumed[at:at + size] = [True] * size
                    at += size
                    break
            else:
                at += 1
        topics.discard(IGNORE_TOPIC)
        if not words or topics:
            return bool(words), topics, []
        return True, topics, _terms(toks, consumed, ignored)


def _name_skips(words, consumed):
    """Chữ có thể là tên người: tối đa 2 chữ ngay sau một chữ gợi tên (NAME_TRIGGERS), không phân biệt hoa/thường.

    Dừng ở chữ thuộc cụm từ khoá, chữ gợi tên khác ("em là Thảo": "là" tự lo phần sau) hoặc stopword CÓ dấu
    ("chị ơi cho em hỏi bãi đỗ": "ơi"/"hỏi" không thể là tên nên "bãi đỗ" vẫn được giữ). Stopword không dấu vẫn
    có thể là tên gõ không dấu ("anh Minh Tuấn": "minh" là tên) nên không dừng. Chữ đã coi là tên thì không gợi
    tên tiếp. Quy tắc đoán, không chắc bắt hết mọi tên.
    """
    n = len(words)
    skip = [False] * n
    for i, word in enumerate(words):
        if skip[i] or consumed[i] or word not in NAME_TRIGGERS:
            continue
        for j in (i + 1, i + 2):
            if j >= n or consumed[j] or words[j] in NAME_TRIGGERS or (
                    words[j] in STOPWORDS and has_diacritics(words[j])):
                break
            skip[j] = True
    return skip


def _terms(toks, consumed, ignored):
    """Từ chưa phân loại: cặp chữ liền nhau, hoặc chữ lẻ không có chữ giữ lại bên cạnh. Tối đa MAX_TERMS."""
    n = len(toks)
    name_skip = _name_skips([w for w, _ in toks], consumed)
    kept = [not consumed[i] and not name_skip[i] and toks[i][0] not in STOPWORDS for i in range(n)]
    ignored_norm = {normalize_phrase(x) for x in (ignored or ())}
    out = []
    for i in range(n):
        if not kept[i]:
            continue
        left = i > 0 and kept[i - 1]
        right = i + 1 < n and kept[i + 1]
        if right:
            out.append(f"{toks[i][0]} {toks[i + 1][0]}")
        elif not left:
            out.append(toks[i][0])
    terms = []
    for term in dict.fromkeys(out):
        if term not in ignored_norm:
            terms.append(term)
            if len(terms) == MAX_TERMS:
                break
    return terms


def compile_dictionary(dictionary):
    """Dựng sẵn bảng so khớp cho nhiều tin liên tiếp; `.classify(text, ignored)` → (có chữ, {nhóm}, [từ])."""
    return _Matcher(dictionary)


def classify(text, dictionary, ignored):
    """(nhóm khớp, từ chưa phân loại). Tin rỗng/chỉ có biểu tượng → (set(), []) và người gọi không đếm tin đó."""
    _, topics, terms = _Matcher(dictionary).classify(text, ignored)
    return topics, terms
