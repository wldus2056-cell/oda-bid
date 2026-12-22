# intl_sources/aiib.py — AIIB(아시아인프라투자은행) 사업 조달공고 수집
#
# AIIB 'Project Procurement Opportunities' 화면이 쓰는 공개 데이터 파일을 읽습니다.
#   화면: https://www.aiib.org/en/opportunities/business/project-procurement/list.html
#   데이터: .../project-procurement/_common/ppo-data-all.js (robots.txt 허용)
# 공고별 상세페이지가 없고 공고문 PDF로 바로 연결되며, 공고명 대신 사업명이 제공됩니다.

import json
import re
import time
from datetime import date, datetime

import requests

SOURCE = "AIIB"
SOURCE_NAME = "AIIB"

BASE = "https://www.aiib.org"
DATA_URL = BASE + "/en/opportunities/business/project-procurement/_common/ppo-data-all.js"
LIST_PAGE = BASE + "/en/opportunities/business/project-procurement/list.html"
HEADERS = {"User-Agent": "oda-bid-bot/1.0"}

# 컨설팅 공고 유형만 (물품/공사 SPN, 계약결과, 조달계획 등은 제외)
WANTED_TYPES = {"Request for Expressions of Interest", "Request for Expression of Interest"}


def _download() -> list[dict] | None:
    for attempt in range(3):
        try:
            r = requests.get(DATA_URL, params={"t": int(time.time())}, headers=HEADERS, timeout=60)
            r.raise_for_status()
            text = r.text
            body = text[text.index("["): text.rindex("]") + 1]
            # JS 객체 리터럴의 따옴표 없는 키(id:, cd: ...)를 JSON 키로 바꿈
            body = re.sub(r'([{,]\s*)(id|cd|mb|pj|ds|cr|sd|pc|st|ct|tp|dc):', r'\1"\2":', body)
            return json.loads(body)
        except (requests.RequestException, ValueError) as e:
            print(f"⚠️ [AIIB] 요청 실패 (시도 {attempt + 1}/3): {type(e).__name__}")
            time.sleep(5)
    return None


def _parse_date(s: str | None) -> date | None:
    """'Dec 16, 2026' 또는 'Nov 20 , 2026' 형식"""
    if not s:
        return None
    s = re.sub(r"\s*,\s*", ", ", s.strip())
    for fmt in ("%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _normalize(n: dict) -> dict:
    project = " ".join((n.get("pj") or "").split())
    notice_type = n.get("tp") or ""
    doc = n.get("dc") or ""
    url = (BASE + doc) if doc.startswith("/") else (doc or LIST_PAGE)
    deadline = _parse_date(n.get("cd"))
    is_indv = bool(re.search(r"individual|_ic_|-ic-", doc + " " + (n.get("ds") or ""), re.I))
    return {
        "source": SOURCE,
        "source_name": SOURCE_NAME,
        "id": doc or f"{n.get('id')}|{project}",
        # AIIB는 공고명이 따로 없어 '사업명 + 공고 유형'으로 표시
        "title": f"{project} - {notice_type}" if project else notice_type,
        "notice_type": notice_type,
        "procurement_group": "",
        "method": "INDV" if is_indv else "",
        "method_name": notice_type,
        "country": n.get("mb") or "-",
        "project_id": "",
        "project_name": f"{project} ({n.get('st')})" if n.get("st") else project,
        "org": "-",
        "lang": "English",
        "reference": "",
        "published": _parse_date(n.get("id")),
        "deadline": deadline,
        "deadline_text": deadline.isoformat() if deadline else "-",
        "url": url,
        "project_url": LIST_PAGE,
    }


def fetch(since: date) -> list[dict]:
    """since(포함) 이후 게시된 컨설팅 공고(REOI)를 정규화해 반환"""
    data = _download()
    if data is None:
        print("❌ [AIIB] 데이터 응답 없음")
        return []
    results = []
    for n in data:
        if (n.get("tp") or "").strip() not in WANTED_TYPES:
            continue
        item = _normalize(n)
        if item["published"] and item["published"] >= since:
            results.append(item)
    print(f"📡 [AIIB] 전체 {len(data)}건 중 {since} 이후 컨설팅 공고 {len(results)}건 수집")
    return results
