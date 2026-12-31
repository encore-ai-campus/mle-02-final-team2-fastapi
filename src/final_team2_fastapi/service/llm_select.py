"""작업마다 답변 LLM 을 고른다. 기본은 자체 GPU 서버이고 상한이 없다.

TRADE_LLM_PROVIDER        local(기본) 또는 openai
TRADE_LLM_FALLBACK_OPENAI GPU 서버가 꺼져 있을 때 OpenAI 로 넘길지. 기본 false
OpenAI 를 켜려면 전체·회원별 하루 상한이 둘 다 있어야 서버가 뜬다 (trade/common/openai_usage.py).
OpenAI 는 백엔드가 회원 ID(X-Member-Id)를 붙여 보낸 요청만 쓴다. 승인 여부는 백엔드가 확인한다.
상한에 걸리면 GPU 서버로 바꾸지 않고 안내한다.
"""

import logging
import os
import time

from openai import APIStatusError, OpenAI

from final_team2_fastapi.service.api_error import ApiError
from final_team2_fastapi.trade.common import embedding
from final_team2_fastapi.trade.common import openai_usage
from final_team2_fastapi.trade.engines.simple_project_graph.llm_provider import LOCAL, OPENAI, local_settings

logger = logging.getLogger(__name__)

GPU_CHECK_TIMEOUT = 10                    # 상태 확인 한 번의 제한 시간(초). 첫 연결은 3초를 넘기도 한다
RETRY_WAITS = (1, 3)                      # 상태 확인 재시도 간격(초)


def _flag(name: str) -> bool:
    return (os.getenv(name) or "").strip().lower() in ("1", "true", "yes")


def gpu_available(sleep=time.sleep) -> bool:
    try:
        values = local_settings()
    except ValueError:
        return False
    client = OpenAI(api_key=values["HYEMI_API_KEY"], base_url=values["HYEMI_BASE_URL"], timeout=GPU_CHECK_TIMEOUT, max_retries=0)
    for wait in (*RETRY_WAITS, None):
        try:
            client.models.list()
            return True
        except APIStatusError as error:
            if error.status_code == 429:  # 켜져 있고 바쁜 상태
                return True
        except Exception as error:
            logger.warning("GPU 서버 확인 실패: %s", type(error).__name__)
        if wait is not None:
            sleep(wait)
    return False


def openai_chat_enabled() -> bool:
    return (os.getenv("TRADE_LLM_PROVIDER") or "").strip().lower() == OPENAI or _flag("TRADE_LLM_FALLBACK_OPENAI")


def validate_settings() -> None:
    """서버를 띄우기 전에 확인한다. 잘못되면 ValueError."""
    provider = (os.getenv("TRADE_LLM_PROVIDER") or LOCAL).strip().lower()
    if provider not in (LOCAL, OPENAI):
        raise ValueError("TRADE_LLM_PROVIDER 는 local 또는 openai 여야 해요")
    embedding.spec()
    if openai_usage.limit_of(openai_usage.EMBED_LIMIT) is None:
        raise ValueError(f"{openai_usage.EMBED_LIMIT} 는 0 이상의 정수여야 해요")
    if openai_chat_enabled():
        missing = [name for name in (openai_usage.CHAT_LIMIT, openai_usage.CHAT_USER_LIMIT) if not openai_usage.limit_of(name)]
        if missing:
            raise ValueError(f"OpenAI 채팅을 켜려면 {', '.join(missing)} 를 1 이상으로 설정해야 해요")


def _take_openai_slot(member: str) -> None:
    if not member:
        raise ApiError(403, "MEMBER_REQUIRED", "로그인한 승인 회원의 요청만 처리할 수 있습니다.")
    try:
        reserved = openai_usage.reserve_chat(member)
    except (OSError, ValueError, KeyError) as error:
        logger.error("사용량 집계 실패: %s", type(error).__name__)
        raise ApiError(503, "LLM_UNAVAILABLE", "사용량을 확인할 수 없어 처리하지 않았습니다.") from None
    if not reserved:
        raise ApiError(429, "OPENAI_LIMIT", "오늘 사용량을 다 썼습니다. 내일 다시 이용해 주세요.")


def choose(member: str = "") -> tuple[str, bool]:
    """(답변 LLM, GPU 대신 넘긴 것인지). 쓸 수 없으면 ApiError."""
    provider = (os.getenv("TRADE_LLM_PROVIDER") or LOCAL).strip().lower()
    if provider not in (LOCAL, OPENAI):
        raise ApiError(503, "LLM_UNAVAILABLE", "답변 모델 설정이 올바르지 않습니다.")
    if provider == OPENAI:
        _take_openai_slot(member)
        return OPENAI, False
    if gpu_available():
        return LOCAL, False
    if _flag("TRADE_LLM_FALLBACK_OPENAI"):
        _take_openai_slot(member)
        return OPENAI, True
    raise ApiError(503, "LLM_UNAVAILABLE", "답변 서버가 꺼져 있습니다. 잠시 뒤 다시 시도해 주세요.")
