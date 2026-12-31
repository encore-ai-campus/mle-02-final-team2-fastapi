"""/internal 요청은 같은 서버(루프백)에서 X-Internal-Token 을 맞춰 보낸 것만 받는다. 요청 ID 도 여기서 붙인다."""

import hmac
import os
import uuid

from fastapi import Request

from final_team2_fastapi.exception_handlers import error_response

MIN_TOKEN_LENGTH = 32
LOOPBACK = ("127.0.0.1", "::1")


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
        if request.client is None or request.client.host not in LOOPBACK:
            response = error_response(request, 403, "FORBIDDEN", "이 서버는 직접 부를 수 없습니다.")
        elif expected is None or not hmac.compare_digest(given.encode(), expected.encode()):
            response = error_response(request, 401, "UNAUTHORIZED", "내부 호출 인증에 실패했습니다.")
    response = response or await call_next(request)
    response.headers["X-Request-Id"] = request.state.request_id
    return response
