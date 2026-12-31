"""TRADE_EMBEDDING_MODEL 에 따라 임베딩 호출, 벡터 컬럼, 벡터 인덱스가 함께 바뀌는지. 실제 API 는 부르지 않는다."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from openai import APIConnectionError

from final_team2_fastapi.trade.common import embedding, openai_usage
from final_team2_fastapi.trade.common.oracle_db_session import OracleDbSession

ENGINES = Path(__file__).resolve().parents[1] / "src/final_team2_fastapi/trade/engines"


class FakeClient:
    def __init__(self, dimension, error=None):
        self.calls = []
        self.dimension, self.error = dimension, error
        self.embeddings = SimpleNamespace(create=self.create)

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return SimpleNamespace(data=[SimpleNamespace(embedding=[0.1] * self.dimension)],
                               usage=SimpleNamespace(total_tokens=3))


def test_default_is_gemma_and_names_move_together(monkeypatch):
    monkeypatch.delenv(embedding.ENV_MODEL, raising=False)
    assert (embedding.spec().column, embedding.spec().graph_index, embedding.spec().dimension) == ("EMBD_GEMMA", "TCA_CHUNK_EMBD_GEMMA", 768)
    monkeypatch.setenv(embedding.ENV_MODEL, "openai")
    assert (embedding.spec().column, embedding.spec().graph_index, embedding.spec().dimension) == ("EMBEDDING", "TCA_CHUNK_EMBEDDING", 1536)
    monkeypatch.setenv(embedding.ENV_MODEL, "other")
    with pytest.raises(ValueError):
        embedding.spec()


def test_gemma_adds_query_prefix_and_skips_openai(monkeypatch):
    gemma = FakeClient(768)
    openai_client = FakeClient(1536)
    monkeypatch.setattr(embedding, "gemma_client", lambda: gemma)
    monkeypatch.setenv("TRADE_OPENAI_EMBED_DAILY_LIMIT", "0")   # 상한은 openai 에만 적용

    vector = embedding.embed_query(openai_client, "리튬 배터리", lambda *_: None)

    assert len(vector) == 768 and openai_client.calls == []
    assert gemma.calls[0]["input"] == ["task: search result | query: 리튬 배터리"]
    assert openai_usage.report(1) == []


def test_openai_uses_only_openai(monkeypatch):
    openai_client = FakeClient(1536)
    monkeypatch.setenv(embedding.ENV_MODEL, "openai")
    monkeypatch.setattr(embedding, "gemma_client", lambda: pytest.fail("gemma 를 부르면 안 된다"))

    assert len(embedding.embed_query(openai_client, "질문", lambda *_: None)) == 1536
    assert openai_client.calls[0]["input"] == ["질문"]
    assert openai_client.calls[0]["model"] == "text-embedding-3-small"


@pytest.mark.parametrize("model", ["openai", "gemma"])
def test_failed_call_falls_back_to_keyword_search(monkeypatch, model):
    broken = FakeClient(1, error=APIConnectionError(request=None))
    monkeypatch.setenv(embedding.ENV_MODEL, model)
    monkeypatch.setattr(embedding, "gemma_client", lambda: broken)
    notes: set[str] = set()
    openai_usage.notes.set(notes)

    assert embedding.embed_query(broken, "질문", lambda *_: None) is None
    assert embedding.FAILED_NOTE in notes


@pytest.mark.parametrize("model, column", [("openai", "EMBEDDING"), ("gemma", "EMBD_GEMMA")])
@pytest.mark.parametrize("engine", ["simple", "simple_project"])
def test_sql_uses_the_column_of_the_model(monkeypatch, engine, model, column):
    monkeypatch.setenv(embedding.ENV_MODEL, model)
    session = object.__new__(OracleDbSession)
    session.mapper_root, session.mapper_suffix = ENGINES / engine / "repository", ".sql"
    session.mappers, session.mapper_paths = {}, {}
    sql = "\n".join(session.register_mappers().values())

    assert f"VECTOR_DISTANCE(C.{column}, :QUERY_VECTOR, COSINE)" in sql and "__VECTOR_COLUMN__" not in sql
    other = "EMBD_GEMMA" if column == "EMBEDDING" else "EMBEDDING"
    assert f"C.{other}" not in sql


@pytest.mark.parametrize("engine", ["simple_graph", "simple_project_graph"])
def test_cypher_takes_the_index_as_parameter(engine):
    cypher = (ENGINES / engine / "repository/trade_repository.cypher").read_text(encoding="utf-8")
    code = (ENGINES / engine / "repository/trade_repository.py").read_text(encoding="utf-8")

    assert "queryNodes('" not in cypher
    assert cypher.count("queryNodes($vector_index,") == code.count('"vector_index": embedding.spec().graph_index')


def test_local_chat_model_needs_no_openai_key(monkeypatch):
    import final_team2_fastapi.trade.engines.simple_project_graph  # noqa: F401  공용 모듈 경로 등록
    from final_team2_fastapi.trade.engines.simple_project_graph import llm_provider

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(llm_provider, "local_settings",
                        lambda: {"HYEMI_API_KEY": "k", "HYEMI_BASE_URL": "http://127.0.0.1:1/v1", "HYEMI_MODEL": "m"})
    llm_provider.local_client.cache_clear()
    try:
        assert llm_provider.create_local_chat_model([]) is not None
    finally:
        llm_provider.local_client.cache_clear()
