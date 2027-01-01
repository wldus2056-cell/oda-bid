# intl_sources/undp.py — UNDP(유엔개발계획) 조달공고 수집
#
# UNDP가 외부 활용을 위해 공식 제공하는 RSS 피드 파일 하나만 읽습니다 (매시간 갱신).
#   안내: https://procurement-notices.undp.org/proc_notices_rss_feed.cfm
# 사이트 화면은 robots.txt로 크롤링을 금지하므로 상세페이지는 열지 않습니다.

import re
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime

import requests

SOURCE = "UNDP"
SOURCE_NAME = "UNDP (유엔개발계획)"

FEED_URL = "https://procurement-notices.undp.org/rss_feeds/rss.xml"
HEADERS = {"User-Agent": "oda-bid-bot/1.0"}

# 개인 컨설턴트 채용 공고 (UNDP 표기: IC, National/International Consultant 등)
_INDIVIDUAL = re.compile(
    r"\b(national|international|local|individual)\s+(individual\s+)?consu\w{0,2}tant(?![a-z])"
    r"|^consultant\s*[-–:]"  # 'Consultant - ...' 로 시작하는 개인 채용 공고
    r"|\bindividual\s+(consultant|contract)|\bIC\b"
    r"|consultant(e)?\s+(individuel|national|international)|consultor(a)?\s+(individual|nacional|internacional)",
    re.IGNORECASE,
)


def _download() -> ET.Element | None:
    for attempt in range(3):
        try:
            r = requests.get(FEED_URL, headers=HEADERS, timeout=60)
            r.raise_for_status()
            # 선언은 ISO-8859-1이지만 실제로는 cp1252 문자가 섞여 있음
            text = r.content.decode("cp1252", errors="replace")
            return ET.fromstring(re.sub(r"^\s*<\?xml[^>]*\?>", "", text))
        except (requests.RequestException, ET.ParseError) as e:
            print(f"⚠️ [UNDP] 요청 실패 (시도 {attempt + 1}/3): {type(e).__name__}")
            time.sleep(5)
    return None


def _parse_date(s: str | None) -> date | None:
    try:
        return datetime.strptime((s or "")[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _normalize(n: dict) -> dict:
    title = re.sub(r"\s+-\s+UNDP$", "", " ".join((n.get("subject") or n.get("title") or "(제목 없음)").split()))
    ref = re.match(r"UNDP-[A-Z]+-[\d,]+", n.get("title") or "")
    deadline = _parse_date(n.get("deadline"))
    return {
        "source": SOURCE,
        "source_name": SOURCE_NAME,
        "id": n.get("link") or title,
        "title": title,
        "notice_type": "Procurement Notice",
        "procurement_group": "",
        "method": "INDV" if _INDIVIDUAL.search(title) else "",
        "method_name": "Procurement Notice",
        "country": (n.get("duty_station_cty") or "-").title(),
        "project_id": "",
        "project_name": "",
        "org": "UNDP",
        "lang": "",
        "reference": ref.group(0) if ref else "",
        "published": _parse_date(n.get("date")),
        "deadline": deadline,
        "deadline_text": deadline.isoformat() if deadline else "-",
        "url": n.get("link") or "",
        "project_url": "",
    }


def fetch(since: date) -> list[dict]:
    """since(포함) 이후 게시된 공고를 정규화해 반환"""
    root = _download()
    if root is None:
        print("❌ [UNDP] 피드 응답 없음")
        return []
    total = broken = 0
    results = []
    for node in root:
        if node.tag.split("}")[-1] != "item":
            continue
        total += 1
        item = _normalize({c.tag.split("}")[-1]: (c.text or "").strip() for c in node})
        if not item["published"] or item["published"] < since:
            continue
        # 러시아어 등은 피드에서 글자가 '?'로 깨져 나와 판별할 수 없음
        if "???" in item["title"]:
            broken += 1
            continue
        results.append(item)
    print(f"📡 [UNDP] 피드 {total}건 중 {since} 이후 {len(results)}건 수집 (제목 깨짐 {broken}건 제외)")
    return results
