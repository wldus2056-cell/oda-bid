# 🌍 오다(ODA)주웠다 봇

나라장터(G2B)에 올라오는 수천 건의 공고 중, 팀세일러스의 타겟인 **ODA(국제개발협력) 관련 사업**만 정확하게 솎아내어 디스코드로 알려주는 자동화 봇입니다. 

단순 키워드 매칭의 한계를 극복하기 위해 **[1차 정규식 키워드 필터링 + 2차 LLM(AI) 문맥 분석]**이라는 하이브리드 필터링 시스템을 도입하여 오탐지율을 최소화했습니다.

## ✨ 주요 기능 (Key Features)

* **투트랙(Two-Track) 공고 수집**
  * 📢 **본공고 (입찰공고):** 매일 신규 입찰 공고를 수집 (파란색 띠)
  * 🔔 **사전공고 (사전규격공고):** 본공고가 뜨기 전 규격 검토 단계의 용역 사업을 남들보다 빠르게 수집 (초록색 띠)
* **🌐 국외 발주처 공고 (MDB/국제기구)**
  * World Bank 조달공고 중 컨설팅 관심표명요청(REOI)을 매일 수집 (보라색 띠)
  * EBRD 홈페이지 공개 조달공고 수집 (청록색 띠). EBRD 사업 조달 대부분은 ECEPP에만 게시되어 여기서는 일부만 잡힘
  * AIIB 공개 조달 데이터에서 컨설팅 관심표명(REOI) 수집 (파란색 띠). 공고명이 따로 없어 사업명으로 표시, 링크는 공고문 PDF
  * IsDB 홈페이지 조달공고 목록에서 진행 중인 컨설팅 공고(EOI, 컨설팅성 SPN) 수집 (초록색 띠), 공고일은 상세페이지에서 확인
  * IDB(미주개발은행) 공식 오픈데이터 API에서 컨설팅 관심표명(EOI) 수집 (분홍색 띠, 정정 공고 제외)
  * TED(EU 조달 포털) 공식 API에서 EIB, EU 집행위 대외원조, GIZ, Expertise France, Enabel의 EU 역외 용역 공고 수집 (노란색 띠). 국적 제한 등 참가자격은 공고문에서 확인 필요
  * UNDP 공식 RSS 피드에서 공고 수집 (진한 파란색 띠, 러시아어 등 제목이 깨진 공고는 제외)
  * ADB 공식 RSS는 2026년 4월 이후 갱신이 멈춰 사용하지 않음
  * ADB CMS, EBRD ECEPP, UNGM, AfDB, IFAD, GGGI(In-tend 포털)는 사이트가 자동 접속을 차단하거나 robots.txt 또는 이용약관으로 금지하고 있어 수집하지 않음
  * 개인 컨설턴트 채용(INDV), 회계감사, 시공감리 등은 규칙으로 먼저 걸러내고, 남은 공고는 AI가 회사 수주 분야 적합 여부를 판별하며 공고명과 국가명을 한국어로 번역
  * 최근 2일(`INTL_LOOKBACK_DAYS`, 세계은행, AIIB, IsDB는 등록이 늦어 5일 `INTL_LOOKBACK_DAYS_WB`) 공고를 매 실행마다 다시 판별해 알림 (이미 알린 공고도 기간 안이면 다시 표시), 마감 임박순 정렬
  * Actions 탭에서 수동 실행(Run workflow) 시 `only_intl`을 체크하면 국외 공고만 실행
* **하이브리드 AI 필터링 (Hybrid Filtering)**
  * **1차 그물망 (`filters.py`):** 파이썬 정규식을 통해 ODA 관련 단어, 전 세계 개도국 명단, 실무 키워드가 하나라도 포함된 공고만 1차로 빠르게 추출 (비용 0원, 초고속)
  * **2차 AI 판별 (`ai_filter.py`):** 1차를 통과한 애매한 공고들을 AI에게 넘겨, "단순 행정/물품/교류행사"인지 "진성 ODA 컨설팅 용역"인지 문맥을 파악해 최종 선별 (OpenRouter → Gemini → DeepSeek 순서로 시도)
* **완전 자동화 (GitHub Actions)**
  * 별도의 서버 없이 GitHub Actions의 Cron 스케줄러를 통해 매일 정해진 시간(오전 11시경)에 본공고와 사전공고 봇이 연속으로 실행됨

## 🗂️ 파일 구조 (File Structure)

* `main.py` : 본공고(입찰공고) 수집 및 알림 메인 실행 파일
* `main_pre.py` : 사전규격공고(용역) 수집 및 알림 메인 실행 파일
* `main_intl.py` : 국외 발주처(WB 등) 공고 수집 및 알림 메인 실행 파일
* `intl_sources/` : 국외 발주처별 수집 모듈 (`worldbank.py`, `ebrd.py`, `SOURCES`에 등록)
* `intl_filter.py` : 국외 공고 필터 (규칙 기반 1차 + AI 적합도 판별 및 한글 번역 2차)
* `g2b.py` : 공공데이터포털(나라장터) API 통신 및 데이터 페칭(Fetching) 담당
* `filters.py` : 1차 키워드 필터링 (ODA 핵심 용어, 기관명, 개도국 리스트 총망라)
* `ai_filter.py` : 2차 AI 필터링 (LLM 프롬프트 세팅 및 OpenRouter/Gemini/DeepSeek API 호출)
* `discord_notify.py` : 디스코드 웹후크(Webhook) 메시지 전송 모듈
* `.github/workflows/run_bot.yml` : 자동 실행 스케줄 및 환경 변수(Secrets) 세팅 파일

## ⚙️ 설정 및 실행 방법 (Setup)

이 봇을 포크(Fork)하거나 새 환경에서 세팅하려면 아래의 **API Keys**가 필요합니다. GitHub 저장소의 `Settings` > `Secrets and variables` > `Actions`에 다음 변수들을 등록하세요.

1. `G2B_API_KEY`: 공공데이터포털 나라장터 입찰공고 & 사전규격공고(용역) API 활용 승인 키
2. `DISCORD_WEBHOOK_URL`: 알림을 받을 디스코드 채널의 웹후크 URL
3. `OPENROUTER_GEARUP_API_KEY`: OpenRouter API 키 (1순위 AI 판별기, 유료지만 하루 몇 원 수준)
   * 기본 모델: `anthropic/claude-haiku-5.5` → `deepseek/deepseek-v4.1-flash` → `openai/gpt-5.6-luna` 순서 (OpenRouter가 자동 전환). 바꾸려면 `OPENROUTER_MODELS` 시크릿에 쉼표로 구분해 지정
4. `GEMINI_API_KEY`: Google Gemini API 키 (2순위, 무료 한도 내 사용)
5. `DEEPSEEK_API_KEY`: DeepSeek API 키 (3순위 최후 폴백)
6. `GEMINI_MODEL` (선택): 사용할 Gemini 모델 이름. 없으면 `gemini-flash-latest`, `gemini-flash-lite-latest`, `gemini-2.5-flash`, `gemini-2.5-flash-lite` 순서로 시도하며, 단종(404)이거나 일시 과부하(503)가 계속되는 모델은 자동으로 건너뜀
7. `DISCORD_WEBHOOK_URL_INTL` (선택): 국외 공고를 별도 채널로 받고 싶을 때의 웹후크 URL. 없으면 `DISCORD_WEBHOOK_URL`로 전송

> World Bank 공고 API는 인증키가 필요 없습니다.

## 🛠️ 유지보수 가이드 (Maintenance)

* **엉뚱한 고유명사가 키워드로 오인될 때:** `filters.py`의 `FALSE_POSITIVE_PHRASES`에 추가하세요 (예: '수원국토'가 '수원국'으로 오인). 영문 약어는 단어 단위로만 매칭되므로 'PILOT' 안의 'ILO' 같은 오탐은 자동으로 걸러집니다.
* **Gemini 무료 한도:** 호출 사이에 7초(`GEMINI_MIN_INTERVAL_SEC`) 간격을 두고, 한도초과(429)가 나면 65초 기다렸다가 한 번 더 시도한 뒤 다음 모델로 넘어갑니다.
* **새로운 타겟 국가나 기관이 생겼을 때:** `filters.py`의 리스트에 단어를 추가하세요.
* **국외 공고 판별 기준을 바꾸고 싶을 때:** `intl_filter.py`의 `EXCLUDE_KEYWORDS`(확실한 제외) 또는 `_build_prompt`의 적합/부적합 기준을 수정하세요.
* **국외 발주처를 추가할 때:** `intl_sources/`에 `fetch(since)`를 가진 모듈을 만들고 `intl_sources/__init__.py`의 `SOURCES`에 등록하세요. 반환 형식은 `__init__.py` 주석을 참고하세요.
* **자꾸 엉뚱한(필요 없는) 공고가 AI를 통과할 때:** `ai_filter.py`의 `prompt` (즉시 탈락 기준) 부분에 해당 공고의 패턴이나 예시를 추가하여 AI를 재학습시키세요.
