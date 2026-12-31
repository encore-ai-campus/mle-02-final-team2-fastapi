"""/internal 요청은 X-Internal-Token 이 맞아야 받는다(없거나 틀리면 401). 요청 ID 도 여기서 붙인다."""

import hmac
import os
import uuid

from fastapi import Request

from final_team2_fastapi.exception_handlers import error_response

MIN_TOKEN_LENGTH = 32


def internal_token() -> str | None:
    token = (os.getenv("TRADE_INTERNAL_TOKEN") or "").strip()
    return token if len(token) >= MIN_TOKEN_LENGTH else None


async def guard(request: Request, call_next):
    incoming = request.headers.get("X-Request-Id", "")
    request.state.request_id = incoming if 0 < len(incoming) <= 64 and incoming.replace("-", "").isalnum() else str(uuid.uuid4())
    response = None
    if request.url.path.startswith("/internal"):
        expected = internal_token()
        given = request.headers.get("X-Internal-Token", "")
        if expected is None or not hmac.compare_digest(given.encode(), expected.encode()):
            response = error_response(request, 401, "UNAUTHORIZED", "내부 호출 인증에 실패했습니다.")
    response = response or await call_next(request)
    response.headers["X-Request-Id"] = request.state.request_id
    return response
