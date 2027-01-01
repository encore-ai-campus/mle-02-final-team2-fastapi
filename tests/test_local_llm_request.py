"""원격 LLM 에 실제로 나가는 요청 본문. 가짜 서버로 받아 필드 설명과 추론 차단을 확인한다."""

import json                                                                                                      # 요청 본문 해석
import threading                                                                                                 # 가짜 서버 스레드
from http.server import BaseHTTPRequestHandler, HTTPServer                                                       # HTTP 가짜 서버

import pytest                                                                                                    # 테스트 도구
from langchain_core.messages import HumanMessage, SystemMessage                                                  # LangChain 메시지
from pydantic import BaseModel, Field                                                                            # 구조화 출력 모델

from final_team2_fastapi.trade.engines.simple_project_graph import llm_provider                                  # LLM 설정 모듈


# ==============================================================
# 목록 항목 모델
# ==============================================================
class Item(BaseModel):
    code: str = Field(description="번호 설명")                                                                       # 설명이 있는 필드


# ==============================================================
# 응답 모델
# ==============================================================
class Answer(BaseModel):
    """전체 설명"""

    name: str = Field(description="이름\n설명")
    items: list[Item] = Field(description="목록")


DESCRIPTIONS = "응답 JSON 의 필드 설명:\n- (전체): 전체 설명\n- name: 이름 설명\n- items: 목록\n- items[].code: 번호 설명\n"


# ==============================================================
# 요청 본문을 기록하는 가짜 LLM 서버
# ==============================================================
@pytest.fixture
def server(monkeypatch):
    seen: list[dict] = []                                                                                        # 받은 본문 목록

    # ==============================================================
    # 요청을 받아 고정 응답을 돌려주는 처리기
    # ==============================================================
    class Handler(BaseHTTPRequestHandler):
        # ==============================================================
        # 본문을 기록하고 채팅 완료 응답 반환
        # ==============================================================
        def do_POST(self):
            seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))                        # 요청 본문 보관
            body = json.dumps({"id": "x", "object": "chat.completion", "created": 0, "model": "m", "choices": [  # OpenAI 호환 응답
                {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": '{"name":"a","items":[]}'}}]}).encode()
            self.send_response(200)                                                                              # 성공 상태
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)                                                                               # 본문 전송

        # ==============================================================
        # 시험 출력에 접속 로그를 남기지 않음
        # ==============================================================
        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)                                                                # 빈 포트에 서버 생성
    threading.Thread(target=httpd.serve_forever, daemon=True).start()                                            # 배경에서 실행
    monkeypatch.setenv("HYEMI_API_KEY", "k")
    monkeypatch.setenv("HYEMI_BASE_URL", f"http://127.0.0.1:{httpd.server_port}/v1")
    monkeypatch.setenv("HYEMI_MODEL", "gemma-4-test")
    llm_provider.local_client.cache_clear()                                                                      # 새 주소로 client 생성
    yield seen                                                                                                   # 시험에 기록 전달
    httpd.shutdown()                                                                                             # 서버 종료
    llm_provider.local_client.cache_clear()


# ==============================================================
# 구조화 출력으로 가짜 서버 호출
# ==============================================================
def ask(messages):
    # 응답 스키마를 지정한 모델
    model = llm_provider.create_local_chat_model([], structured=True).with_structured_output(Answer, method="json_schema")
    return model.invoke(messages)


# ==============================================================
# 요청에 필드 설명이 들어가고 추론을 끄는지
# ==============================================================
def test_structured_request_carries_field_descriptions(server):
    assert ask([SystemMessage(content="지시"), HumanMessage(content="질문")]).name == "a"

    body = server[0]                                                                                             # 실제로 나간 본문
    assert body["messages"][0] == {"role": "system", "content": f"지시\n\n{DESCRIPTIONS}"}
    assert body["messages"][1] == {"role": "user", "content": "질문"}
    assert body["thinking_budget_tokens"] == 0                                                                   # 추론 토큰 0
    assert "schema_descriptions" not in body
    sent = body["response_format"]["json_schema"]["schema"]                                                      # 실제로 나간 스키마와 설명이 같아야 한다
    assert body["messages"][0]["content"].endswith(llm_provider.describe_schema(sent))


# ==============================================================
# system 메시지가 없으면 추가하는지
# ==============================================================
def test_system_message_is_added_when_missing(server):
    ask([HumanMessage(content="질문")])

    assert [m["role"] for m in server[0]["messages"]] == ["system", "user"]
    assert server[0]["messages"][0]["content"] == DESCRIPTIONS


# ==============================================================
# 일반 요청은 바꾸지 않는지
# ==============================================================
def test_plain_request_is_unchanged(server):
    llm_provider.create_local_chat_model([]).invoke([HumanMessage(content="질문")])

    assert server[0]["messages"] == [{"role": "user", "content": "질문"}]
    assert "thinking_budget_tokens" not in server[0]


# ==============================================================
# 직접 연결과 게이트웨이 주소를 구분하는지
# ==============================================================
def test_gateway_address_gets_no_budget():
    assert llm_provider.is_direct("http://127.0.0.1:8080/v1")
    assert not llm_provider.is_direct("https://gateway.example.com/v1")
