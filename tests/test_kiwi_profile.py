import pytest                                                                                       # 테스트 도구

from final_team2_fastapi.trade.common.kiwi_profile import create_kiwi, kiwi_options                 # Kiwi 설정


# ==============================================================
# 설정이 없으면 기본 옵션
# ==============================================================
def test_default_is_full(monkeypatch):
    monkeypatch.delenv("TRADE_KIWI_PROFILE", raising=False)
    assert kiwi_options() == {}


# ==============================================================
# lite 는 추가 사전을 끄고 분석은 동작
# ==============================================================
def test_lite_turns_off_extra_dictionaries(monkeypatch):
    monkeypatch.setenv("TRADE_KIWI_PROFILE", "lite")
    assert kiwi_options() == {"load_multi_dict": False, "load_typo_dict": False, "num_workers": 1}
    assert [token.form for token in create_kiwi().tokenize("관세율")]                                  # 형태소가 나오는지


# ==============================================================
# 알 수 없는 설정은 거절
# ==============================================================
def test_unknown_profile_is_rejected(monkeypatch):
    monkeypatch.setenv("TRADE_KIWI_PROFILE", "small")
    with pytest.raises(ValueError):
        kiwi_options()
