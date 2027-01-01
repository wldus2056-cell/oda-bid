# intl_sources/ted.py — TED(EU 공식 조달 포털)에서 유럽 개발협력 기관 공고 수집
#
# 공식 검색 API를 사용합니다 (게시된 공고 검색은 인증 불필요).
#   https://docs.ted.europa.eu/api/latest/search.html
# 대상: EIB, EU 집행위 대외원조(INTPA, ENEST 등), GIZ, Expertise France, Enabel
# 용역(services) 입찰공고만 받고, EU 역내에서만 수행하는 공고는 제외합니다.

import time
from datetime import date, datetime

import requests

SOURCE = "TED"
SOURCE_NAME = "TED (EU 조달 포털)"

API_URL = "https://api.ted.europa.eu/v3/notices/search"
HEADERS = {"User-Agent": "oda-bid-bot/1.0"}
PAGE_SIZE = 100
MAX_PAGES = 5

# (발주처 표시명, TED 발주기관명 검색어)
BUYERS = [
    ("EIB (유럽투자은행)", "European Investment Bank"),
    ("EU 집행위원회", "European Commission"),
    ("GIZ (독일)", "Gesellschaft für Internationale Zusammenarbeit"),
    ("Expertise France", "Expertise France"),
    ("Enabel (벨기에)", "Enabel"),
]
FIELDS = [
    "publication-number", "notice-title", "buyer-name", "publication-date",
    "deadline-receipt-tender-date-lot", "deadline-receipt-request-date-lot",
    "place-of-performance-country-lot",
]

EU_CODES = set(
    "AUT BEL BGR HRV CYP CZE DNK EST FIN FRA DEU GRC HUN IRL ITA LVA LTU LUX MLT NLD POL PRT ROU SVK SVN ESP SWE".split()
)
EU_NAMES = set(
    "Austria,Belgium,Bulgaria,Croatia,Cyprus,Czechia,Denmark,Estonia,Finland,France,Germany,Greece,Hungary,Ireland,"
    "Italy,Latvia,Lithuania,Luxembourg,Malta,Netherlands,Poland,Portugal,Romania,Slovakia,Slovenia,Spain,Sweden".split(",")
)


def _search(since: date, page: int) -> dict | None:
    buyers = " OR ".join(f'buyer-name ~ "{q}"' for _, q in BUYERS)
    body = {
        "query": f"({buyers}) AND publication-date>={since:%Y%m%d} AND notice-type=cn-standard "
                 "AND contract-nature=services SORT BY publication-date DESC",
        "fields": FIELDS,
        "limit": PAGE_SIZE,
        "page": page,
    }
    for attempt in range(3):
        try:
            r = requests.post(API_URL, json=body, headers=HEADERS, timeout=60)
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError) as e:
            print(f"⚠️ [TED] 요청 실패 (시도 {attempt + 1}/3): {type(e).__name__}")
            time.sleep(5)
    return None


def _parse_date(s: str | None) -> date | None:
    try:
        return datetime.strptime((s or "")[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _pick(multilang: dict | None) -> str:
    """언어별 값에서 영어 우선으로 하나 선택"""
    if not multilang:
        return ""
    value = multilang.get("eng") or next(iter(multilang.values()))
    return " ".join((value[0] if isinstance(value, list) else value).split())


def _buyer_label(buyer: str) -> str:
    for label, query in BUYERS:
        if query.lower() in buyer.lower():
            return label
    return buyer


def _normalize(n: dict) -> dict | None:
    """EU 역내 전용 공고면 None"""
    full_title = _pick(n.get("notice-title"))
    # TED 제목 형식: '국가 – 품목분류 – 공고명'
    parts = full_title.split(" – ", 2)
    title_country = parts[0] if len(parts) == 3 else ""
    title = parts[2] if len(parts) == 3 else full_title

    places = sorted(set(n.get("place-of-performance-country-lot") or []))
    outside = [p for p in places if p not in EU_CODES]
    if places and not outside:
        return None
    if not places and (not title_country or all(c.strip() in EU_NAMES for c in title_country.split(","))):
        return None

    buyer = _pick(n.get("buyer-name")) or "-"
    # 로트별 마감이 다르면 가장 빠른 날짜를 표시
    raw = (n.get("deadline-receipt-tender-date-lot") or []) + (n.get("deadline-receipt-request-date-lot") or [])
    deadlines = [d for d in map(_parse_date, raw) if d]
    deadline = min(deadlines) if deadlines else None
    number = n.get("publication-number") or ""
    return {
        "source": SOURCE,
        "source_name": _buyer_label(buyer),
        "id": number,
        "title": title or "(제목 없음)",
        "notice_type": "Contract notice",
        "procurement_group": "",
        "method": "",
        "method_name": parts[1] if len(parts) == 3 else "Services",
        "country": ", ".join(outside) if outside else title_country,
        "project_id": "",
        "project_name": "",
        "org": buyer,
        "lang": "",
        "reference": number,
        "published": _parse_date(n.get("publication-date")),
        "deadline": deadline,
        "deadline_text": deadline.isoformat() if deadline else "-",
        "url": f"https://ted.europa.eu/en/notice/-/detail/{number}",
        "project_url": "",
    }


def fetch(since: date) -> list[dict]:
    """since(포함) 이후 게시된 EU 역외 용역 입찰공고를 정규화해 반환"""
    results: dict[str, dict] = {}
    seen = 0
    for page in range(1, MAX_PAGES + 1):
        data = _search(since, page)
        if data is None:
            print("❌ [TED] 응답 없음, 수집 중단")
            break
        notices = data.get("notices") or []
        seen += len(notices)
        for n in notices:
            item = _normalize(n)
            if item:
                results[item["id"]] = item
        if len(notices) < PAGE_SIZE:
            break

    print(f"📡 [TED] {since} 이후 용역 공고 {seen}건 중 EU 역외 {len(results)}건 수집")
    return list(results.values())
