"""요청마다 엔진을 고르고, 처리 시간과 모델 호출 목록을 작업에 싣는지. 외부 접속은 하지 않는다."""

import logging  # 재실행 로그 logger
import time     # 작업 완료 대기

import pytest  # 테스트 도구

from final_team2_fastapi.schemas.trade import TradeJobRequest
from final_team2_fastapi.service import llm_select, trade_engine, trade_jobs
from final_team2_fastapi.trade.common import call_usage, query_log_config
from final_team2_fastapi.trade.core import llm_provider, performance
from final_team2_fastapi.trade.core.service import trade_guard_service


# ==============================================================
# 엔진 대신 고른 엔진 이름을 기록하는 가짜 실행
# ==============================================================
@pytest.fixture
def seen(monkeypatch):
    found: list[str] = []

    def ask(question, llm, previous, facts, progress, selected=None):
        found.append(trade_engine.engine_name())
        call_usage.add(call_usage.LOCAL, "m", "answer_generation", 10, 2, 0.5)
        return {"status": "ANSWERED", "answer": "답", "question": question}

    monkeypatch.delenv("TRADE_ENGINE", raising=False)
    monkeypatch.setattr(llm_select, "choose", lambda member="": ("local", False))
    monkeypatch.setattr(trade_engine, "ask", ask)
    return found


def finished(job: trade_jobs.Job) -> trade_jobs.Job:
    until = time.monotonic() + 5
    while job.finished is None:
        assert time.monotonic() < until, "작업이 끝나지 않음"
        time.sleep(0.01)
    return job


def test_engine_per_job_and_follow_up(seen):
    first = finished(trade_jobs.submit(TradeJobRequest(question="가", engine="simple_project"), "r1"))
    other = finished(trade_jobs.submit(TradeJobRequest(question="나"), "r2"))
    # 이어 묻기는 다른 엔진을 적어 보내도 앞 작업의 엔진
    follow = finished(trade_jobs.submit(
        TradeJobRequest(question="다", previous_job_id=first.job_id, engine="simple_project_graph"), "r3"))

    assert seen == ["simple_project", "simple_project_graph", "simple_project"]
    assert [first.engine, other.engine, follow.engine] == seen
    view = trade_jobs.view(first)
    assert view.engine == "simple_project" and view.elapsed_seconds is not None
    assert [(call.provider, call.input_tokens) for call in view.usage] == [("LOCAL", 10)]
    assert trade_engine.chosen.get() is None  # 작업 밖에는 남지 않음


def test_failed_job_keeps_usage(seen, monkeypatch):
    def broken(*args, **kwargs):
        call_usage.add(call_usage.OPENAI, None, "guard_input.self_check_input", None, None, 1.0, "Timeout")
        raise RuntimeError

    monkeypatch.setattr(trade_engine, "ask", broken)
    view = trade_jobs.view(finished(trade_jobs.submit(TradeJobRequest(question="가"), "r4")))
    assert view.job_status == "FAILED" and view.elapsed_seconds is not None
    assert (view.usage[0].provider, view.usage[0].model, view.usage[0].success) == ("OPENAI", "unknown", False)


def test_unknown_engine_is_rejected():
    with pytest.raises(ValueError):
        TradeJobRequest(question="가", engine="simple")


@pytest.mark.parametrize("value, expected", [("", 1), ("2", 2)])
def test_workers_setting(monkeypatch, value, expected):
    monkeypatch.setenv("TRADE_WORKERS", value)
    assert trade_jobs.workers() == expected


@pytest.mark.parametrize("value", ["0", "9", "두 개"])
def test_bad_workers_setting(monkeypatch, value):
    monkeypatch.setenv("TRADE_WORKERS", value)
    with pytest.raises(ValueError):
        trade_jobs.workers()


# ==============================================================
# 업무용 LLM 호출과 안전 검사 호출의 제공처·모델
# ==============================================================
@pytest.mark.parametrize("llm, provider, model", [("local", "LOCAL", "local-model"), ("openai", "OPENAI", "gpt-6-luna")])
def test_call_provider(monkeypatch, llm, provider, model):
    monkeypatch.setenv("HYEMI_MODEL", "local-model")
    token = llm_provider.answer_llm.set(llm)
    try:
        found = call_usage.start()
        performance.add_call(None, "answer_generation", 5, 1, 0.1)
        measure = trade_guard_service.GuardMeasure(calls=[{
            "task": "topic_safety_check_input $model=topic_control", "model": "unknown", "seconds": 0.2,
            "input_tokens": 7, "output_tokens": 1}])
        trade_guard_service.add_guard_usage("input", measure, "PASSED", 0.3)
        trade_guard_service.add_guard_usage("output", trade_guard_service.GuardMeasure(), "ERROR", 0.4)
    finally:
        llm_provider.answer_llm.reset(token)
        call_usage.calls.set(None)

    assert [(row["provider"], row["model"]) for row in found] == [(provider, model)] * 3
    assert [row["purpose"] for row in found] == ["answer_generation", "guard_input.topic_safety_check_input",
                                                 "guard_output"]
    assert [row["success"] for row in found] == [True, True, False]


# ==============================================================
# 두 엔진을 한 프로세스에서 써도 재실행 로그가 섞이지 않음
# ==============================================================
def test_replay_logs_stay_apart(tmp_path):
    sql, cypher = tmp_path / "replay.sql", tmp_path / "replay.cypher"
    query_log_config.detach_query_log_handlers()
    query_log_config.attach_query_log_handlers(terminal=False, file_path=sql)
    query_log_config.attach_cypher_file_handler(cypher)
    try:
        logging.getLogger(query_log_config.SQL_LOGGER_NAME).info("SELECT 1", extra={"sql_file_replay": True,
                                                                                     "sql_statement_id": "a.b"})
        logging.getLogger(query_log_config.CYPHER_FILE_LOGGER_NAME).info("MATCH (n) RETURN n")
        assert "SELECT 1" in sql.read_text("utf-8") and "MATCH" not in sql.read_text("utf-8")
        assert "MATCH" in cypher.read_text("utf-8") and "SELECT 1" not in cypher.read_text("utf-8")
    finally:
        query_log_config.detach_query_log_handlers()
        target = logging.getLogger(query_log_config.CYPHER_FILE_LOGGER_NAME)
        for handler in list(target.handlers):
            target.removeHandler(handler)
            handler.close()
