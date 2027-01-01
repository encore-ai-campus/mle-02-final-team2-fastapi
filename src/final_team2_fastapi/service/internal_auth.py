"""/internal 요청은 X-Internal-Token 이 맞아야 받는다(없거나 틀리면 401). 요청 ID 도 여기서 붙인다."""

import hmac                                                                                 # 시간 차이가 드러나지 않는 문자열 비교
import os                                                                                   # 환경 변수
import uuid                                                                                 # 요청 ID 생성

from fastapi import Request                                                                 # 요청 객체

from final_team2_fastapi.exception_handlers import error_response                           # 공통 오류 응답

MIN_TOKEN_LENGTH = 32                                                                       # 내부 토큰 최소 길이


# ==============================================================
# 설정한 내부 토큰 반환 (32자 미만이면 None)
# ==============================================================
def internal_token() -> str | None:
    token = (os.getenv("TRADE_INTERNAL_TOKEN") or "").strip()                               # 설정값 (앞뒤 공백 제거)
    return token if len(token) >= MIN_TOKEN_LENGTH else None                                # 짧은 토큰은 없는 것으로 취급


# ==============================================================
# 요청 ID 를 붙이고 /internal 의 토큰을 확인하는 미들웨어
# ==============================================================
async def guard(request: Request, call_next):
    incoming = request.headers.get("X-Request-Id", "")                                      # 백엔드가 보낸 요청 ID
    # 형식이 맞으면 그대로, 아니면 새로 생성
    request.state.request_id = incoming if 0 < len(incoming) <= 64 and incoming.replace("-", "").isalnum() else str(uuid.uuid4())
    response = None                                                                         # 거절 응답 (통과면 None)
    if request.url.path.startswith("/internal"):                                            # 내부 API 만 토큰 확인
        expected = internal_token()                                                         # 기대하는 토큰
        given = request.headers.get("X-Internal-Token", "")                                 # 받은 토큰
        if expected is None or not hmac.compare_digest(given.encode(), expected.encode()):  # 미설정이거나 다르면
            response = error_response(request, 401, "UNAUTHORIZED", "내부 호출 인증에 실패했습니다.")    # 401 응답
    response = response or await call_next(request)                                         # 거절하지 않았으면 다음 처리 실행
    response.headers["X-Request-Id"] = request.state.request_id                             # 응답에도 요청 ID 기록
    return response                                                                         # 최종 응답
