import pytest


# 시험이 실제 사용량 파일을 건드리지 않게 한다.
@pytest.fixture(autouse=True)
def usage_file(tmp_path, monkeypatch):
    path = tmp_path / "usage.json"
    monkeypatch.setenv("TRADE_USAGE_FILE", str(path))
    for name in ("TRADE_LLM_PROVIDER", "TRADE_LLM_FALLBACK_OPENAI", "TRADE_OPENAI_CHAT_DAILY_LIMIT",
                 "TRADE_OPENAI_CHAT_USER_DAILY_LIMIT", "TRADE_OPENAI_EMBED_DAILY_LIMIT",
                 "TRADE_EMBEDDING_MODEL", "TRADE_EMBEDDING_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    return path
