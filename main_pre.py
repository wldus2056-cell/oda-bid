# main_pre.py
import os
import time
from datetime import datetime, timedelta, timezone

from g2b import fetch_prebid_list        # 💡 사전공고 함수 임포트
from filters import keyword_match
from discord_notify import send_discord
from ai_filter import gemini_is_oda

KST = timezone(timedelta(hours=9))

print("MAIN_PRE.PY TOP LOADED (사전공고)")

def to_dt_str(dt: datetime) -> str:
    return dt.strftime("%Y%m%d%H%M")

def get_prebid_title(item: dict) -> str:
    raw_title = (
        item.get("prdctClsfcNoNm") or  # 품명
        item.get("prcureItemNm") or    # 물품명
        item.get("bfSpecRgstNm") or    # 규격명
        item.get("bizNm") or ""        # 사업명
    )
    reg_no = item.get("bfSpecRgstNo", "번호없음")
    
    if not str(raw_title).strip():
        return f"(제목 누락 - 규격번호: {reg_no})"
    return str(raw_title).strip()

BID_DETAIL_URL = "https://www.g2b.go.kr/link/PNPE027_01/single/?bidPbancNo={no}&bidPbancOrd={ord}"


def _spec_doc_links(item: dict) -> list[str]:
    """API가 주는 규격서 다운로드 링크 (차세대 나라장터 주소라 정상적으로 열림)"""
    links = []
    for n in range(1, 6):
        url = str(item.get(f"specDocFileUrl{n}") or "").strip()
        if url:
            links.append(f"[규격서 {n}]({url})")
    return links


def _linked_bid_links(item: dict) -> list[str]:
    """사전규격에 연결된 본공고가 있으면 본공고 상세 링크 (본공고 API와 같은 주소 형식)"""
    links = []
    for token in str(item.get("bidNtceNoList") or "").replace(";", ",").split(","):
        token = token.strip()
        if not token:
            continue
        no, _, ord_ = token.partition("-")
        ord_ = ord_ if ord_.isdigit() else "000"
        links.append(f"[본공고 {no}]({BID_DETAIL_URL.format(no=no, ord=ord_.zfill(3))})")
    return links


def build_embed(item: dict) -> dict:
    title = get_prebid_title(item)

    # 수요기관: 실수요기관 → 발주기관 순
    org = item.get("rlDminsttNm") or item.get("orderInsttNm") or item.get("dminsttNm") or "-"

    # 의견등록 마감일시 (사전규격 API의 실제 필드명은 opninRgstClseDt)
    deadline = item.get("opninRgstClseDt") or "-"

    raw_budget = item.get("asignBdgtAmt")
    if raw_budget and str(raw_budget).isdigit():
        budget = f"{int(raw_budget):,}원"
    else:
        budget = str(raw_budget) if raw_budget else "-"

    # 사전규격 API에는 상세페이지 링크가 없고, 예전 주소(www.g2b.go.kr:8143/ep/...)는
    # 차세대 나라장터 전환 후 열리지 않음 → 규격서 다운로드 링크와 사전규격번호를 표시
    reg_no = item.get("bfSpecRgstNo", "")
    ai_reason = item.get("_ai_reason")

    fields = [
        {"name": "수요기관", "value": str(org), "inline": True},
        {"name": "의견등록 마감일시", "value": str(deadline), "inline": True},
        {"name": "배정예산액", "value": str(budget), "inline": False},
    ]
    if reg_no:
        fields.append({"name": "사전규격번호", "value": f"{reg_no} (나라장터 사전규격 검색에 입력)", "inline": False})
    links = _linked_bid_links(item) + _spec_doc_links(item)
    if links:
        fields.append({"name": "링크", "value": "\n".join(links)[:1024], "inline": False})
    if ai_reason:
        fields.append({"name": "필터링 근거", "value": str(ai_reason), "inline": False})

    return {"title": f"[사전공고] {title}", "color": 0x2ecc71, "fields": fields}

def main():
    api_key = os.environ["G2B_API_KEY"].strip()
    webhook_url = os.environ["DISCORD_WEBHOOK_URL"].strip()

    now = datetime.now(KST)
    start = now - timedelta(hours=48)
    start_dt = to_dt_str(start)
    end_dt = to_dt_str(now)

    # 사전공고 데이터 수집
    items = fetch_prebid_list(api_key, start_dt, end_dt)
    print("TOTAL PRE-BID ITEMS:", len(items))

    filtered = []
    skipped_ai = 0
    keyword_passed = 0

    for it in items:
        # 제목 및 정보 추출
        title = get_prebid_title(it)
        org = str(it.get("rlDminsttNm") or it.get("orderInsttNm") or it.get("dminsttNm") or "")
        url = ""  # 사전규격 API에는 상세페이지 링크가 없음

        # 1. 1차 키워드 필터 (filters.py)
        if not keyword_match(title):
            print(f"[1차탈락-사전] {title}")
            continue
            
        print(f"[1차통과-사전] {title}")
        keyword_passed += 1

        # 2. 2차 하이브리드 필터 (ai_filter.py)
        is_oda, reason = gemini_is_oda(title, org, url)
        if is_oda:
            it["_ai_reason"] = reason
            filtered.append(it)
        else:
            skipped_ai += 1
            print(f"[제외-사전] {title[:30]}... | 사유: {reason}")
            
        if not is_oda:
            print(f"[2차탈락-사전] {title} | {reason}")
        
    ai_passed = keyword_passed - skipped_ai
    
    display_start = start.strftime("%m월 %d일 %H:%M")
    display_end = now.strftime("%m월 %d일 %H:%M")
    
    summary_text = (
        f"- 조회기간: {display_start} ~ {display_end} (최근 48시간)\n"
        f"- 사전공고 전체: {len(items)}건\n"
        f"- 1차 키워드 통과: {keyword_passed}건\n"
        f"- 2차 AI 필터링 통과: {ai_passed}건 (제외 {skipped_ai}건)"
    )

    if not filtered:
        send_discord(
            webhook_url,
            content=f"🔔 **ODA 사전공고 알림(일일 요약)**\n{summary_text}\n오늘은 조건에 맞는 사전공고가 없습니다.",
            embeds=None
        )
        return

    # 1. 요약 브리핑 메시지를 먼저 단독으로 보냅니다.
    send_discord(
        webhook_url,
        content=(
            f"🔔 **ODA 사전공고 알림(일일 요약)**\n{summary_text}\n\n"
            f"🚀 *지금부터 조건에 맞는 사전공고({len(filtered)}건) 알림을 전송합니다.*"
        ),
        embeds=None
    )
    time.sleep(1)  # 순서가 꼬이지 않도록 잠시 대기

    # 2. 사업별로 알림 1개씩 전송합니다. (본공고와 동일한 방식)
    for i, it in enumerate(filtered, start=1):
        send_discord(
            webhook_url,
            content=f"🔔 신규 ODA 사전규격공고 알림 ({i}/{len(filtered)})",
            embeds=[build_embed(it)]
        )
        time.sleep(0.5)  # 디스코드 도배(Rate Limit) 방지용 약간의 지연

if __name__ == "__main__":
    main()
