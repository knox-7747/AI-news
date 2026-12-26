from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import calendar
import html
import json
import os
import re
import sys
import time
import unicodedata
from urllib.parse import urlsplit, urlunsplit
import feedparser
import requests

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

VN_TZ = timezone(timedelta(hours=7))
STATE_FILE = "seen.json"
HEARTBEAT_FILE = "heartbeat.txt"
MAX_AGE_HOURS = 6
MAX_SEND_PER_RUN = 5
MAX_NO_DATE_PER_RUN = 3
PRUNE_DAYS = 60
TITLE_DEDUP_HOURS = 48
ERROR_ALERT_THRESHOLD = 12
IDLE_NOTIFY_SECONDS = 6 * 3600 - 300  # ~6 tiếng (trừ 5 phút để không bị trễ sang chu kỳ kế tiếp)
REQUEST_TIMEOUT = 15

GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
}

SOURCES = [
    ("VnExpress", "https://vnexpress.net/rss/giao-duc.rss"),
    ("Tuổi Trẻ", "https://tuoitre.vn/rss/giao-duc.rss"),
    ("Thanh Niên", "https://thanhnien.vn/rss/giao-duc.rss"),
    ("VietNamNet", "https://vietnamnet.vn/rss/giao-duc.rss"),
    ("Dân Trí", "https://dantri.com.vn/rss/giao-duc.rss"),
    ("Tiền Phong", "https://tienphong.vn/rss/giao-duc.rss"),
    ("Giáo Dục & Thời Đại", "https://giaoducthoidai.vn/rss/giao-duc.rss"),
    # RSS trực tiếp của các trường ĐH
    ("ĐH Công nghệ ĐHQG-HN", "https://uet.vnu.edu.vn/feed/"),
    ("ĐH Ngoại ngữ ĐHQG-HN", "https://ulis.vnu.edu.vn/feed/"),
    ("ĐH Kinh tế Quốc dân", "https://neu.edu.vn/feed/"),
    ("Học viện BCVT (PTIT)", "https://ptit.edu.vn/feed/"),
    # Google News RSS (trong 24h) phủ toàn khối ĐHQG & các ĐH top
    ("ĐHQG Hà Nội (Toàn khối)", "https://news.google.com/rss/search?q=(site:vnu.edu.vn+OR+site:khaothi.vnu.edu.vn+OR+site:iqa.vnu.edu.vn+OR+site:ussh.vnu.edu.vn+OR+site:hus.vnu.edu.vn+OR+site:ueb.vnu.edu.vn+OR+site:ump.vnu.edu.vn+OR+site:education.vnu.edu.vn+OR+site:ul.vnu.edu.vn)+when:1d&hl=vi&gl=VN&ceid=VN:vi"),
    ("ĐHQG TP.HCM (Toàn khối)", "https://news.google.com/rss/search?q=(site:vnuhcm.edu.vn+OR+site:thinangluc.vnuhcm.edu.vn+OR+site:hcmut.edu.vn+OR+site:hcmus.edu.vn+OR+site:hcmussh.edu.vn+OR+site:uel.edu.vn+OR+site:uit.edu.vn+OR+site:hcmiu.edu.vn)+when:1d&hl=vi&gl=VN&ceid=VN:vi"),
    ("Các ĐH Top Việt Nam", "https://news.google.com/rss/search?q=(site:hust.edu.vn+OR+site:tsa.hust.edu.vn+OR+site:ftu.edu.vn+OR+site:ueh.edu.vn+OR+site:hnue.edu.vn+OR+site:hcmue.edu.vn+OR+site:hmu.edu.vn+OR+site:ump.edu.vn+OR+site:hlu.edu.vn+OR+site:ctu.edu.vn+OR+site:tdtu.edu.vn)+when:1d&hl=vi&gl=VN&ceid=VN:vi"),
]

# Các trang web chính thức không có RSS (cần parse nhẹ)
SPECIAL_SOURCES = [
    ("Khảo thí ĐHQG-HN", "https://khaothi.vnu.edu.vn/", "nextjs"),
    ("IQA ĐHQG-HN (HSA)", "https://iqa.vnu.edu.vn/tin-tuc/tin-tuc-hsa", "iqa"),
    ("ĐH KHTN ĐHQG-HCM", "https://hcmus.edu.vn/wp-json/wp/v2/posts?per_page=10", "wpjson"),
]

INCLUDE_KEYWORDS = [
    "de an tuyen sinh", "phuong an tuyen sinh", "quy che tuyen sinh",
    "thong tin tuyen sinh", "chi tieu tuyen sinh", "phuong thuc xet tuyen",
    "to hop xet tuyen", "quy doi diem", "diem san", "nguong dam bao chat luong dau vao",
    "diem chuan dai hoc", "dang ky nguyen vong", "loc ao", "xac nhan nhap hoc",
    "xet tuyen bo sung", "xet tuyen thang", "tuyen sinh dai hoc", "xet tuyen dai hoc",
    "xet hoc ba", "tuyen sinh 2026", "tuyen sinh 2027",
    "ky thi tot nghiep thpt", "thi tot nghiep thpt", "thptqg", "thpt quoc gia",
    "quy che thi tot nghiep", "lich thi tot nghiep", "de thi minh hoa",
    "de tham khao", "cau truc dinh dang de thi", "pho diem tot nghiep",
    "diem liet", "mon thi lua chon", "dang ky du thi tot nghiep", "phuc khao bai thi",
    "danh gia nang luc", "danh gia tu duy", "ky thi rieng", "dgnl", "dgtd",
    "danh gia dau vao dai hoc", "v-act", "vact", "hsa", "tsa", "spt",
    "h-sca", "dgnlcb", "v-sat", "vsat", "danh gia cua bo cong an",
    "ky thi nang khieu", "bai thi ca1", "bai thi ca2", "bai thi ca3", "bai thi ca4",
    "tuyen sinh cong an", "tuyen sinh quan su", "testas",
    "diem uu tien", "cong diem uu tien", "quy doi chung chi",
    # Tuyển sinh lớp 10, đề thi cuối kỳ & Sở GD&ĐT TP.HCM (bổ sung)
    "tuyen sinh lop 10", "tuyen sinh 10", "thi vao lop 10", "vao lop 10",
    "tuyen sinh vao 10", "de thi lop 10", "de thi tuyen sinh 10",
    "de minh hoa lop 10", "de tham khao lop 10", "de thi thu lop 10",
    "diem chuan lop 10", "lop 10 chuyen", "thi chuyen",
    "de thi", "de thi cuoi ky", "thi cuoi ky", "kiem tra cuoi ky",
    "de thi hoc ky", "thi hoc ky", "kiem tra hoc ky",
    "cuoi ky 1", "cuoi ky 2", "hoc ky 1", "hoc ky 2",
    "so gd&dt tp.hcm", "so gd&dt tp hcm", "so gd&dt tphcm",
    "so gd-dt tp.hcm", "so gd-dt tp hcm", "so gd-dt tphcm",
    "so giao duc va dao tao tp.hcm", "so giao duc va dao tao tp hcm", "so giao duc va dao tao tphcm",
    "so giao duc tp.hcm", "so giao duc tp hcm", "so giao duc tphcm",
    "de thi so hcm", "de so hcm", "de thi tphcm", "de thi tp.hcm",
]

EXCLUDE_KEYWORDS = [
    "luyen thi", "on thi cap toc", "trung tam luyen thi",
    "gia su", "tang sach", "mua sach", "bo de luyen", "livestream chua de",
    "giai de chi tiet", "meo lam bai", "khoanh lui", "cam ket dau ra",
    "hoc thu mien phi", "uu dai hoc phi khoa", "pass sach", "pass tai lieu",
    "mam non", "tieu hoc", "lop 1", "lop 6", "tuyen sinh thcs", "sau dai hoc",
    "thac si", "tien si", "cao hoc", "nghien cuu sinh", "van bang 2",
    "lien thong", "vua lam vua hoc", "dao tao tu xa", "trung cap", "so cap nghe",
    "danh gia nang luc ngoai ngu", "khung nang luc ngoai ngu", "vstep",
    "danh gia nang luc can bo", "cong chuc", "vien chuc", "nha thau",
    "ho so nang luc", "chung chi hanh nghe", "nang luc doanh nghiep",
    "nang luc nhan su", "kpi",
    "lo de", "doan de", "du doan de van", "tam linh", "cau may",
    "thi ho", "lam bang gia", "mua ban de", "review truong", "boc phot",
    "drama", "tuyen dung", "tim viec lam",
]
EXCLUDE_ACCENTED_KEYWORDS = ["khóa học", "khóa ôn"]


def _clean_lower(text: str) -> str:
    if not text:
        return ""
    text = html.unescape(text)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text.lower()).strip()


def normalize_text(text: str) -> str:
    """Đưa về chữ thường không dấu tiếng Việt để so khớp từ khóa."""
    text = _clean_lower(text).replace("đ", "d")
    text = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn")


def _compile(keywords: list[str]) -> list[tuple[str, re.Pattern]]:
    return [(kw, re.compile(r"(?<!\w)" + re.escape(kw) + r"(?!\w)")) for kw in keywords]


INCLUDE_PATTERNS = _compile(INCLUDE_KEYWORDS)
EXCLUDE_PATTERNS = _compile(EXCLUDE_KEYWORDS)
EXCLUDE_ACCENTED_PATTERNS = _compile(EXCLUDE_ACCENTED_KEYWORDS)


def match_topic(title: str, description: str) -> bool:
    """Lọc chủ đề bằng từ khóa loại trừ trước, từ khóa bắt buộc sau."""
    raw_lower = _clean_lower(f"{title} {description}")
    if any(pat.search(raw_lower) for _, pat in EXCLUDE_ACCENTED_PATTERNS):
        return False
    norm = normalize_text(raw_lower)
    if any(pat.search(norm) for _, pat in EXCLUDE_PATTERNS):
        return False
    return any(pat.search(norm) for _, pat in INCLUDE_PATTERNS)


def canonicalize_url(url: str) -> str:
    """Chuẩn hóa URL: bỏ query string (?utm_...), fragment (#), và dấu / ở cuối."""
    parts = urlsplit((url or "").strip())
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, "", ""))


def parse_pub_timestamp(entry: dict) -> float | None:
    """Trích xuất thời gian đăng (epoch UTC); hỗ trợ cả định dạng MM/DD/YYYY AM/PM của Tuổi Trẻ."""
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if parsed:
        return float(calendar.timegm(parsed))
    raw = (entry.get("published") or entry.get("updated") or "").replace("\u202f", " ").strip()
    if not raw:
        return None
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=VN_TZ)
        return dt.timestamp()
    except Exception:
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%m/%d/%Y %I:%M:%S %p", "%d/%m/%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(raw, fmt).replace(tzinfo=VN_TZ)
            return dt.timestamp()
        except ValueError:
            continue
    return None


STOPWORDS = {
    "cua", "va", "la", "cho", "ve", "trong", "tai", "voi", "cac", "nhung",
    "mot", "duoc", "bi", "tu", "den", "sau", "khi", "da", "se", "dang",
    "theo", "qua", "tren", "duoi", "nhu", "nay", "do", "de", "ra", "vao",
    "nhieu", "moi", "nam", "thong", "bao", "tin", "chinh", "thuc",
}


def title_tokens(title: str) -> set[str]:
    """Chuẩn hóa tiêu đề thành tập từ khóa có nghĩa để phát hiện tin trùng nội dung giữa các báo."""
    norm = normalize_text(title)
    norm = norm.replace("dai hoc quoc gia", "dhqg").replace("tp.hcm", "tphcm").replace("tp hcm", "tphcm")
    norm = norm.replace("ha noi", "hanoi").replace("gd&dt", "gddt").replace("gd-dt", "gddt")
    words = re.findall(r"[a-z0-9]+", norm)
    return {w for w in words if len(w) >= 2 and w not in STOPWORDS}


def is_duplicate_title(title: str, recent_titles: list[dict]) -> str | None:
    """Trả về tiêu đề đã gửi trước đó nếu độ tương đồng từ khóa đủ cao (trùng sự kiện)."""
    tokens = title_tokens(title)
    if len(tokens) < 4:
        return None
    for prev in recent_titles:
        prev_tokens = set(prev.get("tokens", []))
        if len(prev_tokens) < 4:
            continue
        inter = len(tokens & prev_tokens)
        if inter < 4:
            continue
        jaccard = inter / len(tokens | prev_tokens)
        overlap = inter / min(len(tokens), len(prev_tokens))
        if jaccard >= 0.50 or overlap >= 0.65:
            return prev.get("title", "")
    return None


def load_state(path: str = STATE_FILE) -> tuple[dict, bool]:
    """Đọc seen.json. Trả về (state_dict, is_first_run)."""
    if not os.path.exists(path):
        return {"seen": {}, "feeds": {}, "last_heartbeat": "", "last_idle_notify": 0, "recent_titles": []}, True
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    data.setdefault("seen", {})
    data.setdefault("feeds", {})
    data.setdefault("last_heartbeat", "")
    data.setdefault("last_idle_notify", 0)
    data.setdefault("recent_titles", [])
    return data, False


def save_state(state: dict, path: str = STATE_FILE) -> None:
    now = time.time()
    cutoff = now - PRUNE_DAYS * 86400
    state["seen"] = {u: ts for u, ts in state["seen"].items() if ts >= cutoff}
    title_cutoff = now - TITLE_DEDUP_HOURS * 3600
    state["recent_titles"] = [t for t in state.get("recent_titles", []) if t.get("ts", 0) >= title_cutoff]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def _parse_iqa_entries(html_text: str) -> list[dict]:
    """Trích xuất danh sách bài viết từ trang tin tức của iqa.vnu.edu.vn."""
    today_vn = datetime.now(VN_TZ).strftime("%d/%m/%Y")
    items, seen_href = [], set()
    for href, raw_t in re.findall(r'<a[^>]+href=["\']([^"\']*tin-tuc-hsa/[^"\']+)["\'][^>]*>(.*?)</a>', html_text, re.S | re.I):
        full_url = href if href.startswith("http") else f"https://iqa.vnu.edu.vn{href}"
        if full_url in seen_href:
            continue
        txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(raw_t))).strip()
        if len(txt) < 15:
            continue
        seen_href.add(full_url)
        m_date = re.search(r"(\d{2})[-/](\d{2})[-/](\d{4})", txt)
        pub_str = ""
        if m_date:
            date_dmy = f"{m_date.group(1)}/{m_date.group(2)}/{m_date.group(3)}"
            pub_str = "" if date_dmy == today_vn else f"{date_dmy} 00:00:00"
            txt = txt[:m_date.start()].strip(" -|")
        items.append({"title": txt, "link": full_url, "summary": txt, "published": pub_str})
    return items


def fetch_source_entries(source_name: str, url: str, state: dict, is_first_run: bool, mode: str = "rss") -> list[dict] | None:
    """Lấy danh sách bài từ nguồn RSS, Next.js (__NEXT_DATA__) hoặc trang HTML IQA."""
    feed_meta = state["feeds"].setdefault(url, {"etag": "", "modified": "", "errors": 0, "alerted": False})
    req_headers = dict(HEADERS)
    if not is_first_run and mode == "rss":
        if feed_meta.get("etag"):
            req_headers["If-None-Match"] = feed_meta["etag"]
        if feed_meta.get("modified"):
            req_headers["If-Modified-Since"] = feed_meta["modified"]
    try:
        resp = requests.get(url, headers=req_headers, timeout=REQUEST_TIMEOUT)
        if resp.status_code == 304:
            feed_meta["errors"] = 0
            feed_meta["alerted"] = False
            return None
        resp.raise_for_status()
        feed_meta["errors"] = 0
        feed_meta["alerted"] = False
        if mode == "rss":
            if resp.headers.get("ETag"):
                feed_meta["etag"] = resp.headers["ETag"]
            if resp.headers.get("Last-Modified"):
                feed_meta["modified"] = resp.headers["Last-Modified"]
    except Exception as exc:
        feed_meta["errors"] = feed_meta.get("errors", 0) + 1
        print(f"[LỖI NGUỒN] {source_name} (lần {feed_meta['errors']}): {exc}")
        return None

    if mode == "rss":
        return feedparser.parse(resp.content).entries
    if mode == "iqa":
        return _parse_iqa_entries(resp.text)
    if mode == "wpjson":
        return [
            {
                "title": p.get("title", {}).get("rendered", ""),
                "link": p.get("link", ""),
                "summary": p.get("excerpt", {}).get("rendered", ""),
                "published": p.get("date", ""),
            }
            for p in resp.json()
            if isinstance(p, dict) and p.get("link")
        ]

    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', resp.text, re.S)
    if not m:
        return []
    data = json.loads(m.group(1))
    posts = data.get("props", {}).get("pageProps", {}).get("postData", [])
    base = url.rstrip("/")
    return [
        {
            "title": p.get("title", ""),
            "link": f"{base}/bai-dang/{p['id']}",
            "summary": p.get("description", ""),
            "published": p.get("publishedAt") or p.get("updatedAt") or p.get("createdAt") or "",
        }
        for p in posts
        if p.get("id") and p.get("status", True)
    ]


def fetch_and_filter(state: dict, is_first_run: bool, now_ts: float | None = None) -> tuple[list[dict], dict]:
    """Quét RSS & trang chính thức ĐHQG, lọc từ khóa và chống trùng URL/nội dung/tin cũ."""
    now_ts = now_ts or time.time()
    min_ts = now_ts - MAX_AGE_HOURS * 3600
    seen = state["seen"]
    recent_titles = state["recent_titles"]
    stats = {"read": 0, "matched": 0, "sent": 0, "ai_calls": 0}
    candidates = []
    no_date_count = 0

    all_sources = [(n, u, "rss") for n, u in SOURCES] + SPECIAL_SOURCES
    for source_name, url, mode in all_sources:
        entries = fetch_source_entries(source_name, url, state, is_first_run, mode)
        if entries is None:
            continue
        for entry in entries:
            stats["read"] += 1
            canon = canonicalize_url(entry.get("link", ""))
            if not canon or canon in seen:
                continue

            title = html.unescape(entry.get("title", "")).strip()
            desc = re.sub(r"<[^>]+>", " ", html.unescape(entry.get("summary", entry.get("description", ""))))
            desc = re.sub(r"\s+", " ", desc).strip()
            pub_ts = parse_pub_timestamp(entry)

            # Lần chạy đầu: chỉ lưu vào seen.json, tuyệt đối không gửi
            if is_first_run:
                seen[canon] = now_ts
                continue

            if not match_topic(title, desc):
                seen[canon] = now_ts  # Lưu cả tin bị lọc bỏ để lần sau không xử lý lại
                continue

            stats["matched"] += 1
            if pub_ts is None:
                if no_date_count >= MAX_NO_DATE_PER_RUN:
                    seen[canon] = now_ts
                    continue
                no_date_count += 1
                pub_ts_sort = now_ts
            elif pub_ts < min_ts:
                seen[canon] = now_ts  # Tin cũ hơn 6 giờ: chỉ lưu, không gửi
                continue
            else:
                pub_ts_sort = pub_ts

            dup_of = is_duplicate_title(title, recent_titles)
            if dup_of:
                print(f"[TRÙNG NỘI DUNG] Bỏ qua '{title}' (trùng '{dup_of}')")
                seen[canon] = now_ts
                continue

            candidates.append({
                "source": source_name,
                "title": title,
                "desc": desc[:400],
                "link": canon,
                "pub_ts": pub_ts_sort,
                "has_date": pub_ts is not None,
            })

    # Nếu nhiều hơn 5 tin mới, chỉ lấy 5 tin mới nhất
    candidates.sort(key=lambda x: x["pub_ts"], reverse=True)
    if len(candidates) > MAX_SEND_PER_RUN:
        print(f"[LOG] Có {len(candidates)} tin mới, giới hạn gửi {MAX_SEND_PER_RUN} tin mới nhất.")
        for dropped in candidates[MAX_SEND_PER_RUN:]:
            seen[dropped["link"]] = now_ts
        candidates = candidates[:MAX_SEND_PER_RUN]
    return candidates, stats


def summarize_with_gemini(items: list[dict], api_key: str) -> tuple[list[dict], int]:
    """Gom tất cả tin mới vào 1 lần gọi Gemini Flash-Lite. Lỗi AI vẫn giữ tin (không tóm tắt)."""
    if not items:
        return [], 0
    if not api_key:
        print("[CẢNH BÁO] Thiếu GEMINI_API_KEY, gửi tin không kèm tóm tắt.")
        return [{**it, "summary": ""} for it in items], 0

    payload_items = [
        {"id": idx, "source": it["source"], "title": it["title"], "desc": it["desc"][:300]}
        for idx, it in enumerate(items)
    ]
    prompt = (
        "Bạn là biên tập viên lọc tin Giáo dục tại Việt Nam gồm: Tuyển sinh Đại học, Kỳ thi Tốt nghiệp THPT, ĐGNL/ĐGTD, "
        "Tuyển sinh lớp 10, Đề thi/Kiểm tra cuối kỳ & Thông báo/Đề thi của Sở GD&ĐT TP.HCM.\n"
        "Đánh giá danh sách tin sau và trả về ĐÚNG JSON dạng mảng (array) gồm các object có khóa:\n"
        '- "id": số nguyên đúng theo input\n'
        '- "relevance": số nguyên từ 1 đến 5 (1: không liên quan/tin rác/quảng cáo, 3: liên quan vừa, 5: tin chính thức/quan trọng về tuyển sinh ĐH, THPTQG, ĐGNL, ĐGTD, tuyển sinh lớp 10, đề thi cuối kỳ, đề Sở TP.HCM, điểm chuẩn, quy chế)\n'
        '- "summary": chuỗi tóm tắt tối đa 2 câu tiếng Việt súc tích\n'
        '- "reason": lý do ngắn gọn dưới 15 từ\n'
        f"Dữ liệu tin:\n{json.dumps(payload_items, ensure_ascii=False)}"
    )
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
    }
    headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}

    ai_calls = 0
    for attempt in range(2):  # Thử lại tối đa 1 lần nếu parse JSON lỗi
        try:
            ai_calls += 1
            resp = requests.post(GEMINI_URL, headers=headers, json=body, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()
            raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
            parsed = json.loads(raw_text)
            if not isinstance(parsed, list):
                raise ValueError("JSON trả về không phải danh sách")
            by_id = {int(r["id"]): r for r in parsed if isinstance(r, dict) and "id" in r}
            kept, rejected = [], []
            for idx, it in enumerate(items):
                info = by_id.get(idx)
                if not info or int(info.get("relevance", 0)) >= 3:
                    summary = str(info.get("summary", "")).strip() if info else ""
                    kept.append({**it, "summary": summary})
                else:
                    rejected.append(it)
            return kept, rejected, ai_calls
        except Exception as exc:
            print(f"[CẢNH BÁO] Lỗi Gemini (lần {attempt + 1}): {type(exc).__name__}")
            if attempt == 0:
                continue
    # Nếu AI lỗi cả 2 lần: vẫn trả về tiêu đề + link (không tóm tắt) để không mất tin
    return [{**it, "summary": ""} for it in items], [], ai_calls


def send_telegram(token: str, chat_id: str, text_html: str) -> bool:
    """Gửi 1 tin nhắn Telegram (HTML). Không in token hay chat_id khi có lỗi."""
    if not token or not chat_id:
        print("[LỖI TELEGRAM] Thiếu TELEGRAM_BOT_TOKEN hoặc TELEGRAM_CHAT_ID.")
        return False
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        resp = requests.post(
            url,
            json={"chat_id": chat_id, "text": text_html, "parse_mode": "HTML", "disable_web_page_preview": False},
            timeout=REQUEST_TIMEOUT,
        )
        data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        if resp.status_code == 200 and data.get("ok"):
            print("[TELEGRAM] Gửi tin nhắn thành công.")
            return True
        print(f"[LỖI TELEGRAM] HTTP {resp.status_code}: {data.get('description', 'Unknown error')}")
    except Exception as exc:
        print(f"[LỖI TELEGRAM] {type(exc).__name__}")
    return False


def format_news_message(item: dict) -> str:
    """Định dạng 1 tin nhắn Telegram: tiêu đề in đậm, tóm tắt, tên báo, link."""
    title = html.escape(item["title"])
    source = html.escape(item["source"])
    link = html.escape(item["link"])
    summary = html.escape(item.get("summary", "").strip())
    if summary:
        return f"<b>{title}</b>\n\n{summary}\n\n📰 {source}\n🔗 {link}"
    return f"<b>{title}</b>\n\n📰 {source}\n🔗 {link}"


def handle_weekly_heartbeat(state: dict, tg_token: str, tg_chat_id: str, dry_run: bool) -> None:
    """Mỗi tuần ghi heartbeat.txt để giữ lịch GitHub Actions và gửi 1 tin báo bot còn sống."""
    now_vn = datetime.now(VN_TZ)
    week_key = now_vn.strftime("%G-W%V")
    if state.get("last_heartbeat") == week_key:
        return
    if not dry_run:
        with open(HEARTBEAT_FILE, "w", encoding="utf-8") as f:
            f.write(f"heartbeat: {now_vn.isoformat()}\n")
        msg = f"🤖 <b>Bot Tuyển Sinh</b> vẫn đang hoạt động bình thường ({week_key})."
        if send_telegram(tg_token, tg_chat_id, msg):
            state["last_heartbeat"] = week_key
        elif not tg_token or not tg_chat_id:
            state["last_heartbeat"] = week_key


def handle_source_alerts(state: dict, tg_token: str, tg_chat_id: str, dry_run: bool) -> None:
    """Nếu một nguồn lỗi liên tiếp >= 12 lần, gửi cảnh báo Telegram đúng 1 lần."""
    for source_name, url in SOURCES + [(n, u) for n, u, _ in SPECIAL_SOURCES]:
        meta = state["feeds"].get(url, {})
        if meta.get("errors", 0) >= ERROR_ALERT_THRESHOLD and not meta.get("alerted"):
            msg = f"⚠️ Nguồn RSS <b>{html.escape(source_name)}</b> đã lỗi liên tiếp {meta['errors']} lần chạy."
            if dry_run:
                print(f"[CẢNH BÁO GIẢ LẬP] {msg}")
            elif send_telegram(tg_token, tg_chat_id, msg):
                meta["alerted"] = True


def handle_idle_notify(state: dict, tg_token: str, tg_chat_id: str, now_ts: float, dry_run: bool) -> None:
    """Khi không có tin mới, chỉ gửi thông báo 'Không có tin tức mới liên quan.' mỗi ~6 tiếng 1 lần."""
    last_ts = float(state.get("last_idle_notify", 0) or 0)
    if now_ts - last_ts < IDLE_NOTIFY_SECONDS:
        print("[IDLE] Chưa đủ 6 tiếng từ lần báo trước, bỏ qua gửi tin trống.")
        return
    no_news_msg = "Không có tin tức mới liên quan."
    if dry_run:
        print(f"[DRY-RUN SẼ GỬI] {no_news_msg}")
        state["last_idle_notify"] = now_ts
    elif send_telegram(tg_token, tg_chat_id, no_news_msg):
        state["last_idle_notify"] = now_ts


def main() -> None:
    dry_run = "--dry-run" in sys.argv
    state, is_first_run = load_state()
    candidates, stats = fetch_and_filter(state, is_first_run)
    if is_first_run:
        save_state(state)
        print(f"[LẦN ĐẦU] Đã lưu {len(state['seen'])} tin vào {STATE_FILE}, gửi 0 tin.")
        return

    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

    if not gemini_key and candidates:
        ready_to_send, rejected, ai_calls = [{**it, "summary": ""} for it in candidates], [], 0
        print("[CẢNH BÁO] Thiếu GEMINI_API_KEY, gửi tin không kèm tóm tắt.")
    elif candidates:
        ready_to_send, rejected, ai_calls = summarize_with_gemini(candidates, gemini_key)
    else:
        ready_to_send, rejected, ai_calls = [], [], 0
    stats["ai_calls"] = ai_calls

    now_ts = time.time()
    # Tin bị AI đánh giá không liên quan (< 3): đánh dấu seen để lần sau không gọi AI lại
    for item in rejected:
        state["seen"][item["link"]] = now_ts

    if not ready_to_send:
        handle_idle_notify(state, tg_token, tg_chat_id, now_ts, dry_run)
    else:
        for item in ready_to_send:
            dup_of = is_duplicate_title(item["title"], state["recent_titles"])
            if dup_of:
                print(f"[TRÙNG NỘI DUNG] Bỏ qua '{item['title']}' (trùng '{dup_of}')")
                state["seen"][item["link"]] = now_ts
                continue
            msg = format_news_message(item)
            if dry_run:
                print(f"[DRY-RUN SẼ GỬI]\n{msg}\n")
                state["recent_titles"].append({"title": item["title"], "tokens": sorted(title_tokens(item["title"])), "ts": now_ts})
                continue
            if send_telegram(tg_token, tg_chat_id, msg):
                state["seen"][item["link"]] = now_ts
                state["recent_titles"].append({"title": item["title"], "tokens": sorted(title_tokens(item["title"])), "ts": now_ts})
                stats["sent"] += 1
            else:
                print(f"[BỎ QUA SEEN] Gửi Telegram thất bại, giữ lại để thử lần sau: {item['link']}")

    handle_source_alerts(state, tg_token, tg_chat_id, dry_run)
    handle_weekly_heartbeat(state, tg_token, tg_chat_id, dry_run)
    save_state(state)
    print(f"[LOG] Đọc: {stats['read']} | Qua lọc: {stats['matched']} | Gửi: {stats['sent']} | AI calls: {stats['ai_calls']}")


if __name__ == "__main__":
    main()
