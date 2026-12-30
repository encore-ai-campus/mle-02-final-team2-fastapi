import os                                                                       # 환경 변수 조회

import uvicorn                                                                  # ASGI 서버
from fastapi import FastAPI                                                     # 웹 애플리케이션

from final_team2_fastapi import __version__                                     # 서비스 버전
from final_team2_fastapi.exception_handlers import register_exception_handlers  # 공통 예외 처리
from final_team2_fastapi.router import health_router                            # 상태 확인 라우터

app = FastAPI(                                                                  # OpenAPI 문서의 기본 정보
    title="MLE 2기 최종 2팀 FastAPI",
    description="Java 서버가 중계해 호출하는 Python 서비스",
    version=__version__,
)
register_exception_handlers(app)                                                # 422·500 응답 형식
app.include_router(health_router.router)                                        # GET /health


# ==============================================================
# 콘솔 실행 진입점 (기본 127.0.0.1:8000)
# ==============================================================
def run() -> None:
    host = os.getenv("APP_HOST", "127.0.0.1")                                   # 수신 주소
    port = int(os.getenv("APP_PORT", "8000"))                                   # 수신 포트
    uvicorn.run(app, host=host, port=port)                                      # 서버 실행
