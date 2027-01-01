# intl_filter.py — 국외 발주처(MDB/국제기구) 공고 필터
#
# 1차: 규칙 기반 (비용 0원)
#   - 컨설팅 용역(CS) 공고만
#   - 개인 컨설턴트 채용(INDV)은 제외 (우리는 법인으로 응찰)
#   - 마감이 이미 지난 공고 제외
#   - 명백한 비대상 키워드(회계감사, 시공감리 등) 제외
# 2차: LLM 판별 (회사 수주 가능 분야 적합 여부 + 한글 제목 번역)

import re
from datetime import date

from ai_filter import ask_llm_json, clean_text

# 법인이 응찰하지 않는 선정 방식 (개인 컨설턴트)
EXCLUDED_METHODS = {"INDV"}

# 공고명에 있으면 바로 탈락시키는 키워드 (영/불/스/포)
# 애매한 건 AI에게 맡기고, 여기에는 '확실히 우리 영역이 아닌 것'만 둡니다.
EXCLUDE_KEYWORDS = [
    # 회계/재무감사
    "financial audit", "external audit", "internal audit", "auditor",
    "audit des comptes", "audit financier", "auditoría financiera", "auditor externo",
    # 시공감리 (엔지니어링사 영역)
    "construction supervision", "supervision of works", "supervision of the works",
    "supervision of construction", "contrôle et surveillance", "mission de contrôle",
    "supervisión de obras", "fiscalização de obras", "owner's engineer", "owner’s engineer",
    "review of construction drawings",
    # 보상/이주 계획 (환경사회 전문사 영역)
    "resettlement action plan", "plan d'action de réinstallation", "plan d’action de réinstallation",
]
_EXCLUDE_PATTERN = re.compile("|".join(map(re.escape, EXCLUDE_KEYWORDS)), re.IGNORECASE)


def rule_filter(item: dict, today: date) -> tuple[bool, str]:
    """규칙 기반 1차 필터. (통과 여부, 사유)"""
    group = item.get("procurement_group")
    if group and group != "CS":
        return False, f"컨설팅 아님({group})"
    if item.get("method") in EXCLUDED_METHODS:
        return False, "개인 컨설턴트 채용"
    deadline = item.get("deadline")
    if deadline and deadline < today:
        return False, f"마감 지남({deadline})"
    m = _EXCLUDE_PATTERN.search(item.get("title", ""))
    if m:
        return False, f"제외 키워드({m.group(0)})"
    return True, "1차 통과"


# 한 번의 AI 호출에 묶어 보낼 공고 수 (무료 한도 절약: 공고마다 호출하지 않음)
BATCH_SIZE = 12

UNVERIFIED = (True, "⚠️ AI 미검증 (LLM 호출 실패, 직접 확인 필요)", None, None)


def _build_batch_prompt(items: list[dict]) -> str:
    lines = []
    for no, it in enumerate(items, start=1):
        lines.append(
            f"[{no}] 공고명: {it['title']}\n"
            f"    사업명: {it['project_name']}\n"
            f"    국가/지역: {it['country']}\n"
            f"    선정방식/유형: {it['method'] or '-'} ({it['method_name'] or '-'})\n"
            f"    발주기관: {it['org']}"
        )
    notices = "\n".join(lines)
    source_name = ", ".join(dict.fromkeys(it["source_name"] for it in items))
    return f"""
너는 ODA(공적개발원조) 및 국제개발협력 컨설팅 전문 기업의 해외 입찰 스크리닝 AI다.
아래는 {source_name}의 조달 공고 {len(items)}건이다. 대부분 컨설팅 용역 관심표명요청(REOI)이지만 공사나 물품 공고가 섞여 있을 수 있다.
공고는 영어, 프랑스어, 스페인어, 포르투갈어 중 하나로 작성되어 있다.

각 공고마다 우리 회사가 응찰할 만한지 판별하고, 공고명과 국가/지역을 한국어로 번역하라.

【적합(true)】 아래 유형의 컨설팅 펌(법인) 대상 용역
1. 기획, 조사, 평가, 연구: 타당성조사(F/S), 진단, 전략 및 정책 수립, 마스터플랜, 로드맵,
   중간/종료/영향 평가, 모니터링 및 평가(M&E), 성과관리, 베이스라인 조사
2. 사업관리 및 기술자문: PMC, PIU/PMU 지원 기술자문(TA), 제도 및 법령 개선 자문
3. 디지털 및 스마트 분야: 정보시스템 구축 컨설팅, 디지털 전환, 전자정부, 스마트시티,
   ITS, 모빌리티, 토지정보 및 지적 시스템, 데이터 플랫폼
4. 역량강화: 공무원 및 기관 역량강화, 교육훈련 프로그램 설계 및 운영
5. 분야 무관(교육, 보건, 농업, 물, 에너지, 교통, 도시, 기후, 거버넌스 등)하게 위 성격의 소프트 컨설팅
6. 기후, 환경, 자원 분야의 평가 및 조사 용역 (블루카본, 탄소흡수원, 생태계 평가 등). 현장 조사나 측정이 중심이어도 적합으로 본다

【부적합(false)】
- 회계감사, 재무감사, 내부감사
- 시공감리, 상세설계, 엔지니어링 감독, 측량 등 엔지니어링 전업 영역
- 보상 및 이주계획(RAP), 환경사회영향평가(ESIA) 단독 용역
- 현지 NGO 대상 사업 집행 위탁, 단순 서비스 대행(설문조사 실사만, 행사 대행 등)
- 특정 생물종의 생식, 성장 등 생물학 연구처럼 정책이나 사업과 무관한 순수 학술 연구 (단, 위 6번 유형은 제외하지 말 것)
- 기자재 공급, 공사

【공고 목록】
{notices}

가운뎃점(·)은 쓰지 말고 쉼표나 '및'을 써라. 반드시 아래 형식의 JSON 객체 하나만 반환하라. results에는 위 {len(items)}건 모두를 번호 순서대로 넣어라.
{{"results": [{{"no": 1, "is_fit": true/false, "title_ko": "공고명 한국어 번역(60자 이내)", "country_ko": "국가/지역 한국어 번역(예: 콩고민주공화국, 동남부 아프리카)", "reason": "40자 이내 판단 근거(한국어)"}}]}}
""".strip()


def _parse_result(r: dict, model: str) -> tuple[bool, str, str | None, str | None]:
    is_fit = r.get("is_fit", False)
    if isinstance(is_fit, str):
        is_fit = is_fit.strip().lower() == "true"
    reason = clean_text(str(r.get("reason", "")).strip())[:80] or "근거 없음"
    title_ko = clean_text(str(r.get("title_ko", "")).strip())[:120] or None
    country_ko = clean_text(str(r.get("country_ko", "")).strip())[:60] or None
    return bool(is_fit), f"🤖 [{model}] {reason}", title_ko, country_ko


def llm_filter_batch(items: list[dict]) -> list[tuple[bool, str, str | None, str | None]]:
    """LLM 2차 판별을 묶음으로 수행. 각 공고마다 (통과 여부, 근거, 한글 제목, 한글 국가명)

    LLM이 실패하거나 결과에서 빠진 공고는 놓치지 않도록 '미검증'으로 통과시킵니다.
    (1차 규칙 필터를 거친 소량이므로 오탐 비용이 작음)
    """
    out: list[tuple[bool, str, str | None, str | None]] = []
    for start in range(0, len(items), BATCH_SIZE):
        chunk = items[start:start + BATCH_SIZE]
        print(f"   ㄴ[AI 판별] {start + 1}~{start + len(chunk)}번째 공고 {len(chunk)}건 묶음 요청")
        obj, model = ask_llm_json(_build_batch_prompt(chunk), max_tokens=8192)

        by_no: dict[int, dict] = {}
        if obj is not None and isinstance(obj.get("results"), list):
            for r in obj["results"]:
                if not isinstance(r, dict):
                    continue
                try:
                    by_no[int(r.get("no"))] = r
                except (TypeError, ValueError):
                    continue
        else:
            print("   ㄴ[AI 판별 실패] 이 묶음은 미검증으로 통과")

        for no in range(1, len(chunk) + 1):
            out.append(_parse_result(by_no[no], model) if no in by_no else UNVERIFIED)
    return out
