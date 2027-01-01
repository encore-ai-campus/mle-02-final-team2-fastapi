"""OpenAI 사용량 집계를 API 모양으로 바꾼다."""

from final_team2_fastapi.schemas.usage import DayUsage, MemberUsage, OpenAIUsageView                                   # 사용량 응답 모델
from final_team2_fastapi.service import llm_select                                                                     # OpenAI 사용 여부
from final_team2_fastapi.service.api_error import ApiError                                                             # 코드가 있는 오류
from final_team2_fastapi.trade.common import openai_usage                                                              # 사용량 집계


# ==============================================================
# 최근 days 일 사용량을 응답 모델로 변환
# ==============================================================
def view(days: int) -> OpenAIUsageView:
    try:
        rows = openai_usage.report(days)                                                                               # (날짜, 집계) 목록
    except (OSError, ValueError):                                                                                      # 파일을 읽을 수 없거나 깨진 경우
        raise ApiError(503, "USAGE_UNAVAILABLE", "사용량 집계를 읽을 수 없습니다.") from None                                       # 503 안내
    return OpenAIUsageView(                                                                                            # 상한 설정과 날짜별 내역
        chat_enabled=llm_select.openai_chat_enabled(),
        chat_daily_limit=openai_usage.limit_of(openai_usage.CHAT_LIMIT),
        chat_user_daily_limit=openai_usage.limit_of(openai_usage.CHAT_USER_LIMIT),
        embed_daily_limit=openai_usage.limit_of(openai_usage.EMBED_LIMIT),
        days=[DayUsage(date=day, chat_requests=row["chat"], embed_requests=row["embed"],
                       chat_input_tokens=row["chat_input_tokens"], chat_output_tokens=row["chat_output_tokens"],
                       embed_tokens=row["embed_tokens"], cost_usd=round(row["cost_usd"], 8),
                       members=[MemberUsage(member_id=key, chat_requests=item["chat"], input_tokens=item["input_tokens"],
                                            output_tokens=item["output_tokens"], cost_usd=round(item["cost_usd"], 8))
                                for key, item in sorted(row["members"].items())])
              for day, row in rows])
