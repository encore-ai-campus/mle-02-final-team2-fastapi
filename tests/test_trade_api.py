"""질문 API 시험. 엔진과 LLM 은 가짜로 바꿔 외부 호출(비용)이 없다."""

import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from final_team2_fastapi.main import app
from final_team2_fastapi.service import llm_select, trade_engine, trade_jobs
from final_team2_fastapi.service.api_error import ApiError
from final_team2_fastapi.trade.engines.simple_project_graph import llm_provider

TOKEN = "test-token-" + "x" * 32
HEADERS = {"X-Internal-Token": TOKEN}
JOBS = "/internal/v1/trade/jobs"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("TRADE_INTERNAL_TOKEN", TOKEN)
    monkeypatch.setattr(llm_select, "choose", lambda: "local")
    trade_jobs._jobs.clear()
    return TestClient(app)


def wait_done(client, job_id):
    for _ in range(200):
        data = client.get(f"{JOBS}/{job_id}", headers=HEADERS).json()["data"]
        if data["jobStatus"] in ("DONE", "FAILED"):
            return data
        time.sleep(0.01)
    raise AssertionError("작업이 끝나지 않았어요")


def fake_result(question, llm, previous, facts, progress, selected=None):
    progress("검색")
    return {"question": question, "status": "ANSWERED", "answer": "답",
            "classification": {"questions": [] if previous else [{"id": "q1", "yes_fact": "네"}],
                               "items": [{"item_id": "I1", "name": "이어폰", "stage": "NATIONAL",
                                          "status": "DONE" if previous else "ASKING"}],
                               "tree": {"nodes": [{"code": "8518", "parent": "85", "component": "I1"},
                                                  {"code": "851830", "parent": "8518", "component": "I1", "name": "이어폰"}]}},
            "documents": [{"id": "d1", "kind": "case", "title": "제목", "text": "본문", "locator": "p1"}],
            "national_codes": {"851830": [{"code": "8518300000", "name": "이어폰"}]}}


def test_token_required(client, monkeypatch):
    for headers in ({}, {"X-Internal-Token": "wrong"}):
        response = client.post(JOBS, json={"question": "q"}, headers=headers)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "UNAUTHORIZED"
    monkeypatch.delenv("TRADE_INTERNAL_TOKEN")
    assert client.post(JOBS, json={"question": "q"}, headers=HEADERS).status_code == 401
    assert client.get("/health").status_code == 200


def test_job_result_and_follow_up(client, monkeypatch):
    monkeypatch.setattr(trade_engine, "ask", fake_result)
    response = client.post(JOBS, json={"question": "이어폰"}, headers=HEADERS | {"X-Request-Id": "abc-1"})
    assert response.status_code == 202
    assert response.headers["X-Request-Id"] == "abc-1"
    assert response.json()["requestId"] == "abc-1"

    first = wait_done(client, response.json()["data"]["jobId"])
    assert first["progress"] == ["검색"]
    assert first["result"]["needsMoreFacts"] is True
    assert first["result"]["questions"] == [{"id": "q1", "yesFact": "네"}]
    assert first["result"]["nationalCodes"] == [{"hs6": "851830", "codes": [{"code": "8518300000", "name": "이어폰"}]}]
    assert "text" not in first["result"]["evidence"][0]

    body = {"question": "무선이에요", "previousJobId": first["jobId"]}
    second = wait_done(client, client.post(JOBS, json=body, headers=HEADERS).json()["data"]["jobId"])
    assert second["result"]["needsMoreFacts"] is False

    assert [o["code"] for o in first["result"]["items"][0]["options"]] == ["851830"]
    pick = {"previousJobId": first["jobId"], "selectedCodes": {"I1": "851830"}}
    assert client.post(JOBS, json=pick, headers=HEADERS).status_code == 202
    bad = client.post(JOBS, json=pick | {"selectedCodes": {"I1": "999999"}}, headers=HEADERS)
    assert bad.json()["error"]["code"] == "INVALID_SELECTION"


def test_errors_hide_details(client, monkeypatch):
    def broken(*args):
        raise RuntimeError("http://internal-host secret")

    monkeypatch.setattr(trade_engine, "ask", broken)
    job = client.post(JOBS, json={"question": "q"}, headers=HEADERS).json()["data"]
    done = wait_done(client, job["jobId"])
    assert done["failure"]["code"] == "ENGINE_ERROR"
    assert "internal-host" not in json.dumps(done)
    assert client.get(f"{JOBS}/none", headers=HEADERS).json()["error"]["code"] == "JOB_NOT_FOUND"
    missing = client.post(JOBS, json={"question": "q", "previousJobId": "none"}, headers=HEADERS)
    assert missing.json()["error"]["code"] == "PREVIOUS_JOB_NOT_FOUND"
    invalid = client.post(JOBS, json={"question": ""}, headers=HEADERS)
    assert invalid.status_code == 422 and invalid.json()["error"]["code"] == "INVALID_REQUEST"


def test_sources(client, monkeypatch):
    monkeypatch.setattr(trade_engine, "sources", lambda: [{"key": "k", "title": "t", "provider": None, "url": None, "notice": "n"}])
    response = client.get("/internal/v1/trade/sources", headers=HEADERS)
    assert response.json()["data"][0]["notice"] == "n"

    def broken():
        raise RuntimeError("db")

    monkeypatch.setattr(trade_engine, "sources", broken)
    assert client.get("/internal/v1/trade/sources", headers=HEADERS).json()["error"]["code"] == "SOURCES_UNAVAILABLE"


def test_llm_choice(monkeypatch):
    monkeypatch.setattr(llm_select, "gpu_available", lambda: True)
    assert llm_select.choose() == "local"

    monkeypatch.setattr(llm_select, "gpu_available", lambda: False)
    monkeypatch.setenv("TRADE_LLM_PROVIDER", "openai")          # 예전 설정을 넣어도 넘기지 않는다
    monkeypatch.setenv("TRADE_LLM_FALLBACK_OPENAI", "true")
    monkeypatch.setenv("TRADE_OPENAI_DAILY_LIMIT", "10")
    with pytest.raises(ApiError) as off:
        llm_select.choose()
    assert off.value.code == "LLM_UNAVAILABLE"


@pytest.mark.parametrize("url", ["https://api.openai.com/v1", "https://API.OpenAI.com./v1", "https://x.openai.azure.com", "api.openai.com/v1"])
def test_answer_server_cannot_be_openai(monkeypatch, url):
    monkeypatch.setenv("HYEMI_API_KEY", "test")
    monkeypatch.setenv("HYEMI_MODEL", "test")
    monkeypatch.setenv("HYEMI_BASE_URL", url)
    with pytest.raises(ValueError):
        llm_provider.local_settings()
    assert llm_select.gpu_available() is False


def test_no_openai_chat_in_source():
    src = Path(__file__).parents[1] / "src"
    found = [f"{path.name}: {word}" for path in [*src.rglob("*.py"), *src.rglob("*.yml")]
             for word in ("gpt-", "ANSWER_MODEL", "FALLBACK_OPENAI", "TRADE_LLM_PROVIDER")
             if word in path.read_text(encoding="utf-8")]
    assert not found


def test_openapi_file_is_current():
    saved = json.loads((Path(__file__).parents[1] / "openapi.json").read_text(encoding="utf-8"))
    assert saved == app.openapi(), "openapi.json 을 다시 만들어 주세요 (README 참고)"


@pytest.mark.parametrize("name", trade_engine.ENGINES)
def test_follow_up_reaches_engine(monkeypatch, name):
    """이어서 답하면 앞 질문과 앞 답 묶음이 엔진에 전달되는지 (네 엔진 모두)."""
    monkeypatch.setenv("TRADE_ENGINE", name)
    controller, _ = trade_engine._controller()
    function = "answer_trade_graph_question" if name.endswith("graph") else "answer_trade_question"
    seen = {}

    def fake(question, *, search_only=False, progress=None, choices=None, reuse=None):
        seen.update(question=question, choices=choices, reuse=reuse)
        return {"status": "ANSWERED"}

    monkeypatch.setattr(controller, function, fake)
    previous = {"question": "처음 질문", "choices": {"facts": ["가"]}, "classification": {"items": []}, "search_reuse": {"k": 1}}
    result = trade_engine.ask("무선이에요", "local", previous, ["가", "나"], print)
    assert result["question"] == seen["question"] == "처음 질문"
    assert seen["choices"]["said"] == "무선이에요"
    assert seen["choices"]["facts"] == ["가", "나"]
