"""작업마다 답변 LLM 을 고른다. 기본은 자체 GPU 서버이고 상한이 없다.

TRADE_LLM_PROVIDER        local(기본) 또는 openai
TRADE_LLM_FALLBACK_OPENAI GPU 서버가 꺼져 있을 때 OpenAI 로 넘길지. 기본 false
OpenAI 를 켜려면 전체·회원별 하루 상한이 둘 다 있어야 서버가 뜬다 (trade/common/openai_usage.py).
OpenAI 는 백엔드가 회원 ID(X-Member-Id)를 붙여 보낸 요청만 쓴다. 승인 여부는 백엔드가 확인한다.
상한에 걸리면 GPU 서버로 바꾸지 않고 안내한다.
"""

import logging                                                                                                      # 서버 로그
import os                                                                                                           # 환경 변수
import time                                                                                                         # 재시도 대기

from openai import APIStatusError, OpenAI                                                                           # OpenAI 호환 client 와 상태 코드 오류

from final_team2_fastapi.service.api_error import ApiError                                                          # 코드가 있는 오류
from final_team2_fastapi.trade.common import embedding                                                              # 임베딩 설정
from final_team2_fastapi.trade.common import openai_usage                                                           # 사용량 집계
from final_team2_fastapi.trade.engines.simple_project_graph.llm_provider import LOCAL, OPENAI, local_settings       # 자체 GPU 서버 접속 설정

logger = logging.getLogger(__name__)                                                                                # 모듈 로거

GPU_CHECK_TIMEOUT = 10                                                                                              # 상태 확인 한 번의 제한 시간(초). 첫 연결은 3초를 넘기도 한다
RETRY_WAITS = (1, 3)                                                                                                # 상태 확인 재시도 간격(초)


# ==============================================================
# 환경 변수가 켜짐 값인지 확인
# ==============================================================
def _flag(name: str) -> bool:
    return (os.getenv(name) or "").strip().lower() in ("1", "true", "yes")                                          # 1, true, yes 만 켜짐


# ==============================================================
# 자체 GPU 서버가 응답하는지 확인 (재시도 포함)
# ==============================================================
def gpu_available(sleep=time.sleep) -> bool:
    try:
        values = local_settings()                                                                                   # 접속 설정 읽기
    except ValueError:
        return False                                                                                                # 설정이 없으면 사용할 수 없음
    # 짧은 제한 시간, 자동 재시도 끔
    client = OpenAI(api_key=values["HYEMI_API_KEY"], base_url=values["HYEMI_BASE_URL"], timeout=GPU_CHECK_TIMEOUT, max_retries=0)
    for wait in (*RETRY_WAITS, None):                                                                               # 마지막 시도 뒤에는 기다리지 않음
        try:
            client.models.list()                                                                                    # 모델 목록 조회로 생존 확인
            return True                                                                                             # 응답하면 사용 가능
        except APIStatusError as error:
            if error.status_code == 429:                                                                            # 켜져 있고 바쁜 상태
                return True                                                                                         # 켜져 있음
        except Exception as error:
            logger.warning("GPU 서버 확인 실패: %s", type(error).__name__)                                                # 예외 종류만 기록
        if wait is not None:
            sleep(wait)                                                                                             # 다음 시도 전 대기
    return False                                                                                                    # 모두 실패


# ==============================================================
# OpenAI 채팅이 켜져 있는지 확인
# ==============================================================
def openai_chat_enabled() -> bool:
    return (os.getenv("TRADE_LLM_PROVIDER") or "").strip().lower() == OPENAI or _flag("TRADE_LLM_FALLBACK_OPENAI")  # 기본 제공자이거나 대체 사용이 켜진 경우


# ==============================================================
# 서버를 띄우기 전 LLM·임베딩 설정 검사
# ==============================================================
def validate_settings() -> None:
    """서버를 띄우기 전에 확인한다. 잘못되면 ValueError."""
    provider = (os.getenv("TRADE_LLM_PROVIDER") or LOCAL).strip().lower()                                           # 설정한 제공자
    if provider not in (LOCAL, OPENAI):                                                                             # 허용 값 확인
        raise ValueError("TRADE_LLM_PROVIDER 는 local 또는 openai 여야 해요")
    embedding.spec()                                                                                                # 임베딩 모델 설정 검사
    if openai_usage.limit_of(openai_usage.EMBED_LIMIT) is None:                                                     # 임베딩 상한 검사
        raise ValueError(f"{openai_usage.EMBED_LIMIT} 는 0 이상의 정수여야 해요")
    if openai_chat_enabled():                                                                                       # 채팅을 쓸 때만 상한 필수
        # 설정이 없거나 0 인 상한 이름
        missing = [name for name in (openai_usage.CHAT_LIMIT, openai_usage.CHAT_USER_LIMIT) if not openai_usage.limit_of(name)]
        if missing:                                                                                                 # 하나라도 없으면 기동 중단
            raise ValueError(f"OpenAI 채팅을 켜려면 {', '.join(missing)} 를 1 이상으로 설정해야 해요")


# ==============================================================
# OpenAI 질문 한 건을 예약 (안 되면 ApiError)
# ==============================================================
def _take_openai_slot(member: str) -> None:
    if not member:                                                                                                  # 회원을 알 수 없으면
        raise ApiError(403, "MEMBER_REQUIRED", "로그인한 승인 회원의 요청만 처리할 수 있습니다.")                                       # 거절
    try:
        reserved = openai_usage.reserve_chat(member)                                                                # 전체·회원 상한을 함께 확인
    except (OSError, ValueError, KeyError) as error:                                                                # 집계 파일 문제
        logger.error("사용량 집계 실패: %s", type(error).__name__)                                                         # 예외 종류만 기록
        raise ApiError(503, "LLM_UNAVAILABLE", "사용량을 확인할 수 없어 처리하지 않았습니다.") from None                               # 확인할 수 없으면 쓰지 않음
    if not reserved:                                                                                                # 상한 도달
        raise ApiError(429, "OPENAI_LIMIT", "오늘 사용량을 다 썼습니다. 내일 다시 이용해 주세요.")                                       # 429 안내


# ==============================================================
# 작업에 쓸 답변 LLM 선택
# ==============================================================
def choose(member: str = "") -> tuple[str, bool]:
    """(답변 LLM, GPU 대신 넘긴 것인지). 쓸 수 없으면 ApiError."""
    provider = (os.getenv("TRADE_LLM_PROVIDER") or LOCAL).strip().lower()                                           # 설정한 제공자
    if provider not in (LOCAL, OPENAI):                                                                             # 허용 값 밖이면
        raise ApiError(503, "LLM_UNAVAILABLE", "답변 모델 설정이 올바르지 않습니다.")                                              # 실행 중 설정 오류
    if provider == OPENAI:                                                                                          # OpenAI 를 기본으로 쓰는 경우
        _take_openai_slot(member)                                                                                   # 상한 예약
        return OPENAI, False                                                                                        # 대체가 아닌 OpenAI
    if gpu_available():                                                                                             # GPU 서버가 살아 있으면
        return LOCAL, False                                                                                         # 자체 서버 사용
    if _flag("TRADE_LLM_FALLBACK_OPENAI"):                                                                          # 꺼졌고 대체를 허용하면
        _take_openai_slot(member)                                                                                   # 상한 예약
        return OPENAI, True                                                                                         # 대체 사용
    raise ApiError(503, "LLM_UNAVAILABLE", "답변 서버가 꺼져 있습니다. 잠시 뒤 다시 시도해 주세요.")                                      # 쓸 수 있는 모델 없음
