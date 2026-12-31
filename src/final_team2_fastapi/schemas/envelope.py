from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

T = TypeVar("T")


# ==============================================================
# 오가는 JSON 은 camelCase, Python 안에서는 snake_case
# ==============================================================
class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class ErrorDetail(CamelModel):
    code: str
    message: str


# ==============================================================
# 공통 응답 틀 (Java 서버와 같은 모양). /health 만 감싸지 않는다.
# ==============================================================
class Envelope(CamelModel, Generic[T]):
    request_id: str
    status: Literal["SUCCESS", "ERROR"]
    data: T | None = None
    error: ErrorDetail | None = None
