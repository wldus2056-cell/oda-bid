# intl_sources/ebrd.py — EBRD(유럽부흥개발은행) 조달공고 수집
#
# EBRD 홈페이지의 공개 조달공고 목록(로그인 불필요, robots.txt 허용)을 읽습니다.
#   https://www.ebrd.com/home/work-with-us/project-procurement/procurement-notices.html
# 주의: EBRD 사업 조달공고 대부분은 이제 ECEPP(ecepp.ebrd.com)에만 게시되며,
#       ECEPP는 자동 접속을 차단합니다. 여기서는 ECEPP 밖에서 게시되는 공고만 잡힙니다.

import time
from datetime import date, datetime

import requests

SOURCE = "EBRD"
SOURCE_NAME = "EBRD"

LIST_URL = "https://www.ebrd.com/bin/ebrd_dxp/filterlistservlet"
PARENT_PATH = "/content/ebrd_dxp/uk/en/home/work-with-us/project-procurement/procurement-notices"
MAX_PAGES = 10

# 응찰 대상이 아닌 공고 유형 (사업 전체 조달계획 공지)
SKIP_NOTICE_TYPES = {"General Procurement Notices"}


def _post(page: int) -> dict | None:
    data = {
        "parentPath": PARENT_PATH,
        "cardType": "procurement-notices",
        "currentPage": page,
        "sortBy": "newest-first",
        "searchKey": "",
        "filters": "",
        "IsLoggedIn": "false",
        "isAlumni": "false",
        "isBeeps": "false",
    }
    for attempt in range(3):
        try:
            r = requests.post(LIST_URL, data=data, timeout=60)
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError) as e:
            print(f"⚠️ [EBRD] 요청 실패 (시도 {attempt + 1}/3): {type(e).__name__}")
            time.sleep(5)
    return None


def _parse_date(s: str | None) -> date | None:
    if not s:
        return None
    for fmt in ("%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(s.strip(), fmt).date()
        except ValueError:
            continue
    return None


def _normalize(n: dict) -> dict:
    notice_type = (n.get("projectNoticeType") or n.get("projectContractType") or "").strip()
    deadline = _parse_date(n.get("projectCloseDate"))
    url = n.get("projectUrl") or ""
    return {
        "source": SOURCE,
        "source_name": SOURCE_NAME,
        "id": n.get("pagePath") or url,
        "title": " ".join((n.get("title") or "(제목 없음)").split()),
        "notice_type": notice_type,
        "procurement_group": "",
        "method": "",
        "method_name": notice_type,
        "country": n.get("projectCountry") or "-",
        "project_id": "",
        "project_name": n.get("projectSector") or "",
        "org": "-",
        "lang": "English",
        "reference": "",
        "published": _parse_date(n.get("projectIssueDate")),
        "deadline": deadline,
        "deadline_text": deadline.isoformat() if deadline else "-",
        "url": url,
        "project_url": "",
    }


def fetch(since: date) -> list[dict]:
    """since(포함) 이후 게시된 공고를 정규화해 반환"""
    results: list[dict] = []
    seen_ids: set[str] = set()
    for page in range(1, MAX_PAGES + 1):
        data = _post(page)
        if data is None:
            print("❌ [EBRD] 응답 없음, 수집 중단")
            break
        notices = data.get("searchResult") or []
        new = [n for n in notices if (n.get("pagePath") or n.get("projectUrl")) not in seen_ids]
        if not new:
            break
        for n in new:
            seen_ids.add(n.get("pagePath") or n.get("projectUrl"))
            item = _normalize(n)
            if item["notice_type"] in SKIP_NOTICE_TYPES:
                continue
            if item["published"] and item["published"] >= since:
                results.append(item)

    print(f"📡 [EBRD] 공개 공고 {len(seen_ids)}건 중 {since} 이후 {len(results)}건 수집")
    return results
