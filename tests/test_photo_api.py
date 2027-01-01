"""사진 읽기 API 시험. GPU 서버는 가짜로 바꿔 외부 호출이 없다."""

import io                                                                                                             # 메모리에 JPEG 만들기
import json                                                                                                           # 가짜 모델 응답
import logging                                                                                                        # 로그 검사

import pytest                                                                                                         # 테스트 도구
from fastapi.testclient import TestClient                                                                             # 앱 호출
from PIL import Image                                                                                                 # 시험 이미지

from final_team2_fastapi.main import app                                                                              # 대상 앱
from final_team2_fastapi.service import photo_reader                                                                  # 사진 읽기

TOKEN = "test-token-" + "x" * 32                                                                                      # 시험용 내부 토큰
PHOTOS = "/internal/v1/trade/photos"                                                                                  # 사진 API 경로
HEADERS = {"X-Internal-Token": TOKEN, "Content-Type": "image/jpeg"}                                                   # 인증과 본문 형식
SECRET = b"PHOTO-CONTENT-MUST-NOT-BE-LOGGED"                                                                          # 로그에 남으면 안 되는 표식


# ==============================================================
# 시험용 JPEG. 뒤에 표식을 붙여도 읽는 데는 문제가 없음
# ==============================================================
def jpeg(width=800, height=600, tail=SECRET):
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(buffer, "JPEG")
    return buffer.getvalue() + tail


# ==============================================================
# 토큰을 갖춘 시험 client
# ==============================================================
@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("TRADE_INTERNAL_TOKEN", TOKEN)
    return TestClient(app, client=("127.0.0.1", 50000))


# ==============================================================
# 정해진 답을 돌려주는 가짜 모델
# ==============================================================
def answer(monkeypatch, kind, *fields):
    rows = [{"name": name, "value": value, "basis": basis} for name, value, basis in fields]
    monkeypatch.setattr(photo_reader, "ask_model", lambda _: json.dumps({"photoKind": kind, "fields": rows}))


def test_label_keeps_read_and_guess(client, monkeypatch):
    answer(monkeypatch, "DOCUMENT", ("use", "간식", "GUESS"), ("productName", "  아몬드\n캔디 ", "READ"))
    data = client.post(PHOTOS, content=jpeg(), headers=HEADERS).json()["data"]
    assert data == {"photoKind": "DOCUMENT", "fields": [
        {"name": "productName", "value": "아몬드 캔디", "basis": "READ"},
        {"name": "use", "value": "간식", "basis": "GUESS"}]}


def test_object_values_are_always_guesses(client, monkeypatch):
    answer(monkeypatch, "OBJECT", ("material", "플라스틱", "READ"))
    data = client.post(PHOTOS, content=jpeg(), headers=HEADERS).json()["data"]
    assert data["fields"][0]["basis"] == "GUESS"


@pytest.mark.parametrize("kind, fields", [("UNREADABLE", [("use", "?", "GUESS")]), ("DOCUMENT", [])])
def test_nothing_to_use_is_unreadable(client, monkeypatch, kind, fields):
    answer(monkeypatch, kind, *fields)
    data = client.post(PHOTOS, content=jpeg(), headers=HEADERS).json()["data"]
    assert data == {"photoKind": "UNREADABLE", "fields": []}


@pytest.mark.parametrize("body, content_type, status, code", [
    (b"\x89PNG\r\n\x1a\n0000", "image/jpeg", 400, "INVALID_PHOTO"),
    (jpeg(), "image/png", 400, "INVALID_PHOTO"),
    (jpeg(width=2100), "image/jpeg", 400, "INVALID_PHOTO"),
    (b"\xff\xd8\xff\xc0\x00\x08\x08\x00\x10\x00\x10\x01broken", "image/jpeg", 400, "INVALID_PHOTO"),
    (jpeg(tail=b"0" * photo_reader.MAX_BYTES), "image/jpeg", 413, "PHOTO_TOO_LARGE")])
def test_bad_photo_is_rejected_before_the_model(client, monkeypatch, body, content_type, status, code):
    monkeypatch.setattr(photo_reader, "ask_model", lambda _: pytest.fail("모델을 부르면 안 돼요"))
    response = client.post(PHOTOS, content=body, headers=HEADERS | {"Content-Type": content_type})
    assert (response.status_code, response.json()["error"]["code"]) == (status, code)


def test_requires_internal_token(client):
    assert client.post(PHOTOS, content=jpeg(), headers={"Content-Type": "image/jpeg"}).status_code == 401


def test_model_failure_hides_photo_and_detail(client, monkeypatch, caplog):
    def broken(data):
        raise RuntimeError(f"http://gpu.invalid {data!r}")
    monkeypatch.setattr(photo_reader, "ask_model", broken)
    caplog.set_level(logging.DEBUG)
    response = client.post(PHOTOS, content=jpeg(), headers=HEADERS)
    assert (response.status_code, response.json()["error"]["code"]) == (503, "LLM_UNAVAILABLE")
    assert SECRET.decode() not in caplog.text and "gpu.invalid" not in caplog.text + response.text


def test_busy_when_another_photo_holds_the_slot(client, monkeypatch):
    monkeypatch.setattr(photo_reader, "WAIT_SECONDS", 0.01)
    assert photo_reader._slot.acquire(blocking=False)
    try:
        assert client.post(PHOTOS, content=jpeg(), headers=HEADERS).json()["error"]["code"] == "BUSY"
    finally:
        photo_reader._slot.release()


def test_large_photo_is_sent_as_overview_and_four_tiles():
    parts = photo_reader.tiles(jpeg(1600, 1200))
    sizes = [Image.open(io.BytesIO(part)).size for part in parts]
    assert sizes == [(768, 576)] + [(768, 576)] * 4
    assert sum(map(len, parts)) < 700_000 and not any(SECRET in part for part in parts)


def test_small_photo_is_not_tiled():
    assert len(photo_reader.tiles(jpeg(600, 400))) == 1
