"""OpenAI 사용량 집계를 API 모양으로 바꾼다."""

from final_team2_fastapi.schemas.usage import DayUsage, MemberUsage, OpenAIUsageView
from final_team2_fastapi.service import llm_select
from final_team2_fastapi.service.api_error import ApiError
from final_team2_fastapi.trade.common import openai_usage


def view(days: int) -> OpenAIUsageView:
    try:
        rows = openai_usage.report(days)
    except (OSError, ValueError):
        raise ApiError(503, "USAGE_UNAVAILABLE", "사용량 집계를 읽을 수 없습니다.") from None
    return OpenAIUsageView(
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
