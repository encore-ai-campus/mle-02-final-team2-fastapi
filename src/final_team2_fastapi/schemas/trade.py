from typing import Any, Literal

from pydantic import Field, model_validator

from final_team2_fastapi.schemas.envelope import CamelModel, ErrorDetail


class TradeJobRequest(CamelModel):
    question: str = Field(default="", max_length=2000, title="질문. 이어서 답할 때는 사용자의 답")
    previous_job_id: str | None = Field(default=None, max_length=64, title="되묻기에 답할 때 앞 작업 ID")
    facts: list[str] = Field(default_factory=list, max_length=20, title="고른 물품 사실 문장")
    selected_codes: dict[str, str] = Field(default_factory=dict, max_length=10, title="물품 ID 별로 고른 번호 (previousJobId 필요)")

    @model_validator(mode="after")
    def check(self) -> "TradeJobRequest":
        if self.selected_codes and not self.previous_job_id:
            raise ValueError("selectedCodes 는 previousJobId 와 함께 보냅니다")
        if not self.question.strip() and not self.selected_codes:
            raise ValueError("question 또는 selectedCodes 가 필요합니다")
        return self


class TradeSourceView(CamelModel):
    key: str
    title: str
    provider: str | None = None
    url: str | None = None
    notice: str | None = Field(default=None, title="화면에 표시할 이용 조건 안내")


class TradeJobAccepted(CamelModel):
    job_id: str
    job_status: Literal["QUEUED", "RUNNING", "DONE", "FAILED"]


class TradeCodeOption(CamelModel):
    code: str
    name: str
    parent: str


class TradeItemView(CamelModel):
    item_id: str
    name: str
    stage: str
    status: str = Field(title="ASKING 이면 번호를 고르거나 사실을 더 알려 달라는 상태")
    decided: list[dict[str, Any]] = Field(default_factory=list, title="단계별로 정해진 번호")
    options: list[TradeCodeOption] = Field(default_factory=list, title="고를 수 있는 6자리·10자리 번호")


class TradeResultView(CamelModel):
    answer_status: str
    answer: str | None = None
    reason: str | None = None
    badge: str | None = None
    needs_more_facts: bool = Field(title="되묻는 중간 상태인지. 참이면 최종 답이 아니다")
    questions: list[dict[str, Any]] = Field(default_factory=list)
    items: list[TradeItemView] = Field(default_factory=list)
    reviews: list[dict[str, Any]] = Field(default_factory=list, title="고른 번호의 검토 결과")
    hs_candidates: list[dict[str, Any]] = Field(default_factory=list)
    evidence: list[dict[str, Any]] = Field(default_factory=list, title="근거. kind 가 tariff 면 territory, sourceAsOf, rates(세율 행) 포함")
    national_codes: list[dict[str, Any]] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    notices: list[str] = Field(default_factory=list)


class TradeJobView(TradeJobAccepted):
    progress: list[str] = Field(default_factory=list)
    llm: str | None = Field(default=None, title="답변에 쓴 LLM: local(자체 GPU 서버) 또는 openai")
    fallback: bool = Field(default=False, title="GPU 서버 대신 OpenAI 로 넘겼는지")
    result: TradeResultView | None = None
    failure: ErrorDetail | None = None
