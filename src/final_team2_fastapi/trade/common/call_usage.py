"""질문 작업 하나에서 부른 LLM·임베딩 호출을 모은다. 백엔드가 이 목록을 이력에 저장한다.

작업 밖(앱 시작 준비, 도구 실행)의 호출은 모으지 않는다. 질문과 답의 원문은 담지 않는다.
"""

from contextvars import ContextVar  # 작업별 목록

LOCAL = "LOCAL"    # 자체 서버
OPENAI = "OPENAI"  # OpenAI API

calls: ContextVar[list[dict] | None] = ContextVar("trade_call_usage", default=None)  # 지금 작업의 호출 목록


# ==============================================================
# 이번 작업의 빈 목록을 만들어 연결
# ==============================================================
def start() -> list[dict]:
    found: list[dict] = []  # 이번 작업의 호출
    calls.set(found)
    return found


# ==============================================================
# 호출 한 건 추가. 토큰을 모르면 0 이 아니라 None 으로 둔다
# ==============================================================
def add(provider: str, model: str | None, purpose: str, input_tokens: int | None, output_tokens: int | None,
        seconds: float, error: str | None = None) -> None:
    if (found := calls.get()) is not None:
        found.append({"provider": provider, "model": (model or "unknown")[:100], "purpose": purpose[:60],
                      "input_tokens": input_tokens, "output_tokens": output_tokens, "seconds": round(seconds, 3),
                      "success": error is None, "error_code": error[:50] if error else None})
