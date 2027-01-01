import os                                                                        # 환경 변수 조회
from contextlib import asynccontextmanager                                       # 시작 때 준비 작업

import uvicorn                                                                   # ASGI 서버
from fastapi import FastAPI                                                      # 웹 애플리케이션

from final_team2_fastapi import __version__                                      # 서비스 버전
from final_team2_fastapi.exception_handlers import register_exception_handlers   # 공통 예외 처리
from final_team2_fastapi.router import health_router, trade_router               # 상태 확인·질문 라우터
from final_team2_fastapi.service import internal_auth, llm_select, trade_engine  # 내부 토큰, 설정 검사, 엔진 준비


# ==============================================================
# 첫 질문이 느리지 않게 검색 색인을 미리 올린다. TRADE_WARM_UP=true 일 때만 한다.
# ==============================================================
@asynccontextmanager
async def lifespan(_: FastAPI):
    llm_select.validate_settings()                                               # OpenAI 상한 설정이 틀리면 뜨지 않는다
    if (os.getenv("TRADE_WARM_UP") or "").strip().lower() == "true":             # 설정값이 true 일 때만
        trade_engine.warm_up()                                                   # 엔진 색인 미리 올리기
    yield                                                                        # 여기서부터 요청 처리


app = FastAPI(                                                                   # OpenAPI 문서의 기본 정보
    lifespan=lifespan,
    title="MLE 2기 최종 2팀 FastAPI",
    description="Java 서버가 중계해 호출하는 Python 서비스",
    version=__version__,
)
register_exception_handlers(app)                                                 # 422·500 응답 형식
app.include_router(health_router.router)                                         # GET /health
app.include_router(trade_router.router)                                          # /internal/v1/trade
app.middleware("http")(internal_auth.guard)                                      # 요청 ID 와 내부 토큰


# ==============================================================
# 콘솔 실행 진입점 (기본 127.0.0.1:8000)
# ==============================================================
def run() -> None:
    if internal_auth.internal_token() is None:                                   # 토큰 없이는 띄우지 않는다
        raise SystemExit("TRADE_INTERNAL_TOKEN 을 32자 이상으로 설정하세요.")
    host = os.getenv("APP_HOST", "127.0.0.1")                                    # 수신 주소
    port = int(os.getenv("APP_PORT", "8000"))                                    # 수신 포트
    uvicorn.run(app, host=host, port=port)                                       # 서버 실행
