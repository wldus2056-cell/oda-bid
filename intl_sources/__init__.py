# intl_sources — 국외 발주처(MDB/국제기구) 입찰공고 수집 모듈 모음
#
# 각 소스 모듈은 fetch(since: date) -> list[dict] 를 제공하고,
# 아래 공통 포맷(정규화된 dict)으로 공고를 반환합니다.
#
#   source       : 발주처 약칭 (예: "WB")
#   source_name  : 발주처 표시명 (예: "World Bank")
#   id           : 발주처 내 고유 공고 ID (중복 알림 방지 키)
#   title        : 공고명 (원문)
#   notice_type  : 공고 유형 (예: "Request for Expression of Interest")
#   method       : 선정 방식 코드 (예: "QCBS", "CQS", "INDV")
#   method_name  : 선정 방식 이름
#   country      : 대상 국가/지역
#   project_id   : 발주처 사업 ID
#   project_name : 발주처 사업명
#   org          : 발주(시행)기관
#   published    : 공고일 (datetime.date)
#   deadline     : 제출 마감일 (datetime.date 또는 None)
#   deadline_text: 마감 표시용 문자열
#   url          : 공고 상세 링크
#   project_url  : 사업 상세 링크
#
# 새 발주처를 추가하려면 이 폴더에 모듈을 만들고 SOURCES 에 등록하세요.

from . import aiib, ebrd, idb, isdb, ted, undp, worldbank

SOURCES = [
    worldbank,
    ebrd,
    aiib,
    isdb,
    idb,
    ted,
    undp,
]
