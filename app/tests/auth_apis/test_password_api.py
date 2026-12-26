"""비밀번호 변경(2-5)과 찾기(2-7)."""

import asyncio
import re
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient, Response
from pydantic import TypeAdapter, ValidationError
from starlette import status
from tortoise.contrib.test import TestCase

from app.core.jwt.tokens import AccessToken, RefreshToken
from app.core.utils.security import hash_password, verify_password
from app.core.validators import Email, validate_password
from app.dtos.auth import LoginRequest, PasswordResetConfirmRequest, PasswordResetRequest, SignUpRequest
from app.dtos.pairs import PairInviteRequest
from app.main import app
from app.models.users import User
from app.services.events import redis_client
from app.services.mail import MailSendError
from app.services.password import DAILY_LIMIT, KEY_PREFIX
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data

RESET = "/api/v1/auth/password-reset"
CONFIRM = f"{RESET}/confirm"
CHANGE = "/api/v1/users/me/password"
SEND_MAIL = "app.services.password.send_mail"
EMAIL = "reset@example.com"
UNKNOWN = "nobody@example.com"
NEW_PASSWORD = "NewPair2care!"


def test_every_email_field_rejects_non_ascii() -> None:
    for address in ("réset@example.com", "ｒeset@example.com", "reset@exámple.com", "reset@xn--exmple-qta.com"):
        with pytest.raises(ValidationError):
            TypeAdapter(Email).validate_python(address)
    for model in (SignUpRequest, LoginRequest, PasswordResetRequest, PasswordResetConfirmRequest, PairInviteRequest):
        with pytest.raises(ValidationError) as error:
            model.model_validate({"email": "réset@example.com"})
        assert ("email",) in [item["loc"] for item in error.value.errors()], model.__name__


def test_password_length_limit_and_unusable_values_are_just_wrong() -> None:
    assert validate_password("Aa1!" * 32) == "Aa1!" * 32
    with pytest.raises(ValueError, match="128자까지"):
        validate_password("Aa1!" * 32 + "a")
    hashed = hash_password(DEFAULT_PASSWORD)
    assert verify_password(DEFAULT_PASSWORD, hashed)
    for bad in ("a" * 5000, "Pair2care!\x00"):  # 500이 나면 가입한 이메일인지 드러남
        assert not verify_password(bad, hashed)


class PasswordTestCase(TestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await self.clear()
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        response = await self.client.post("/api/v1/auth/signup", json=make_signup_data(EMAIL))
        assert response.status_code == status.HTTP_201_CREATED, response.json()
        self.headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
        self.refresh_token = self.cookie(response)

    @staticmethod
    def cookie(response: Response) -> str:
        match = re.search(r"refresh_token=([^;]+)", response.headers.get("set-cookie", ""))
        assert match
        return match.group(1)

    async def statuses(self, headers: dict[str, str], refresh_token: str) -> tuple[int, int]:
        """그 기기의 (access로 내 정보 조회, refresh로 갱신) 결과."""
        me = await self.client.get("/api/v1/users/me", headers=headers)
        refresh = await self.client.post(
            "/api/v1/auth/token/refresh", headers={"Cookie": f"refresh_token={refresh_token}"}
        )
        return me.status_code, refresh.status_code

    @staticmethod
    async def clear(kind: str = "*") -> None:
        async with redis_client() as redis:
            async for key in redis.scan_iter(f"{KEY_PREFIX}{kind}:*"):
                await redis.delete(key)

    async def login(self, password: str) -> int:
        response = await self.client.post("/api/v1/auth/login", json={"email": EMAIL, "password": password})
        return response.status_code


class TestPasswordChange(PasswordTestCase):
    async def change(self, current: str, new: str) -> Response:
        return await self.client.patch(
            CHANGE, json={"current_password": current, "new_password": new}, headers=self.headers
        )

    async def test_change(self) -> None:
        response = await self.change(DEFAULT_PASSWORD, NEW_PASSWORD)
        assert response.status_code == status.HTTP_200_OK
        assert await self.login(NEW_PASSWORD) == status.HTTP_200_OK
        assert await self.login(DEFAULT_PASSWORD) == status.HTTP_401_UNAUTHORIZED

    async def test_change_signs_out_other_devices_only(self) -> None:
        assert await self.statuses(self.headers, self.refresh_token) == (200, 200)
        response = await self.change(DEFAULT_PASSWORD, NEW_PASSWORD)
        assert await self.statuses(self.headers, self.refresh_token) == (401, 401)  # 바꾸기 전 토큰 = 다른 기기
        new_headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
        assert await self.statuses(new_headers, self.cookie(response)) == (200, 200)  # 바꾼 기기

    async def test_token_without_password_mark_is_401(self) -> None:
        # 이 기능 전에 받은 토큰 : 비밀번호를 바꿨는지 알 수 없어서 다시 로그인
        user = await User.get(email=EMAIL)
        access, refresh = AccessToken.for_user(user), RefreshToken.for_user(user)
        del access["pw"], refresh["pw"]
        assert await self.statuses({"Authorization": f"Bearer {access}"}, str(refresh)) == (401, 401)

    async def test_wrong_current_403_and_weak_new_422(self) -> None:
        wrong = await self.change("Wrong-pass1!", NEW_PASSWORD)
        assert wrong.status_code == status.HTTP_403_FORBIDDEN
        assert wrong.json()["detail"] == "현재 비밀번호가 맞지 않아요."
        weak = await self.change(DEFAULT_PASSWORD, "onlyletters")
        assert weak.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert await self.login(DEFAULT_PASSWORD) == status.HTTP_200_OK

    async def test_five_wrong_current_locks_change_but_not_login(self) -> None:
        codes = [(await self.change("Wrong-pass1!", NEW_PASSWORD)).status_code for _ in range(5)]
        assert codes == [403, 403, 403, 403, 429]
        async with redis_client() as redis:
            [key] = [key async for key in redis.scan_iter(f"{KEY_PREFIX}change:*")]
            await redis.expire(key, 60)  # 잠기고 9분이 지난 것처럼
            locked = await self.change(DEFAULT_PASSWORD, NEW_PASSWORD)  # 맞는 비밀번호도 잠긴 동안은 안 됨
            assert await redis.ttl(key) <= 60  # 다시 눌러도 10분이 새로 시작되지 않음
        assert locked.status_code == status.HTTP_429_TOO_MANY_REQUESTS
        assert locked.json()["detail"] == "현재 비밀번호를 5번 틀려서 10분 뒤에 다시 시도할 수 있어요."
        assert await self.login(DEFAULT_PASSWORD) == status.HTTP_200_OK

    async def test_right_current_resets_wrong_count(self) -> None:
        for _ in range(4):
            await self.change("Wrong-pass1!", NEW_PASSWORD)
        changed = await self.change(DEFAULT_PASSWORD, NEW_PASSWORD)
        assert changed.status_code == status.HTTP_200_OK
        self.headers = {"Authorization": f"Bearer {changed.json()['access_token']}"}
        assert (await self.change("Wrong-pass1!", DEFAULT_PASSWORD)).status_code == status.HTTP_403_FORBIDDEN

    async def test_login_required(self) -> None:
        response = await self.client.patch(CHANGE, json={"current_password": "a", "new_password": NEW_PASSWORD})
        assert response.status_code == status.HTTP_401_UNAUTHORIZED


class TestPasswordReset(PasswordTestCase):
    async def request(self, email: str = EMAIL) -> tuple[Response, AsyncMock]:
        with patch(SEND_MAIL, AsyncMock()) as mail:
            response = await self.client.post(RESET, json={"email": email})
        return response, mail

    async def get_code(self) -> str:
        response, mail = await self.request()
        assert response.status_code == status.HTTP_202_ACCEPTED
        return mail.await_args.args[1][-6:]  # 제목 끝이 번호

    async def confirm(self, code: str, email: str = EMAIL, password: str = NEW_PASSWORD) -> Response:
        return await self.client.post(CONFIRM, json={"email": email, "code": code, "new_password": password})

    @staticmethod
    def other(code: str) -> str:
        return f"{(int(code) + 1) % 1_000_000:06d}"

    async def test_reset_once_and_unlocks_login(self) -> None:
        for _ in range(5):  # 비밀번호를 잊어 로그인이 잠긴 상태
            await self.login("Wrong-pass1!")
        assert await self.login(DEFAULT_PASSWORD) == status.HTTP_429_TOO_MANY_REQUESTS
        code = await self.get_code()
        assert (await self.confirm(code)).status_code == status.HTTP_204_NO_CONTENT
        assert await self.statuses(self.headers, self.refresh_token) == (401, 401)  # 로그인돼 있던 기기는 끊김
        assert await self.login(NEW_PASSWORD) == status.HTTP_200_OK
        again = await self.confirm(code, password="Another1234!")
        assert again.status_code == status.HTTP_410_GONE  # 1회용

    async def test_same_code_at_once_passes_only_one(self) -> None:
        code = await self.get_code()
        responses = await asyncio.gather(*(self.confirm(code) for _ in range(3)))
        codes = sorted(r.status_code for r in responses)
        assert codes == [status.HTTP_204_NO_CONTENT, status.HTTP_410_GONE, status.HTTP_410_GONE]

    async def test_five_wrong_codes_drop_the_code(self) -> None:
        code = await self.get_code()
        wrong = [(await self.confirm(self.other(code))).status_code for _ in range(5)]
        assert wrong == [status.HTTP_403_FORBIDDEN] * 4 + [status.HTTP_429_TOO_MANY_REQUESTS]
        assert (await self.confirm(code)).status_code == status.HTTP_410_GONE
        assert await self.login(DEFAULT_PASSWORD) == status.HTTP_200_OK

    async def test_unknown_email_answers_the_same_without_mail(self) -> None:
        known, _ = await self.request()
        unknown, mail = await self.request(UNKNOWN)
        assert (unknown.status_code, unknown.json()) == (known.status_code, known.json())
        mail.assert_not_awaited()
        async with redis_client() as redis:
            saved = await redis.get(f"{KEY_PREFIX}code:{UNKNOWN}")
        assert (await self.confirm(self.other(saved), UNKNOWN)).status_code == status.HTTP_403_FORBIDDEN
        assert (await self.confirm(saved, UNKNOWN)).status_code == status.HTTP_410_GONE

    async def test_inactive_account_gets_no_mail(self) -> None:
        await User.filter(email=EMAIL).update(is_active=False)
        response, mail = await self.request()
        assert response.status_code == status.HTTP_202_ACCEPTED
        mail.assert_not_awaited()

    async def test_wait_a_minute_then_new_code_replaces_old(self) -> None:
        old = await self.get_code()
        soon, mail = await self.request()
        assert soon.status_code == status.HTTP_429_TOO_MANY_REQUESTS
        mail.assert_not_awaited()
        await self.clear("wait")
        new = await self.get_code()
        if new != old:
            assert (await self.confirm(old)).status_code == status.HTTP_403_FORBIDDEN
        assert (await self.confirm(new)).status_code == status.HTTP_204_NO_CONTENT

    async def test_daily_limit(self) -> None:
        for _ in range(DAILY_LIMIT):
            await self.clear("wait")
            assert (await self.request())[0].status_code == status.HTTP_202_ACCEPTED
        await self.clear("wait")
        over, mail = await self.request()
        assert over.status_code == status.HTTP_429_TOO_MANY_REQUESTS
        mail.assert_not_awaited()

    async def test_expired_code_410_weak_password_keeps_code(self) -> None:
        code = await self.get_code()
        assert (await self.confirm(code, password="weak")).status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        await self.clear("code")
        assert (await self.confirm(code)).status_code == status.HTTP_410_GONE

    async def test_mail_failure_is_hidden(self) -> None:
        with patch(SEND_MAIL, AsyncMock(side_effect=MailSendError)):
            response = await self.client.post(RESET, json={"email": EMAIL})
        assert response.status_code == status.HTTP_202_ACCEPTED
