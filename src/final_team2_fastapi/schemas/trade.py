from typing import Any, Literal  # 자유 형식 값과 고정 값 타입

from pydantic import Field, model_validator  # 필드 제약과 모델 검증

from final_team2_fastapi.schemas.envelope import CamelModel, ErrorDetail  # camelCase 모델과 오류 상세


# ==============================================================
# 질문 작업 접수 요청
# ==============================================================
class TradeJobRequest(CamelModel):
    question: str = Field(default="", max_length=2000, title="질문. 이어서 답할 때는 사용자의 답")
    previous_job_id: str | None = Field(default=None, max_length=64, title="되묻기에 답할 때 앞 작업 ID")
    facts: list[str] = Field(default_factory=list, max_length=20, title="고른 물품 사실 문장")
    selected_codes: dict[str, str] = Field(default_factory=dict, max_length=10,
                                           title="물품 ID 별로 고른 번호 (previousJobId 필요)")
    engine: Literal["simple_project_graph", "simple_project"] | None = Field(
        default=None, title="답할 엔진. 없으면 서버 설정. 이어 묻기는 앞 작업의 엔진")

    # ==============================================================
    # 필드 사이의 조건 검사
    # ==============================================================
    @model_validator(mode="after")
    def check(self) -> "TradeJobRequest":
        if self.selected_codes and not self.previous_job_id:             # 번호만 고르고 앞 작업을 안 보낸 경우
            raise ValueError("selectedCodes 는 previousJobId 와 함께 보냅니다")
        if not self.question.strip() and not self.selected_codes:        # 질문도 선택도 없는 경우
            raise ValueError("question 또는 selectedCodes 가 필요합니다")
        return self                                                      # 검증을 통과한 모델


# ==============================================================
# 근거 자료 하나의 출처
# ==============================================================
class TradeSourceView(CamelModel):
    key: str                                                            # 자료 식별 key
    title: str                                                          # 자료 이름
    provider: str | None = None                                         # 제공 기관
    url: str | None = None                                              # 원문 주소
    notice: str | None = Field(default=None, title="화면에 표시할 이용 조건 안내")


# ==============================================================
# 접수한 작업
# ==============================================================
class TradeJobAccepted(CamelModel):
    job_id: str                                                 # 작업 ID
    job_status: Literal["QUEUED", "RUNNING", "DONE", "FAILED"]  # 작업 상태
    engine: str                                                 # 답하는 엔진


# ==============================================================
# 고를 수 있는 품목번호 하나
# ==============================================================
class TradeCodeOption(CamelModel):
    code: str                       # 품목번호
    name: str                       # 품명
    parent: str                     # 상위 번호


# ==============================================================
# 분류 대상 물품 하나의 진행 상태
# ==============================================================
class TradeItemView(CamelModel):
    item_id: str                                                                               # 물품 식별자
    name: str                                                                                  # 물품 이름
    stage: str                                                                                 # 분류 단계
    status: str = Field(title="ASKING 이면 번호를 고르거나 사실을 더 알려 달라는 상태")
    decided: list[dict[str, Any]] = Field(default_factory=list, title="단계별로 정해진 번호")
    options: list[TradeCodeOption] = Field(default_factory=list, title="고를 수 있는 6자리·10자리 번호")


# ==============================================================
# 화면에 보여 줄 분류 결과
# ==============================================================
class TradeResultView(CamelModel):
    answer_status: str                                                                 # 답변 상태
    answer: str | None = None                                                          # 답변 본문
    reason: str | None = None                                                          # 답을 보류·차단한 이유
    badge: str | None = None                                                           # 답변 근거 등급 표시
    needs_more_facts: bool = Field(title="되묻는 중간 상태인지. 참이면 최종 답이 아니다")
    questions: list[dict[str, Any]] = Field(default_factory=list)                      # 되물을 질문
    items: list[TradeItemView] = Field(default_factory=list)                           # 물품별 상태
    reviews: list[dict[str, Any]] = Field(default_factory=list, title="고른 번호의 검토 결과")
    tree: dict[str, Any] | None = Field(default=None,
                                        title="번호 고르기 트리. items[{id, name, selected, hints, nodes[{key, code, label, pick, hints, children}]}]")
    hs_candidates: list[dict[str, Any]] = Field(default_factory=list)                  # 품목번호 후보
    evidence: list[dict[str, Any]] = Field(default_factory=list,
                                           title="근거. kind 가 tariff 면 territory, territoryName, sourceAsOf, rates(세율 행), 아니면 text(원문) 포함")
    national_codes: list[dict[str, Any]] = Field(default_factory=list)                 # 국내 세번 목록
    gaps: list[str] = Field(default_factory=list)                                      # 부족한 정보
    notices: list[str] = Field(default_factory=list)                                   # 안내 문구


# ==============================================================
# LLM·임베딩 호출 한 건 (백엔드가 이력에 저장)
# ==============================================================
class TradeCallUsage(CamelModel):
    provider: Literal["LOCAL", "OPENAI"]
    model: str
    purpose: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    seconds: float
    success: bool
    error_code: str | None = None


# ==============================================================
# 작업 상태와 결과
# ==============================================================
class TradeJobView(TradeJobAccepted):
    progress: list[str] = Field(default_factory=list)                                     # 진행 단계 문구
    llm: str | None = Field(default=None, title="답변에 쓴 LLM: local(자체 GPU 서버) 또는 openai")
    fallback: bool = Field(default=False, title="GPU 서버 대신 OpenAI 로 넘겼는지")
    result: TradeResultView | None = None                                                 # 완료 시 결과
    failure: ErrorDetail | None = None                                                    # 실패 시 오류
    elapsed_seconds: float | None = Field(default=None, title="대기를 뺀 처리 시간(초). 끝난 작업만")
    usage: list[TradeCallUsage] = Field(default_factory=list, title="LLM·임베딩 호출 목록. 끝난 작업만")
