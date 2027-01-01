"""OpenAI 사용량. 하루 상한을 확인하고, 날짜별 집계를 파일에 남기며, 호출마다 로그를 적는다.

TRADE_OPENAI_CHAT_DAILY_LIMIT       OpenAI 채팅 하루 전체 상한 (질문 수). 채팅을 켜려면 필수
TRADE_OPENAI_CHAT_USER_DAILY_LIMIT  OpenAI 채팅 회원별 하루 상한 (질문 수). 채팅을 켜려면 필수
TRADE_OPENAI_EMBED_DAILY_LIMIT      OpenAI 임베딩 하루 전체 상한 (호출 수). 기본 1000
TRADE_OPENAI_*_USD_PER_1M           예상 비용 계산용 100만 토큰 단가. 비우면 비용은 기록하지 않는다
TRADE_USAGE_FILE                    집계 파일. 기본 logs/openai_usage.json (실행 폴더 기준)

자체 GPU 서버 호출은 세지 않는다. 하루는 한국 시간 기준이다. 프로세스 하나를 전제로 한다.
"""

import json
import logging
import os
import threading
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import perf_counter
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult

CHAT_LIMIT = "TRADE_OPENAI_CHAT_DAILY_LIMIT"
CHAT_USER_LIMIT = "TRADE_OPENAI_CHAT_USER_DAILY_LIMIT"
EMBED_LIMIT = "TRADE_OPENAI_EMBED_DAILY_LIMIT"
DEFAULT_EMBED_LIMIT = 1000
PRICES = {"chat_input": "TRADE_OPENAI_CHAT_INPUT_USD_PER_1M", "chat_output": "TRADE_OPENAI_CHAT_OUTPUT_USD_PER_1M",
          "embed": "TRADE_OPENAI_EMBED_USD_PER_1M"}
KEEP_DAYS = 90
SEOUL = timezone(timedelta(hours=9))
EMBED_SKIPPED_NOTICE = "오늘 의미 검색 사용량을 다 써서 키워드·그래프 검색 결과만으로 답했습니다."

# 요청한 회원과, 이번 작업에서 생긴 일. notes 는 엔진의 다른 스레드와 같은 객체를 함께 쓴다.
member_id: ContextVar[str] = ContextVar("trade_member_id", default="")
notes: ContextVar[set | None] = ContextVar("trade_usage_notes", default=None)

logger = logging.getLogger("final_team2_fastapi.openai_usage")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
_lock = threading.Lock()


# ==============================================================
# 설정한 사용량 상한 반환
# ==============================================================
def limit_of(name: str) -> int | None:
    """설정한 상한. 비었거나 0 이상의 정수가 아니면 None (임베딩만 비었을 때 기본값)."""
    value = (os.getenv(name) or "").strip()
    if not value and name == EMBED_LIMIT:
        return DEFAULT_EMBED_LIMIT
    return int(value) if value.isdigit() else None


# ==============================================================
# 서울 기준 오늘 날짜
# ==============================================================
def today() -> str:
    return datetime.now(SEOUL).date().isoformat()


# ==============================================================
# 사용량 집계 파일 경로
# ==============================================================
def _path() -> Path:
    return Path((os.getenv("TRADE_USAGE_FILE") or "").strip() or "logs/openai_usage.json")


# ==============================================================
# 사용량 집계 읽기
# ==============================================================
def _load() -> dict:
    path = _path()
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


# ==============================================================
# 사용량 집계를 임시 파일을 거쳐 저장
# ==============================================================
def _save(data: dict) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(dict(sorted(data.items())[-KEEP_DAYS:]), ensure_ascii=False), encoding="utf-8")
    os.replace(temp, path)


# ==============================================================
# 오늘 날짜의 집계 항목 반환 (없으면 생성)
# ==============================================================
def _day(data: dict) -> dict:
    return data.setdefault(today(), {"chat": 0, "embed": 0, "chat_input_tokens": 0, "chat_output_tokens": 0,
                                     "embed_tokens": 0, "cost_usd": 0.0, "members": {}})


# ==============================================================
# 회원별 집계 항목 반환 (없으면 생성)
# ==============================================================
def _member(day: dict, key: str) -> dict:
    return day["members"].setdefault(key, {"chat": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0})


# ==============================================================
# 채팅 질문 한 건 예약 (상한 초과면 False)
# ==============================================================
def reserve_chat(member: str) -> bool:
    """OpenAI 로 처리할 질문 하나를 센다. 전체나 회원 상한이 찼거나 설정이 없으면 False."""
    total, per_member = limit_of(CHAT_LIMIT), limit_of(CHAT_USER_LIMIT)
    if not member or not total or not per_member:
        return False
    with _lock:
        data = _load()
        day = _day(data)
        row = _member(day, member)
        if day["chat"] >= total or row["chat"] >= per_member:
            return False
        day["chat"] += 1
        row["chat"] += 1
        _save(data)
    return True


# ==============================================================
# 임베딩 호출 한 건 예약 (상한 초과면 False)
# ==============================================================
def reserve_embedding() -> bool:
    """임베딩 호출 하나를 센다. 상한이 찼거나 집계를 못 하면 False 이고 이번 작업에 표시를 남긴다."""
    try:
        limit = limit_of(EMBED_LIMIT)
        with _lock:
            data = _load()
            day = _day(data)
            allowed = limit is not None and day["embed"] < limit
            if allowed:
                day["embed"] += 1
                _save(data)
    except (OSError, ValueError, KeyError) as error:
        logger.error("사용량 집계 실패: %s", type(error).__name__)
        allowed = False
    if not allowed and (found := notes.get()) is not None:
        found.add("embed_skipped")
    return allowed


# ==============================================================
# 단가 설정값 반환 (없으면 None)
# ==============================================================
def _price(key: str) -> float | None:
    try:
        return float(os.getenv(PRICES[key]) or "")
    except ValueError:
        return None


# ==============================================================
# 토큰 수와 단가로 예상 비용 계산
# ==============================================================
def _cost(input_tokens: int | None, output_tokens: int | None, kind: str) -> float | None:
    if input_tokens is None:
        return None
    if kind == "embed":
        price = _price("embed")
        return None if price is None else input_tokens * price / 1_000_000
    in_price, out_price = _price("chat_input"), _price("chat_output")
    if in_price is None or out_price is None:
        return None
    return (input_tokens * in_price + (output_tokens or 0) * out_price) / 1_000_000


# ==============================================================
# OpenAI 호출의 토큰과 예상 비용 기록
# ==============================================================
def record(kind: str, purpose: str, model: str | None, input_tokens: int | None, output_tokens: int | None = None,
           calls: int = 1) -> None:
    """OpenAI 호출의 토큰과 예상 비용을 로그와 집계에 남긴다. 질문·답 내용은 적지 않는다. kind: chat 또는 embed"""
    member = member_id.get()
    cost = _cost(input_tokens, output_tokens, kind)
    logger.info("openai kind=%s purpose=%s model=%s member=%s calls=%s input_tokens=%s output_tokens=%s cost_usd=%s",
                kind, purpose, model or "-", member or "-", calls,
                "unknown" if input_tokens is None else input_tokens,
                "unknown" if output_tokens is None and kind == "chat" else output_tokens or 0,
                "unknown" if cost is None else f"{cost:.8f}")
    try:
        with _lock:
            data = _load()
            day = _day(data)
            day["cost_usd"] += cost or 0.0
            if kind == "embed":
                day["embed_tokens"] += input_tokens or 0
            else:
                day["chat_input_tokens"] += input_tokens or 0
                day["chat_output_tokens"] += output_tokens or 0
                row = _member(day, member or "-")
                row["input_tokens"] += input_tokens or 0
                row["output_tokens"] += output_tokens or 0
                row["cost_usd"] += cost or 0.0
            _save(data)
    except (OSError, ValueError, KeyError) as error:
        logger.error("사용량 집계 실패: %s", type(error).__name__)


# ==============================================================
# 최근 날짜의 사용량 집계 목록
# ==============================================================
def report(days: int) -> list[tuple[str, dict]]:
    """최근 날짜부터 (날짜, 집계)."""
    with _lock:
        data = _load()
    since = (datetime.now(SEOUL).date() - timedelta(days=days - 1)).isoformat()
    return [(day, row) for day, row in sorted(data.items(), reverse=True) if day >= since]


# ==============================================================
# OpenAI 채팅 호출의 사용량을 기록하는 callback
# ==============================================================
class OpenAIUsageCallback(BaseCallbackHandler):
    """OpenAI 채팅 모델에만 붙인다. 호출마다 record 를 부른다."""

    # ==============================================================
    # 호출별 시작 시각 저장소 초기화
    # ==============================================================
    def __init__(self) -> None:
        self.starts: dict[UUID, float] = {}

    # ==============================================================
    # 호출 시작 시각 보관
    # ==============================================================
    def on_chat_model_start(self, serialized: dict, messages: list, *, run_id: UUID, **kwargs: object) -> None:
        self.starts[run_id] = perf_counter()

    # ==============================================================
    # 응답의 토큰 사용량 기록
    # ==============================================================
    def on_llm_end(self, response: LLMResult, *, run_id: UUID, **kwargs: object) -> None:
        self.starts.pop(run_id, None)
        message = getattr(response.generations[0][0], "message", None)
        usage = getattr(message, "usage_metadata", None) or {}
        model = (getattr(message, "response_metadata", None) or {}).get("model_name")
        record("chat", "answer", model, usage.get("input_tokens"), usage.get("output_tokens"))

    # ==============================================================
    # 실패한 호출 기록
    # ==============================================================
    def on_llm_error(self, error: BaseException, *, run_id: UUID, **kwargs: object) -> None:
        self.starts.pop(run_id, None)
        record("chat", "answer_failed", None, None)
