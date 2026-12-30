from fastapi import APIRouter                                                               # 라우터

from final_team2_fastapi import __version__                                                 # 서비스 버전
from final_team2_fastapi.schemas.health import HealthResponse                               # 응답 모델

router = APIRouter(tags=["health"])                                                         # 상태 확인 라우터


# ==============================================================
# 서버 상태 확인
# ==============================================================
@router.get("/health", operation_id="getHealth", summary="서버 상태 확인")
def get_health() -> HealthResponse:
    return HealthResponse(status="UP", service="final-team2-fastapi", version=__version__)  # 고정 응답
