import pytest                                                                                         # 테스트 fixture


# ==============================================================
# 시험이 실제 사용량 파일을 건드리지 않게 한다.
# ==============================================================
@pytest.fixture(autouse=True)
def usage_file(tmp_path, monkeypatch):
    path = tmp_path / "usage.json"                                                                    # 임시 사용량 파일
    monkeypatch.setenv("TRADE_USAGE_FILE", str(path))                                                 # 실제 파일 대신 사용
    for name in ("TRADE_LLM_PROVIDER", "TRADE_LLM_FALLBACK_OPENAI", "TRADE_OPENAI_CHAT_DAILY_LIMIT",  # 개발 PC 설정의 영향 제거
                 "TRADE_OPENAI_CHAT_USER_DAILY_LIMIT", "TRADE_OPENAI_EMBED_DAILY_LIMIT",
                 "TRADE_EMBEDDING_MODEL", "TRADE_EMBEDDING_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    return path                                                                                       # 시험에서 확인할 경로
