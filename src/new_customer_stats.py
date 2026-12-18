"""Thống kê khách mới mỗi page: số của Facebook (insights) khi có, nếu không thì app tự đếm.

Tự đếm (D67): khách mới = lần đầu app THẤY một hội thoại (gần đúng, ghi trong hướng dẫn).
- Gieo (`seed_page`): lần đầu, mọi hội thoại đang có (tối đa 40 trang × 25) được đánh dấu "đã thấy" mà không
  tính là khách mới; trước khi gieo, `record_seen` không làm gì (tránh ngày đầu nhảy vọt).
- Nguồn "thấy": mỗi lượt nhắc tin (page_runner → on_seen) + việc hằng ngày đọc bù từ 0 giờ hôm qua (tính cả
  ngoài giờ làm và page đang tắt). Trùng hội thoại → INSERT OR IGNORE, chỉ tính một lần.
- Hội thoại cũ hơn cửa sổ gieo mà quay lại sau → tính là mới ở lần thấy đầu tiên (giới hạn đã biết).

Mỗi ngày: số Facebook ưu tiên hơn số tự đếm. Ngày theo giờ VN, tuần bắt đầu thứ Hai.
Module này chỉ ghi các cột page_runtime: seeded_at, insights_ok.
"""
from datetime import date, datetime, timedelta, timezone

import core

SEED_MAX_PAGES = 40
SEED_SINCE = datetime(2004, 1, 1, tzinfo=timezone.utc)  # "mọi lúc": giới hạn thật là SEED_MAX_PAGES
INSIGHTS_DAYS = 90
WEEKS_SHOWN = 12
MONTHS_SHOWN = 6


def vn_day(dt):
    """Ngày VN 'YYYY-MM-DD' của một datetime có múi giờ."""
    return dt.astimezone(core.VN_TZ).date().isoformat()


def _vn_midnight(day):
    return datetime.combine(day, datetime.min.time(), tzinfo=core.VN_TZ)


def seed_page(store, page_id, fb_page_id, token, now, fetch_ids=core.fetch_conversation_ids):
    """Đánh dấu mọi hội thoại đang có là "đã thấy" (không tính khách mới) rồi ghi seeded_at.

    Lỗi Facebook/mạng (FbError/NetError) được ném lên để việc nền thử lại sau. Trả về số hội thoại đã gieo.
    """
    found = fetch_ids(fb_page_id, token, since_utc=SEED_SINCE, max_pages=SEED_MAX_PAGES)
    ids = [cid for cid, _ in found]
    with store.transaction():
        store.mark_seen(page_id, ids, vn_day(now), seeded=True)
        store.save_runtime(page_id, seeded_at=now.isoformat())
    return len(ids)


def record_seen(store, page_id, conv_ids, now, day=None):
    """Ghi các hội thoại vừa thấy; hội thoại lần đầu thấy → +1 khách mới (tự đếm) cho `day`.

    Chưa gieo (seeded_at trống) → không làm gì, trả về 0. Trả về số khách mới vừa cộng.
    """
    if not conv_ids:
        return 0
    day = day or vn_day(now)
    with store.transaction():  # đọc-cộng-ghi trong một giao dịch: luồng nhắc và luồng việc nền không cộng lệch
        if not store.get_runtime(page_id).get("seeded_at"):
            return 0
        added = store.mark_seen(page_id, conv_ids, day)
        if added:
            current = store.daily_new(page_id, day, day).get((day, "self"), 0)
            store.upsert_daily_new(page_id, day, "self", current + added)
    return added


def _fb_failure(e):
    return {"ok": False, "rate_limited": isinstance(e, core.FbError) and e.is_rate_limit}


def daily_job(store, page, now, fetch_insights=core.fetch_insights_new_conversations,
              fetch_ids=core.fetch_conversation_ids):
    """Việc hằng ngày của một page: đọc bù hội thoại từ 0 giờ hôm qua + lấy số Facebook cho các ngày còn thiếu.

    Trả về {"ok", "rate_limited"}. ok=False (mạng, token, giới hạn) → người gọi thử lại sau, không ghi jobs_day.
    Facebook từ chối riêng phần insights (thiếu quyền, page nhỏ, chỉ số bị bỏ) → insights_ok=0, vẫn ok.
    """
    page_id, fb_id, token = page["id"], page["fb_page_id"], page["token"]
    today = date.fromisoformat(vn_day(now))
    yesterday = today - timedelta(days=1)

    # 1) Đọc bù: hội thoại cập nhật từ 0 giờ hôm qua, ngày = ngày VN của lần cập nhật.
    try:
        found = fetch_ids(fb_id, token, since_utc=_vn_midnight(yesterday))
    except (core.FbError, core.NetError) as e:
        return _fb_failure(e)
    by_day = {}
    for cid, updated in found:
        by_day.setdefault(vn_day(updated), []).append(cid)
    for day, ids in sorted(by_day.items()):
        record_seen(store, page_id, ids, now, day=day)

    # 2) Số Facebook cho các ngày đã trọn trong 90 ngày qua mà chưa có.
    first = today - timedelta(days=INSIGHTS_DAYS)
    have = store.daily_new(page_id, first.isoformat(), yesterday.isoformat())
    missing = [d for d in _days(first, yesterday) if (d, "api") not in have]
    if missing:
        try:
            values = fetch_insights(fb_id, token, missing[0], missing[-1])
        except core.NetError as e:
            return _fb_failure(e)
        except core.FbError as e:
            if e.is_rate_limit:
                return _fb_failure(e)
            store.save_runtime(page_id, insights_ok=0)
            return {"ok": True, "rate_limited": False}
        wanted = set(missing)
        with store.transaction():
            for day, value in values.items():
                if day in wanted:
                    store.upsert_daily_new(page_id, day, "api", value)
            store.save_runtime(page_id, insights_ok=1 if values else 0)
    return {"ok": True, "rate_limited": False}


def _days(first, last):
    out, d = [], first
    while d <= last:
        out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _month_start(d, back=0):
    y, m = d.year, d.month - back
    while m < 1:
        y, m = y - 1, m + 12
    return date(y, m, 1)


def summary(store, page_id, today):
    """Số liệu cho GET /api/pages/{id}/stats.

    this_week (thứ Hai → hôm nay), this_month, avg_4w (4 tuần ĐÃ TRỌN trước tuần này), avg_3m (3 tháng đã trọn),
    weeks (12 tuần, cũ → mới, có tuần này), months (6 tháng, có tháng này).
    Mỗi ngày: số Facebook nếu có, không thì số tự đếm, không có gì = 0.
    source: xét 90 ngày đã trọn gần nhất (đúng cửa sổ việc hằng ngày lấy số Facebook) – mọi ngày có số Facebook
    → "api", không ngày nào → "self", còn lại "mixed".
    """
    t = date.fromisoformat(today)
    week = t - timedelta(days=t.weekday())
    first_week = week - timedelta(weeks=WEEKS_SHOWN - 1)
    first_month = _month_start(t, MONTHS_SHOWN - 1)
    first = min(first_week, first_month, t - timedelta(days=INSIGHTS_DAYS))
    raw = store.daily_new(page_id, first.isoformat(), today)

    def value(d):
        key = d.isoformat()
        if (key, "api") in raw:
            return raw[(key, "api")]
        return raw.get((key, "self"), 0)

    def total(a, b):  # a..b tính cả hai đầu
        n, d = 0, a
        while d <= b:
            n += value(d)
            d += timedelta(days=1)
        return n

    weeks = []
    for i in range(WEEKS_SHOWN):
        start = first_week + timedelta(weeks=i)
        weeks.append({"start": start.isoformat(), "value": total(start, min(start + timedelta(days=6), t))})
    months = []
    for back in range(MONTHS_SHOWN - 1, -1, -1):
        start = _month_start(t, back)
        end = min(_month_start(t, back - 1) - timedelta(days=1), t) if back else t
        months.append({"start": start.isoformat(), "value": total(start, end)})

    avg_4w = total(week - timedelta(weeks=4), week - timedelta(days=1)) / 4
    this_month = _month_start(t)
    avg_3m = total(_month_start(t, 3), this_month - timedelta(days=1)) / 3

    window = _days(t - timedelta(days=INSIGHTS_DAYS), t - timedelta(days=1))
    api_days = sum(1 for d in window if (d, "api") in raw)
    source = "api" if api_days == len(window) else ("self" if api_days == 0 else "mixed")

    return {
        "this_week": total(week, t),
        "this_month": total(this_month, t),
        "avg_4w": round(avg_4w, 1),
        "avg_3m": round(avg_3m, 1),
        "source": source,
        "weeks": weeks,
        "months": months,
    }
