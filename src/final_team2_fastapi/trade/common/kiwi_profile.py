"""Kiwi 형태소 분석기 설정. TRADE_KIWI_PROFILE 로 고른다.

full (기본): Kiwi 기본 설정.
lite       : 추가 사전·오타 사전을 끄고 작업 스레드 1개. 메모리가 작은 서버용이며, 색인 생성은 느려진다.
"""

import os

from kiwipiepy import Kiwi

PROFILES: dict[str, dict] = {
    "full": {},
    "lite": {"load_multi_dict": False, "load_typo_dict": False, "num_workers": 1},
}


# ==============================================================
# 환경 변수에 따른 Kiwi 생성 옵션 반환
# ==============================================================
def kiwi_options() -> dict:
    name = (os.getenv("TRADE_KIWI_PROFILE") or "full").strip().lower()
    if name not in PROFILES:
        raise ValueError(f"TRADE_KIWI_PROFILE 은 {', '.join(PROFILES)} 중 하나여야 해요: {name}")
    return PROFILES[name]


# ==============================================================
# 설정에 맞는 Kiwi 형태소 분석기 생성
# ==============================================================
def create_kiwi() -> Kiwi:
    return Kiwi(**kiwi_options())
