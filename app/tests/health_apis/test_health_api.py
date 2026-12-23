"""15-1 헬스 체크 API (api.md 15장)."""

import asyncio
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.main import app

URL = "/api/v1/health"
PING_DB = "app.services.health_check._ping_db"
PING_REDIS = "app.services.health_check._ping_redis"


async def _get() -> tuple[int, dict]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(URL)
    return response.status_code, response.json()


async def _fail() -> None:
    raise ConnectionError("down")


async def _hang() -> None:
    await asyncio.sleep(5)


class TestHealthApi(TestCase):
    async def test_all_ok_without_login(self) -> None:
        code, body = await _get()  # Authorization 헤더 없이
        assert code == status.HTTP_200_OK
        assert body == {"status": "ok", "db": "ok", "redis": "ok"}

    async def test_db_down_is_503(self) -> None:
        with patch(PING_DB, _fail):
            code, body = await _get()
        assert code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert body == {"status": "error", "db": "error", "redis": "ok"}

    async def test_redis_down_is_503(self) -> None:
        with patch(PING_REDIS, _fail):
            code, body = await _get()
        assert code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert body == {"status": "error", "db": "ok", "redis": "error"}

    async def test_hanging_check_times_out(self) -> None:
        with patch(PING_REDIS, _hang), patch("app.services.health_check.CHECK_TIMEOUT_SECONDS", 0.05):
            started = asyncio.get_running_loop().time()
            code, body = await _get()
            elapsed = asyncio.get_running_loop().time() - started
        assert code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert body["redis"] == "error"
        assert elapsed < 1

    async def test_error_text_is_not_exposed(self) -> None:
        with patch(PING_DB, _fail):
            _, body = await _get()
        assert set(body) == {"status", "db", "redis"}  # 에러 내용, 버전, 호스트는 안 보임
