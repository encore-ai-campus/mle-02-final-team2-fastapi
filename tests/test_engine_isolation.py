"""구조를 바꿔도 지켜야 하는 것: 엔진마다 로그 위치와 추적 이름이 지금과 같고, 캐시가 섞이지 않는다.

캐시 분리는 두 엔진을 한 프로세스에서 같이 돌릴 때의 필수 조건이다. 외부 접속은 하지 않는다.
"""

import importlib                   # 엔진별 모듈 import
from datetime import date          # 로그 폴더 날짜
from pathlib import Path           # 파일 경로
from types import SimpleNamespace  # 가짜 저장소

import pytest  # 테스트 도구

ROOT = Path(__file__).resolve().parents[1]            # 저장소 루트
ENGINES = ("simple_project", "simple_project_graph")


# ==============================================================
# 엔진 하나의 설정 모듈
# ==============================================================
def engine_config(engine: str):
    return importlib.import_module(f"final_team2_fastapi.trade.engines.{engine}.config")


# ==============================================================
# 엔진 하나의 추적 모듈
# ==============================================================
def engine_tracing(engine: str):
    return importlib.import_module(f"final_team2_fastapi.trade.engines.{engine}.tracing")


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
    config = engine_config(engine)
    base = ROOT / "logs" / "trade_compliance_assistant" / engine / "pytest"
    day = date(2027, 1, 2)
    replay_path = config.sql_log_path if replay.endswith("sql") else config.cypher_log_path

    assert config.LOG_MODULE == engine
    assert config.performance_log_path(day) == base / "2027-01-02" / "performance.log"
    assert config.error_log_path(day) == base / "2027-01-02" / "error.log"
    assert replay_path(day) == base / "2027-01-02" / replay
    assert config.trace_log_path() == base / "trace.jsonl"


# ==============================================================
# 추적에 붙는 이름과 구분 값
# ==============================================================
@pytest.mark.parametrize("engine, name, mode", [
    ("simple_project", "trade-oracle-simple_project", "rag"),
    ("simple_project_graph", "trade-oracle-simple_project-graph", "graphrag")])
def test_trace_identity(engine, name, mode):
    tracing = engine_tracing(engine)

    assert tracing.TRACE_NAME == name
    assert tracing.TRACE_INFO == {"package": f"engines.{engine}", "database": "oracle", "mode": mode}


# ==============================================================
# 시험 앞뒤로 캐시를 비움. 두 엔진 사이에서는 비우지 않아야 공유를 잡아낼 수 있다
# ==============================================================
@pytest.fixture
def empty_caches():
    def clear() -> None:
        for engine in ENGINES:
            engine_module(engine, "service.trade_search_service").CORPUS.clear()
            reference = engine_module(engine, "service.trade_form_reference_service")
            for cached in (reference.load_all, reference.read_standard_items, reference.read_korean_rates):
                cached.cache_clear()

    clear()
    yield
    clear()  # 가짜 값이 다른 시험에 남지 않게


# ==============================================================
# 검색 색인은 엔진마다 따로 만든다
# ==============================================================
def test_search_corpus_is_not_shared(monkeypatch, empty_caches):
    built = []
    for engine in ENGINES:
        search = engine_module(engine, "service.trade_search_service")
        monkeypatch.setattr(search, "Corpus", lambda chunks, headings: tuple(chunks))             # 색인 대신 읽은 청크를 보관
        service = object.__new__(search.TradeSearchService)
        service.repository = SimpleNamespace(load_chunks=lambda policy, engine=engine: [engine],
                                             load_hs_headings=lambda policy: [])
        service._policy, service._corpus = SimpleNamespace(signature="same"), None                # 정책이 같아도
        built.append(service.corpus)

    assert built == [("simple_project",), ("simple_project_graph",)]  # 각자 읽은 값


# ==============================================================
# 표준품명·관세율·문서 근거의 캐시도 엔진마다 따로다
# ==============================================================
def fake_repository(engine: str):
    line = {"item_no": 1, "name_ko": engine, "item_name": engine, "spec_name": None}
    heading = {"edition_label": engine, "hs_code": "850760", "name_en": engine}

    return SimpleNamespace(
        load_policy=lambda: None, close=lambda: None,
        standard_item_lines=lambda policy, code: [line],
        rates=lambda *_: {},
        tariff_document=lambda *_: {"rates": [{"national_code": "8507600000", "engine": engine}]},
        load_chunks=lambda policy: [], load_hs_headings=lambda policy: [heading], decision_documents=lambda *_: [])


def test_reference_caches_are_not_shared(monkeypatch, empty_caches):
    seen = []
    for engine in ENGINES:
        reference = engine_module(engine, "service.trade_form_reference_service")
        monkeypatch.setattr(reference, "TradeRepository", lambda engine=engine: fake_repository(engine))
        seen.append((reference.standard_items("8507600000")[0]["name"],
                     reference.korean_rate_rows("8507600000")[0]["engine"],
                     reference.load_all()["edition"]))
    assert seen == [(engine,) * 3 for engine in ENGINES]
