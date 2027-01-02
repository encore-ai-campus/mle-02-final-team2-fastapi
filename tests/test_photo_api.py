"""사진 읽기 API 시험. GPU 서버는 가짜로 바꿔 외부 호출이 없다."""

import io                                                                                                             # 메모리에 JPEG 만들기
import json                                                                                                           # 가짜 모델 응답
import logging                                                                                                        # 로그 검사

import httpx                                                                                                          # 가짜 GPU 서버 응답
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
# 방향 확인은 따로 시험하므로 항상 바로 선 사진으로 답함
# ==============================================================
@pytest.fixture(autouse=True)
def upright(monkeypatch):
    monkeypatch.setattr(photo_reader, "text_top", lambda *_: "UP")


# ==============================================================
# 정해진 답을 돌려주는 가짜 모델
# ==============================================================
def answer(monkeypatch, kind, *fields):
    rows = [{"name": name, "value": value, "basis": basis} for name, value, basis in fields]
    text = json.dumps({"photoKind": kind, "fields": rows})
    monkeypatch.setattr(photo_reader, "ask_model", lambda *_: (text, None))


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
    monkeypatch.setattr(photo_reader, "ask_model", lambda *_: pytest.fail("모델을 부르면 안 돼요"))
    response = client.post(PHOTOS, content=body, headers=HEADERS | {"Content-Type": content_type})
    assert (response.status_code, response.json()["error"]["code"]) == (status, code)


def test_requires_internal_token(client):
    assert client.post(PHOTOS, content=jpeg(), headers={"Content-Type": "image/jpeg"}).status_code == 401


def test_model_failure_hides_photo_and_detail(client, monkeypatch, caplog):
    def broken(data, *_):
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


# ==============================================================
# 모델의 JSON 글과, 지정한 조각만 확률이 낮은 토큰 목록
# ==============================================================
def reply(values, low=""):
    rows = [{"name": name, "value": value, "basis": "READ"} for name, value in values.items()]
    text = json.dumps({"photoKind": "DOCUMENT", "fields": rows}, ensure_ascii=False)
    pieces = text.replace(low, f"\0{low}\0").split("\0") if low else [text]
    return text, [{"token": piece, "bytes": list(piece.encode()), "logprob": -2.0 if piece == low else -0.01}
                  for piece in pieces if piece]


def bases(view):
    return {field.name: field.basis for field in view.fields}


def test_low_probability_value_becomes_guess(monkeypatch):
    monkeypatch.setattr(photo_reader, "ask_model", lambda *_: reply({"productName": "통아몬드", "spec": "90g"}, "아몬"))
    assert bases(photo_reader.read(jpeg())) == {"productName": "GUESS", "spec": "READ"}


def test_without_probabilities_the_photo_is_read_twice(monkeypatch):
    answers = [reply({"material": "설탕, 우유", "spec": "90g"})[0], reply({"material": "설탕, 유유", "spec": "90 g"})[0]]
    monkeypatch.setattr(photo_reader, "ask_model", lambda *_: (answers.pop(0), None))
    assert bases(photo_reader.read(jpeg())) == {"material": "GUESS", "spec": "READ"}
    assert answers == []


def test_failed_second_reading_marks_everything_guess(monkeypatch):
    answers = [reply({"spec": "90g"})[0]]
    monkeypatch.setattr(photo_reader, "ask_model", lambda *_: (answers.pop(0), None))
    assert bases(photo_reader.read(jpeg())) == {"spec": "GUESS"}


def test_server_that_rejects_logprobs_is_asked_without_them(monkeypatch):
    sent = []

    def post(url, json, **_):
        sent.append("logprobs" in json)
        request = httpx.Request("POST", url)
        if "logprobs" in json:
            return httpx.Response(400, json={"error": {"param": "logprobs"}}, request=request)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]}, request=request)

    monkeypatch.setattr(photo_reader, "local_settings",
                        lambda: {"HYEMI_BASE_URL": "http://gpu.invalid/v1", "HYEMI_API_KEY": "k", "HYEMI_MODEL": "m"})
    monkeypatch.setattr(photo_reader, "_no_logprobs", set())
    monkeypatch.setattr(photo_reader.httpx, "post", post)
    assert photo_reader.ask_model([b"x"]) == ("{}", None)
    assert photo_reader.ask_model([b"x"]) == ("{}", None)
    assert sent == [True, False, False]


def test_exif_orientation_is_applied():
    exif = Image.Exif()
    exif[274] = 6
    buffer = io.BytesIO()
    Image.new("RGB", (600, 400), "white").save(buffer, "JPEG", exif=exif)
    assert Image.open(io.BytesIO(photo_reader.tiles(buffer.getvalue())[0])).size == (400, 600)


def test_label_product_name_wins_over_logo():
    view = photo_reader.parse(reply({"logoName": "통아몬드", "productName": "통아몬드 캔디"})[0])
    assert [(field.name, field.value, field.basis) for field in view.fields] == [("productName", "통아몬드 캔디", "READ")]


def test_logo_alone_is_a_guessed_product_name():
    view = photo_reader.parse(reply({"logoName": "Werther's"})[0])
    assert [(field.name, field.value, field.basis) for field in view.fields] == [("productName", "Werther's", "GUESS")]


@pytest.mark.parametrize("read, merged", [
    ("백설탕, 식물성유지, 백설탕, 식물성유지(경화유)", "백설탕, 식물성유지(경화유)"),
    ("백설탕, 당코팅 아몬드(아몬드, 백설탕, 물엿), 물엿", "백설탕, 당코팅 아몬드(아몬드, 백설탕, 물엿), 물엿"),
    ("설탕 , 우유,, 설 탕", "설탕, 우유")])
def test_repeated_ingredients_are_merged_outside_brackets(read, merged):
    assert photo_reader.merge_repeats(read) == merged


# ==============================================================
# 답한 방향대로 돌려 바로 세우고, 못 정하면 원본을 쓰는지
# ==============================================================
@pytest.mark.parametrize("answers, size", [
    (["UP"], (800, 600)),                        # 바로 선 사진은 그대로
    (["LEFT", "LEFT", "UP"], (800, 600)),        # 거꾸로: 270도씩 두 번
    (["RIGHT", "UP"], (600, 800)),               # 누운 사진
    (["LEFT", "LEFT", "LEFT", "LEFT"], (800, 600))])  # UP 이 안 나오면 원본
def test_photo_is_turned_until_upright(monkeypatch, answers, size):
    data, left = jpeg(), list(answers)
    monkeypatch.setattr(photo_reader, "text_top", lambda *_: left.pop(0))
    assert photo_reader.jpeg_size(photo_reader.straighten(data)) == size and not left


# ==============================================================
# 방향 확인이 실패해도 원본으로 읽는지
# ==============================================================
def test_direction_failure_keeps_original(monkeypatch):
    def broken(*_):
        raise httpx.ConnectError("x")

    data = jpeg()
    monkeypatch.setattr(photo_reader, "text_top", broken)
    assert photo_reader.straighten(data) is data
