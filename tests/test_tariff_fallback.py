"""새해 세율 자료가 없을 때 이전 연도 자료를 쓰는지. 외부 호출은 없다."""

import importlib
from types import SimpleNamespace

import pytest

from final_team2_fastapi.trade.engines.simple_project_graph.service.data_usage_service import (
    DataUsagePolicy, read_with_fallback)

ENGINES = ["simple", "simple_graph", "simple_project", "simple_project_graph"]


def policy(*years):
    return DataUsagePolicy([{"usage_no": number, "source_artifact_id": f"A{year}", "data_kind_cd": "TARIFF_RATE",
                             "data_usage_cd": "CONDITIONAL", "release_key": year, "load_state_cd": "VERIFIED",
                             "sql_allowed": 1, "rag_allowed": 1} for number, year in enumerate(years)])


def test_latest_year_is_used_only_forward():
    only_2026 = policy("2026")
    assert only_2026.tariff_sources(["A2026"], "20270101")[:2] == (["A2026"], None)
    assert only_2026.fallback_year(["A2026"], "20270101") == "2026"
    assert only_2026.fallback_year(["A2026"], "20261231") is None
    assert only_2026.fallback_year(["A2026"], "20250601") is None
    assert only_2026.fallback_year([], "20270101") is None


def test_new_year_data_turns_fallback_off():
    both = policy("2026", "2027")
    assert both.tariff_sources(["A2026", "A2027"], "20270101")[:2] == (["A2027"], None)
    assert both.fallback_year(["A2026", "A2027"], "20270101") is None


def test_rows_are_read_at_year_end_and_marked():
    asked = []

    def read(territories, day):
        asked.append((territories, day))
        return {("KOR", "850760"): [{}]}

    rates = read_with_fallback(policy("2026"), {"KOR": ["A2026"]}, "20270101", read)
    assert asked == [(["KOR"], "20261231")]
    assert rates[("KOR", "850760")] == [{"fallback_year": "2026", "requested_year": "2027"}]


@pytest.mark.parametrize("engine", ENGINES)
def test_every_engine_reads_with_fallback(engine):
    service = importlib.import_module(f"final_team2_fastapi.trade.engines.{engine}.service.trade_search_service")
    search = object.__new__(service.TradeSearchService)
    asked = []
    search.repository = SimpleNamespace(tariff_artifacts=lambda codes: {code: ["A2026"] for code in codes},
                                        rates_for=lambda *args: asked.append(args[3]) or {})
    search._policy = policy("2026")          # policy 속성이 읽는 값
    search._last_rates = None
    search._plan_artifacts = {}
    search.read_rates(["KOR"], ["850760"], "20270101")
    assert asked == ["20261231"]
