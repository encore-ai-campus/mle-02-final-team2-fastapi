"""관세율 근거를 응답 모양으로 바꾸고, 고른 10자리 번호의 한국 세율을 답변에 붙인다.

세율은 DB 조회값(근거 문서의 rates)을 그대로 쓴다. LLM 이 만든 숫자를 쓰지 않는다.
"""

import re                                                                                                          # 품목번호 숫자 추출

from final_team2_fastapi.trade.engines.simple_project_graph.service.data_usage_service import fallback_notice      # 이전 연도 안내 문구


# ==============================================================
# 날짜 값을 YYYY-MM-DD 로 변환 (8자리가 아니면 None)
# ==============================================================
def _date(value: object) -> str | None:
    digits = re.sub(r"\D", "", str(value or ""))[:8]                                                               # 숫자만 앞 8자리
    return f"{digits[:4]}-{digits[4:6]}-{digits[6:]}" if len(digits) == 8 else None                                # 연-월-일 조립


# ==============================================================
# 값에서 숫자만 남김
# ==============================================================
def _digits(code: object) -> str:
    return re.sub(r"\D", "", str(code or ""))


# ==============================================================
# 근거 문서를 응답 모양으로 변환
# ==============================================================
def evidence_view(doc: dict) -> dict:
    view = {key: doc.get(key) for key in ("id", "kind", "title", "locator")}                                       # 모든 근거의 공통 항목
    if doc.get("kind") != "tariff":                                                                                # 관세율이 아니면
        return view | {"text": doc.get("text")}                                                                    # 공통 항목과 검색한 원문
    return view | {                                                                                                # 관세율 근거는 세율 정보 추가
        "fallbackYear": doc.get("fallback_year"),
        "territory": str(doc.get("id", "")).split(":")[1],                                                         # ID 의 두 번째 칸이 관세 영역
        "territoryName": doc.get("territory_name"),                                                                # 관세 영역 표시 이름
        "sourceAsOf": _date(doc.get("source_as_of")),
        "rates": [{"nationalCode": rate.get("national_code"), "nationalName": rate.get("national_name"),           # 세율 행을 camelCase 로
                   "rateKind": rate.get("rate_kind"), "rateKindName": rate.get("rate_kind_name"),
                   "value": rate.get("value"), "expression": rate.get("raw"), "agreement": rate.get("agreement"),
                   "validStart": _date(rate.get("valid_start")), "validEnd": _date(rate.get("valid_end")),
                   "validity": rate.get("validity")} for rate in doc.get("rates") or []],
    }


# ==============================================================
# 번호 하나의 한국 세율 안내 글 생성
# ==============================================================
def _section(code: str, doc: dict) -> str:
    rows = [rate for rate in [*(doc.get("rates") or []), *(doc.get("hidden_rates") or [])]                         # 화면용과 숨긴 세율을 함께 검사
            if _digits(rate.get("national_code")) == code]
    shown_code = f"{code[:4]}.{code[4:6]}-{code[6:]}"                                                              # 표시 형식 0000.00-0000
    head = f"### 고른 번호 {shown_code} 의 한국 수입 관세율"                                                                   # 안내 제목
    if not rows:                                                                                                   # 해당 번호의 세율이 없으면
        return f"{head}\n이 번호의 세율 자료가 없어요."                                                                        # 없음 안내
    basic: list[str] = []                                                                                          # 협정이 아닌 세율 줄
    agreements: dict[str, list[str]] = {}                                                                          # 세율 값 -> 협정 이름 목록
    for rate in rows:
        value = str(rate.get("value") or rate.get("raw") or "확인 필요")                                               # 표시할 세율
        if rate.get("agreement"):                                                                                  # 협정세율이면
            agreements.setdefault(value, []).append(str(rate["agreement"]))                                        # 같은 값끼리 묶음
        else:                                                                                                      # 일반 세율이면
            basic.append(f"- {rate.get('rate_kind_name') or rate.get('rate_kind') or '구분 미상'}: {value}")           # 구분 이름과 값
    lines = [head, *dict.fromkeys(basic)]                                                                          # 중복 줄 제거
    lines += [f"- 협정세율 {value}: {', '.join(dict.fromkeys(names))}" for value, names in agreements.items()]         # 협정세율은 값별 한 줄
    lines.append(f"원천 자료 기준일 {_date(doc.get('source_as_of')) or '확인되지 않음'} (법적 시행일이 아님). "                         # 기준일과 주의 문구
                 "협정세율은 원산지 기준과 증빙을 갖춘 경우에만 적용될 수 있어요.")
    return "\n".join(lines)                                                                                        # 줄 단위 글


# ==============================================================
# 고른 10자리 번호의 한국 세율을 답변에 덧붙임
# ==============================================================
def with_rates(answer: str | None, items: list[dict], documents: list[dict]) -> str | None:
    """번호를 10자리까지 정한 물품마다 한국 세율을 덧붙인다. 한국 관세율을 조회하지 않은 답은 그대로 둔다."""
    tariffs = {doc.get("id"): doc for doc in documents if doc.get("kind") == "tariff"}                             # ID -> 관세율 근거
    sections: list[str] = []                                                                                       # 덧붙일 안내 글
    for item in items:                                                                                             # 물품마다 확인
        code = _digits(((item.get("selected") or {}).get("NATIONAL") or {}).get("code"))                           # 정해진 국내 10자리 번호
        doc = tariffs.get(f"TARIFF:KOR:{code[:6]}")                                                                # 한국 세율 근거
        if item.get("status") == "DONE" and len(code) == 10 and doc:                                               # 결정이 끝난 10자리만
            sections.append(_section(code, doc))                                                                   # 안내 글 추가
    return "\n\n".join([answer, *dict.fromkeys(sections)]) if answer and sections else answer                      # 답과 안내가 모두 있을 때만 덧붙임


# ==============================================================
# 이전 연도 세율 사용 안내 목록
# ==============================================================
def fallback_notices(documents: list[dict]) -> list[str]:
    """이전 연도 세율을 보여 줄 때의 안내. 해당 없으면 빈 목록."""
    return list(dict.fromkeys(fallback_notice(doc["requested_year"], doc["fallback_year"])                         # 같은 문구는 한 번만
                              for doc in documents if doc.get("fallback_year")))
