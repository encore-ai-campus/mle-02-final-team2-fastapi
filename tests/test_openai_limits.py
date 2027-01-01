"""OpenAI 옵션의 조건과 상한 시험. 외부 호출은 없다."""

from types import SimpleNamespace                                                                                     # 가짜 객체

import pytest                                                                                                         # 테스트 도구
from fastapi.testclient import TestClient                                                                             # 앱 호출

from final_team2_fastapi.main import app                                                                              # 대상 앱
from final_team2_fastapi.service import llm_select, trade_engine, trade_jobs                                          # LLM 선택, 엔진, 작업 큐
from final_team2_fastapi.service.api_error import ApiError                                                            # 코드가 있는 오류
from final_team2_fastapi.trade.common import openai_usage                                                             # 사용량 집계
from final_team2_fastapi.trade.engines.simple.service.trade_search_service import TradeSearchService as SimpleSearch  # simple 엔진 검색
from final_team2_fastapi.trade.engines.simple_project_graph import llm_provider                                       # LLM 설정
from final_team2_fastapi.trade.engines.simple_project_graph.service.trade_search_service import TradeSearchService    # 기본 엔진 검색

TOKEN = "test-token-" + "x" * 32                                                                                      # 시험용 내부 토큰


# ==============================================================
# OpenAI 사용 설정과 상한 지정
# ==============================================================
def enable(monkeypatch, total="50", per_member="10", provider="openai"):
    monkeypatch.setenv("TRADE_LLM_PROVIDER", provider)
    monkeypatch.setenv("TRADE_OPENAI_CHAT_DAILY_LIMIT", total)
    monkeypatch.setenv("TRADE_OPENAI_CHAT_USER_DAILY_LIMIT", per_member)


# ==============================================================
# 선택이 거절될 때의 오류 코드 반환
# ==============================================================
def code_of(member):
    with pytest.raises(ApiError) as error:
        llm_select.choose(member)
    return error.value.code


# ==============================================================
# 기본은 GPU 를 상한 없이 쓰고 OpenAI 로 넘기지 않는지
# ==============================================================
def test_default_uses_gpu_without_limit_and_never_falls_back(monkeypatch):
    llm_select.validate_settings()
    monkeypatch.setattr(llm_select, "gpu_available", lambda: True)
    assert all(llm_select.choose() == ("local", False) for _ in range(100))
    monkeypatch.setattr(llm_select, "gpu_available", lambda: False)
    assert code_of("M1") == "LLM_UNAVAILABLE"
    assert openai_usage.report(1) == []


# ==============================================================
# OpenAI 를 켜면 상한 둘 다 있어야 기동하는지
# ==============================================================
@pytest.mark.parametrize("total,per_member", [("", ""), ("50", ""), ("", "10"), ("0", "10"), ("x", "10")])
@pytest.mark.parametrize("switch", [("TRADE_LLM_PROVIDER", "openai"), ("TRADE_LLM_FALLBACK_OPENAI", "true")])
def test_openai_needs_both_limits_to_start(monkeypatch, switch, total, per_member):
    monkeypatch.setenv(*switch)
    monkeypatch.setenv("TRADE_OPENAI_CHAT_DAILY_LIMIT", total)
    monkeypatch.setenv("TRADE_OPENAI_CHAT_USER_DAILY_LIMIT", per_member)
    with pytest.raises(ValueError), TestClient(app):
        pass


# ==============================================================
# 회원·전체 상한에 걸려도 GPU 로 바꾸지 않는지
# ==============================================================
def test_limits_per_member_and_total_without_switching_to_gpu(monkeypatch):
    enable(monkeypatch, total="3", per_member="2")
    monkeypatch.setattr(llm_select, "gpu_available", lambda: pytest.fail("GPU 로 바꾸면 안 된다"))
    assert code_of("") == "MEMBER_REQUIRED"
    assert llm_select.choose("M1") == llm_select.choose("M1") == ("openai", False)
    assert code_of("M1") == "OPENAI_LIMIT"                                                                            # 회원 상한
    assert llm_select.choose("M2") == ("openai", False)
    assert code_of("M3") == "OPENAI_LIMIT"                                                                            # 전체 상한


# ==============================================================
# GPU 가 꺼졌을 때만 대체 사용을 세는지
# ==============================================================
def test_fallback_counts_only_when_gpu_is_off(monkeypatch):
    enable(monkeypatch, total="1", per_member="1", provider="local")
    monkeypatch.setenv("TRADE_LLM_FALLBACK_OPENAI", "true")
    monkeypatch.setattr(llm_select, "gpu_available", lambda: True)
    assert llm_select.choose("M1") == ("local", False)
    monkeypatch.setattr(llm_select, "gpu_available", lambda: False)
    assert llm_select.choose("M1") == ("openai", True)
    assert code_of("M1") == "OPENAI_LIMIT"


# ==============================================================
# 사용량이 파일에 남고 토큰이 있어야 조회되는지
# ==============================================================
def test_usage_is_kept_in_file_and_shown_with_token_only(monkeypatch, usage_file):
    enable(monkeypatch)
    monkeypatch.setenv("TRADE_INTERNAL_TOKEN", TOKEN)
    monkeypatch.setenv("TRADE_OPENAI_CHAT_INPUT_USD_PER_1M", "1")
    monkeypatch.setenv("TRADE_OPENAI_CHAT_OUTPUT_USD_PER_1M", "2")
    assert openai_usage.reserve_chat("M1")
    openai_usage.member_id.set("M1")
    openai_usage.record("chat", "answer", "m", 1_000_000, 500_000)
    openai_usage.member_id.set("")
    assert usage_file.exists()                                                                                        # 재시작해도 남는다

    local = TestClient(app, client=("127.0.0.1", 50000))                                                              # 같은 장비의 호출자
    url = "/internal/v1/trade/usage"
    assert local.get(url).status_code == 401
    data = local.get(url, headers={"X-Internal-Token": TOKEN}).json()["data"]
    day = data["days"][0]
    assert (day["chatRequests"], day["costUsd"], day["members"][0]["memberId"]) == (1, 2.0, "M1")

    other_server = TestClient(app, client=("203.0.113.5", 50000))                                                     # 다른 장비의 호출자
    assert other_server.get(url, headers={"X-Internal-Token": TOKEN}).status_code == 200
    assert other_server.get(url).status_code == 401
    assert other_server.get(url, headers={"X-Internal-Token": TOKEN + "x"}).status_code == 401


# ==============================================================
# 사용량 파일이 깨지면 OpenAI 를 쓰지 않는지
# ==============================================================
def test_broken_usage_file_blocks_openai(monkeypatch, usage_file):
    monkeypatch.setenv("TRADE_EMBEDDING_MODEL", "openai")
    enable(monkeypatch)
    usage_file.write_text("{broken", encoding="utf-8")
    assert code_of("M1") == "LLM_UNAVAILABLE"
    assert openai_usage.reserve_embedding() is False


# ==============================================================
# 임베딩 상한을 넘으면 키워드 검색만 하는지
# ==============================================================
@pytest.mark.parametrize("service", [SimpleSearch, TradeSearchService])
def test_embedding_limit_keeps_keyword_search(monkeypatch, service):
    monkeypatch.setenv("TRADE_EMBEDDING_MODEL", "openai")
    monkeypatch.setenv("TRADE_OPENAI_EMBED_DAILY_LIMIT", "0")
    search = object.__new__(service)                                                                                  # 초기화 없이 객체 생성
    search.client = SimpleNamespace(embeddings=SimpleNamespace(create=lambda **_: pytest.fail("임베딩을 부르면 안 된다")))
    search.repository = SimpleNamespace(search_chunks_by_vector=lambda *_: pytest.fail("벡터 검색을 하면 안 된다"))
    corpus = SimpleNamespace(search_chunks=lambda *_: ["c1"], by_id={"c1": {"chunk_id": "c1"}})
    monkeypatch.setattr(service, "corpus", property(lambda _: corpus))
    monkeypatch.setattr(service, "policy", property(lambda _: None), raising=False)
    notes: set[str] = set()
    openai_usage.notes.set(notes)

    vector = search.embed("질문")
    hits = search.search("질문", vector, "CLASSIFICATION_DECISION")
    assert vector is None and notes == {"embed_skipped"}
    assert [(hit["chunk_id"], hit["vector_rank"], hit["keyword_rank"]) for hit in hits] == [("c1", None, 1)]


# ==============================================================
# 임베딩을 건너뛰면 안내가 붙는지
# ==============================================================
def test_skipped_embedding_adds_notice(monkeypatch):
    monkeypatch.setenv("TRADE_EMBEDDING_MODEL", "openai")
    monkeypatch.setenv("TRADE_OPENAI_EMBED_DAILY_LIMIT", "0")
    monkeypatch.setattr(llm_select, "choose", lambda *_: ("local", False))

    # ==============================================================
    # 상한에 걸리는 가짜 엔진
    # ==============================================================
    def ask(*args, **kwargs):
        openai_usage.reserve_embedding()
        return {"status": "ANSWERED", "notices": ["기존 안내"]}

    monkeypatch.setattr(trade_engine, "ask", ask)
    job = trade_jobs.Job(job_id="j")
    trade_jobs._run(job, SimpleNamespace(question="q", facts=[], selected_codes=None), None, "r", "M1")
    assert job.result["notices"] == [openai_usage.EMBED_SKIPPED_NOTICE, "기존 안내"]


# ==============================================================
# GPU 주소로 OpenAI 를 지정할 수 없는지
# ==============================================================
def test_gpu_address_cannot_be_openai(monkeypatch):
    monkeypatch.setenv("HYEMI_API_KEY", "test")
    monkeypatch.setenv("HYEMI_MODEL", "test")
    for url in ("https://api.openai.com/v1", "https://API.OpenAI.com./v1", "https://x.openai.azure.com", "api.openai.com/v1"):
        monkeypatch.setenv("HYEMI_BASE_URL", url)
        with pytest.raises(ValueError):
            llm_provider.local_settings()
