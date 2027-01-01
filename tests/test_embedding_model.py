"""TRADE_EMBEDDING_MODEL 에 따라 임베딩 호출, 벡터 컬럼, 벡터 인덱스가 함께 바뀌는지. 실제 API 는 부르지 않는다."""

from pathlib import Path                                                                                                # 소스 파일 경로
from types import SimpleNamespace                                                                                       # 가짜 응답 객체

import pytest                                                                                                           # 테스트 도구
from openai import APIConnectionError                                                                                   # 연결 실패 예외

from final_team2_fastapi.trade.common import embedding, openai_usage                                                    # 임베딩 설정과 사용량
from final_team2_fastapi.trade.common.oracle_db_session import OracleDbSession                                          # SQL mapper 등록

ENGINES = Path(__file__).resolve().parents[1] / "src/final_team2_fastapi/trade/engines"                                 # 엔진 폴더


# ==============================================================
# 호출을 기록하는 가짜 임베딩 client
# ==============================================================
class FakeClient:
    # ==============================================================
    # 벡터 차원과 발생시킬 오류를 설정
    # ==============================================================
    def __init__(self, dimension, error=None):
        self.calls = []                                                                                                 # 받은 인자 기록
        self.dimension, self.error = dimension, error                                                                   # 응답 차원과 오류
        self.embeddings = SimpleNamespace(create=self.create)                                                           # client.embeddings.create 모양

    # ==============================================================
    # 호출을 기록하고 가짜 벡터 반환
    # ==============================================================
    def create(self, **kwargs):
        self.calls.append(kwargs)                                                                                       # 인자 보관
        if self.error:                                                                                                  # 오류를 지정한 경우
            raise self.error                                                                                            # 실패 재현
        return SimpleNamespace(data=[SimpleNamespace(embedding=[0.1] * self.dimension)],                                # 지정 차원의 벡터
                               usage=SimpleNamespace(total_tokens=3))


# ==============================================================
# 기본은 gemma 이고 컬럼·인덱스·차원이 함께 바뀌는지
# ==============================================================
def test_default_is_gemma_and_names_move_together(monkeypatch):
    monkeypatch.delenv(embedding.ENV_MODEL, raising=False)                                                              # 설정 없는 상태
    assert (embedding.spec().column, embedding.spec().graph_index, embedding.spec().dimension) == ("EMBD_GEMMA", "TCA_CHUNK_EMBD_GEMMA", 768)
    monkeypatch.setenv(embedding.ENV_MODEL, "openai")
    assert (embedding.spec().column, embedding.spec().graph_index, embedding.spec().dimension) == ("EMBEDDING", "TCA_CHUNK_EMBEDDING", 1536)
    monkeypatch.setenv(embedding.ENV_MODEL, "other")
    with pytest.raises(ValueError):                                                                                     # 알 수 없는 값은 거절
        embedding.spec()


# ==============================================================
# gemma 는 질문 접두어를 붙이고 OpenAI 를 쓰지 않는지
# ==============================================================
def test_gemma_adds_query_prefix_and_skips_openai(monkeypatch):
    gemma = FakeClient(768)                                                                                             # gemma 서버 대역
    openai_client = FakeClient(1536)                                                                                    # OpenAI 대역
    monkeypatch.setattr(embedding, "gemma_client", lambda: gemma)
    monkeypatch.setenv("TRADE_OPENAI_EMBED_DAILY_LIMIT", "0")                                                           # 상한은 openai 에만 적용

    vector = embedding.embed_query(openai_client, "리튬 배터리", lambda *_: None)

    assert len(vector) == 768 and openai_client.calls == []                                                             # gemma 만 호출
    assert gemma.calls[0]["input"] == ["task: search result | query: 리튬 배터리"]
    assert openai_usage.report(1) == []                                                                                 # OpenAI 사용량 없음


# ==============================================================
# openai 설정이면 OpenAI 만 부르는지
# ==============================================================
def test_openai_uses_only_openai(monkeypatch):
    openai_client = FakeClient(1536)
    monkeypatch.setenv(embedding.ENV_MODEL, "openai")
    monkeypatch.setattr(embedding, "gemma_client", lambda: pytest.fail("gemma 를 부르면 안 된다"))

    assert len(embedding.embed_query(openai_client, "질문", lambda *_: None)) == 1536                                     # OpenAI 차원
    assert openai_client.calls[0]["input"] == ["질문"]
    assert openai_client.calls[0]["model"] == "text-embedding-3-small"


# ==============================================================
# 임베딩 호출이 실패하면 None 과 표시를 남기는지
# ==============================================================
@pytest.mark.parametrize("model", ["openai", "gemma"])
def test_failed_call_falls_back_to_keyword_search(monkeypatch, model):
    broken = FakeClient(1, error=APIConnectionError(request=None))                                                      # 항상 실패하는 client
    monkeypatch.setenv(embedding.ENV_MODEL, model)
    monkeypatch.setattr(embedding, "gemma_client", lambda: broken)
    notes: set[str] = set()                                                                                             # 작업 표시 저장소
    openai_usage.notes.set(notes)

    assert embedding.embed_query(broken, "질문", lambda *_: None) is None                                                 # 벡터 없이 진행
    assert embedding.FAILED_NOTE in notes                                                                               # 안내용 표시


# ==============================================================
# SQL 이 선택한 모델의 벡터 컬럼을 쓰는지
# ==============================================================
@pytest.mark.parametrize("model, column", [("openai", "EMBEDDING"), ("gemma", "EMBD_GEMMA")])
@pytest.mark.parametrize("engine", ["simple", "simple_project"])
def test_sql_uses_the_column_of_the_model(monkeypatch, engine, model, column):
    monkeypatch.setenv(embedding.ENV_MODEL, model)
    session = object.__new__(OracleDbSession)                                                                           # DB 접속 없이 객체만 생성
    session.mapper_root, session.mapper_suffix = ENGINES / engine / "repository", ".sql"                                # 엔진의 SQL 폴더
    session.mappers, session.mapper_paths = {}, {}                                                                      # 등록 결과를 담을 곳
    sql = "\n".join(session.register_mappers().values())                                                                # 모든 SQL 을 이어 붙임

    assert f"VECTOR_DISTANCE(C.{column}, :QUERY_VECTOR, COSINE)" in sql and "__VECTOR_COLUMN__" not in sql
    other = "EMBD_GEMMA" if column == "EMBEDDING" else "EMBEDDING"                                                      # 선택하지 않은 컬럼
    assert f"C.{other}" not in sql


# ==============================================================
# Cypher 가 인덱스 이름을 파라미터로 받는지
# ==============================================================
@pytest.mark.parametrize("engine", ["simple_graph", "simple_project_graph"])
def test_cypher_takes_the_index_as_parameter(engine):
    cypher = (ENGINES / engine / "repository/trade_repository.cypher").read_text(encoding="utf-8")                      # Cypher 원문
    code = (ENGINES / engine / "repository/trade_repository.py").read_text(encoding="utf-8")                            # 호출하는 코드

    assert "queryNodes('" not in cypher                                                                                 # 인덱스 이름을 직접 적지 않음
    assert cypher.count("queryNodes($vector_index,") == code.count('"vector_index": embedding.spec().graph_index')


# ==============================================================
# 자체 LLM 모델 생성에 OpenAI 키가 필요 없는지
# ==============================================================
def test_local_chat_model_needs_no_openai_key(monkeypatch):
    import final_team2_fastapi.trade.engines.simple_project_graph                                                       # noqa: F401  공용 모듈 경로 등록
    from final_team2_fastapi.trade.engines.simple_project_graph import llm_provider

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)                                                                 # OpenAI 키 없는 상태
    monkeypatch.setattr(llm_provider, "local_settings",
                        lambda: {"HYEMI_API_KEY": "k", "HYEMI_BASE_URL": "http://127.0.0.1:1/v1", "HYEMI_MODEL": "m"})
    llm_provider.local_client.cache_clear()                                                                             # 캐시한 client 초기화
    try:
        assert llm_provider.create_local_chat_model([]) is not None
    finally:                                                                                                            # 다른 시험에 남지 않게 정리
        llm_provider.local_client.cache_clear()
