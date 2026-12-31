"""작업 전에 답변 LLM(자체 GPU 서버)이 켜져 있는지 확인한다.

답변에는 자체 GPU 서버만 쓴다. 꺼져 있으면 다른 곳으로 넘기지 않고 실패한다. 임베딩은 OpenAI 를 쓴다.
"""

import logging
import time

from openai import APIStatusError, OpenAI

from final_team2_fastapi.service.api_error import ApiError
from final_team2_fastapi.trade.engines.simple_project_graph.llm_provider import LOCAL, local_settings

logger = logging.getLogger(__name__)

GPU_CHECK_TIMEOUT = 10                    # 상태 확인 한 번의 제한 시간(초). 첫 연결은 3초를 넘기도 한다
RETRY_WAITS = (1, 3)                      # 상태 확인 재시도 간격(초)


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


def choose() -> str:
    """답변 LLM 이름. 쓸 수 없으면 ApiError."""
    if gpu_available():
        return LOCAL
    raise ApiError(503, "LLM_UNAVAILABLE", "답변 서버가 꺼져 있습니다. 잠시 뒤 다시 시도해 주세요.")
