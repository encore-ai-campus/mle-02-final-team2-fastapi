"""질문 API 시험. 엔진과 LLM 은 가짜로 바꿔 외부 호출(비용)이 없다."""

import json                                                                                                            # 응답 검사
import time                                                                                                            # 작업 완료 대기
from pathlib import Path                                                                                               # 명세 파일 경로

import pytest                                                                                                          # 테스트 도구
from fastapi.testclient import TestClient                                                                              # 앱 호출

from final_team2_fastapi.main import app                                                                               # 대상 앱
from final_team2_fastapi.service import llm_select, trade_engine, trade_jobs                                           # LLM 선택, 엔진, 작업 큐
from final_team2_fastapi.service.api_error import ApiError                                                             # 코드가 있는 오류

TOKEN = "test-token-" + "x" * 32                                                                                       # 시험용 내부 토큰
HEADERS = {"X-Internal-Token": TOKEN}                                                                                  # 인증 헤더
JOBS = "/internal/v1/trade/jobs"                                                                                       # 작업 API 경로


# ==============================================================
# 토큰과 빈 작업 목록을 갖춘 시험 client
# ==============================================================
@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("TRADE_INTERNAL_TOKEN", TOKEN)
    monkeypatch.setattr(llm_select, "choose", lambda *_: ("local", False))                                             # GPU 확인 없이 local 선택
    trade_jobs._jobs.clear()                                                                                           # 이전 시험의 작업 제거
    return TestClient(app, client=("127.0.0.1", 50000))


# ==============================================================
# 작업이 끝날 때까지 조회
# ==============================================================
def wait_done(client, job_id):
    for _ in range(200):                                                                                               # 최대 2초
        data = client.get(f"{JOBS}/{job_id}", headers=HEADERS).json()["data"]
        if data["jobStatus"] in ("DONE", "FAILED"):
            return data
        time.sleep(0.01)
    raise AssertionError("작업이 끝나지 않았어요")


# ==============================================================
# 외부 호출 없는 가짜 엔진
# ==============================================================
def fake_result(question, llm, previous, facts, progress, selected=None):
    progress("검색")
    return {"question": question, "status": "ANSWERED", "answer": "답",
            "classification": {"questions": [] if previous else [{"id": "q1", "yes_fact": "네"}],
                               "items": [{"item_id": "I1", "name": "이어폰", "stage": "NATIONAL",
                                          "status": "DONE" if previous else "ASKING"}],
                               "tree": {"nodes": [{"code": "8518", "parent": "85", "component": "I1", "name": "헤드폰"},
                                                  {"code": "851830", "parent": "8518", "component": "I1", "name": "이어폰"}]}},
            "documents": [{"id": "d1", "kind": "case", "title": "제목", "text": "본문", "locator": "p1"}],
            "national_codes": {"851830": [{"code": "8518300000", "name": "이어폰"}]}}


# ==============================================================
# 토큰이 없거나 틀리면 401 인지
# ==============================================================
def test_token_required(client, monkeypatch):
    for headers in ({}, {"X-Internal-Token": "wrong"}):
        response = client.post(JOBS, json={"question": "q"}, headers=headers)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "UNAUTHORIZED"
    monkeypatch.delenv("TRADE_INTERNAL_TOKEN")
    assert client.post(JOBS, json={"question": "q"}, headers=HEADERS).status_code == 401
    assert client.get("/health").status_code == 200


# ==============================================================
# 접수부터 이어 묻기·번호 선택까지 확인
# ==============================================================
def test_job_result_and_follow_up(client, monkeypatch):
    monkeypatch.setattr(trade_engine, "ask", fake_result)
    response = client.post(JOBS, json={"question": "이어폰"}, headers=HEADERS | {"X-Request-Id": "abc-1"})
    assert response.status_code == 202
    assert response.headers["X-Request-Id"] == "abc-1"
    assert response.json()["requestId"] == "abc-1"

    first = wait_done(client, response.json()["data"]["jobId"])                                                        # 첫 질문 결과
    assert first["progress"] == ["검색"]
    assert first["result"]["needsMoreFacts"] is True
    assert first["result"]["questions"] == [{"id": "q1", "yesFact": "네"}]
    assert first["result"]["nationalCodes"] == [{"hs6": "851830", "codes": [{"code": "8518300000", "name": "이어폰"}]}]
    assert first["result"]["evidence"][0]["text"] == "본문"

    body = {"question": "무선이에요", "previousJobId": first["jobId"]}                                                      # 앞 작업에 대한 답
    second = wait_done(client, client.post(JOBS, json=body, headers=HEADERS).json()["data"]["jobId"])
    assert second["result"]["needsMoreFacts"] is False

    assert [o["code"] for o in first["result"]["items"][0]["options"]] == ["851830"]
    pick = {"previousJobId": first["jobId"], "selectedCodes": {"I1": "851830"}}
    assert client.post(JOBS, json=pick, headers=HEADERS).status_code == 202
    bad = client.post(JOBS, json=pick | {"selectedCodes": {"I1": "999999"}}, headers=HEADERS)
    assert bad.json()["error"]["code"] == "INVALID_SELECTION"


# ==============================================================
# 실패 응답에 내부 정보가 없는지
# ==============================================================
def test_errors_hide_details(client, monkeypatch):
    # ==============================================================
    # 내부 주소가 담긴 예외를 내는 엔진
    # ==============================================================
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


# ==============================================================
# 출처 조회와 실패 응답 확인
# ==============================================================
def test_sources(client, monkeypatch):
    monkeypatch.setattr(trade_engine, "sources", lambda: [{"key": "k", "title": "t", "provider": None, "url": None, "notice": "n"}])
    response = client.get("/internal/v1/trade/sources", headers=HEADERS)
    assert response.json()["data"][0]["notice"] == "n"

    # ==============================================================
    # DB 실패를 흉내 냄
    # ==============================================================
    def broken():
        raise RuntimeError("db")

    monkeypatch.setattr(trade_engine, "sources", broken)
    assert client.get("/internal/v1/trade/sources", headers=HEADERS).json()["error"]["code"] == "SOURCES_UNAVAILABLE"


# ==============================================================
# 저장한 openapi.json 이 현재 API 와 같은지
# ==============================================================
def test_openapi_file_is_current():
    saved = json.loads((Path(__file__).parents[1] / "openapi.json").read_text(encoding="utf-8"))
    assert saved == app.openapi(), "openapi.json 을 다시 만들어 주세요 (README 참고)"


# ==============================================================
# 이어 묻기가 네 엔진 모두에 전달되는지
# ==============================================================
@pytest.mark.parametrize("name", trade_engine.ENGINES)
def test_follow_up_reaches_engine(monkeypatch, name):
    """이어서 답하면 앞 질문과 앞 답 묶음이 엔진에 전달되는지 (네 엔진 모두)."""
    monkeypatch.setenv("TRADE_ENGINE", name)
    controller, _ = trade_engine._controller()
    function = "answer_trade_graph_question" if name.endswith("graph") else "answer_trade_question"
    seen = {}

    # ==============================================================
    # 전달받은 인자를 기록하는 가짜 질문 함수
    # ==============================================================
    def fake(question, *, search_only=False, progress=None, choices=None, reuse=None):
        seen.update(question=question, choices=choices, reuse=reuse)
        return {"status": "ANSWERED"}

    monkeypatch.setattr(controller, function, fake)
    previous = {"question": "처음 질문", "choices": {"facts": ["가"]}, "classification": {"items": []}, "search_reuse": {"k": 1}}
    result = trade_engine.ask("무선이에요", "local", previous, ["가", "나"], print)
    assert result["question"] == seen["question"] == "처음 질문"
    assert seen["choices"]["said"] == "무선이에요"
    assert seen["choices"]["facts"] == ["가", "나"]
