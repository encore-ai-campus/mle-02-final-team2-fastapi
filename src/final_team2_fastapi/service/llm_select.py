"""작업마다 답변 LLM 을 고른다.

TRADE_LLM_PROVIDER        local(기본, 자체 GPU 서버) 또는 openai
TRADE_LLM_FALLBACK_OPENAI GPU 서버가 꺼져 있을 때 OpenAI 로 넘길지. 기본 false
TRADE_OPENAI_DAILY_LIMIT  OpenAI 로 처리할 하루 작업 수 상한. OpenAI 를 쓰려면 필수
임베딩은 어느 쪽이든 OpenAI 를 쓴다. 바쁨(429)은 꺼짐이 아니므로 넘기지 않는다.
"""

import logging
import os
import threading
import time
from datetime import date

from openai import APIStatusError, OpenAI

from final_team2_fastapi.service.api_error import ApiError
from final_team2_fastapi.trade.engines.simple_project_graph.llm_provider import LOCAL, OPENAI, local_settings

logger = logging.getLogger(__name__)

GPU_CHECK_TIMEOUT = 10                    # 상태 확인 한 번의 제한 시간(초). 첫 연결은 3초를 넘기도 한다
RETRY_WAITS = (1, 3)                      # 상태 확인 재시도 간격(초)
_used: dict[date, int] = {}               # 오늘 OpenAI 로 처리한 작업 수 (재시작하면 다시 센다)
_lock = threading.Lock()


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


def _take_openai_slot() -> None:
    limit = (os.getenv("TRADE_OPENAI_DAILY_LIMIT") or "").strip()
    with _lock:
        today = date.today()
        if not limit.isdigit() or _used.get(today, 0) >= int(limit):
            raise ApiError(503, "OPENAI_LIMIT", "오늘 사용할 수 있는 OpenAI 처리 한도를 넘었거나 한도가 설정되지 않았습니다.")
        _used[today] = _used.get(today, 0) + 1


def choose() -> tuple[str, bool]:
    """(답변 LLM, GPU 대신 넘긴 것인지). 쓸 수 없으면 ApiError."""
    provider = (os.getenv("TRADE_LLM_PROVIDER") or LOCAL).strip().lower()
    if provider not in (LOCAL, OPENAI):
        raise ApiError(503, "LLM_UNAVAILABLE", "답변 모델 설정이 올바르지 않습니다.")
    if provider == OPENAI:
        _take_openai_slot()
        return OPENAI, False
    if gpu_available():
        return LOCAL, False
    if _flag("TRADE_LLM_FALLBACK_OPENAI"):
        _take_openai_slot()
        return OPENAI, True
    raise ApiError(503, "LLM_UNAVAILABLE", "답변 서버가 꺼져 있습니다. 잠시 뒤 다시 시도해 주세요.")
