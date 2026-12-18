"""Việc chạy hằng ngày của "Khách hay hỏi gì": đọc tin khách các ngày đã trọn, phân loại trong bộ nhớ, chỉ lưu số đếm.

Quyền riêng tư (D70): nội dung tin chỉ nằm trong bộ nhớ trong lúc phân loại, không bao giờ ghi vào CSDL, nhật ký
hay báo cáo. Chỉ lưu: số hội thoại theo nhóm theo ngày (D71) và các từ 1–2 chữ chưa phân loại.
Mạng: chỉ gọi Facebook qua `fetch` (mặc định core.fetch_customer_messages); báo cáo Zalo do người gọi truyền `send`.
"""
import csv
import io
import unicodedata
from datetime import date, datetime, timedelta, timezone

import core
import topic_classifier
from topic_classifier import DEFAULT_WORDS, IGNORE_TOPIC

TOTAL, OTHER = "_tong", "_khac"
NOTE_NO_CONTENT = "Facebook không cho đọc nội dung tin của page này"
NO_CONTENT_CODE = 10
TOP_N = 5
WEEKS, MONTHS = 8, 6
MAX_TOPIC_LEN = 60
CSV_KEYWORDS_HEADER = ("nhom", "tu_khoa")
CSV_UNCLASSIFIED_HEADER = ("tu", "so_lan", "lan_cuoi", "nhom")
_TOPIC_COLS = ("nhom", "topic")
_PHRASE_COLS = ("tu_khoa", "phrase", "tu")


# ------------------------------------------------------------------ từ điển

def seed_default_dictionary(store, path=DEFAULT_WORDS):
    """Nạp bộ từ khoá mặc định CHỈ khi từ điển đang trống (người dùng đã sửa thì không đụng). Trả về số cụm đã thêm."""
    if store.topic_dictionary():
        return 0
    words = topic_classifier.load_words_file(path)
    added = 0
    with store.transaction():
        for topic, phrases in words.items():
            for phrase in phrases:
                added += bool(store.add_keyword(topic, phrase))
    return added


# ------------------------------------------------------------------ thu thập + phân loại

def _vn_midnight(now):
    return now.astimezone(core.VN_TZ).replace(hour=0, minute=0, second=0, microsecond=0)


def _parse_cursor(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None  # mốc hỏng: coi như chưa có, đọc lại hôm qua
    return dt if dt.tzinfo else dt.replace(tzinfo=core.VN_TZ)


def collect_and_classify(store, page, now, fetch=core.fetch_customer_messages):
    """Đọc tin khách của các ngày VN đã trọn trong [collect_cursor, hôm nay 00:00) và cộng số đếm.

    Đọc từng ngày một (mỗi lần gọi Facebook chỉ một ngày VN, cũ → mới), mỗi ngày xong là ghi số + dời mốc sang
    0 giờ ngày sau. Facebook trả hội thoại mới trước nên khi chạm giới hạn trang, phần bị thiếu là tin cũ nhất CỦA
    NGÀY ĐÓ; đọc lại cũng không hơn → giữ số đã đọc, ghi nhật ký, sang ngày sau (không bao giờ nhảy qua ngày cũ
    hơn, không đếm trùng).

    Trả về {"ok": True, "conversations": n} | {"ok": False} | {"ok": False, "rate_limited": True}
    | {"ok": False, "reason": "no_content_permission"}. Lỗi → mốc ở ngày lỗi, các ngày trước đó đã ghi giữ nguyên.
    """
    page_id = page["id"]
    today = _vn_midnight(now)
    cursor = _parse_cursor(store.get_runtime(page_id).get("collect_cursor")) or today - timedelta(days=1)
    matcher = ignored = None  # đọc từ điển một lần, chỉ khi có ngày cần đọc
    conversations = set()
    while cursor < today:
        day_end = min(_vn_midnight(cursor) + timedelta(days=1), today)
        try:
            messages, truncated = fetch(page["fb_page_id"], page["token"],
                                        cursor.astimezone(timezone.utc), day_end.astimezone(timezone.utc))
        except core.FbError as e:
            if e.code == NO_CONTENT_CODE:
                store.save_runtime(page_id, topics_note=NOTE_NO_CONTENT)
                return {"ok": False, "reason": "no_content_permission"}
            if e.is_rate_limit:
                return {"ok": False, "rate_limited": True}
            return {"ok": False}
        except core.NetError:
            return {"ok": False}
        if matcher is None:
            matcher = topic_classifier.compile_dictionary(store.topic_dictionary())
            ignored = store.ignored_terms()
        conversations |= _count_window(store, page_id, messages, matcher, ignored, day_end)
        if truncated:
            store.add_log("warn", f"Đọc chưa hết tin của page {page.get('name', '')} ngày "
                                  f"{cursor.astimezone(core.VN_TZ):%d/%m}", page_id)
        cursor = day_end
    return {"ok": True, "conversations": len(conversations)}


def _count_window(store, page_id, messages, matcher, ignored, new_cursor):
    """Phân loại tin của một khoảng đọc, ghi số đếm + mốc mới trong MỘT giao dịch. Trả về tập hội thoại có chữ."""
    groups = {}  # (conv_id, ngày VN) → {"topics": set, "terms": dict có thứ tự}
    for m in messages:
        has_words, topics, terms = matcher.classify(m.get("text") or "", ignored)
        if not has_words:
            continue  # tin rỗng / chỉ biểu tượng: không tính
        day = m["created"].astimezone(core.VN_TZ).date().isoformat()
        g = groups.setdefault((m["conv_id"], day), {"topics": set(), "terms": {}})
        g["topics"] |= topics
        g["terms"].update(dict.fromkeys(terms))

    counts, day_terms = {}, {}
    for (_, day), g in groups.items():
        c = counts.setdefault(day, {})
        for topic in g["topics"] | {TOTAL}:
            c[topic] = c.get(topic, 0) + 1
        if not g["topics"]:
            c[OTHER] = c.get(OTHER, 0) + 1
        day_terms.setdefault(day, []).extend(g["terms"])

    with store.transaction():
        for day, c in counts.items():
            store.add_topic_counts(page_id, day, c)
        for day, terms in day_terms.items():
            if terms:
                store.bump_unclassified(page_id, terms, day)
        store.save_runtime(page_id, collect_cursor=new_cursor.isoformat(), topics_note="")
    return {conv for conv, _ in groups}


# ------------------------------------------------------------------ tổng hợp

def _monday(day):
    return day - timedelta(days=day.weekday())


def _add_months(first, n):
    k = first.year * 12 + first.month - 1 + n
    return date(k // 12, k % 12 + 1, 1)


def _aggregate(store, page_id, start, end):
    """Cộng số đếm các ngày start..end (date, tính cả hai đầu): ({nhóm thật: số}, tổng, chưa phân loại)."""
    topics, total, other = {}, 0, 0
    for day_counts in store.topic_counts(page_id, start.isoformat(), end.isoformat()).values():
        for topic, n in day_counts.items():
            if topic == TOTAL:
                total += n
            elif topic == OTHER:
                other += n
            elif not topic.startswith("_"):
                topics[topic] = topics.get(topic, 0) + n
    return topics, total, other


def _ranked(topics):
    return sorted(topics.items(), key=lambda kv: (-kv[1], kv[0]))


def topics_summary(store, page_id, kind, today):
    """8 tuần (kind="week") hoặc 6 tháng (kind="month") gần nhất, cũ → mới, kèm ghi chú của page."""
    day = date.fromisoformat(today)
    if kind == "week":
        starts = [_monday(day) - timedelta(weeks=k) for k in range(WEEKS - 1, -1, -1)]
        ends = [s + timedelta(days=6) for s in starts]
    elif kind == "month":
        first = day.replace(day=1)
        starts = [_add_months(first, -k) for k in range(MONTHS - 1, -1, -1)]
        ends = [_add_months(s, 1) - timedelta(days=1) for s in starts]
    else:
        raise ValueError("kind phải là week hoặc month")
    periods = []
    for start, end in zip(starts, ends):
        topics, total, other = _aggregate(store, page_id, start, end)
        periods.append({"start": start.isoformat(), "total": total, "khac": other,
                        "topics": [{"topic": t, "count": n} for t, n in _ranked(topics)]})
    return {"periods": periods, "note": store.get_runtime(page_id).get("topics_note") or ""}


# ------------------------------------------------------------------ báo cáo tuần qua Zalo

def weekly_report_text(store, page, week):
    """Tin báo cáo tuần (thứ Hai `week` → Chủ nhật): 5 nhóm nhiều nhất + số khách chưa phân loại."""
    start = date.fromisoformat(week)
    end = start + timedelta(days=6)
    head = f"📊 {page['name']} | Tuần {start:%d/%m}–{end:%d/%m}"
    topics, total, other = _aggregate(store, page["id"], start, end)
    if not total:
        return f"{head}\nTuần này chưa có tin khách"
    lines = [head] + [f"🔹 {t}: {n} khách hỏi" for t, n in _ranked(topics)[:TOP_N]]
    lines.append(f"🔸 Chưa phân loại: {other} / {total} khách")
    return "\n".join(lines)


def send_weekly_if_due(store, page, now, send):
    """Gửi báo cáo của tuần trước (một lần/tuần, bù khi máy tắt hôm thứ Hai). True khi vừa gửi.

    `send(cfg, text)` có dạng core.zalo_send_all; chỉ đánh dấu đã gửi khi ít nhất một nơi nhận thành công.
    """
    week = (_monday(now.astimezone(core.VN_TZ).date()) - timedelta(weeks=1)).isoformat()
    if store.report_sent(page["id"], week):
        return False
    recipients = store.page_recipients(page["id"])
    zalo_token = store.get_settings().get("zalo_token", "")
    if not recipients or not zalo_token.strip():
        return False
    cfg = {"zalo_token": zalo_token,
           "zalo_chat_ids": ",".join(r["chat_id"] for r in recipients),
           "zalo_labels": {r["chat_id"]: r["label"] for r in recipients}}
    text = weekly_report_text(store, page, week)
    try:
        errors = send(cfg, text) or []
    except (core.ZaloError, core.NetError, OSError):
        errors = None
    if errors is None or len(errors) >= len(recipients):
        store.add_log("warn", f"Chưa gửi được báo cáo tuần của page {page.get('name', '')}, sẽ thử lại", page["id"])
        return False
    store.mark_report_sent(page["id"], week)
    return True


# ------------------------------------------------------------------ CSV cho Excel

def export_csv(store, what, page_id=None):
    """CSV UTF-8 có BOM (Excel mở đúng tiếng Việt). what = "keywords" | "unclassified"."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    if what == "keywords":
        w.writerow(CSV_KEYWORDS_HEADER)
        for topic, phrases in store.topic_dictionary().items():
            for phrase in phrases:
                w.writerow((topic, phrase))
    elif what == "unclassified":
        w.writerow(CSV_UNCLASSIFIED_HEADER)
        for u in store.unclassified(page_id, limit=100_000):
            w.writerow((u["term"], u["count"], u["last_day"], ""))
    else:
        raise ValueError("what phải là keywords hoặc unclassified")
    return buf.getvalue().encode("utf-8-sig")


def _decode(data):
    if isinstance(data, str):
        return data
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1258", errors="replace")  # Excel lưu "CSV (Comma delimited)" trên máy tiếng Việt


def _col(header, names):
    return next((header.index(n) for n in names if n in header), None)


def _topic_error(topic):
    if not topic:
        return "thiếu tên nhóm"
    if len(topic) > MAX_TOPIC_LEN:
        return "tên nhóm quá dài"
    if topic.startswith("_") and topic != IGNORE_TOPIC:
        return "tên nhóm không dùng được"
    return None


def import_csv(store, data):
    """Nhập file từ khoá (nhom,tu_khoa) hoặc file từ chưa phân loại đã điền cột nhom (tu,so_lan,lan_cuoi,nhom).

    Dấu phân cách "," hoặc ";" (theo dòng tiêu đề); bỏ BOM, dòng trống; cụm đã có → skipped; lỗi ghi theo số dòng.
    Mỗi cụm được thêm cũng bị xoá khỏi danh sách từ chưa phân loại.
    """
    lines = _decode(data).splitlines()
    head_at = next((i for i, line in enumerate(lines) if line.strip()), None)
    result = {"added": 0, "skipped": 0, "errors": []}
    if head_at is None:
        result["errors"].append("Dòng 1: không nhận ra cột")
        return result
    head_line = lines[head_at]
    sep = ";" if head_line.count(";") > head_line.count(",") else ","
    header = [unicodedata.normalize("NFC", h).strip().lower() for h in next(csv.reader([head_line], delimiter=sep))]
    ti, pi = _col(header, _TOPIC_COLS), _col(header, _PHRASE_COLS)
    if ti is None or pi is None:
        result["errors"].append(f"Dòng {head_at + 1}: không nhận ra cột")
        return result
    unclassified_file = header[pi] == "tu"
    with store.transaction():
        for n, row in enumerate(csv.reader(lines[head_at + 1:], delimiter=sep), start=head_at + 2):
            cells = [unicodedata.normalize("NFC", c).strip() for c in row]
            if not any(cells):
                continue
            topic = cells[ti] if ti < len(cells) else ""
            raw_phrase = cells[pi] if pi < len(cells) else ""
            if not topic and unclassified_file:
                continue  # từ chưa được xếp nhóm: để nguyên
            problem = _topic_error(topic)
            phrase = topic_classifier.normalize_phrase(raw_phrase)
            if not problem and not raw_phrase:
                problem = "thiếu từ khoá"
            elif not problem and not phrase:
                problem = "từ khoá không hợp lệ (chỉ có số hoặc ký hiệu)"
            if problem:
                result["errors"].append(f"Dòng {n}: {problem}")
                continue
            if store.add_keyword(topic, phrase):
                result["added"] += 1
            else:
                result["skipped"] += 1
            store.drop_unclassified(phrase)
    return result
