"""설정한 엔진을 부르고 결과를 API 모양으로 바꾼다. 엔진 모듈은 처음 쓸 때 import 한다 (색인이 크다)."""

import importlib                                                                                                        # 엔진 모듈 동적 import
import inspect                                                                                                          # 함수가 받는 인자 확인
import os                                                                                                               # 환경 변수
import re                                                                                                               # 남은 근거 표시 지우기
from typing import Any                                                                                                  # 자유 형식 타입

from pydantic.alias_generators import to_camel                                                                          # snake_case -> camelCase 변환

from final_team2_fastapi.schemas.trade import TradeCodeOption, TradeItemView, TradeResultView                           # 응답 모델
from final_team2_fastapi.service.api_error import ApiError                                                              # 코드가 있는 오류
from final_team2_fastapi.service import tariff_view                                                                     # 관세율 표시

ENGINES = ("simple", "simple_graph", "simple_project", "simple_project_graph")                                          # 선택할 수 있는 엔진


# ==============================================================
# 설정한 엔진 이름 반환
# ==============================================================
def engine_name() -> str:
    name = (os.getenv("TRADE_ENGINE") or "simple_project_graph").strip()                                                # 기본은 검사·검증이 있는 graph 엔진
    if name not in ENGINES:                                                                                             # 알 수 없는 이름이면
        raise ValueError(f"TRADE_ENGINE 은 {', '.join(ENGINES)} 중 하나여야 해요")                                              # 설정 오류
    return name


# ==============================================================
# 설정한 엔진의 controller 모듈과 이름 반환
# ==============================================================
def _controller():
    name = engine_name()
    module = "trade_graph_controller" if name.endswith("graph") else "trade_controller"                                 # graph 엔진은 controller 이름이 다름
    return importlib.import_module(f"final_team2_fastapi.trade.engines.{name}.controller.{module}"), name               # 처음 쓸 때 import


# ==============================================================
# 엔진의 색인을 미리 올림
# ==============================================================
def warm_up() -> None:
    controller, _ = _controller()                                                                                       # 사용할 controller
    if hasattr(controller, "warm_up"):                                                                                  # 준비 함수가 있는 엔진만
        controller.warm_up()


# ==============================================================
# 근거 자료의 출처 목록 조회
# ==============================================================
def sources() -> list[dict]:
    """근거 자료의 출처와 이용 조건. DB 만 읽고 LLM·임베딩은 부르지 않는다."""
    module = importlib.import_module(f"final_team2_fastapi.trade.engines.{engine_name()}.repository.trade_repository")  # 엔진의 저장소 모듈
    return [{"key": key, **info} for key, info in module.TradeRepository().sources.items()]                             # {key, title, provider, ...} 목록


# ==============================================================
# 물품 하나에서 고를 수 있는 번호 목록
# ==============================================================
def _options(case: dict, item_id: str) -> list[TradeCodeOption]:
    """트리에서 사용자가 고를 수 있는 번호 (6자리 이상)."""
    nodes = (case.get("tree") or {}).get("nodes") or []                                                                 # 트리의 번호 노드
    return [TradeCodeOption(code=node["code"], name=node.get("name") or "", parent=node.get("parent") or "")            # 물품의 6자리 이상 번호만
            for node in nodes if node.get("component") == item_id and len(node["code"]) > 4]


# ==============================================================
# 고른 번호가 선택지에 있는지 확인
# ==============================================================
def check_selection(previous: dict, selected: dict[str, str]) -> None:
    case = previous.get("classification") or {}                                                                         # 앞 결과의 분류 상태
    for item_id, code in selected.items():                                                                              # 물품별 선택 확인
        if code not in {option.code for option in _options(case, item_id)}:                                             # 선택지에 없으면
            raise ApiError(422, "INVALID_SELECTION", "고를 수 없는 번호입니다.")                                                  # 422 거절


# ==============================================================
# 설정한 엔진에 질문하고 결과 반환
# ==============================================================
def ask(question: str, llm: str, previous: dict | None, facts: list[str], progress,
        selected: dict[str, str] | None = None) -> dict:
    """previous: 앞 작업의 엔진 결과. 있으면 question 은 되묻기에 대한 답이다."""
    controller, name = _controller()                                                                                    # 사용할 controller 와 엔진 이름
    provider = importlib.import_module(f"final_team2_fastapi.trade.engines.{name}.llm_provider")                        # 엔진의 LLM 선택 모듈
    provider.answer_llm.set(llm)                                                                                        # 이번 작업에 쓸 LLM 지정
    answer = getattr(controller, "answer_trade_graph_question" if name.endswith("graph") else "answer_trade_question")  # 엔진 종류별 질문 함수
    options: dict[str, Any] = {"progress": progress}                                                                    # 진행 상황 callback
    if previous:                                                                                                        # 이어서 답하는 경우
        stage = importlib.import_module(                                                                                # 상담 상태를 다루는 모듈
            f"final_team2_fastapi.trade.engines.{name}.service.trade_classification_stage_service")
        choices = dict(previous.get("choices") or {})                                                                   # 앞 차례의 선택 상태 사본
        choices["facts"] = list(dict.fromkeys([*choices.get("facts", []), *facts]))                                     # 확인한 사실 누적 (중복 제거)
        case = previous.get("classification")                                                                           # 앞 분류 상태
        if selected:                                                                                                    # 고른 번호를 트리에 적으면 엔진이 다시 찾지 않고 그 번호를 검토한다
            case = case | {"tree": case["tree"] | {"selected": selected}}                                               # 고른 번호를 트리에 기록
        options["choices"] = stage.answer_choices(case, choices, said=question)                                         # 이번 답을 반영한 선택 상태
        question = previous["question"]                                                                                 # 검색은 처음 질문으로 유지
        if "reuse" in inspect.signature(answer).parameters:                                                             # 검색 재사용을 지원하는 엔진만
            options["reuse"] = previous.get("search_reuse")                                                             # 앞 검색 결과 전달
    result = answer(question, **options)                                                                                # 엔진 실행
    return dict(result) | {"question": question}                                                                        # 결과에 질문을 함께 보관


# ==============================================================
# 후보 트리를 화면용 계층(류 → 호 → 소호 → 10자리)으로 변환. 트리가 없으면 None
# ==============================================================
def _tree(case: dict) -> dict | None:
    tree = case.get("tree")                                                                                       # 엔진이 만든 후보 트리
    if not tree or not tree.get("nodes"):                                                                         # 트리를 만들지 않은 답변
        return None
    base = f"final_team2_fastapi.trade.engines.{engine_name()}"                                                   # 설정한 엔진의 모듈 경로
    builder = importlib.import_module(f"{base}.service.trade_candidate_tree_service")                             # 화면용 트리 생성
    chapters = importlib.import_module(f"{base}.model.hs_chapter_model").CHAPTER_NAMES                            # {류 2자리: 류 이름}
    view = builder.hierarchy(case, {"questions": []} | tree, tree.get("selected") or {})                                              # 물품별 호 아래 계층
    for item in view["items"]:                                                                                    # 호를 류 아래로 묶음
        grouped: dict[str, dict] = {}                                                                             # 류 번호 -> 류 노드 (호 순서 유지)
        for node in item["nodes"]:
            chapter = node["key"][:2]                                                                             # 호 앞 2자리가 류
            if chapter not in grouped:                                                                            # 처음 나온 류
                grouped[chapter] = {"key": f"chapter:{chapter}", "code": f"제{int(chapter)}류",
                                    "label": chapters.get(chapter, ""), "pick": "", "hints": [], "children": []}
            grouped[chapter]["children"].append(node)                                                             # 류 아래에 호 추가
        item["nodes"] = list(grouped.values())                                                                    # 최상위를 류로 교체
    return view


# ==============================================================
# dict 키를 재귀로 camelCase 변환
# ==============================================================
def _camel(value: Any) -> Any:
    if isinstance(value, dict):                                                                                         # dict 이면
        return {to_camel(str(key)): _camel(item) for key, item in value.items()}                                        # 키와 값을 변환
    if isinstance(value, list):                                                                                         # 목록이면
        return [_camel(item) for item in value]                                                                         # 항목마다 변환
    return value                                                                                                        # 그 밖의 값은 그대로


# ==============================================================
# 답변의 근거 ID([RULE:30] 등)를 출처명으로 바꿈. 근거 목록에 없는 ID 는 지움
# ==============================================================
LEFT_TAG = re.compile(r"[ \t]*\[\s*(?:CASE|RULE|TARIFF):[^\[\]]*\]")                                                        # 바꾸지 못하고 남은 내부 표시


def _readable(answer: str | None, documents: list) -> str | None:
    if not answer:
        return answer
    service = importlib.import_module(f"final_team2_fastapi.trade.engines.{engine_name()}.service.trade_answer_service")
    if replace := getattr(service, "readable_answer", None):                                                            # 치환 함수가 있는 엔진만
        named = [doc for doc in documents if doc.get("kind") != "case" or doc.get("decision")]                           # 이름을 만들 수 있는 문서만
        answer = replace(answer, named)
    return LEFT_TAG.sub("", answer)


# ==============================================================
# 엔진 결과를 API 응답 모델로 변환
# ==============================================================
def to_view(result: dict) -> TradeResultView:
    case = result.get("classification") or {}                                                                           # 분류 상태
    questions = case.get("questions") or (result.get("rule_path") or {}).get("questions") or []                         # 되물을 질문 (상담 상태 우선)
    items = [TradeItemView(                                                                                             # 물품별 진행 상태
        item_id=item["item_id"], name=item.get("name") or "", stage=item.get("stage") or "",
        status=item.get("status") or "",
        decided=[{"stage": stage, "code": row.get("code"), "name": row.get("name")}
                 for stage, row in (item.get("selected") or {}).items()],
        options=_options(case, item["item_id"])) for item in case.get("items") or []]
    asking = any(item.status == "ASKING" for item in items)                                                             # 번호 선택을 기다리는지
    reviews = (case.get("tree") or {}).get("review") or []                                                              # 고른 번호의 검토 결과
    documents = result.get("documents") or []                                                                           # 근거 문서
    answer = _readable(result.get("answer"), documents)                                                                 # 답변 본문 (내부 근거 ID 는 보이지 않게)
    if result.get("status") == "ANSWERED":                                                                              # 답한 경우에만
        answer = tariff_view.with_rates(answer, case.get("items") or [], documents)                                     # 한국 세율 덧붙임
    evidence = [tariff_view.evidence_view(doc) for doc in documents]                                                    # 응답용 근거
    stale = tariff_view.fallback_notices(documents)                                                                     # 이전 연도 세율 안내
    asking_now = any(item.status == "ASKING" for item in items) or bool(questions)                                      # 아직 되묻는 중인지
    if stale and answer and result.get("status") == "ANSWERED" and not asking_now:                                      # 최종 답일 때만
        answer = "\n\n".join([answer, *(f"※ {text}" for text in stale)])                                                # 본문에 안내 추가
    return TradeResultView(                                                                                             # 응답 조립
        answer_status=result.get("status") or "SEARCH_ONLY",
        answer=answer,
        reason=result.get("withheld_reason") or result.get("blocked_reason"),
        badge=result.get("badge"),
        needs_more_facts=result.get("status") == "ANSWERED" and (asking or bool(questions)),
        questions=_camel(questions),
        items=items,
        reviews=_camel(reviews),
        tree=_tree(case),                                                                                         # 번호를 고르는 계층 트리
        hs_candidates=_camel(result.get("hs_candidates") or []),
        evidence=evidence,
        # HS 번호를 키로 둔 dict 는 배열로 바꾼다.
        # HS6 -> 국내 번호 목록
        national_codes=[{"hs6": hs6, "codes": _camel(codes)} for hs6, codes in (result.get("national_codes") or {}).items()],
        gaps=result.get("gaps") or [],
        notices=[*stale, *(result.get("notices") or [])],
    )
