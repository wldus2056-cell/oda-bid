# intl_sources/idb.py — IDB(미주개발은행) 사업 조달공고 수집
#
# IDB 공식 오픈데이터 API를 사용합니다 (로그인 불필요, CC BY 4.0, robots.txt에서 API 이용 안내).
#   https://data.iadb.org/dataset/project-procurement-bidding-notices-and-notification-of-contract-awards
# 홈페이지(www.iadb.org)는 자동 접속을 차단하므로 쓰지 않습니다.

import re
import time
from datetime import date, datetime

import requests

SOURCE = "IDB"
SOURCE_NAME = "IDB (미주개발은행)"

API_URL = "https://data.iadb.org/api/3/action/datastore_search"
RESOURCE_ID = "856aabfd-2c6a-48fb-a8b8-19f3ff443618"
HEADERS = {"User-Agent": "oda-bid-bot/1.0"}
PAGE_SIZE = 200
MAX_PAGES = 10

# 컨설팅 관심표명(EOI)만. SPECIFIC은 공사/물품, AWARD는 계약 결과, GENERAL은 조달계획
WANTED_TYPE = "EOI"
# 기존 공고의 정정(수정) 공고는 새 공고가 아니므로 제외
_AMENDMENT = re.compile(r"^\s*(enmienda|amendment|emenda|amendement)\b", re.IGNORECASE)
_INDIVIDUAL = re.compile(r"\bindividu(al|ales|ais|el|els)\b", re.IGNORECASE)


def _get(offset: int) -> list[dict] | None:
    params = {
        "resource_id": RESOURCE_ID,
        "limit": PAGE_SIZE,
        "offset": offset,
        "sort": '"publicationdate" desc, "_id" desc',
    }
    for attempt in range(3):
        try:
            r = requests.get(API_URL, params=params, headers=HEADERS, timeout=60)
            r.raise_for_status()
            return r.json()["result"]["records"]
        except (requests.RequestException, ValueError, KeyError) as e:
            print(f"⚠️ [IDB] 요청 실패 (시도 {attempt + 1}/3): {type(e).__name__}")
            time.sleep(5)
    return None


def _parse_date(s: str | None) -> date | None:
    try:
        return datetime.strptime((s or "")[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _normalize(n: dict) -> dict:
    title = " ".join((n.get("noticetitle") or "(제목 없음)").split())
    category = n.get("category_nm") or ""
    method_name = n.get("prcrmnt_mthd_engl_nm") or ""
    # 분류값이 비어 있는 공고가 많아 제목의 '개인 컨설턴트' 표현도 함께 확인
    is_indv = bool(_INDIVIDUAL.search(f"{category} {method_name} {title}"))
    deadline = _parse_date(n.get("deadline"))
    return {
        "source": SOURCE,
        "source_name": SOURCE_NAME,
        "id": n.get("noticeid") or "",
        "title": title,
        "notice_type": "Expression of Interest",
        "procurement_group": "",
        "method": "INDV" if is_indv else "",
        "method_name": method_name or "Expression of Interest",
        "country": (n.get("countryname") or "-").title(),
        "project_id": n.get("projectnumber") or "",
        "project_name": n.get("projectname") or "",
        "org": "-",
        "lang": "",
        "reference": n.get("loannumber") or "",
        "published": _parse_date(n.get("publicationdate")),
        "deadline": deadline,
        "deadline_text": deadline.isoformat() if deadline else "-",
        "url": n.get("documenturl") or n.get("proyecturl") or "",
        "project_url": n.get("proyecturl") or "",
    }


def fetch(since: date) -> list[dict]:
    """since(포함) 이후 게시된 컨설팅 관심표명 공고를 정규화해 반환"""
    results: dict[str, dict] = {}
    for page in range(MAX_PAGES):
        records = _get(page * PAGE_SIZE)
        if records is None:
            print("❌ [IDB] 응답 없음, 수집 중단")
            break
        for n in records:
            published = _parse_date(n.get("publicationdate"))
            if not published or published < since or n.get("type") != WANTED_TYPE:
                continue
            if _AMENDMENT.search(n.get("noticetitle") or ""):
                continue
            item = _normalize(n)
            results.setdefault(item["id"], item)
        oldest = _parse_date(records[-1].get("publicationdate")) if records else None
        if len(records) < PAGE_SIZE or (oldest and oldest < since):
            break

    print(f"📡 [IDB] {since} 이후 컨설팅 관심표명 {len(results)}건 수집")
    return list(results.values())
