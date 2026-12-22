# intl_sources/isdb.py — IsDB(이슬람개발은행) 사업 조달공고 수집
#
# IsDB 홈페이지의 공개 조달공고 목록(로그인 불필요, robots.txt 허용)을 읽습니다.
#   https://www.isdb.org/project-procurement/tenders
# 목록에는 공고일이 없어서, 진행 중인 컨설팅 공고만 골라 상세페이지에서
# 공고일(Issue Date), 사업코드, 사업명을 읽습니다.

import html
import re
import time
from datetime import date, datetime

import requests

SOURCE = "IsDB"
SOURCE_NAME = "IsDB"

BASE = "https://www.isdb.org"
LIST_URL = BASE + "/project-procurement/tenders"
HEADERS = {"User-Agent": "oda-bid-bot/1.0"}
MAX_PAGES = 8
DETAIL_DELAY_SEC = 1.0

# 컨설팅 공고 유형만 (Contract Award, GPN, 사전자격심사 등은 응찰 대상 아님)
EOI_TYPES = {"Expression of Interest"}
# SPN(특정조달공고)은 대부분 공사/물품이라, 제목에 컨설팅 단서가 있을 때만 포함
SPN_TYPES = {"Specific Procurement Notice"}
_CONSULT_HINT = re.compile(
    r"consult|recrutement|recruitment|étude|etude|study|studies|assistance technique|technical assistance",
    re.IGNORECASE,
)
_ACTIVE = {"active", "actif"}

_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7,
    "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
}


def _get(url: str, params: dict | None = None) -> str | None:
    for attempt in range(3):
        try:
            r = requests.get(url, params=params, headers=HEADERS, timeout=60)
            r.raise_for_status()
            return r.text
        except requests.RequestException as e:
            print(f"⚠️ [IsDB] 요청 실패 (시도 {attempt + 1}/3): {type(e).__name__}")
            time.sleep(5)
    return None


def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def _parse_text_date(s: str | None) -> date | None:
    """'22 December 2026' 형식"""
    if not s:
        return None
    m = re.match(r"\s*(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})", s)
    if not m or m.group(2).lower() not in _MONTHS:
        return None
    return date(int(m.group(3)), _MONTHS[m.group(2).lower()], int(m.group(1)))


def _parse_list(page_html: str) -> list[dict]:
    rows = []
    for r in page_html.split('class="views-row"')[1:]:
        path = re.search(r'about="(/project-procurement/[^"]+)"', r)
        title = re.search(r'<h2><a [^>]*>(.*?)</a>', r, re.S)
        badges = [_text(b) for b in re.findall(r'class="taxonomy-term[^"]*">(.*?)</div>', r, re.S)]
        country = re.search(r'field--name-field-world-country[^>]*>(.*?)</div>', r, re.S)
        close = re.search(r"<time[^>]*>([^<]+)</time>", r)
        if not path:
            continue
        rows.append({
            "path": path.group(1),
            "title": _text(title.group(1)) if title else "",
            "status": badges[0] if badges else "",
            "type": badges[1] if len(badges) > 1 else "",
            "country": _text(country.group(1)) if country else "-",
            "deadline": _parse_text_date(close.group(1)) if close else None,
        })
    return rows


def _field(page_html: str, name: str) -> str:
    i = page_html.find(f"field--name-field-{name}")
    if i < 0:
        return ""
    m = re.search(r'class="field--item">(.*?)</div>', page_html[i:i + 1500], re.S)
    return _text(m.group(1)) if m else ""


def _iso_field(page_html: str, name: str) -> date | None:
    i = page_html.find(f"field--name-field-{name}")
    if i < 0:
        return None
    m = re.search(r'<time datetime="(\d{4}-\d{2}-\d{2})', page_html[i:i + 800])
    return datetime.strptime(m.group(1), "%Y-%m-%d").date() if m else None


def _wanted(row: dict, today: date) -> bool:
    if row["status"].lower() not in _ACTIVE:
        return False
    if row["deadline"] and row["deadline"] < today:
        return False
    if row["type"] in EOI_TYPES:
        return True
    return row["type"] in SPN_TYPES and bool(_CONSULT_HINT.search(row["title"]))


def fetch(since: date) -> list[dict]:
    """since(포함) 이후 공고된 진행 중 컨설팅 공고를 정규화해 반환"""
    today = date.today()
    rows: list[dict] = []
    for page in range(MAX_PAGES):
        page_html = _get(LIST_URL, {"page": page})
        if page_html is None:
            print("❌ [IsDB] 목록 응답 없음, 수집 중단")
            break
        page_rows = _parse_list(page_html)
        if not page_rows:
            break
        rows.extend(page_rows)

    candidates = [r for r in rows if _wanted(r, today)]
    results: list[dict] = []
    for row in candidates:
        url = BASE + row["path"]
        time.sleep(DETAIL_DELAY_SEC)
        detail = _get(url)
        if detail is None:
            continue
        published = _iso_field(detail, "issue-date")
        if not published or published < since:
            continue
        deadline = _iso_field(detail, "close-date") or row["deadline"]
        h1 = re.search(r'<h1[^>]*class="[^"]*page-title[^"]*"[^>]*>(.*?)</h1>', detail, re.S)
        title = row["title"] or (_text(h1.group(1)) if h1 else "") or "(제목 없음)"
        project_code = _field(detail, "project-code")
        results.append({
            "source": SOURCE,
            "source_name": SOURCE_NAME,
            "id": row["path"],
            "title": title,
            "notice_type": row["type"],
            "procurement_group": "",
            "method": "INDV" if re.search(r"individual|individuel", title, re.I) else "",
            "method_name": row["type"],
            "country": row["country"],
            "project_id": project_code,
            "project_name": _field(detail, "project-title"),
            "org": "-",
            "lang": "",
            "reference": project_code,
            "published": published,
            "deadline": deadline,
            "deadline_text": deadline.isoformat() if deadline else "-",
            "url": url,
            "project_url": "",
        })

    print(f"📡 [IsDB] 목록 {len(rows)}건 중 진행 중 컨설팅 {len(candidates)}건, {since} 이후 공고 {len(results)}건 수집")
    return results
