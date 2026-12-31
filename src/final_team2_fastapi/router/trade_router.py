import logging

from fastapi import APIRouter, Request

from final_team2_fastapi.schemas.envelope import Envelope
from final_team2_fastapi.schemas.trade import TradeJobAccepted, TradeJobRequest, TradeJobView, TradeSourceView
from final_team2_fastapi.service import trade_engine, trade_jobs
from final_team2_fastapi.service.api_error import ApiError

router = APIRouter(prefix="/internal/v1/trade", tags=["trade"])
logger = logging.getLogger(__name__)


@router.post("/jobs", status_code=202, operation_id="createTradeJob", summary="질문 작업 접수")
def create_job(body: TradeJobRequest, request: Request) -> Envelope[TradeJobAccepted]:
    job = trade_jobs.submit(body, request.state.request_id)
    return Envelope(request_id=request.state.request_id, status="SUCCESS",
                    data=TradeJobAccepted(job_id=job.job_id, job_status=job.status))


@router.get("/jobs/{job_id}", operation_id="getTradeJob", summary="작업 상태와 결과")
def get_job(job_id: str, request: Request) -> Envelope[TradeJobView]:
    return Envelope(request_id=request.state.request_id, status="SUCCESS", data=trade_jobs.view(trade_jobs.get(job_id)))


@router.get("/sources", operation_id="listTradeSources", summary="근거 자료 출처와 이용 조건")
def list_sources(request: Request) -> Envelope[list[TradeSourceView]]:
    try:
        rows = trade_engine.sources()
    except Exception as error:
        logger.error("출처 조회 실패: %s", type(error).__name__)
        raise ApiError(503, "SOURCES_UNAVAILABLE", "출처 정보를 지금 읽을 수 없습니다.") from None
    return Envelope(request_id=request.state.request_id, status="SUCCESS", data=[TradeSourceView(**row) for row in rows])
