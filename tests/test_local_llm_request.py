"""원격 LLM 에 실제로 나가는 요청 본문. 가짜 서버로 받아 필드 설명과 추론 차단을 확인한다."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from final_team2_fastapi.trade.engines.simple_project_graph import llm_provider


class Item(BaseModel):
    code: str = Field(description="번호 설명")


class Answer(BaseModel):
    """전체 설명"""

    name: str = Field(description="이름\n설명")
    items: list[Item] = Field(description="목록")


DESCRIPTIONS = "응답 JSON 의 필드 설명:\n- (전체): 전체 설명\n- name: 이름 설명\n- items: 목록\n- items[].code: 번호 설명\n"


@pytest.fixture
def server(monkeypatch):
    seen: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            body = json.dumps({"id": "x", "object": "chat.completion", "created": 0, "model": "m", "choices": [
                {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": '{"name":"a","items":[]}'}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setenv("HYEMI_API_KEY", "k")
    monkeypatch.setenv("HYEMI_BASE_URL", f"http://127.0.0.1:{httpd.server_port}/v1")
    monkeypatch.setenv("HYEMI_MODEL", "gemma-4-test")
    llm_provider.local_client.cache_clear()
    yield seen
    httpd.shutdown()
    llm_provider.local_client.cache_clear()


def ask(messages):
    model = llm_provider.create_local_chat_model([], structured=True).with_structured_output(Answer, method="json_schema")
    return model.invoke(messages)


def test_structured_request_carries_field_descriptions(server):
    assert ask([SystemMessage(content="지시"), HumanMessage(content="질문")]).name == "a"

    body = server[0]
    assert body["messages"][0] == {"role": "system", "content": f"지시\n\n{DESCRIPTIONS}"}
    assert body["messages"][1] == {"role": "user", "content": "질문"}
    assert body["thinking_budget_tokens"] == 0
    assert "schema_descriptions" not in body
    sent = body["response_format"]["json_schema"]["schema"]                 # 실제로 나간 스키마와 설명이 같아야 한다
    assert body["messages"][0]["content"].endswith(llm_provider.describe_schema(sent))


def test_system_message_is_added_when_missing(server):
    ask([HumanMessage(content="질문")])

    assert [m["role"] for m in server[0]["messages"]] == ["system", "user"]
    assert server[0]["messages"][0]["content"] == DESCRIPTIONS


def test_plain_request_is_unchanged(server):
    llm_provider.create_local_chat_model([]).invoke([HumanMessage(content="질문")])

    assert server[0]["messages"] == [{"role": "user", "content": "질문"}]
    assert "thinking_budget_tokens" not in server[0]


def test_gateway_address_gets_no_budget():
    assert llm_provider.is_direct("http://127.0.0.1:8080/v1")
    assert not llm_provider.is_direct("https://gateway.example.com/v1")
