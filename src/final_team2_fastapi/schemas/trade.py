from typing import Any, Literal

from pydantic import Field

from final_team2_fastapi.schemas.envelope import CamelModel, ErrorDetail


class TradeJobRequest(CamelModel):
    question: str = Field(min_length=1, max_length=2000, title="질문. 이어서 답할 때는 사용자의 답")
    previous_job_id: str | None = Field(default=None, max_length=64, title="되묻기에 답할 때 앞 작업 ID")
    facts: list[str] = Field(default_factory=list, max_length=20, title="고른 물품 사실 문장")


class TradeSourceView(CamelModel):
    key: str
    title: str
    provider: str | None = None
    url: str | None = None
    notice: str | None = Field(default=None, title="화면에 표시할 이용 조건 안내")


class TradeJobAccepted(CamelModel):
    job_id: str
    job_status: Literal["QUEUED", "RUNNING", "DONE", "FAILED"]


class TradeResultView(CamelModel):
    answer_status: str
    answer: str | None = None
    reason: str | None = None
    badge: str | None = None
    needs_more_facts: bool = Field(title="되묻는 중간 상태인지. 참이면 최종 답이 아니다")
    questions: list[dict[str, Any]] = Field(default_factory=list)
    hs_candidates: list[dict[str, Any]] = Field(default_factory=list)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    national_codes: list[dict[str, Any]] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    notices: list[str] = Field(default_factory=list)


class TradeJobView(TradeJobAccepted):
    progress: list[str] = Field(default_factory=list)
    llm: str | None = Field(default=None, title="답변에 쓴 LLM: local 또는 openai")
    fallback: bool = Field(default=False, title="GPU 서버 대신 OpenAI 로 넘겼는지")
    result: TradeResultView | None = None
    failure: ErrorDetail | None = None
