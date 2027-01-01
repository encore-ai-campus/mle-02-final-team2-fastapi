from pydantic import Field                                       # 필드 설명

from final_team2_fastapi.schemas.envelope import CamelModel      # camelCase 모델


# ==============================================================
# 회원 한 명의 하루 사용량
# ==============================================================
class MemberUsage(CamelModel):
    member_id: str                                               # 회원 ID
    chat_requests: int                                           # 채팅 질문 수
    input_tokens: int                                            # 입력 토큰
    output_tokens: int                                           # 출력 토큰
    cost_usd: float                                              # 예상 비용(USD)


# ==============================================================
# 하루 사용량
# ==============================================================
class DayUsage(CamelModel):
    date: str                                                    # 날짜 (서울 기준)
    chat_requests: int                                           # 채팅 질문 수
    embed_requests: int                                          # 임베딩 호출 수
    chat_input_tokens: int                                       # 채팅 입력 토큰
    chat_output_tokens: int                                      # 채팅 출력 토큰
    embed_tokens: int                                            # 임베딩 토큰
    cost_usd: float = Field(title="예상 비용. 단가를 설정하지 않은 호출은 빠진다")
    members: list[MemberUsage] = Field(default_factory=list)     # 회원별 내역


# ==============================================================
# 사용량 조회 응답
# ==============================================================
class OpenAIUsageView(CamelModel):
    chat_enabled: bool                                           # OpenAI 채팅 사용 여부
    chat_daily_limit: int | None                                 # 하루 전체 채팅 상한
    chat_user_daily_limit: int | None                            # 회원별 채팅 상한
    embed_daily_limit: int | None                                # 하루 임베딩 상한
    days: list[DayUsage]                                         # 날짜별 사용량
