"""app/core/config.py: SECRET_KEY 검사 (#176). .env의 빈 칸은 기본값이 아니라 빈 문자열로 들어옴."""

from typing import Any

import pytest
from pydantic import ValidationError

from app.core.config import MIN_SECRET_KEY_LENGTH, Config, Env

STRONG_KEY = "k" * MIN_SECRET_KEY_LENGTH
# dev·prod는 사진 저장소가 r2여야 시작함 (식단 저장소 검사) → SECRET_KEY만 보려고 가짜 R2 값을 채움
FAKE_R2_SETTINGS: dict[str, Any] = {  # Any: 필드마다 타입이 달라서
    "MEAL_STORAGE": "r2",
    "R2_ENDPOINT": "https://r2.example.com",
    "R2_ACCESS_KEY_ID": "fake-access-key-id",
    "R2_SECRET_ACCESS_KEY": "fake-secret-for-test-only",
    "R2_BUCKET": "meals-test",
}


@pytest.fixture(autouse=True)
def clean_storage_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """셸의 MEAL_STORAGE·R2 환경변수가 SECRET_KEY 테스트에 섞이지 않게."""
    for name in ("MEAL_STORAGE", *FAKE_R2_SETTINGS):
        monkeypatch.delenv(name, raising=False)


def make_config(env: Env, secret_key: str) -> Config:
    storage: dict[str, Any] = {} if env == Env.LOCAL else FAKE_R2_SETTINGS
    return Config(_env_file=None, ENV=env, SECRET_KEY=secret_key, **storage)  # type: ignore[call-arg]


def test_local_empty_key_gets_random_key() -> None:
    first = make_config(Env.LOCAL, "").SECRET_KEY
    assert len(first) >= MIN_SECRET_KEY_LENGTH
    assert first != make_config(Env.LOCAL, "").SECRET_KEY


@pytest.mark.parametrize("env", [Env.DEV, Env.PROD])
@pytest.mark.parametrize("secret_key", ["", "short-key"])
def test_dev_prod_reject_empty_or_short_key(env: Env, secret_key: str) -> None:
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        make_config(env, secret_key)


@pytest.mark.parametrize("env", [Env.LOCAL, Env.DEV, Env.PROD])
def test_strong_key_is_kept(env: Env) -> None:
    assert make_config(env, STRONG_KEY).SECRET_KEY == STRONG_KEY
