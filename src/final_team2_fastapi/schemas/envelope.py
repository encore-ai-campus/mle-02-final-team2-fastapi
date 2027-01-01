from typing import Generic, Literal, TypeVar                                    # 제네릭 타입과 고정 값 타입

from pydantic import BaseModel, ConfigDict                                      # 모델 기반 클래스와 설정
from pydantic.alias_generators import to_camel                                  # snake_case -> camelCase 변환

T = TypeVar("T")                                                                # data 의 타입 변수


# ==============================================================
# 오가는 JSON 은 camelCase, Python 안에서는 snake_case
# ==============================================================
class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)  # JSON 키는 camelCase, 생성은 두 이름 모두 허용


# ==============================================================
# 오류 코드와 사용자 문구
# ==============================================================
class ErrorDetail(CamelModel):
    code: str                                                                   # 화면에서 분기할 고정 코드
    message: str                                                                # 사용자에게 보여 줄 설명


# ==============================================================
# 공통 응답 틀 (Java 서버와 같은 모양). /health 만 감싸지 않는다.
# ==============================================================
class Envelope(CamelModel, Generic[T]):
    request_id: str                                                             # 요청 추적 ID
    status: Literal["SUCCESS", "ERROR"]                                         # 처리 결과
    data: T | None = None                                                       # 성공 데이터
    error: ErrorDetail | None = None                                            # 실패 정보
