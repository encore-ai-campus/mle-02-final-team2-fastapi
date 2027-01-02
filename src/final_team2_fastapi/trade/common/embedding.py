"""
검색 임베딩 모델 선택. 질문 임베딩, 벡터 컬럼, 벡터 인덱스가 항상 같은 모델을 쓴다.

TRADE_EMBEDDING_MODEL       gemma(기본) 또는 openai
TRADE_EMBEDDING_BASE_URL    gemma 임베딩 서버 (OpenAI 호환). 기본 http://127.0.0.1:8091/v1
TRADE_EMBEDDING_API_KEY     gemma 임베딩 서버에 키가 필요할 때만

gemma 는 문서와 질문 앞에 정해진 접두어를 붙인다. 적재(tools/load_gemma_embeddings.py)와 검색이 이 파일을 함께 쓴다.
"""

import logging
import math
import os
from dataclasses import dataclass
from functools import lru_cache
from time import perf_counter

from openai import OpenAI, OpenAIError

from . import call_usage, openai_usage

logger = logging.getLogger("final_team2_fastapi.embedding")

ENV_MODEL = "TRADE_EMBEDDING_MODEL"
ENV_BASE_URL = "TRADE_EMBEDDING_BASE_URL"
ENV_API_KEY = "TRADE_EMBEDDING_API_KEY"
DEFAULT_BASE_URL = "http://127.0.0.1:8091/v1"
FAILED_NOTE = "embed_failed"
FAILED_NOTICE = "의미 검색을 지금 쓸 수 없어 키워드·그래프 검색 결과만으로 답했습니다."


# ==============================================================
# 임베딩 모델 설정: 이름·모델·차원·저장 위치
# ==============================================================
@dataclass(frozen=True)
class Spec:
    name: str
    model: str
    dimension: int
    column: str          # Oracle 벡터 컬럼
    graph_index: str     # Neo4j 벡터 인덱스


SPECS = {
    "openai": Spec("openai", "text-embedding-3-small", 1536, "EMBEDDING", "TCA_CHUNK_EMBEDDING"),
    "gemma": Spec("gemma", "embeddinggemma-300M", 768, "EMBD_GEMMA", "TCA_CHUNK_EMBD_GEMMA"),
}
DEFAULT = "gemma"


# ==============================================================
# 환경 변수로 고른 임베딩 모델 설정 반환
# ==============================================================
def spec() -> Spec:
    name = (os.getenv(ENV_MODEL) or DEFAULT).strip().lower()
    if name not in SPECS:
        raise ValueError(f"{ENV_MODEL} 는 {' 또는 '.join(SPECS)} 여야 해요")
    return SPECS[name]


# ==============================================================
# gemma 문서 입력 형식 적용
# ==============================================================
def document_input(title: str | None, body: str) -> str:
    """gemma 문서 입력."""
    return f"title: {' '.join((title or '').split()) or 'none'} | text: {body}"


# ==============================================================
# gemma 질문 입력 형식 적용
# ==============================================================
def query_input(text: str) -> str:
    """gemma 질문 입력."""
    return f"task: search result | query: {text}"


# ==============================================================
# 자체 임베딩 서버용 OpenAI 호환 client 생성
# ==============================================================
@lru_cache(maxsize=1)
def gemma_client() -> OpenAI:
    return OpenAI(api_key=os.getenv(ENV_API_KEY) or "none", base_url=os.getenv(ENV_BASE_URL) or DEFAULT_BASE_URL,
                  timeout=30.0, max_retries=1)


# ==============================================================
# 질문 임베딩 생성 (상한 초과·실패면 None)
# ==============================================================
def embed_query(openai_client, text: str, add_embedding) -> list[float] | None:
    """
    질문 벡터. 상한을 다 썼거나 임베딩 호출이 실패하면 None 이고, 검색은 키워드·그래프만으로 이어 간다.
    openai 만 하루 상한과 사용량 집계를 적용한다.
    """
    current = spec()
    paid = current.name == "openai"
    if paid and not openai_usage.reserve_embedding():
        return None
    started = perf_counter()
    try:
        if paid:
            response = openai_client.embeddings.create(model=current.model, dimensions=current.dimension, input=[text])
        else:
            response = gemma_client().embeddings.create(model=current.model, input=[query_input(text)],
                                                        encoding_format="float")
    except OpenAIError as error:
        logger.warning("질문 임베딩 실패: model=%s type=%s", current.name, type(error).__name__)
        call_usage.add(call_usage.OPENAI if paid else call_usage.LOCAL, current.model, "embedding", None, None,
                       perf_counter() - started, type(error).__name__)
        if (found := openai_usage.notes.get()) is not None:
            found.add(FAILED_NOTE)
        return None
    tokens = getattr(response.usage, "total_tokens", None)
    if paid:
        openai_usage.record("embed", "query", current.model, tokens)
    add_embedding(perf_counter() - started, tokens)
    call_usage.add(call_usage.OPENAI if paid else call_usage.LOCAL, current.model, "embedding", tokens, None,
                   perf_counter() - started)
    vector = response.data[0].embedding

    if len(vector) != current.dimension or not all(math.isfinite(value) for value in vector):
        raise ValueError("질문 벡터의 차원 또는 숫자 값이 올바르지 않습니다.")
    return vector
