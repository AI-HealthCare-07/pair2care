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


def slow(function: Callable[..., Any]) -> Callable[..., Any]:
    """실제 bcrypt 앞에 동기 대기를 붙여 '오래 걸리는 계산'을 흉내 냄 (루프에서 돌면 그동안 다른 작업이 멈춤)."""

    def wrapped(*args: Any) -> Any:
        time.sleep(SLOW_SECONDS)
        return function(*args)

    return wrapped


async def ticks_while(request: Awaitable[Response]) -> tuple[Response, int]:
    """요청이 도는 동안 10ms마다 깨어나는 작업이 몇 번 돌았는지 (루프가 막히면 거의 0)."""
    ticks = 0
    is_done = False

    async def ticker() -> None:
        nonlocal ticks
        while not is_done:
            await asyncio.sleep(0.01)
            ticks += 1

    task = asyncio.create_task(ticker())
    response = await request
    is_done = True
    await task
    return response, ticks


class TestPasswordHashingOffLoop(TestCase):
    async def test_signup_and_login_keep_loop_running(self) -> None:
        email = "off-loop@example.com"
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            with (
                patch("app.services.auth.hash_password", new=slow(hash_password)),
                patch("app.services.auth.verify_password", new=slow(verify_password)),
            ):
                signup, signup_ticks = await ticks_while(
                    client.post("/api/v1/auth/signup", json=make_signup_data(email))
                )
                login, login_ticks = await ticks_while(
                    client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
                )

        assert signup.status_code == status.HTTP_201_CREATED
        assert login.status_code == status.HTTP_200_OK
        # 0.3초 동안 10ms 작업이 여러 번 돌았으면 루프가 안 막힌 것 (막히면 1~2번)
        assert signup_ticks >= 10
        assert login_ticks >= 10
