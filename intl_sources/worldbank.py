# intl_sources/worldbank.py — World Bank 조달공고 수집
#
# 공식 공개 API(인증키 불필요): https://search.worldbank.org/api/v2/procnotices
# 서버 측 날짜 필터가 동작하지 않으므로, 최신순으로 페이지를 넘기다가
# 공고일(noticedate)이 since 보다 오래된 페이지가 나오면 멈춥니다.

import time
from datetime import date, datetime

import requests

SOURCE = "WB"
SOURCE_NAME = "World Bank"

API_URL = "https://search.worldbank.org/api/v2/procnotices"
NOTICE_URL = "https://projects.worldbank.org/en/projects-operations/procurement-detail/{id}"
PROJECT_URL = "https://projects.worldbank.org/en/projects-operations/project-detail/{id}"

# 컨설팅 회사가 응찰하는 공고 유형: 관심표명요청(REOI)
NOTICE_TYPES = [
    "Request for Expression of Interest",
]

FIELDS = ",".join([
    "id", "notice_type", "noticedate", "notice_lang_name",
    "submission_deadline_date", "submission_deadline_time",
    "project_ctry_name", "project_id", "project_name",
    "bid_reference_no", "bid_description",
    "procurement_group", "procurement_method_code", "procurement_method_name",
    "contact_organization", "contact_ctry_name",
])

PAGE_SIZE = 100
MAX_PAGES = 20


def _get(params: dict) -> dict | None:
    for attempt in range(3):
        try:
            r = requests.get(API_URL, params=params, timeout=60)
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError) as e:
            print(f"⚠️ [WB] 요청 실패 (시도 {attempt + 1}/3): {type(e).__name__}")
            time.sleep(5)
    return None


def _parse_notice_date(s: str | None) -> date | None:
    if not s:
        return None
    try:
        return datetime.strptime(s, "%d-%b-%Y").date()
    except ValueError:
        return None


def _parse_iso_date(s: str | None) -> date | None:
    if not s:
        return None
    try:
        return datetime.strptime(s[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _normalize(n: dict) -> dict:
    deadline = _parse_iso_date(n.get("submission_deadline_date"))
    deadline_text = deadline.isoformat() if deadline else "-"
    if deadline and n.get("submission_deadline_time"):
        deadline_text += f" {n['submission_deadline_time']} (현지시각)"

    title = (n.get("bid_description") or "").strip() or "(제목 없음)"
    project_id = n.get("project_id") or ""

    return {
        "source": SOURCE,
        "source_name": SOURCE_NAME,
        "id": n.get("id", ""),
        "title": " ".join(title.split()),
        "notice_type": n.get("notice_type", ""),
        "procurement_group": n.get("procurement_group") or "",
        "method": n.get("procurement_method_code") or "",
        "method_name": n.get("procurement_method_name") or "",
        "country": n.get("project_ctry_name") or n.get("contact_ctry_name") or "-",
        "project_id": project_id,
        "project_name": (n.get("project_name") or "").strip(),
        "org": (n.get("contact_organization") or "").strip() or "-",
        "lang": n.get("notice_lang_name") or "",
        "reference": n.get("bid_reference_no") or "",
        "published": _parse_notice_date(n.get("noticedate")),
        "deadline": deadline,
        "deadline_text": deadline_text,
        "url": NOTICE_URL.format(id=n.get("id", "")),
        "project_url": PROJECT_URL.format(id=project_id) if project_id else "",
    }


def fetch(since: date) -> list[dict]:
    """since(포함) 이후 공고일의 REOI 공고를 정규화해 반환"""
    results: list[dict] = []
    for notice_type in NOTICE_TYPES:
        for page in range(MAX_PAGES):
            data = _get({
                "format": "json",
                "rows": PAGE_SIZE,
                "os": page * PAGE_SIZE,
                "srt": "submission_date",
                "order": "desc",
                "notice_type_exact": notice_type,
                "fl": FIELDS,
            })
            if data is None:
                print("❌ [WB] API 응답 없음, 수집 중단")
                break

            notices = data.get("procnotices") or []
            if not notices:
                break

            page_has_recent = False
            for n in notices:
                item = _normalize(n)
                if item["published"] and item["published"] >= since:
                    page_has_recent = True
                    results.append(item)

            if not page_has_recent or len(notices) < PAGE_SIZE:
                break

    print(f"📡 [WB] {since} 이후 공고 {len(results)}건 수집")
    return results
