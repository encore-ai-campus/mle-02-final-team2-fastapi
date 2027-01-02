"""구조를 바꿔도 지켜야 하는 것: 엔진마다 로그 위치와 추적 이름이 지금과 같고, 캐시가 섞이지 않는다.

캐시 분리는 두 엔진을 한 프로세스에서 같이 돌릴 때의 필수 조건이다. 외부 접속은 하지 않는다.
"""

import importlib                   # 엔진별 모듈 import
from datetime import date          # 로그 폴더 날짜
from pathlib import Path           # 파일 경로
from types import SimpleNamespace  # 가짜 저장소

import pytest  # 테스트 도구

from final_team2_fastapi.trade.core import config as paths         # 로그 경로
from final_team2_fastapi.trade.core import detail_log, tracing     # 상세 로그, 추적
from final_team2_fastapi.trade.core.service import trade_form_reference_service, trade_search_service
from final_team2_fastapi.trade.core.engine import Engine, current  # 실행 중인 엔진

ROOT = Path(__file__).resolve().parents[1]            # 저장소 루트
ENGINES = ("simple_project", "simple_project_graph")


# ==============================================================
# 엔진 하나의 설정 모듈
# ==============================================================
def engine_config(engine: str):
    return importlib.import_module(f"final_team2_fastapi.trade.engines.{engine}.config")


# ==============================================================
# 엔진이 쓰는 검색·자료 조회 모듈
# ==============================================================
def engine_module(engine: str, name: str):
    return importlib.import_module(f"final_team2_fastapi.trade.engines.{engine}.{name}")


# ==============================================================
# 로그 파일의 위치와 이름
# ==============================================================
@pytest.mark.parametrize("engine, replay", [("simple_project", "replay.sql"),
                                            ("simple_project_graph", "replay.cypher")])
def test_log_paths(monkeypatch, engine, replay):
    monkeypatch.delenv("TRADE_LOG_SUBDIR", raising=False)
    base = ROOT / "logs" / "trade_compliance_assistant" / engine / "pytest"
    day = date(2027, 1, 2)
    replay_path = paths.sql_log_path if replay.endswith("sql") else paths.cypher_log_path

    assert engine_config(engine).LOG_MODULE == engine
    with engine_module(engine, "engine").ENGINE.use():
        assert paths.performance_log_path(day) == base / "2027-01-02" / "performance.log"
        assert paths.error_log_path(day) == base / "2027-01-02" / "error.log"
        assert replay_path(day) == base / "2027-01-02" / replay
        assert paths.trace_log_path() == base / "trace.jsonl"


# ==============================================================
# 추적에 붙는 이름과 구분 값
# ==============================================================
@pytest.mark.parametrize("engine, name, mode", [
    ("simple_project", "trade-oracle-simple_project", "rag"),
    ("simple_project_graph", "trade-oracle-simple_project-graph", "graphrag")])
def test_trace_identity(monkeypatch, engine, name, mode):
    seen = []
    monkeypatch.setattr(tracing, "detail_begin", lambda label, *_: seen.append(label))

    with engine_module(engine, "engine").ENGINE.use():
        assert tracing.trace_name() == name
        tracing.traced(tracing.trace_name)(lambda: None)()  # 요청 함수에 붙는 방식
        assert tracing.trace_info() == {"package": f"engines.{engine}", "database": "oracle", "mode": mode}
    assert seen == [name]


# ==============================================================
# 합친 뒤와 같은 조건으로 시험: 두 엔진이 모듈 하나를 번갈아 씀. 캐시 키에 엔진이 없으면 섞임
# ==============================================================
@pytest.fixture
def shared_modules():
    search = trade_search_service
    reference = trade_form_reference_service

    def clear() -> None:
        search.CORPUS.clear()
        for cached in (reference.load_all, reference.read_standard_items, reference.read_korean_rates):
            cached.cache_clear()

    clear()
    yield search, reference
    clear()                  # 가짜 값이 다른 시험에 남지 않게


# ==============================================================
# 엔진마다 자기 저장소를 등록했는지
# ==============================================================
@pytest.mark.parametrize("engine", ENGINES)
def test_engine_uses_its_own_repository(engine):
    spec = engine_module(engine, "engine").ENGINE

    assert spec.name == engine
    assert spec.repository is engine_module(engine, "repository.trade_repository").TradeRepository


# ==============================================================
# 엔진이 정해지지 않으면 조용히 넘어가지 않고 실패
# ==============================================================
def test_missing_engine_fails(shared_modules):
    _, reference = shared_modules

    with pytest.raises(LookupError):
        current()
    for read in (reference.standard_items, reference.korean_rate_rows):
        with pytest.raises(LookupError):
            read("8507600000")
    with pytest.raises(LookupError):
        reference.load_reference([], "850760")


# ==============================================================
# 검색 색인은 엔진마다 따로 만든다
# ==============================================================
def test_search_corpus_is_not_shared(monkeypatch, shared_modules):
    search, _ = shared_modules
    monkeypatch.setattr(search, "Corpus", lambda chunks, headings: tuple(chunks))  # 색인 대신 읽은 청크를 보관
    built = []

    for name in ENGINES * 2:                                                                    # 번갈아 두 번: 다시 읽을 때도 자기 값
        with Engine(name, None, "oracle").use():
            service = object.__new__(search.TradeSearchService)
            service.repository = SimpleNamespace(load_chunks=lambda policy, name=name: [name],
                                                 load_hs_headings=lambda policy: [])
            service._policy, service._corpus = SimpleNamespace(signature="same"), None          # 정책이 같아도
            built.append(service.corpus)

    assert built == [(name,) for name in ENGINES * 2]
    assert set(search.CORPUS) == set(ENGINES)


# ==============================================================
# 표준품명·관세율·문서 근거의 캐시도 엔진마다 따로다
# ==============================================================
def fake_repository(engine: str):
    line = {"item_no": 1, "name_ko": engine, "item_name": engine, "spec_name": None}
    heading = {"edition_label": engine, "hs_code": "850760", "name_en": engine}

    return SimpleNamespace(
        load_policy=lambda: SimpleNamespace(fallback_year=lambda ids, day: None), close=lambda: None,
        standard_item_lines=lambda policy, code: [line],
        tariff_artifacts=lambda territories: {"KOR": []}, rates_for=lambda *_: {},
        tariff_document=lambda *_: {"rates": [{"national_code": "8507600000", "engine": engine}]},
        load_chunks=lambda policy: [], load_hs_headings=lambda policy: [heading], decision_documents=lambda *_: [])


def test_reference_caches_are_not_shared(shared_modules):
    _, reference = shared_modules
    seen = []

    for name in ENGINES * 2:
        with Engine(name, lambda name=name: fake_repository(name), "oracle").use():
            seen.append((reference.standard_items("8507600000")[0]["name"],
                         reference.korean_rate_rows("8507600000")[0]["engine"],
                         reference.load_reference([], "850760")["edition"]))

    assert seen == [(name,) * 3 for name in ENGINES * 2]


# ==============================================================
# 상세 로그의 오래된 파일 정리는 엔진 폴더마다 실행한다
# ==============================================================
def test_old_detail_logs_are_purged_per_engine(tmp_path, monkeypatch):
    monkeypatch.delenv("TRADE_DETAIL_LOG_KEEP_DAYS", raising=False)
    monkeypatch.setattr(detail_log, "purged_days", set())
    old = []

    for name in ENGINES:
        old.append(tmp_path / name / "2000-01-01" / "execution.log")
        old[-1].parent.mkdir(parents=True)
        old[-1].write_text("x", encoding="utf-8")
        detail_log.purge_old(tmp_path / name / "today")

    assert [path.exists() for path in old] == [False, False]
