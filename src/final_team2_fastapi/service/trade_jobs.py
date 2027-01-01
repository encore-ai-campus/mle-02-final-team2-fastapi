"""작업을 메모리에 두고 한 번에 하나씩 처리한다. 재시작하면 작업은 사라진다.

동시에 하나만 처리하는 이유: 작은 서버의 메모리와 GPU 서버의 동시 요청 제한.
"""

import logging                                                                                                  # 서버 로그
import threading                                                                                                # 작업 목록 잠금
import time                                                                                                     # 작업 완료 시각
import uuid                                                                                                     # 작업 ID 생성
from concurrent.futures import ThreadPoolExecutor                                                               # 단일 작업 스레드
from contextvars import copy_context                                                                            # 요청 문맥을 작업 스레드에 전달
from dataclasses import dataclass, field                                                                        # 작업 상태 객체

from final_team2_fastapi.schemas.envelope import ErrorDetail                                                    # 오류 상세
from final_team2_fastapi.schemas.trade import TradeJobRequest, TradeJobView                                     # 요청·응답 모델
from final_team2_fastapi.service import llm_select, trade_engine                                                # LLM 선택과 엔진
from final_team2_fastapi.service.api_error import ApiError                                                      # 코드가 있는 오류
from final_team2_fastapi.trade.common import embedding                                                          # 임베딩 실패 표시
from final_team2_fastapi.trade.common import openai_usage                                                       # 사용량 집계

logger = logging.getLogger(__name__)                                                                            # 모듈 로거

MAX_WAITING = 5                                                                                                 # 처리 중을 포함해 받아 두는 작업 수
KEEP_SECONDS = 3600                                                                                             # 끝난 작업을 보관하는 시간


# ==============================================================
# 질문 작업 하나의 상태
# ==============================================================
@dataclass
class Job:
    job_id: str                                                                                                 # 작업 ID
    status: str = "QUEUED"                                                                                      # QUEUED, RUNNING, DONE, FAILED
    progress: list[str] = field(default_factory=list)                                                           # 진행 단계 문구
    llm: str | None = None                                                                                      # 답변에 쓴 LLM
    fallback: bool = False                                                                                      # OpenAI 로 대체했는지
    result: dict | None = None                                                                                  # 엔진 결과
    failure: ErrorDetail | None = None                                                                          # 실패 정보
    finished: float | None = None                                                                               # 끝난 시각 (끝나기 전에는 None)


_jobs: dict[str, Job] = {}                                                                                      # 작업 ID -> 작업
_lock = threading.Lock()                                                                                        # 작업 목록 보호
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="trade-job")                                       # 작업을 하나씩 처리


# ==============================================================
# 작업을 검사해 큐에 넣고 반환
# ==============================================================
def submit(request: TradeJobRequest, request_id: str, member_id: str = "") -> Job:
    with _lock:                                                                                                 # 검사와 등록을 한 번에
        now = time.time()                                                                                       # 현재 시각
        for key in [k for k, j in _jobs.items() if j.finished and now - j.finished > KEEP_SECONDS]:             # 보관 시간이 지난 작업
            del _jobs[key]                                                                                      # 삭제
        previous = None                                                                                         # 이어 갈 앞 결과
        if request.previous_job_id:                                                                             # 이어서 답하는 요청
            before = _jobs.get(request.previous_job_id)                                                         # 앞 작업
            if before is None or before.result is None:                                                         # 없거나 결과가 없으면
                raise ApiError(404, "PREVIOUS_JOB_NOT_FOUND", "이어서 답할 앞 작업이 없습니다. 처음부터 다시 질문해 주세요.")            # 404 안내
            previous = before.result                                                                            # 앞 결과 사용
            if request.selected_codes:                                                                          # 번호를 고른 경우
                trade_engine.check_selection(previous, request.selected_codes)                                  # 선택지 확인
        if sum(j.finished is None for j in _jobs.values()) >= MAX_WAITING:                                      # 끝나지 않은 작업 수 확인
            raise ApiError(429, "BUSY", "처리 중인 질문이 많습니다. 잠시 뒤 다시 시도해 주세요.")                                     # 429 안내
        job = Job(job_id=uuid.uuid4().hex)                                                                      # 새 작업
        _jobs[job.job_id] = job                                                                                 # 목록에 등록
    _pool.submit(copy_context().run, _run, job, request, previous, request_id, member_id)                       # 작업 스레드에서 실행
    return job                                                                                                  # 접수 결과


# ==============================================================
# 작업 하나를 실행해 결과나 실패를 기록
# ==============================================================
def _run(job: Job, request: TradeJobRequest, previous: dict | None, request_id: str, member_id: str) -> None:
    job.status = "RUNNING"                                                                                      # 실행 시작
    openai_usage.member_id.set(member_id)                                                                       # 사용량 집계에 쓸 회원
    notes: set[str] = set()                                                                                     # 작업 중 남기는 표시
    openai_usage.notes.set(notes)                                                                               # 이번 작업의 표시 저장소 지정
    try:
        job.llm, job.fallback = llm_select.choose(member_id)                                                    # 답변 LLM 결정
        job.result = trade_engine.ask(request.question, job.llm, previous, request.facts, job.progress.append,  # 엔진 실행
                                      request.selected_codes)
        if "embed_skipped" in notes:                                                                            # 임베딩 상한으로 건너뛴 경우
            job.result["notices"] = [openai_usage.EMBED_SKIPPED_NOTICE, *(job.result.get("notices") or [])]     # 안내 추가
        if embedding.FAILED_NOTE in notes:                                                                      # 임베딩 호출이 실패한 경우
            job.result["notices"] = [embedding.FAILED_NOTICE, *(job.result.get("notices") or [])]               # 안내 추가
        job.status = "DONE"                                                                                     # 완료
    except ApiError as error:                                                                                   # 안내할 수 있는 오류
        job.failure = ErrorDetail(code=error.code, message=error.message)                                       # 그대로 전달
        job.status = "FAILED"                                                                                   # 실패
    except Exception as error:                                                                                  # 예상 밖 오류
        code, message = _failure(error)                                                                         # 화면용 코드와 문구로 변환
        # 예외 문구에는 질문이나 내부 주소가 섞일 수 있어 종류만 남긴다.
        logger.error("작업 실패: requestId=%s type=%s code=%s", request_id, type(error).__name__, code)
        job.failure = ErrorDetail(code=code, message=message)                                                   # 실패 정보 기록
        job.status = "FAILED"                                                                                   # 실패
    finally:                                                                                                    # 성공·실패 공통
        job.finished = time.time()                                                                              # 보관 시간 계산 기준


# ==============================================================
# 예외 연쇄를 살펴 화면용 코드와 문구 결정
# ==============================================================
def _failure(error: BaseException) -> tuple[str, str]:
    seen: set[int] = set()                                                                                      # 순환 방지
    current: BaseException | None = error                                                                       # 지금 살피는 예외
    while current is not None and id(current) not in seen:                                                      # 원인을 따라감
        seen.add(id(current))                                                                                   # 방문 표시
        kind = type(current)                                                                                    # 예외 종류
        if kind.__module__.split(".")[0] in ("openai", "nemoguardrails", "httpx", "langchain_openai"):          # LLM·통신 라이브러리의 예외만
            if "RateLimit" in kind.__name__:                                                                    # 호출 제한
                return "LLM_BUSY", "답변 서버가 바쁩니다. 잠시 뒤 다시 시도해 주세요."                                              # 바쁨 안내
            if "Timeout" in kind.__name__:                                                                      # 시간 초과
                return "LLM_TIMEOUT", "답변 서버의 응답이 늦어 처리하지 못했습니다."                                               # 지연 안내
        current = current.__cause__ or current.__context__                                                      # 다음 원인
    return "ENGINE_ERROR", "질문을 처리하지 못했습니다."                                                                    # 그 밖의 실패


# ==============================================================
# 작업 조회 (없으면 404)
# ==============================================================
def get(job_id: str) -> Job:
    job = _jobs.get(job_id)                                                                                     # 작업 또는 None
    if job is None:                                                                                             # 없으면
        raise ApiError(404, "JOB_NOT_FOUND", "작업을 찾을 수 없습니다.")                                                  # 404
    return job                                                                                                  # 작업 반환


# ==============================================================
# 작업을 응답 모델로 변환
# ==============================================================
def view(job: Job) -> TradeJobView:
    return TradeJobView(job_id=job.job_id, job_status=job.status, progress=list(job.progress), llm=job.llm,     # 결과는 있을 때만 변환
                        fallback=job.fallback, failure=job.failure,
                        result=trade_engine.to_view(job.result) if job.result else None)
