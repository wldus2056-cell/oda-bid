# main_intl.py — 국외 발주처(WB 등 MDB/국제기구) 입찰공고 수집 및 알림
import os
import time
from datetime import date, datetime, timedelta, timezone

from discord_notify import send_discord
from intl_filter import llm_filter_batch, rule_filter
from intl_sources import SOURCES

KST = timezone(timedelta(hours=9))

# 발주처 공고 등록이 며칠 늦게 반영되는 경우가 있어 넉넉히 조회합니다.
# 중복 방지 기록은 두지 않으므로, 조회 기간 안의 공고는 실행할 때마다 다시 판별하고 알립니다.
LOOKBACK_DAYS = int(os.environ.get("INTL_LOOKBACK_DAYS", "2"))
# 세계은행, AIIB, IsDB는 공고일보다 며칠 늦게 사이트에 올리는 경우가 있어(등록일 정보 없음) 더 길게 조회합니다.
_LATE_LOOKBACK_DAYS = int(os.environ.get("INTL_LOOKBACK_DAYS_WB", "5"))
SOURCE_LOOKBACK_DAYS = {
    "WB": _LATE_LOOKBACK_DAYS,
    "AIIB": _LATE_LOOKBACK_DAYS,
    "IsDB": _LATE_LOOKBACK_DAYS,
}


def _lookback(source: str) -> int:
    return SOURCE_LOOKBACK_DAYS.get(source, LOOKBACK_DAYS)

SOURCE_COLORS = {
    "WB": 0x9B59B6,   # 보라
    "ADB": 0xE67E22,  # 주황
    "EBRD": 0x1ABC9C,  # 청록
    "AIIB": 0x3498DB,  # 파랑
    "IsDB": 0x27AE60,  # 초록
    "IDB": 0xE91E63,  # 분홍
    "TED": 0xF1C40F,  # 노랑
    "UNDP": 0x0468B1,  # 진한 파랑
}

print("MAIN_INTL.PY TOP LOADED (국외 발주처)")


def _clip(s: str, n: int) -> str:
    s = str(s)
    return s if len(s) <= n else s[: n - 1] + "…"


def _country_text(item: dict) -> str:
    ko, en = item.get("_country_ko"), item["country"]
    if ko and ko != en and en != "-":
        return f"{ko} ({en})"
    return ko or en


def _method_text(item: dict) -> str:
    if item.get("method") and item.get("method_name"):
        return f"{item['method']} ({item['method_name']})"
    return item.get("method") or item.get("method_name") or "-"


def build_embed(item: dict) -> dict:
    title_ko = item.get("_title_ko")
    title = f"[{item['source']}] {title_ko or item['title']}"

    fields = [
        {"name": "발주처", "value": item["source_name"], "inline": True},
        {"name": "국가/지역", "value": _clip(_country_text(item), 100), "inline": True},
        {"name": "제출 마감", "value": item["deadline_text"], "inline": True},
        {"name": "선정방식/유형", "value": _clip(_method_text(item), 200), "inline": True},
        {"name": "공고일", "value": item["published"].isoformat() if item["published"] else "-", "inline": True},
        {"name": "발주기관", "value": _clip(item["org"], 200), "inline": False},
    ]
    if item.get("project_name"):
        project = _clip(item["project_name"], 300)
        if item.get("project_url"):
            project = f"[{project}]({item['project_url']})"
        fields.append({"name": "사업명", "value": _clip(project, 1024), "inline": False})
    if item.get("url"):
        fields.append({"name": "링크", "value": item["url"], "inline": False})
    if item.get("_ai_reason"):
        fields.append({"name": "필터링 근거", "value": _clip(item["_ai_reason"], 1024), "inline": False})

    embed = {
        "title": _clip(title, 256),
        "color": SOURCE_COLORS.get(item["source"], 0x95A5A6),
        "fields": fields,
    }
    if title_ko:
        embed["description"] = _clip(f"원문: {item['title']}", 4000)
    if item.get("url"):
        embed["url"] = item["url"]
    return embed


def main():
    webhook_url = (os.environ.get("DISCORD_WEBHOOK_URL_INTL") or os.environ["DISCORD_WEBHOOK_URL"]).strip()

    now = datetime.now(KST)
    today = now.date()

    total = rule_passed = 0
    per_source: list[str] = []
    selected: list[dict] = []

    for src in SOURCES:
        try:
            items = src.fetch(today - timedelta(days=_lookback(src.SOURCE)))
        except Exception as e:
            print(f"❌ [{src.SOURCE}] 수집 실패: {type(e).__name__}: {e}")
            per_source.append(f"{src.SOURCE_NAME}: 수집 실패")
            continue

        src_pass = 0
        candidates: list[dict] = []
        for it in items:
            total += 1
            ok, reason = rule_filter(it, today)
            if not ok:
                print(f"[1차탈락] {it['title'][:60]} | {reason}")
                continue
            candidates.append(it)
        rule_passed += len(candidates)

        # 1차 통과 공고를 묶어서 AI에 한꺼번에 판별 요청 (호출 수 최소화)
        verdicts = llm_filter_batch(candidates) if candidates else []
        for it, (is_fit, ai_reason, title_ko, country_ko) in zip(candidates, verdicts):
            if not is_fit:
                print(f"[2차탈락] {it['title'][:60]} | {ai_reason}")
                continue

            print(f"[통과] {it['title'][:60]} | {ai_reason}")
            it["_ai_reason"] = ai_reason
            it["_title_ko"] = title_ko
            it["_country_ko"] = country_ko
            selected.append(it)
            src_pass += 1

        per_source.append(f"{src.SOURCE_NAME}: {len(items)}건 중 {src_pass}건 선별")

    selected.sort(key=lambda x: (x["deadline"] or date.max))

    summary_text = (
        "- 조회기간: 공고일 기준 "
        + ", ".join(f"{s.SOURCE_NAME} 최근 {_lookback(s.SOURCE)}일" for s in SOURCES)
        + "\n"
        f"- 전체 공고: {total}건\n"
        f"- 1차 규칙 통과(법인 대상 컨설팅): {rule_passed}건\n"
        f"- 2차 AI 필터링 통과: {len(selected)}건\n"
        + "".join(f"  - {line}\n" for line in per_source)
    ).rstrip()

    if not selected:
        send_discord(
            webhook_url,
            content=f"🌐 **국외 발주처 입찰공고 알림(일일 요약)**\n{summary_text}\n오늘은 조건에 맞는 공고가 없습니다.",
        )
    else:
        send_discord(
            webhook_url,
            content=(
                f"🌐 **국외 발주처 입찰공고 알림(일일 요약)**\n{summary_text}\n\n"
                f"🚀 *지금부터 조건에 맞는 상세 공고({len(selected)}건) 알림을 전송합니다. (마감 임박순)*"
            ),
        )
        time.sleep(1)
        for i, it in enumerate(selected, start=1):
            send_discord(
                webhook_url,
                content=f"🌐 국외 입찰공고 알림 ({i}/{len(selected)})",
                embeds=[build_embed(it)],
            )
            time.sleep(0.5)

    print(f"TOTAL FETCHED: {total}, RULE PASSED: {rule_passed}, SELECTED: {len(selected)}")


if __name__ == "__main__":
    main()
