"""지금 실행 중인 엔진. 공용 코드는 이 값으로 저장소를 고르고 캐시를 엔진별로 나눈다.

두 엔진이 한 프로세스에서 같이 돌 수 있어 전역 설정이 아니라 문맥 변수에 둔다. 새 스레드에는 넘어가지 않으므로
스레드를 직접 만들면 그 안에서 use() 를 다시 부른다.
"""

import functools                       # 감싼 함수의 이름·서명 유지
from collections.abc import Callable   # 함수 형
from contextlib import contextmanager  # with 문
from contextvars import ContextVar     # 요청·스레드별 값
from dataclasses import dataclass      # 값 묶음
from typing import TypeVar             # 반환 형 유지

Function = TypeVar("Function", bound=Callable)  # 감싸는 함수의 형


# ==============================================================
# 엔진 하나의 구분 값
# ==============================================================
@dataclass(frozen=True)
class Engine:
    name: str             # 엔진 이름 (로그 폴더, 캐시 키)
    repository: Callable  # 이 엔진의 TradeRepository 클래스
    database: str         # oracle 또는 neo4j (재실행 로그 종류)

    # ==============================================================
    # 블록 안의 실행을 이 엔진으로 표시
    # ==============================================================
    @contextmanager
    def use(self):
        token = active.set(self)
        try:
            yield self
        finally:
            active.reset(token)

    # ==============================================================
    # 함수 전체를 이 엔진으로 실행
    # ==============================================================
    def bound(self, function: Function) -> Function:
        @functools.wraps(function)
        def run(*args, **kwargs):
            with self.use():
                return function(*args, **kwargs)

        return run


active: ContextVar[Engine | None] = ContextVar("trade_engine", default=None)


# ==============================================================
# 지금 실행 중인 엔진. 정해지지 않았으면 실패
# ==============================================================
def current() -> Engine:
    if (engine := active.get()) is None:
        raise LookupError("실행 중인 엔진이 정해지지 않았어요")
    return engine
