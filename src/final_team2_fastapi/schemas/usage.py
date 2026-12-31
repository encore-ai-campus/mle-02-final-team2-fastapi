from pydantic import Field

from final_team2_fastapi.schemas.envelope import CamelModel


class MemberUsage(CamelModel):
    member_id: str
    chat_requests: int
    input_tokens: int
    output_tokens: int
    cost_usd: float


class DayUsage(CamelModel):
    date: str
    chat_requests: int
    embed_requests: int
    chat_input_tokens: int
    chat_output_tokens: int
    embed_tokens: int
    cost_usd: float = Field(title="예상 비용. 단가를 설정하지 않은 호출은 빠진다")
    members: list[MemberUsage] = Field(default_factory=list)


class OpenAIUsageView(CamelModel):
    chat_enabled: bool
    chat_daily_limit: int | None
    chat_user_daily_limit: int | None
    embed_daily_limit: int | None
    days: list[DayUsage]
