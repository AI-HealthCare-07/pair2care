"""app/core/config.py: SECRET_KEY 검사 (#176). .env의 빈 칸은 기본값이 아니라 빈 문자열로 들어옴."""

import pytest
from pydantic import ValidationError

from app.core.config import MIN_SECRET_KEY_LENGTH, Config, Env

STRONG_KEY = "k" * MIN_SECRET_KEY_LENGTH


def make_config(env: Env, secret_key: str) -> Config:
    return Config(_env_file=None, ENV=env, SECRET_KEY=secret_key)  # type: ignore[call-arg]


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
