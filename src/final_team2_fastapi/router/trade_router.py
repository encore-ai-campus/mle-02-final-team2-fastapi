import logging                                                                                                            # 서버 로그
from typing import Annotated                                                                                              # 타입에 검증 조건 부착

from fastapi import APIRouter, Header, Query, Request                                                                     # 라우터, 헤더·쿼리 파라미터, 요청 객체
from fastapi.concurrency import run_in_threadpool                                                                         # 막히는 작업을 스레드에서 실행

from final_team2_fastapi.schemas.envelope import Envelope                                                                 # 공통 응답 틀
from final_team2_fastapi.schemas.photo import TradePhotoView                                                              # 사진 읽기 응답 모델
from final_team2_fastapi.schemas.trade import TradeJobAccepted, TradeJobRequest, TradeJobView, TradeSourceView            # 질문 작업 요청·응답 모델
from final_team2_fastapi.schemas.usage import OpenAIUsageView                                                             # 사용량 응답 모델
from final_team2_fastapi.service import photo_reader, trade_engine, trade_jobs, usage                                     # 사진 읽기, 엔진, 작업 큐, 사용량 서비스
from final_team2_fastapi.service.api_error import ApiError                                                                # 코드가 있는 오류

router = APIRouter(prefix="/internal/v1/trade", tags=["trade"])                                                           # 백엔드 전용 질문 API 라우터
logger = logging.getLogger(__name__)                                                                                      # 모듈 로거


# ==============================================================
# 질문 작업 접수 (202 와 작업 ID 반환)
# ==============================================================
@router.post("/jobs", status_code=202, operation_id="createTradeJob", summary="질문 작업 접수")
def create_job(body: TradeJobRequest, request: Request,                                                                   # 요청 본문과 요청 객체
               member_id: Annotated[str, Header(alias="X-Member-Id", max_length=40, pattern=r"^[A-Za-z0-9_-]*$",          # 백엔드가 붙인 회원 ID (없으면 빈 값)
                                                description="백엔드가 확인한 승인 회원 ID. OpenAI 를 쓰려면 필수")] = "",
               ) -> Envelope[TradeJobAccepted]:
    job = trade_jobs.submit(body, request.state.request_id, member_id)                                                    # 작업 큐에 등록
    return Envelope(request_id=request.state.request_id, status="SUCCESS",                                                # 접수한 작업의 ID 와 상태 반환
                    data=TradeJobAccepted(job_id=job.job_id, job_status=job.status))


# ==============================================================
# 사진 한 장 읽기. 본문은 JPEG 파일 그대로이며 저장하지 않음
# ==============================================================
@router.post("/photos", operation_id="readTradePhoto", summary="사진에서 품명·재질·용도 읽기",
             openapi_extra={"requestBody": {"required": True, "content": {
                 "image/jpeg": {"schema": {"type": "string", "format": "binary"}}}}})
async def read_photo(request: Request) -> Envelope[TradePhotoView]:
    if request.headers.get("Content-Type", "").split(";")[0].strip() != "image/jpeg":
        raise ApiError(400, "INVALID_PHOTO", "JPEG 사진만 받습니다.")
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > photo_reader.MAX_BYTES:
            raise ApiError(413, "PHOTO_TOO_LARGE", "사진이 너무 큽니다.")
    view = await run_in_threadpool(photo_reader.read, bytes(data))
    return Envelope(request_id=request.state.request_id, status="SUCCESS", data=view)


# ==============================================================
# 작업 상태와 결과 조회
# ==============================================================
@router.get("/jobs/{job_id}", operation_id="getTradeJob", summary="작업 상태와 결과")
def get_job(job_id: str, request: Request) -> Envelope[TradeJobView]:
    return Envelope(request_id=request.state.request_id, status="SUCCESS", data=trade_jobs.view(trade_jobs.get(job_id)))  # 없는 작업이면 404


# ==============================================================
# OpenAI 사용량 조회
# ==============================================================
@router.get("/usage", operation_id="getOpenAIUsage", summary="OpenAI 사용량 (관리자용)")
def get_usage(request: Request, days: Annotated[int, Query(ge=1, le=90)] = 7) -> Envelope[OpenAIUsageView]:
    # 관리자인지는 백엔드가 확인하고 중계한다.
    return Envelope(request_id=request.state.request_id, status="SUCCESS", data=usage.view(days))                         # 최근 days 일 집계


# ==============================================================
# 답변 근거 자료의 출처 목록
# ==============================================================
@router.get("/sources", operation_id="listTradeSources", summary="근거 자료 출처와 이용 조건")
def list_sources(request: Request) -> Envelope[list[TradeSourceView]]:
    try:                                                                                                                  # DB 조회 실패 대비
        rows = trade_engine.sources()                                                                                     # 출처별 dict 목록
    except Exception as error:
        logger.error("출처 조회 실패: %s", type(error).__name__)                                                                # 예외 종류만 기록
        raise ApiError(503, "SOURCES_UNAVAILABLE", "출처 정보를 지금 읽을 수 없습니다.") from None                                      # 원인을 감춘 503
    # 응답 모델로 변환
    return Envelope(request_id=request.state.request_id, status="SUCCESS", data=[TradeSourceView(**row) for row in rows])
