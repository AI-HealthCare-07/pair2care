import asyncio
from collections.abc import Generator
from typing import Any
from unittest.mock import Mock, patch

import pytest
import pytest_asyncio
from _pytest.fixtures import FixtureRequest
from redis import Redis
from tortoise import generate_config
from tortoise.contrib import test as tortoise_test
from tortoise.contrib.test import finalizer, initializer

from app.core import config
from app.core.db.databases import TORTOISE_APP_MODELS
from app.services.auth import LOGIN_FAIL_KEY_PREFIX

TEST_BASE_URL = "http://test"
TEST_DB_LABEL = "models"
TEST_DB_TZ = "Asia/Seoul"
# 다른 프로젝트의 흔한 `test` DB와 안 겹치게 (테스트가 시작할 때 이 DB를 지우고 다시 만듦)
TEST_DB_NAME = "pair2care_test"


@pytest.fixture(autouse=True)
def clear_login_failures() -> Generator[None, None]:
    # 로그인 실패 횟수는 Redis에 10분 남음 → 테스트를 다시 돌려도 잠기지 않게 매 테스트 전에 지움
    with Redis(host=config.REDIS_HOST, port=config.REDIS_PORT) as redis:
        for key in redis.scan_iter(f"{LOGIN_FAIL_KEY_PREFIX}*"):
            redis.delete(key)
    yield


def get_test_db_config() -> dict[str, Any]:
    tortoise_config = generate_config(
        db_url=f"mysql://{config.DB_USER}:{config.DB_PASSWORD}@{config.DB_HOST}:{config.DB_PORT}/{TEST_DB_NAME}",
        app_modules={TEST_DB_LABEL: TORTOISE_APP_MODELS},
        connection_label=TEST_DB_LABEL,
        testing=True,
    )
    tortoise_config["timezone"] = TEST_DB_TZ

    return tortoise_config


@pytest.fixture(scope="session", autouse=True)
def initialize(request: FixtureRequest) -> Generator[None, None]:
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    with patch("tortoise.contrib.test.getDBConfig", Mock(return_value=get_test_db_config())):
        initializer(modules=TORTOISE_APP_MODELS)
    yield
    finalizer()
    loop.close()


@pytest_asyncio.fixture(autouse=True, scope="session")  # type: ignore[type-var]
def event_loop() -> None:
    pass


@pytest.fixture(autouse=True)
def use_db_event_loop() -> None:
    # tortoise TestCase는 테스트마다 "지금 지정된 이벤트 루프"를 쓰는데, DB 연결은 initialize가 만든 루프에 묶여 있음.
    # 앞 테스트가 지금 루프를 비워 둔 채 끝나면(Windows에서 test_seed_feedback_cohort로 확인) TestCase가 새 루프를 만들어
    # "Future attached to a different loop", "There is no current event loop"로 멈춤 → 테스트마다 DB 루프를 다시 지정.
    # 새 루프를 만들거나 닫지 않음
    # _LOOP는 tortoise의 비공개 이름이라 버전을 올리면 바뀔 수 있음. 지금은 uv.lock으로 고정
    # tortoise를 올릴 때 이 fixture가 그대로 도는지 같이 확인 (#378 리뷰)
    loop = tortoise_test._LOOP
    if loop is not None and not loop.is_closed():
        asyncio.set_event_loop(loop)
