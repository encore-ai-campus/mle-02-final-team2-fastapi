from fastapi import APIRouter, Request

from final_team2_fastapi.schemas.envelope import Envelope
from final_team2_fastapi.schemas.trade import TradeJobAccepted, TradeJobRequest, TradeJobView
from final_team2_fastapi.service import trade_jobs

router = APIRouter(prefix="/internal/v1/trade", tags=["trade"])


@router.post("/jobs", status_code=202, operation_id="createTradeJob", summary="질문 작업 접수")
def create_job(body: TradeJobRequest, request: Request) -> Envelope[TradeJobAccepted]:
    job = trade_jobs.submit(body, request.state.request_id)
    return Envelope(request_id=request.state.request_id, status="SUCCESS",
                    data=TradeJobAccepted(job_id=job.job_id, job_status=job.status))


@router.get("/jobs/{job_id}", operation_id="getTradeJob", summary="작업 상태와 결과")
def get_job(job_id: str, request: Request) -> Envelope[TradeJobView]:
    return Envelope(request_id=request.state.request_id, status="SUCCESS", data=trade_jobs.view(trade_jobs.get(job_id)))
