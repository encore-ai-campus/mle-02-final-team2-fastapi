"""작업을 메모리에 두고 한 번에 하나씩 처리한다. 재시작하면 작업은 사라진다.

동시에 하나만 처리하는 이유: 작은 서버의 메모리와 GPU 서버의 동시 요청 제한.
"""

import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import dataclass, field

from final_team2_fastapi.schemas.envelope import ErrorDetail
from final_team2_fastapi.schemas.trade import TradeJobRequest, TradeJobView
from final_team2_fastapi.service import llm_select, trade_engine
from final_team2_fastapi.service.api_error import ApiError
from final_team2_fastapi.trade.common import embedding
from final_team2_fastapi.trade.common import openai_usage

logger = logging.getLogger(__name__)

MAX_WAITING = 5          # 처리 중을 포함해 받아 두는 작업 수
KEEP_SECONDS = 3600      # 끝난 작업을 보관하는 시간


@dataclass
class Job:
    job_id: str
    status: str = "QUEUED"
    progress: list[str] = field(default_factory=list)
    llm: str | None = None
    fallback: bool = False
    result: dict | None = None
    failure: ErrorDetail | None = None
    finished: float | None = None


_jobs: dict[str, Job] = {}
_lock = threading.Lock()
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="trade-job")


def submit(request: TradeJobRequest, request_id: str, member_id: str = "") -> Job:
    with _lock:
        now = time.time()
        for key in [k for k, j in _jobs.items() if j.finished and now - j.finished > KEEP_SECONDS]:
            del _jobs[key]
        previous = None
        if request.previous_job_id:
            before = _jobs.get(request.previous_job_id)
            if before is None or before.result is None:
                raise ApiError(404, "PREVIOUS_JOB_NOT_FOUND", "이어서 답할 앞 작업이 없습니다. 처음부터 다시 질문해 주세요.")
            previous = before.result
            if request.selected_codes:
                trade_engine.check_selection(previous, request.selected_codes)
        if sum(j.finished is None for j in _jobs.values()) >= MAX_WAITING:
            raise ApiError(429, "BUSY", "처리 중인 질문이 많습니다. 잠시 뒤 다시 시도해 주세요.")
        job = Job(job_id=uuid.uuid4().hex)
        _jobs[job.job_id] = job
    _pool.submit(copy_context().run, _run, job, request, previous, request_id, member_id)
    return job


def _run(job: Job, request: TradeJobRequest, previous: dict | None, request_id: str, member_id: str) -> None:
    job.status = "RUNNING"
    openai_usage.member_id.set(member_id)
    notes: set[str] = set()
    openai_usage.notes.set(notes)
    try:
        job.llm, job.fallback = llm_select.choose(member_id)
        job.result = trade_engine.ask(request.question, job.llm, previous, request.facts, job.progress.append,
                                      request.selected_codes)
        if "embed_skipped" in notes:
            job.result["notices"] = [openai_usage.EMBED_SKIPPED_NOTICE, *(job.result.get("notices") or [])]
        if embedding.FAILED_NOTE in notes:
            job.result["notices"] = [embedding.FAILED_NOTICE, *(job.result.get("notices") or [])]
        job.status = "DONE"
    except ApiError as error:
        job.failure = ErrorDetail(code=error.code, message=error.message)
        job.status = "FAILED"
    except Exception as error:
        code, message = _failure(error)
        # 예외 문구에는 질문이나 내부 주소가 섞일 수 있어 종류만 남긴다.
        logger.error("작업 실패: requestId=%s type=%s code=%s", request_id, type(error).__name__, code)
        job.failure = ErrorDetail(code=code, message=message)
        job.status = "FAILED"
    finally:
        job.finished = time.time()


def _failure(error: BaseException) -> tuple[str, str]:
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        kind = type(current)
        if kind.__module__.split(".")[0] in ("openai", "nemoguardrails", "httpx", "langchain_openai"):
            if "RateLimit" in kind.__name__:
                return "LLM_BUSY", "답변 서버가 바쁩니다. 잠시 뒤 다시 시도해 주세요."
            if "Timeout" in kind.__name__:
                return "LLM_TIMEOUT", "답변 서버의 응답이 늦어 처리하지 못했습니다."
        current = current.__cause__ or current.__context__
    return "ENGINE_ERROR", "질문을 처리하지 못했습니다."


def get(job_id: str) -> Job:
    job = _jobs.get(job_id)
    if job is None:
        raise ApiError(404, "JOB_NOT_FOUND", "작업을 찾을 수 없습니다.")
    return job


def view(job: Job) -> TradeJobView:
    return TradeJobView(job_id=job.job_id, job_status=job.status, progress=list(job.progress), llm=job.llm,
                        fallback=job.fallback, failure=job.failure,
                        result=trade_engine.to_view(job.result) if job.result else None)
