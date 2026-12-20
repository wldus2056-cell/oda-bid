# ai_filter.py
import os
import json
import re
import requests
import time

from filters import build_pattern, normalize as _normalize

GEMINI_ENDPOINT_TMPL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

# Gemini 모델은 주기적으로 단종되므로(예: gemini-2.0-flash → 404) 후보를 순서대로 시도합니다.
# 특정 모델을 쓰고 싶으면 GEMINI_MODEL 환경변수(시크릿)로 지정하세요. 맨 앞에서 먼저 시도됩니다.
GEMINI_MODELS = [m for m in [
    os.environ.get("GEMINI_MODEL", "").strip(),
    "gemini-flash-latest",
    "gemini-flash-lite-latest",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
] if m]
GEMINI_MODELS = list(dict.fromkeys(GEMINI_MODELS))
_GEMINI_DEAD_MODELS: set[str] = set()  # 404가 난 모델은 이번 실행 동안 다시 시도하지 않음
_GEMINI_BUSY_COUNT: dict[str, int] = {}  # 과부하 재시도 실패 횟수 (2번 쌓이면 이번 실행에서 제외)

# 무료 한도(분당 요청 수)에 걸리지 않도록 Gemini 호출 사이에 최소 간격을 둠
GEMINI_MIN_INTERVAL_SEC = float(os.environ.get("GEMINI_MIN_INTERVAL_SEC", "7"))
# 분당 한도에 걸렸을 때(429) 같은 모델로 다시 시도하기 전 대기 시간
GEMINI_RATE_LIMIT_WAIT_SEC = 65
_gemini_last_call = 0.0


def _wait_gemini_slot() -> None:
    global _gemini_last_call
    gap = time.monotonic() - _gemini_last_call
    if _gemini_last_call and gap < GEMINI_MIN_INTERVAL_SEC:
        time.sleep(GEMINI_MIN_INTERVAL_SEC - gap)
    _gemini_last_call = time.monotonic()
DEEPSEEK_ENDPOINT = "https://api.deepseek.com/chat/completions"

# ==========================================
# 정규식 패턴 세팅
# ==========================================
# 1. 제외 키워드
EXCLUDE_KEYWORDS = [
    "유지보수", "정비사업", "도로포장", "CCTV", "청사", "사무용품", "단순 수출",
    "박람회", "전시회", "국내", "보도블럭", "조경", "방역", "경비용역", "폐기물", "인도 및 차도",
    "자격시험", "도배", "예방접종", "건강검진", "차량 임차", "구내식당", "사무환경", "기자재 공급", "기자재 도입", "기자재 구매", "제작 및 설치", "가구 제작", 
    "시스템 감리", "감리 용역", "건축물 개보수", "버스 공급", "항공권 구매", "단체보험", "단체 보험", "항공권", "항공권 구매", "비자 발급", "비자발급", "임직원", "보험 공급자",
    "하자소송", "법률대리", "변호사 선임", "체육시설", "안전경영", 
    "재외동포", "차세대동포", "해양법", "모국 초청", "채용 대행", "신규 채용", "렌터카", "차량 임차", "행사 대행", "개막식", "탁구", "마스터즈", "전시물 제작", "기념 특별전", 
    "세계기록유산", "인류무형유산", "상해보험", "달력", "정수기", "자동차보험", "가족캠프", "운동장", "교량", "안테나", "여행자보험", "전자공", "광고물", "대관 용역" ,"비탈면", "CODA", "화물",
    # 국내 시설 감리/관리/청소 용역
    "감리용역", "건축감리", "전기감리", "소방감리", "통신감리", "건설사업관리용역",
    "유지관리용역", "유지관리 용역", "청소용역", "청소 용역", "청소·관리", "청소관리", "졸음쉼터", "비점오염",
]
_EXCLUDE_PATTERN = build_pattern(EXCLUDE_KEYWORDS)

# 2. 핵심 ODA 키워드 (무조건 합격)
CORE_KEYWORDS = [
    "ODA", "공적개발원조", "KOICA", "EDCF", "수출입은행",  "개발협력", "국제협력", "종료평가", "PMC", "형성조사",
    "대외경제협력기금", "국제개발협력", "수원국", "무상원조", "한국국제보건의료재단", "KOFIH", "국제질병퇴치기금", 
    "다자개발은행", "MDB", "글로벌녹색성장기구", "GGGI", "경제발전경험공유사업", "KSP", "경제혁신파트너십프로그램", "EIPP", 
    "월드프렌즈코리아", "WFK", "글로벌 연수사업", "PMC 용역", "형성조사", "예비조사", "초청연수", "초청 연수", "기아대책",     
    # 다자개발은행 (MDB)
    "다자개발은행", "MDB", "세계은행", "World Bank", "WB", "아시아개발은행", "ADB", "아프리카개발은행", "AfDB", "미주개발은행", "IDB", "유럽부흥개발은행", "EBRD", "아시아인프라투자은행", "AIIB",
    
    # UN 및 국제기구
    "UNDP", "유엔개발계획", "UNICEF", "유니세프", "UNHCR", "유엔난민기구", "WHO", "세계보건기구", "WFP", "세계식량계획", "FAO", "식량농업기구", "ILO", "국제노동기구", "IOM", "국제이주기구", "UNIDO", "유엔공업개발기구", "UNEP", "유엔환경계획", "UNFPA", "유엔인구기금",

    # 국가
    "중저소득국", "LMIC", "하위중소득국", "최빈국", "최빈개발도상국", "LMICs", "군소도서개도국", "SIDS", "내륙개도국", "LLDC", "LLDCs", "취약국", "분쟁취약국", "FCV", "글로벌 사우스", "글로벌사우스", "LDC", "LDCs", "중고소득국", "상위중소득국"
]
_CORE_PATTERN = build_pattern(CORE_KEYWORDS, ignore_case=True)

# 3. 애매한 키워드 (전 세계 모든 개발도상국 목록 추가 - LLM 검증 필요)
AMBIGUOUS_KEYWORDS = [
    # 💡 ODA 실무 키워드 및 대륙명
   "기술협력", "개발지원", "조성사업", "강화사업", "구축사업", 
    "역량강화", "역량 강화", "마스터플랜", "타당성조사", "타당성 조사", "심층조사", "심층 조사", "기획조사", "기획 조사", "영향평가", "중간평가",
    "모니터링", "플랫폼", "정보시스템", "현대화", "전략계획", "로드맵", "기획지원", "평가",
    "개발도상국", "개도국", "아프리카", "아시아", "중남미", "오세아니아", "태평양", "CIS", "동유럽", "UNESCO", "유네스코",
    
    # 💡 OECD DAC 수원국 명단 (개발도상국)
    # [아시아]
    "네팔", "동티모르", "라오스", "미얀마", "방글라데시", "아프가니스탄", "캄보디아", "북한", 
    "몽골", "베트남", "부탄", "스리랑카", "인도", "파키스탄", "필리핀", "말레이시아", 
    "몰디브", "인도네시아", "중국", "태국",
    
    # [아프리카]
    "감비아", "기니", "기니비사우", "남수단", "니제르", "라이베리아", "레소토", "르완다", 
    "마다가스카르", "말라위", "말리", "모리타니아", "모잠비크", "베냉", "부룬디", "부르키나파소", 
    "상투메프린시페", "세네갈", "소말리아", "수단", "시에라리온", "앙골라", "에리트레아", 
    "에티오피아", "우간다", "잠비아", "중앙아프리카", "지부티", "차드", "코모로", "탄자니아", 
    "토고", "DR콩고", "콩고", "가나", "나이지리아", "모로코", "알제리", "에스와티니", 
    "이집트", "카메룬", "카보베르데", "코트디부아르", "케냐", "튀니지", "짐바브웨", "가봉", 
    "나미비아", "남아프리카공화국", "리비아", "모리셔스", "보츠와나", "세인트헬레나", "적도기니",
    
    # [중남미]
    "아이티", "니카라과", "볼리비아", "온두라스", "가이아나", "과테말라", "그레나다", 
    "도미니카", "멕시코", "몬트세랫", "베네수엘라", "벨리즈", "브라질", "세인트루시아", 
    "세인트빈센트", "수리남", "아르헨티나", "에콰도르", "엘살바도르", "자메이카", 
    "코스타리카", "콜롬비아", "쿠바", "파나마", "파라과이", "페루",
    
    # [중동/CIS/동유럽]
    "예멘", "시리아", "레바논", "요르단", "우즈베키스탄", "우크라이나", "키르기스스탄", 
    "이란", "타지키스탄", "북마케도니아", "몬테네그로", "몰도바", "벨라루스", "보스니아", 
    "팔레스타인", "세르비아", "아르메니아", "아제르바이잔", "알바니아", "이라크", "조지아", 
    "카자흐스탄", "코소보", "터키", "튀르키예", "투르크메니스탄",
    
    # [오세아니아]
    "솔로몬제도", "키리바시", "투발루", "마이크로네시아", "바누아투", "사모아", "토켈라우", 
    "파푸아뉴기니", "나우루", "피지", "마셜제도", "니우에", "왈리스푸투나"
]
_AMBIGUOUS_PATTERN = build_pattern(AMBIGUOUS_KEYWORDS)


# ==========================================
# 공통 프롬프트
# ==========================================
def _build_prompt(title: str, org: str, url: str = "") -> str:
    return f"""

너는 ODA(공적개발원조) 및 국제개발협력 컨설팅 전문 기업의 입찰 판별 AI다.
우리 회사는 아래 [수주 가능 사업 유형]에 해당하는 용역만 수주한다.

반드시 아래 순서대로 판별하라:
① [즉시 탈락 기준]을 먼저 확인 → 하나라도 해당하면 무조건 is_oda: false
② 탈락이 아닌 경우에만 [합격 기준] 확인

━━━━━━━━━━━━━━━━━━━━━━
【① 즉시 탈락 기준】 — 아래 중 하나라도 해당하면 무조건 false
━━━━━━━━━━━━━━━━━━━━━━

[A. 하드웨어·물품·시설]
기자재/물품/가구 공급, 전시물 제작·설치, 버스·차량 공급, 건축물 신축·개보수,
토목·도로·포장·조경 공사, 시스템 감리 용역

[B. 단순 행정·운영 지원]
채용 대행 (예: 'KOICA 신규 채용 대행'), 렌터카·차량 임차, 항공권 구매,
비자 발급 대행, 단체보험 공급자 선정, 변호사 선임·하자소송,
건물·시설 위탁운영, 구내식당, 경비·방역 용역

[C. 국내 행사·전시·문화·체육 용역]
국내 전시 기획·연출, 전시물 제작 및 설치, 국내 기념행사·특별전 운영,
개막식·부대행사 운영, 학술토론회·포럼 단순 행사대행,
탁구·스포츠 대회 운영 (예: '강릉세계마스터즈탁구선수권대회')

[D. 유네스코·유니세프 등 국제기구 명칭을 쓴 국내 사업]
유네스코 세계기록유산·인류무형유산 등재 신청/전략 수립,
유네스코 창의도시 행사, 유네스코 생태탐방로 조성,
유니세프·WHO 국내 캠페인, 유네스코 센터 차량 임차 등
※ 기관 이름이 ODA 기관(KOICA, 유네스코 등)이더라도 내용이 국내 행정·운영이면 탈락

[E. 비ODA 목적 교류·연수]
재외동포/차세대동포 모국 초청, 해양법 아카데미,
특정 직군 단순 해외연수 (교통공무원 초청, 수도관계자 초청 등),
ODA 컨설팅과 무관한 단발성 교류 행사

[F. 동음이의어·국내 지명·일반명사 오인]
'인도(보행로)', '가나(출판사/식품)', '차드(인명)' 등 개발도상국명이 아닌 용례,
국내 지자체 사업에 국가명이 우연히 포함된 경우

━━━━━━━━━━━━━━━━━━━━━━
【② 합격 기준】 — 탈락이 아닌 경우에만 아래 해당 여부 확인
━━━━━━━━━━━━━━━━━━━━━━

[1. ODA 사업 기획·조사·평가·연구 용역]
형성조사, 타당성조사(F/S), 심층조사, 기획조사, 전략평가, 성과관리, 모니터링,
역량진단, 중장기 로드맵·마스터플랜 수립, 패키지사업 기획, 평가 연구
- 합격 예시: '라오스 암 검진 역량강화 형성조사', '우크라이나 공항 마스터플랜',
  'ODA 시행기관 역량진단', '다지역 유사 ODA 사업 평가', 'ODA 무상사업 성과관리 연구'

[2. ODA 사업 수행(PMC) 및 소프트웨어·IT 구축]
PMC 용역, 지적DB·토지정보 플랫폼 구축, 정보시스템 개발, 스마트시티·교통(ITS),
모빌리티 전략 수립, 스마트 솔루션 시범구축, 수산·농업 개발 연구용역
- 합격 예시: '우즈베키스탄 스마트 버스체계 구축', '탄자니아 지적DB 플랫폼 구축',
  '방글라데시 토지가격 정보시스템 개발', '콜롬비아 모빌리티 스마트 솔루션 시범구축'

[3. 개도국 대상 ODA 역량강화 및 초청연수 운영]
ODA 시행기관 역량강화 프로그램, 국제협력센터 초청연수 운영 대행,
개도국 전문 인력 역량강화, ODA 역량강화 교육 운영
- 합격 예시: '2026년 국제협력센터 초청연수 운영 대행',
  '국제개발협력(ODA) 역량강화 프로그램 운영 용역',
  '감염병 신속대응 인재양성 후속사업 기획지원'

입력 정보:
- 공고명: {title}
- 수요기관: {org}
- 링크: {url}

위 기준을 바탕으로 분석하여, 결과를 반드시 아래 JSON 한 줄만 반환:
{{"is_oda": true/false, "reason": "40자 이내 구체적 판단 근거"}}
""".strip()



# ==========================================
# Gemini 공통 호출 (모델 자동 선택)
# ==========================================
def _gemini_generate(prompt: str, max_tokens: int) -> tuple[str, str] | None:
    """Gemini로 텍스트 생성. 성공 시 (응답 텍스트, 모델명), 실패 시 None (→ DeepSeek로 폴백)"""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None

    for model in GEMINI_MODELS:
        if model in _GEMINI_DEAD_MODELS:
            continue

        config = {"temperature": 0.0, "maxOutputTokens": max_tokens}
        if model.startswith("gemini-2.5"):
            # 2.5 계열은 기본으로 '생각' 토큰을 써서 짧은 출력 한도를 다 소모하므로 끔
            config["thinkingConfig"] = {"thinkingBudget": 0}
        else:
            # 그 이후 모델은 생각 토큰을 끌 수 없을 수 있어 출력 한도를 넉넉히
            config["maxOutputTokens"] = max(max_tokens, 2048)

        r = None
        rate_limited_once = False
        attempt = 0
        while attempt < 3:
            _wait_gemini_slot()
            try:
                r = requests.post(
                    GEMINI_ENDPOINT_TMPL.format(model=model),
                    params={"key": api_key},
                    headers={"Content-Type": "application/json"},
                    json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": config},
                    timeout=120,
                )
            except Exception as e:
                print(f"   ㄴ[Gemini {model} 예외 {type(e).__name__}] (시도 {attempt + 1}/3)")
                r = None
            # 분당 한도(429)는 1분 남짓 기다리면 풀리므로 한 번은 같은 모델로 재시도
            if r is not None and r.status_code == 429 and not rate_limited_once:
                rate_limited_once = True
                print(f"   ㄴ[Gemini {model} 한도초과(429)] {GEMINI_RATE_LIMIT_WAIT_SEC}초 대기 후 재시도")
                time.sleep(GEMINI_RATE_LIMIT_WAIT_SEC)
                continue
            # 일시적 과부하(5xx)나 네트워크 오류면 잠시 쉬고 같은 모델 재시도
            if r is not None and r.status_code < 500:
                break
            attempt += 1
            if attempt < 3:
                time.sleep(5 * attempt)

        if r is None or r.status_code >= 500:
            code = "예외" if r is None else r.status_code
            print(f"   ㄴ[Gemini {model} 일시 오류 {code}, 재시도 실패] → 다음 모델 시도")
            _GEMINI_BUSY_COUNT[model] = _GEMINI_BUSY_COUNT.get(model, 0) + 1
            if _GEMINI_BUSY_COUNT[model] >= 2:
                _GEMINI_DEAD_MODELS.add(model)
            continue

        if r.status_code == 404:
            print(f"   ㄴ[Gemini {model} 없음(404)] → 다음 모델 시도")
            _GEMINI_DEAD_MODELS.add(model)
            continue
        if r.status_code == 429:
            # 기다려도 계속 한도초과면 일일 한도로 보고 다음 모델로 (한도는 모델마다 따로 잡힘)
            detail = " ".join(r.text.split())[:200]
            print(f"   ㄴ[Gemini {model} 한도초과(429)] {detail} → 다음 모델 시도")
            _GEMINI_DEAD_MODELS.add(model)
            continue
        if not r.ok:
            detail = " ".join(r.text.split())[:200]
            print(f"   ㄴ[Gemini {model} 오류 {r.status_code}] {detail} → DeepSeek로 폴백")
            return None

        try:
            parts = r.json()["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
        except (KeyError, IndexError, ValueError, TypeError):
            print(f"   ㄴ[Gemini {model} 응답 형식 이상] → DeepSeek로 폴백")
            return None
        return text, model

    print("   ㄴ[Gemini 사용 가능한 모델 없음] → DeepSeek로 폴백")
    return None


# ==========================================
# OpenRouter 호출 (유료, 1순위)
# ==========================================
OPENROUTER_ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
# 앞에서부터 시도하며, 실패하면 OpenRouter가 자동으로 다음 모델로 넘김 (OPENROUTER_MODELS로 변경 가능)
# (GitHub Actions는 등록하지 않은 시크릿을 빈 문자열로 넘기므로 빈 값이면 기본 목록 사용)
OPENROUTER_DEFAULT_MODELS = "anthropic/claude-haiku-5.5,deepseek/deepseek-v4.1-flash,openai/gpt-5.6-luna"
OPENROUTER_MODELS = [m.strip() for m in (
    os.environ.get("OPENROUTER_MODELS", "").strip() or OPENROUTER_DEFAULT_MODELS
).split(",") if m.strip()]


_OPENROUTER_DISABLED = False  # 키 오류/크레딧 부족이면 이번 실행 동안 다시 시도하지 않음


def _openrouter_key() -> str:
    return (os.environ.get("OPENROUTER_GEARUP_API_KEY") or os.environ.get("OPENROUTER_API_KEY") or "").strip()


def _openrouter_generate(prompt: str, max_tokens: int) -> tuple[str, str] | None:
    """OpenRouter로 텍스트 생성. 성공 시 (응답 텍스트, 실제 사용 모델), 실패 시 None"""
    global _OPENROUTER_DISABLED
    api_key = _openrouter_key()
    if not api_key or _OPENROUTER_DISABLED:
        return None

    body = {
        "model": OPENROUTER_MODELS[0],
        "models": OPENROUTER_MODELS,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.0,
        "max_tokens": max(max_tokens, 1024),
    }
    for attempt in range(2):
        try:
            r = requests.post(
                OPENROUTER_ENDPOINT,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=body,
                timeout=120,
            )
        except Exception as e:
            print(f"   ㄴ[OpenRouter 예외 {type(e).__name__}] (시도 {attempt + 1}/2)")
            time.sleep(5)
            continue

        if r.status_code in (429,) or r.status_code >= 500:
            print(f"   ㄴ[OpenRouter 일시 오류 {r.status_code}] (시도 {attempt + 1}/2)")
            time.sleep(10)
            continue
        if not r.ok:
            # 402(크레딧 부족), 401(키 오류) 등은 재시도해도 소용없음
            detail = " ".join(r.text.split())[:200]
            print(f"   ㄴ[OpenRouter 오류 {r.status_code}] {detail} → Gemini로 폴백")
            if r.status_code in (401, 402, 403):
                _OPENROUTER_DISABLED = True
            return None

        try:
            data = r.json()
            text = (data["choices"][0]["message"].get("content") or "").strip()
        except (KeyError, IndexError, ValueError, TypeError):
            print("   ㄴ[OpenRouter 응답 형식 이상] → Gemini로 폴백")
            return None
        if not text:
            print("   ㄴ[OpenRouter 빈 응답] → Gemini로 폴백")
            return None
        return text, data.get("model") or OPENROUTER_MODELS[0]

    print("   ㄴ[OpenRouter 재시도 실패] → Gemini로 폴백")
    return None


# ==========================================
# DeepSeek 직접 호출 (최후 순위)
# ==========================================
def _deepseek_generate(prompt: str, max_tokens: int) -> tuple[str, str] | None:
    api_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        r = requests.post(
            DEEPSEEK_ENDPOINT,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
            json={
                "model": "deepseek-chat",
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.0,
                "max_tokens": max_tokens,
            },
            timeout=60,
        )
        if not r.ok:
            print(f"   ㄴ[DeepSeek 오류 {r.status_code}]")
            return None
        return r.json()["choices"][0]["message"]["content"], "deepseek-chat"
    except Exception as e:
        print(f"   ㄴ[DeepSeek 예외 {type(e).__name__}]")
        return None


# ==========================================
# 범용 LLM JSON 호출 (국내/국외 공통)
# 순서: OpenRouter(유료, 안정적) → Gemini(무료, 한도/과부하 잦음) → DeepSeek
# ==========================================
def _extract_json(text: str) -> dict | None:
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        return None
    try:
        obj = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None
    return obj if isinstance(obj, dict) else None


def clean_text(text: str) -> str:
    """AI 응답 문구의 가운뎃점(·, ㆍ)을 쉼표로 바꿈 (알림 문구 표기 통일)"""
    return text.replace(" · ", ", ").replace("·", ", ").replace("ㆍ", ", ")


def _model_label(provider: str, model: str) -> str:
    return f"{provider}:{model.split('/')[-1]}" if provider == "OpenRouter" else provider


def ask_llm_json(prompt: str, max_tokens: int = 400) -> tuple[dict | None, str | None]:
    """프롬프트를 보내고 (파싱된 JSON dict, 사용한 모델 표시명) 반환. 모두 실패하면 (None, None)"""
    for provider, generate in (
        ("OpenRouter", _openrouter_generate),
        ("Gemini", _gemini_generate),
        ("DeepSeek", _deepseek_generate),
    ):
        result = generate(prompt, max_tokens)
        if result is None:
            continue
        obj = _extract_json(result[0])
        if obj is not None:
            return obj, _model_label(provider, result[1])
        print(f"   ㄴ[{provider} JSON 파싱 실패] → 다음 순위로")
    return None, None


# ==========================================
# 국내 공고 LLM 판별
# ==========================================
def _is_oda_project_llm(title: str, org: str = "", url: str = "") -> tuple[bool, str]:
    obj, model = ask_llm_json(_build_prompt(title, org), max_tokens=300)
    if obj is None:
        # 최후: 그냥 탈락 (국내 공고는 양이 많아 미검증 통과시키지 않음)
        return (False, "🛑 [전체실패] 모든 AI 호출 실패")
    is_oda = obj.get("is_oda", False)
    if isinstance(is_oda, str):
        is_oda = is_oda.strip().lower() == "true"
    reason = clean_text(str(obj.get("reason", "")).strip())[:60] or "근거 없음"
    return (bool(is_oda), f"🤖 [{model}] {reason}")


# ==========================================
# 하이브리드 필터 진입점 (main.py에서 호출됨)
# ==========================================
def gemini_is_oda(title: str, org: str = "", url: str = "") -> tuple[bool, str]:
    """
    4단계 하이브리드 필터링 컨트롤러
    """
    if not title:
        return (False, "제목 없음")
        
    norm = _normalize(title)  # '수원국토' 등 오인되는 고유명사 제거

    # 1단계: 제외 키워드가 있으면 즉시 버림
    m = _EXCLUDE_PATTERN.search(norm)
    if m:
        return (False, f"🛑 [1차 탈락] 제외 키워드 포함({m.group(0)})")

    # 2단계: 핵심 ODA 키워드가 있으면 즉시 합격
    m = _CORE_PATTERN.search(norm)
    if m:
        return (True, f"⚡관련 ODA 키워드 포함({m.group(0)})")

    # 3단계: 애매한 국가명/단어가 포함된 경우에만 LLM에게 질문 (정확도 확보)
    if _AMBIGUOUS_PATTERN.search(norm):
        print(f"   ㄴ[검증] '{title[:20]}...' -> 애매한 키워드 감지. LLM 호출!")
        return _is_oda_project_llm(title, org, url)
        
    # 4단계: 위 3개 조건에 모두 해당하지 않으면 ODA 사업이 아님
    return (False, "🛑 [탈락] 관련 키워드 없음")


# ==========================================
# 간단한 로컬 테스트 코드
# ==========================================
if __name__ == "__main__":
    # 환경 변수에 API 키가 세팅되어 있어야 3단계 LLM이 정상 작동합니다.
    test_titles = [
        "2024년 르완다 농업기술 역량강화 ODA 사업",      # 2단계에서 즉시 True
        "종로구 율곡로 보행 인도 및 차도 정비사업",        # 1단계에서 즉시 False
        "2025년 인도네시아 직업훈련원 건립 타당성 조사",   # 3단계로 넘어가서 LLM 호출
        "서울시 CCTV 유지보수 용역",                     # 1단계에서 즉시 False
        "신규 지급 수단 도입을 위한 시스템 구축 용역"      # 3단계로 넘어가서 LLM이 False 처리해야 함
    ]

    print("--- 하이브리드 필터링 테스트 시작 ---\n")
    for t in test_titles:
        is_oda, reason = gemini_is_oda(title=t)
        print(f"공고명: {t}")
        print(f"결 과: {is_oda} | 사유: {reason}")
        print("-" * 50)
