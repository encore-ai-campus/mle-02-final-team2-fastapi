from typing import Literal                     # 고정 값 타입

from pydantic import BaseModel, Field          # 모델과 필드 설명


# ==============================================================
# 상태 확인 응답
# ==============================================================
class HealthResponse(BaseModel):
    status: Literal["UP"] = Field(title="상태")
    service: str = Field(title="서비스 이름")
    version: str = Field(title="버전")
