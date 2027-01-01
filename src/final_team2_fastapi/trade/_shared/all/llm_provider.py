"""답변 LLM(기본 자체 GPU 서버, 설정으로 OpenAI 선택)과 RAGAS 채점 LLM 의 선택지, 원격 접속 설정입니다. 안전 검사(Guardrails)는 답변 LLM 을 따라가고, 임베딩은 항상 OpenAI API 입니다.

원격 LLM 은 OpenAI 호환 API(.env 의 HYEMI_API_KEY·HYEMI_BASE_URL·HYEMI_MODEL)이며 모델은 HYEMI_MODEL 로 바꿉니다. 추론(Thinking)을 끄고 부릅니다.
"""

from contextvars import ContextVar                                                                  # 요청마다 다른 답변 LLM 선택
import json                                                                                        # 채점 응답에서 잘림 여부 확인
import os                                                                                          # HYEMI_* 환경변수 읽기
import re                                                                                          # 필드 설명의 공백 정리
from functools import lru_cache                                                                    # 원격 Client 를 프로세스에서 한 번만 생성
from urllib.parse import urlparse                                                                  # 접속 주소의 호스트 확인

from langchain_core.language_models import BaseChatModel                                           # 채팅 모델 자료형
from langchain_openai import ChatOpenAI                                                            # 원격 LLM 요청 본문을 고치는 기반 클래스
from openai import OpenAI                                                                          # OpenAI 호환 Client
from openai.lib._pydantic import to_strict_json_schema                                             # SDK 가 전송할 때 쓰는 스키마 변환

OPENAI = "openai"                                                                                  # 설정으로 켠 경우만 (상한 필수)
LOCAL = "local"                                                                                    # 원격 LLM
LLM_LABELS = {OPENAI: "OpenAI API", LOCAL: "자체 GPU 서버"}                                               # 화면 선택지 이름
LOCAL_TIMEOUT = 180                                                                                # 원격 LLM 요청 하나의 제한 시간(초). 대기열에서 기다리는 시간 포함
THINKING_OFF = {"enable_thinking": False}                                                          # 추론 끄기
LOCAL_ANSWER_TOKENS = 4096                                                                         # 원격 답변의 출력 한도 (서버가 받는 상한)
answer_llm: ContextVar[str] = ContextVar("trade_answer_llm", default=LOCAL)                        # 이번 요청의 답변 LLM. 정하지 않으면 GPU 서버
BLOCKED_HOSTS = ("openai.com", "openai.azure.com")                                                 # GPU 서버 주소로 쓸 수 없는 호스트 (상한 우회 방지)
guard_llm: ContextVar[str] = ContextVar("trade_guard_llm", default="")                             # 안전 검사만 따로 정할 때 씀 (평가). 비면 answer_llm 과 같음


# ==============================================================
# 원격 채점의 출력 한도. 환경변수가 비면 4096(지금 서버가 받는 상한). 서버 상한을 올리면 8192 처럼 바꿈
# ==============================================================
def local_max_tokens() -> int:
    value = (os.getenv("TRADE_LOCAL_JUDGE_MAX_TOKENS") or "4096").strip()

    if not value.isdigit() or int(value) < 1:
        raise ValueError(f"TRADE_LOCAL_JUDGE_MAX_TOKENS 는 1 이상의 정수여야 해요: {value}")
    return int(value)


# ==============================================================
# 채점 응답 본문이 출력 한도에서 잘렸는지 (finish_reason=length). 읽을 수 없는 본문은 잘림으로 세지 않음
# ==============================================================
def is_truncated(body: bytes) -> bool:
    try:
        return any(choice.get("finish_reason") == "length" for choice in json.loads(body)["choices"])
    except (ValueError, KeyError, TypeError, AttributeError):
        return False


# ==============================================================
# 원격 LLM 환경변수 세 개를 읽음. 비어 있으면 ValueError (값은 문구에 넣지 않음)
# ==============================================================
def local_settings() -> dict[str, str]:                                                            # 이름 -> 값 dict 반환
    names = ("HYEMI_API_KEY", "HYEMI_BASE_URL", "HYEMI_MODEL")                                     # 필요한 환경변수 이름
    values = {name: (os.getenv(name) or "").strip() for name in names}                             # dict 컴프리헨션: 없으면 빈 문자열

    if missing := [name for name, value in values.items() if not value]:                           # 비어 있는 이름만 모아 있으면 참
        raise ValueError(f"원격 LLM 환경변수가 없어요: {missing}")                                           # 이름만 알리고 값은 넣지 않음
    host = (urlparse(values["HYEMI_BASE_URL"]).hostname or "").rstrip(".")                        # 주소에서 호스트만 (소문자)
    if not host or any(host == blocked or host.endswith(f".{blocked}") for blocked in BLOCKED_HOSTS):
        raise ValueError("HYEMI_BASE_URL 은 자체 GPU 서버 주소여야 해요")                                     # 주소 값은 문구에 넣지 않음
    return values                                                                                  # 접속 값 세 개


# ==============================================================
# 이번 요청이 원격 LLM 으로 답하는지
# ==============================================================
def is_local_answer() -> bool:
    return answer_llm.get() == LOCAL


# ==============================================================
# 이번 요청의 안전 검사를 원격 LLM 으로 하는지. guard_llm 을 정하지 않으면 답변 LLM 을 따라감
# ==============================================================
def is_local_guard() -> bool:
    return (guard_llm.get() or answer_llm.get()) == LOCAL


# ==============================================================
# 원격 LLM Client. 대기열이 찬 응답(429·503)은 SDK 가 두 번까지 다시 보냄
# ==============================================================
@lru_cache(maxsize=1)
def local_client() -> OpenAI:
    values = local_settings()
    return OpenAI(api_key=values["HYEMI_API_KEY"], base_url=values["HYEMI_BASE_URL"], timeout=LOCAL_TIMEOUT, max_retries=2)


# ==============================================================
# 스키마의 description 을 "- 필드 경로: 설명" 목록으로 만듦. 설명이 없으면 빈 글
#   원격 LLM 은 스키마를 형식 강제에만 쓰고 설명은 읽지 않아서, 프롬프트에 따로 넣어야 함
#   게이트웨이의 schema_descriptions 와 같은 순서·문장. 직접 접속해도 같은 프롬프트가 되게 여기서 만듦
# ==============================================================
def describe_schema(schema: dict) -> str:
    lines: list[str] = []                                                                          # 설명 목록
    seen: set[str] = set()                                                                         # 펼치는 중인 $ref (재귀 정의는 한 번만)

    # ==============================================================
    # JSON 스키마를 재귀로 돌며 설명(description) 모으기
    # ==============================================================
    def walk(node, path: str) -> None:
        if not isinstance(node, dict):                                                             # true/false 스키마는 설명이 없음
            return
        text = node.get("description")                                                             # 이 자리의 설명
        if isinstance(text, str) and text.strip():
            lines.append(f"- {path or '(전체)'}: {re.sub(r'[ \t\r\n\f\v]+', ' ', text.strip())}")
        if isinstance(ref := node.get("$ref"), str):                                               # 공용 정의는 정의를 따라감
            parts = ref.split("/")                                                                 # "#/$defs/이름"
            if len(parts) == 3 and parts[1] in ("$defs", "definitions") and ref not in seen:
                seen.add(ref)
                walk(schema.get(parts[1], {}).get(parts[2]), path)
                seen.discard(ref)
            return
        for name, child in node.get("properties", {}).items():
            walk(child, f"{path}.{name}" if path else name)
        walk(node.get("items"), f"{path}[]")
        for key in ("anyOf", "oneOf", "allOf"):
            for child in node.get(key, []):
                walk(child, path)

    walk(schema, "")
    return "\n".join(lines) + "\n" if lines else ""


# ==============================================================
# 필드 설명을 시스템 메시지 끝에 붙인 새 메시지 목록. 시스템 메시지가 없으면 맨 앞에 만듦
# ==============================================================
def with_field_descriptions(messages: list[dict], schema: dict) -> list[dict]:
    text = describe_schema(schema)                                                                 # 필드 설명 목록
    if not text:
        return messages
    text = "응답 JSON 의 필드 설명:\n" + text
    first = messages[0] if messages else {}                                                        # 첫 메시지
    if first.get("role") == "system" and isinstance(first.get("content"), str):
        return [{**first, "content": f"{first['content']}\n\n{text}"}, *messages[1:]]
    return [{"role": "system", "content": text}, *messages]


# ==============================================================
# 원격 LLM 채팅 모델. 구조화 출력(json_schema) 요청이면 필드 설명을 메시지에 넣어 보냄
# ==============================================================
class LocalChatModel(ChatOpenAI):

    # ==============================================================
    # 구조화 출력 스키마를 자체 LLM 서버 형식에 맞춰 요청 본문 생성
    # ==============================================================
    def _get_request_payload(self, input_, *, stop=None, **kwargs) -> dict:
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)                        # LangChain 이 만든 요청 본문
        response_format = payload.get("response_format")                                           # 구조화 출력 지정
        if isinstance(response_format, type):                                                      # Pydantic 타입은 전송될 스키마로 바꿔 읽음
            schema = to_strict_json_schema(response_format)
        elif isinstance(response_format, dict) and response_format.get("type") == "json_schema":
            schema = response_format["json_schema"]["schema"]                                      # 응답 JSON Schema
        else:
            return payload
        payload["messages"] = with_field_descriptions(payload["messages"], schema)
        return payload


# ==============================================================
# 게이트웨이를 거치지 않고 같은 장비의 llama-server 에 붙는 주소인지
# ==============================================================
def is_direct(base_url: str) -> bool:
    return (urlparse(base_url).hostname or "") in ("127.0.0.1", "localhost", "::1")


# ==============================================================
# 원격 LLM 으로 답하는 LangChain 채팅 모델
#   structured: 구조화 출력(json_schema) 요청이면 True
# ==============================================================
def create_local_chat_model(callbacks: list, structured: bool = False) -> BaseChatModel:
    values = local_settings()                                                                      # 접속 주소·키·모델
    body: dict = {"max_tokens": LOCAL_ANSWER_TOKENS, "chat_template_kwargs": THINKING_OFF}          # OpenAI 표준 밖 요청 값

    # Gemma 는 추론을 꺼도 추론을 먼저 써서 답이 빈 채 끝날 때가 있어 0토큰으로 막음.
    # 게이트웨이는 스스로 넣고 모르는 값은 거절하므로 직접 접속할 때만 보냄
    if structured and is_direct(values["HYEMI_BASE_URL"]) and "gpt-oss" not in values["HYEMI_MODEL"].lower():
        body["thinking_budget_tokens"] = 0
    client = local_client()                                                                        # 프로세스에서 함께 쓰는 Client
    return LocalChatModel(model=values["HYEMI_MODEL"], temperature=0, max_retries=2, use_responses_api=False,
                          client=client.chat.completions, root_client=client, extra_body=body, callbacks=callbacks,
                          api_key=values["HYEMI_API_KEY"], base_url=values["HYEMI_BASE_URL"])
