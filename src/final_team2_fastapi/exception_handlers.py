import logging                                                                                       # 서버 로그

from fastapi import FastAPI, Request                                                                 # 웹 애플리케이션과 요청 객체
from fastapi.exceptions import RequestValidationError                                                # 요청 검증 실패 예외
from fastapi.responses import JSONResponse                                                           # JSON 응답

from final_team2_fastapi.schemas.envelope import Envelope, ErrorDetail                               # 공통 응답 틀
from final_team2_fastapi.service.api_error import ApiError                                           # 코드가 있는 오류

logger = logging.getLogger(__name__)                                                                 # 모듈 로거


# ==============================================================
# 공통 오류 응답
# ==============================================================
def error_response(request: Request, status_code: int, code: str, message: str) -> JSONResponse:
    body = Envelope(request_id=getattr(request.state, "request_id", ""), status="ERROR",             # 요청 ID 와 오류 코드를 담은 본문 구성
                    error=ErrorDetail(code=code, message=message))
    return JSONResponse(status_code=status_code, content=body.model_dump(by_alias=True))             # camelCase 키의 JSON 으로 반환


# ==============================================================
# ApiError 를 공통 오류 응답으로 변환
# ==============================================================
async def handle_api_error(request: Request, error: ApiError) -> JSONResponse:
    return error_response(request, error.status_code, error.code, error.message)                     # 오류가 정한 상태 코드·코드·문구 사용


# ==============================================================
# 요청 검증 실패 응답. 입력값은 되돌려 주지 않는다.
# ==============================================================
async def handle_validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
    return error_response(request, 422, "INVALID_REQUEST", "요청 형식이 올바르지 않습니다.")                      # 입력 내용 없이 422 반환


# ==============================================================
# 처리하지 못한 예외 응답
# 메시지에는 개인정보가 섞일 수 있으므로 예외 종류만 기록하고 응답에는 담지 않는다.
# ==============================================================
async def handle_unexpected_error(request: Request, error: Exception) -> JSONResponse:
    logger.error("서버 요청 처리 실패: %s", type(error).__name__)                                            # 예외 종류만 기록
    return error_response(request, 500, "INTERNAL_ERROR", "서버 내부 오류가 발생했습니다.")


# ==============================================================
# 애플리케이션에 공통 예외 처리기 등록
# ==============================================================
def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, handle_api_error)                                            # 업무 오류
    app.add_exception_handler(RequestValidationError, handle_validation_error)                       # 422
    app.add_exception_handler(Exception, handle_unexpected_error)                                    # 500
