"""새해 세율 자료가 없을 때 이전 연도 자료를 쓰는지. 외부 호출은 없다."""

from types import SimpleNamespace  # 가짜 저장소

import pytest  # 테스트 도구

from final_team2_fastapi.trade.core.engine import Engine                                    # 실행 중인 엔진
from final_team2_fastapi.trade.core.service import trade_followup_service, trade_form_reference_service
from final_team2_fastapi.trade.core.service.data_usage_service import (                     # 세율 사용 정책
    DataUsagePolicy, read_with_fallback)
from final_team2_fastapi.trade.core.service.trade_search_service import TradeSearchService  # 검색 서비스


# ==============================================================
# 지정 연도의 세율 자료만 있는 정책 생성
# ==============================================================
def policy(*years):
    return DataUsagePolicy([{"usage_no": number, "source_artifact_id": f"A{year}", "data_kind_cd": "TARIFF_RATE",
                             "data_usage_cd": "CONDITIONAL", "release_key": year, "load_state_cd": "VERIFIED",
                             "sql_allowed": 1, "rag_allowed": 1} for number, year in enumerate(years)])


# ==============================================================
# 최신 연도 자료는 다음 해로만 이어 쓰는지
# ==============================================================
def test_latest_year_is_used_only_forward():
    only_2026 = policy("2026")
    assert only_2026.tariff_sources(["A2026"], "20270101")[:2] == (["A2026"], None)
    assert only_2026.fallback_year(["A2026"], "20270101") == "2026"
    assert only_2026.fallback_year(["A2026"], "20261231") is None
    assert only_2026.fallback_year(["A2026"], "20250601") is None
    assert only_2026.fallback_year([], "20270101") is None


# ==============================================================
# 새 연도 자료가 있으면 대체하지 않는지
# ==============================================================
def test_new_year_data_turns_fallback_off():
    both = policy("2026", "2027")
    assert both.tariff_sources(["A2026", "A2027"], "20270101")[:2] == (["A2027"], None)
    assert both.fallback_year(["A2026", "A2027"], "20270101") is None


# ==============================================================
# 이전 연도 말일로 읽고 표시하는지
# ==============================================================
def test_rows_are_read_at_year_end_and_marked():
    asked = []                                    # 읽기 호출 기록

    # ==============================================================
    # 호출 조건을 기록하는 가짜 읽기 함수
    # ==============================================================
    def read(territories, day):
        asked.append((territories, day))
        return {("KOR", "850760"): [{}]}

    rates = read_with_fallback(policy("2026"), {"KOR": ["A2026"]}, "20270101", read)
    assert asked == [(["KOR"], "20261231")]
    assert rates[("KOR", "850760")] == [{"fallback_year": "2026", "requested_year": "2027"}]


# ==============================================================
# 검색 서비스가 대체 조회를 쓰는지
# ==============================================================
def test_search_reads_with_fallback():
    search = object.__new__(TradeSearchService)
    asked = []
    search.repository = SimpleNamespace(tariff_artifacts=lambda codes: {code: ["A2026"] for code in codes},
                                        rates_for=lambda *args: asked.append(args[3]) or {})
    search._policy = policy("2026")                                                           # policy 속성이 읽는 값
    search._last_rates = None
    search._plan_artifacts = {}
    search.read_rates(["KOR"], ["850760"], "20270101")
    assert asked == ["20261231"]


# ==============================================================
# 이어 묻기가 DB 에서 읽는 세율: 2027년에도 2026년 자료가 안내와 함께 나오는지 (두 엔진)
# ==============================================================
@pytest.mark.parametrize("engine, database", [("simple_project", "oracle"), ("simple_project_graph", "neo4j")])
def test_follow_up_rates_use_last_year_data(monkeypatch, engine, database):
    asked = []
    row = {"national_code": "8507601000", "rate_kind": "A", "value": "8%"}
    repository = SimpleNamespace(
        load_policy=lambda: policy("2026"),
        tariff_artifacts=lambda territories: {"KOR": ["A2026"]},
        rates_for=lambda *args: asked.append(args[3]) or ({("KOR", "850760"): [{}]} if args[3] <= "20261231" else {}),
        tariff_document=lambda *args: {"rates": [row]} if args[3] else None,
        close=lambda: None)
    monkeypatch.setattr(trade_form_reference_service, "today_text", lambda: "20270103")
    trade_form_reference_service.read_korean_rates.cache_clear()

    with Engine(engine, lambda: repository, database).use():
        lines = trade_followup_service.rate_lines("8507601000", [])
    trade_form_reference_service.read_korean_rates.cache_clear()     # 가짜 값이 다른 시험에 남지 않게

    assert asked == ["20261231"]
    assert len(lines) == 2 and "8%" in lines[0]
    assert "2027년 세율 자료 반영 전, 2026년 기준" in lines[1]

    found = SimpleNamespace(related=True, answer="기본세율은 8% 예요.")
    monkeypatch.setattr(trade_followup_service, "ask_structured", lambda *args: found)
    answer = trade_followup_service.answer_follow_up(None, "\n".join(lines), ["관세율은?"])
    assert answer.startswith(found.answer) and answer.count("2027년 세율 자료 반영 전") == 1
