# main_intl.py — 국외 발주처(WB 등 MDB/국제기구) 입찰공고 수집 및 알림
import json
import os
import time
from datetime import date, datetime, timedelta, timezone

from discord_notify import send_discord
from intl_filter import llm_filter, rule_filter
from intl_sources import SOURCES

KST = timezone(timedelta(hours=9))

# 발주처 공고 등록이 하루 이틀 늦게 반영되는 경우가 있어 넉넉히 조회하고,
# 이미 알린 공고는 상태 파일(seen)로 걸러 중복 알림을 막습니다.
LOOKBACK_DAYS = int(os.environ.get("INTL_LOOKBACK_DAYS", "7"))
STATE_PATH = os.environ.get("INTL_STATE_PATH", "state/intl_seen.json")
STATE_KEEP_DAYS = 60

SOURCE_COLORS = {
    "WB": 0x9B59B6,   # 보라
    "ADB": 0xE67E22,  # 주황
}

print("MAIN_INTL.PY TOP LOADED (국외 발주처)")


def load_seen(path: str) -> dict[str, str]:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return dict(data.get("seen", {}))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_seen(path: str, seen: dict[str, str], today: date) -> None:
    cutoff = (today - timedelta(days=STATE_KEEP_DAYS)).isoformat()
    pruned = {k: v for k, v in seen.items() if v >= cutoff}
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"seen": pruned}, f, ensure_ascii=False, indent=0, sort_keys=True)


def _clip(s: str, n: int) -> str:
    s = str(s)
    return s if len(s) <= n else s[: n - 1] + "…"


def build_embed(item: dict) -> dict:
    title_ko = item.get("_title_ko")
    title = f"[{item['source']}] {title_ko or item['title']}"

    fields = [
        {"name": "발주처", "value": item["source_name"], "inline": True},
        {"name": "국가/지역", "value": _clip(item["country"], 100), "inline": True},
        {"name": "제출 마감", "value": item["deadline_text"], "inline": True},
        {"name": "선정방식", "value": _clip(f"{item['method']} ({item['method_name']})", 200), "inline": True},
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
    since = today - timedelta(days=LOOKBACK_DAYS)
    seen = load_seen(STATE_PATH)

    total = new_count = rule_passed = 0
    per_source: list[str] = []
    selected: list[dict] = []

    for src in SOURCES:
        try:
            items = src.fetch(since)
        except Exception as e:
            print(f"❌ [{src.SOURCE}] 수집 실패: {type(e).__name__}: {e}")
            per_source.append(f"{src.SOURCE_NAME}: 수집 실패")
            continue

        src_new = src_pass = 0
        for it in items:
            total += 1
            key = f"{it['source']}:{it['id']}"
            if key in seen:
                continue
            new_count += 1
            src_new += 1
            # 결과와 무관하게 '검토함'으로 기록 (탈락 공고도 다음 실행에서 다시 AI에 보내지 않음)
            seen[key] = today.isoformat()

            ok, reason = rule_filter(it, today)
            if not ok:
                print(f"[1차탈락] {it['title'][:60]} | {reason}")
                continue
            rule_passed += 1

            is_fit, ai_reason, title_ko = llm_filter(it)
            if not is_fit:
                print(f"[2차탈락] {it['title'][:60]} | {ai_reason}")
                continue

            print(f"[통과] {it['title'][:60]} | {ai_reason}")
            it["_ai_reason"] = ai_reason
            it["_title_ko"] = title_ko
            selected.append(it)
            src_pass += 1

        per_source.append(f"{src.SOURCE_NAME}: 신규 {src_new}건 중 {src_pass}건 선별")

    selected.sort(key=lambda x: (x["deadline"] or date.max))

    summary_text = (
        f"- 조회기간: 공고일 {since.strftime('%m월 %d일')} 이후 (이미 알린 공고 제외)\n"
        f"- 신규 공고(관심표명요청): {new_count}건\n"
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
                content=f"🌐 신규 국외 입찰공고 알림 ({i}/{len(selected)})",
                embeds=[build_embed(it)],
            )
            time.sleep(0.5)

    # 알림 전송까지 성공한 뒤에만 상태 저장 (중간 실패 시 다음 실행에서 재시도)
    save_seen(STATE_PATH, seen, today)
    print(f"TOTAL FETCHED: {total}, NEW: {new_count}, RULE PASSED: {rule_passed}, SELECTED: {len(selected)}")


if __name__ == "__main__":
    main()
