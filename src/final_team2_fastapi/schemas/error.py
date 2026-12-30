from pydantic import BaseModel, Field  # 모델과 필드 설명


# ==============================================================
# 공통 오류 응답 (Java 서버와 같은 code·message 형식)
# ==============================================================
class ErrorResponse(BaseModel):
    code: str = Field(title="오류 코드")   # 화면에서 분기할 때 쓰는 고정 코드
    message: str = Field(title="설명")   # 내부 원인을 담지 않는 설명
