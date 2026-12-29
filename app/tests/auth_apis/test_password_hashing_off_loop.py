"""비밀번호 해시·검사(bcrypt)가 이벤트 루프를 막지 않는지 (데모데이에 로그인이 몰려도 다른 화면이 안 멈추게, 12/3)."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient, Response
from starlette import status
from tortoise.contrib.test import TestCase

from app.core.utils.security import hash_password, verify_password
from app.main import app
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data

SLOW_SECONDS = 0.3


class SlowWindow:
    """느린 계산이 실제로 돈 구간(시작·끝 시각)을 기록 (별도 스레드에서 불려도 되게 시각만 append)."""

    def __init__(self) -> None:
        self.spans: list[tuple[float, float]] = []

    def wrap(self, function: Callable[..., Any]) -> Callable[..., Any]:
        """실제 bcrypt 앞에 동기 대기를 붙여 '오래 걸리는 계산'을 흉내 냄 (루프에서 돌면 그동안 다른 작업이 멈춤)."""

        def wrapped(*args: Any) -> Any:
            started = time.perf_counter()
            time.sleep(SLOW_SECONDS)
            self.spans.append((started, time.perf_counter()))
            return function(*args)

        return wrapped


async def ticks_during_slow(request: Awaitable[Response], window: SlowWindow) -> tuple[Response, int]:
    """느린 계산이 도는 동안에만 10ms 작업이 몇 번 깨어났는지 (루프가 막히면 거의 0).

    요청 전체가 아니라 계산 구간만 세서, DB·Redis 대기 동안의 tick이 섞여 통과하는 일이 없게 함 (#256 CodeRabbit).
    """
    tick_times: list[float] = []
    is_done = False

    async def ticker() -> None:
        while not is_done:
            await asyncio.sleep(0.01)
            tick_times.append(time.perf_counter())

    task = asyncio.create_task(ticker())
    response = await request
    is_done = True
    await task
    started, ended = window.spans[-1]
    return response, sum(started < tick < ended for tick in tick_times)


class TestPasswordHashingOffLoop(TestCase):
    async def test_signup_and_login_keep_loop_running(self) -> None:
        email = "off-loop@example.com"
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            window = SlowWindow()
            with (
                patch("app.services.auth.hash_password", new=window.wrap(hash_password)),
                patch("app.services.auth.verify_password", new=window.wrap(verify_password)),
            ):
                signup, signup_ticks = await ticks_during_slow(
                    client.post("/api/v1/auth/signup", json=make_signup_data(email)), window
                )
                login, login_ticks = await ticks_during_slow(
                    client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD}), window
                )

        assert signup.status_code == status.HTTP_201_CREATED
        assert login.status_code == status.HTTP_200_OK
        # 계산하는 0.3초 동안 10ms 작업이 여러 번 돌았으면 루프가 안 막힌 것 (막히면 0번)
        assert signup_ticks >= 10
        assert login_ticks >= 10
