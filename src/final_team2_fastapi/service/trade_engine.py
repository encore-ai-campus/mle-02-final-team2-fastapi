"""설정한 엔진을 부르고 결과를 API 모양으로 바꾼다. 엔진 모듈은 처음 쓸 때 import 한다 (색인이 크다)."""

import importlib
import inspect
import os
from typing import Any

from pydantic.alias_generators import to_camel

from final_team2_fastapi.schemas.trade import TradeResultView

ENGINES = ("simple", "simple_graph", "simple_project", "simple_project_graph")


def engine_name() -> str:
    name = (os.getenv("TRADE_ENGINE") or "simple_project_graph").strip()
    if name not in ENGINES:
        raise ValueError(f"TRADE_ENGINE 은 {', '.join(ENGINES)} 중 하나여야 해요")
    return name


def _controller():
    name = engine_name()
    module = "trade_graph_controller" if name.endswith("graph") else "trade_controller"
    return importlib.import_module(f"final_team2_fastapi.trade.engines.{name}.controller.{module}"), name


def warm_up() -> None:
    controller, _ = _controller()
    if hasattr(controller, "warm_up"):
        controller.warm_up()


def sources() -> list[dict]:
    """근거 자료의 출처와 이용 조건. DB 만 읽고 LLM·임베딩은 부르지 않는다."""
    module = importlib.import_module(f"final_team2_fastapi.trade.engines.{engine_name()}.repository.trade_repository")
    return [{"key": key, **info} for key, info in module.TradeRepository().sources.items()]


def ask(question: str, llm: str, previous: dict | None, facts: list[str], progress) -> dict:
    """previous: 앞 작업의 엔진 결과. 있으면 question 은 되묻기에 대한 답이다."""
    controller, name = _controller()
    provider = importlib.import_module(f"final_team2_fastapi.trade.engines.{name}.llm_provider")
    provider.answer_llm.set(llm)
    answer = getattr(controller, "answer_trade_graph_question" if name.endswith("graph") else "answer_trade_question")
    options: dict[str, Any] = {"progress": progress}
    if previous:
        stage = importlib.import_module(
            f"final_team2_fastapi.trade.engines.{name}.service.trade_classification_stage_service")
        choices = dict(previous.get("choices") or {})
        choices["facts"] = list(dict.fromkeys([*choices.get("facts", []), *facts]))
        options["choices"] = stage.answer_choices(previous.get("classification"), choices, said=question)
        question = previous["question"]
        if "reuse" in inspect.signature(answer).parameters:
            options["reuse"] = previous.get("search_reuse")
    result = answer(question, **options)
    return dict(result) | {"question": question}


def _camel(value: Any) -> Any:
    if isinstance(value, dict):
        return {to_camel(str(key)): _camel(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_camel(item) for item in value]
    return value


def to_view(result: dict) -> TradeResultView:
    case = result.get("classification") or {}
    questions = case.get("questions") or (result.get("rule_path") or {}).get("questions") or []
    evidence = [{"id": doc.get("id"), "kind": doc.get("kind"), "title": doc.get("title"), "locator": doc.get("locator")}
                for doc in result.get("documents") or []]
    return TradeResultView(
        answer_status=result.get("status") or "SEARCH_ONLY",
        answer=result.get("answer"),
        reason=result.get("withheld_reason") or result.get("blocked_reason"),
        badge=result.get("badge"),
        needs_more_facts=bool(questions) and result.get("status") == "ANSWERED",
        questions=_camel(questions),
        hs_candidates=_camel(result.get("hs_candidates") or []),
        evidence=evidence,
        # HS 번호를 키로 둔 dict 는 배열로 바꾼다.
        national_codes=[{"hs6": hs6, "codes": _camel(codes)} for hs6, codes in (result.get("national_codes") or {}).items()],
        gaps=result.get("gaps") or [],
        notices=result.get("notices") or [],
    )
