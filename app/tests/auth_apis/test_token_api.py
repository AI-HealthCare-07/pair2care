import re
import time
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.core import config
from app.core.jwt.backends import TokenBackend
from app.core.jwt.state import token_backend
from app.main import app
from app.models.users import User
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data


class TestJWTTokenRefreshAPI(TestCase):
    async def test_token_refresh_success(self):
        # 사용자 등록 및 로그인하여 리프레시 토큰 획득
        signup_data = make_signup_data(
            "refresh@example.com", nickname="리프레시테스터", gender="MALE", birthday="1990-01-01"
        )
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await client.post("/api/v1/auth/signup", json=signup_data)

            login_response = await client.post(
                "/api/v1/auth/login", json={"email": "refresh@example.com", "password": DEFAULT_PASSWORD}
            )

            # 쿠키에서 refresh_token 추출
            set_cookie = login_response.headers.get("set-cookie")
            refresh_token = ""
            if set_cookie:
                import re

                match = re.search(r"refresh_token=([^;]+)", set_cookie)
                if match:
                    refresh_token = match.group(1)

            # 토큰 갱신 시도
            client.cookies["refresh_token"] = refresh_token
            response = await client.post("/api/v1/auth/token/refresh")
        assert response.status_code == status.HTTP_200_OK
        assert "access_token" in response.json()

    async def test_token_refresh_missing_token(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/api/v1/auth/token/refresh")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["detail"] == "다시 로그인해 주세요."

    async def test_token_refresh_forged_token_is_401(self):
        # 위조·깨진 쿠키도 만료와 똑같이 401 (api.md 2-3) → 프론트가 로그인 화면으로
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            client.cookies["refresh_token"] = "not-a-jwt"
            response = await client.post("/api/v1/auth/token/refresh")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["detail"] == "다시 로그인해 주세요."

    async def test_token_refresh_get_not_allowed(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/api/v1/auth/token/refresh")
        assert response.status_code == status.HTTP_405_METHOD_NOT_ALLOWED


class TestTokenLifetimeAndType(TestCase):
    """발급한 토큰의 실제 만료 시각(refresh 14일, access 30분)과 종류 검사 (api.md 2장)."""

    async def signup_tokens(self, client: AsyncClient, email: str) -> tuple[str, str]:
        """가입 응답에서 (access, refresh) 토큰을 꺼냄."""
        signup = await client.post("/api/v1/auth/signup", json=make_signup_data(email))
        match = re.search(r"refresh_token=([^;]+)", signup.headers.get("set-cookie", ""))
        assert match
        return signup.json()["access_token"], match.group(1)

    async def test_tokens_expire_within_configured_time(self) -> None:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            access_token, refresh_token = await self.signup_tokens(client, "token-exp@example.com")
            client.cookies["refresh_token"] = refresh_token
            refreshed = await client.post("/api/v1/auth/token/refresh")
        now = time.time()
        for token, minutes in (
            (refresh_token, 14 * 24 * 60),
            (access_token, 30),
            (refreshed.json()["access_token"], 30),
        ):
            left_seconds = token_backend.decode(token)["exp"] - now
            assert minutes * 60 - 60 < left_seconds <= minutes * 60

    async def test_refresh_token_is_not_accepted_as_access(self) -> None:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            _, refresh_token = await self.signup_tokens(client, "refresh-as-access@example.com")
            response = await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {refresh_token}"})
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["detail"] == "다시 로그인해 주세요."

    async def test_access_token_is_not_accepted_as_refresh(self) -> None:
        # 통과하면 30분짜리 access 토큰으로 새 토큰을 끝없이 받을 수 있음
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            access_token, _ = await self.signup_tokens(client, "access-as-refresh@example.com")
            client.cookies["refresh_token"] = access_token
            response = await client.post("/api/v1/auth/token/refresh")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["detail"] == "다시 로그인해 주세요."


class TestTokenAfterKeyRotation(TestCase):
    """SECRET_KEY를 바꾸면(11/30 배포 서버) 그 전에 받은 토큰은 서명이 틀림 → 400이 아니라 401 (api.md 공통 인증)."""

    async def test_old_tokens_are_401_after_key_rotation(self) -> None:
        email = "rotation@example.com"
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await client.post("/api/v1/auth/signup", json=make_signup_data(email))
            login = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
            access_token = login.json()["access_token"]
            # 쿠키 도메인(localhost)과 테스트 주소가 달라 httpx가 저장하지 않아서 set-cookie에서 직접 꺼냄
            match = re.search(r"refresh_token=([^;]+)", login.headers.get("set-cookie", ""))
            assert match
            client.cookies["refresh_token"] = match.group(1)

            rotated = TokenBackend(
                algorithm=config.JWT_ALGORITHM, signing_key="rotated-" + "x" * 48, leeway=config.JWT_LEEWAY
            )
            with patch("app.core.jwt.tokens.token_backend", rotated):
                me = await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {access_token}"})
                refresh = await client.post("/api/v1/auth/token/refresh")

        # access 401 → 프론트가 갱신 시도 → 갱신도 401 → 로그인 화면 (client.test.ts "401 뒤 refresh도 실패하면 알림")
        assert me.status_code == status.HTTP_401_UNAUTHORIZED
        assert me.json()["detail"] == "다시 로그인해 주세요."
        assert refresh.status_code == status.HTTP_401_UNAUTHORIZED
        assert refresh.json()["detail"] == "다시 로그인해 주세요."

    async def test_broken_access_token_is_401(self) -> None:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/api/v1/users/me", headers={"Authorization": "Bearer not-a-jwt"})
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["detail"] == "다시 로그인해 주세요."


class TestInactiveUserToken(TestCase):
    """계정을 막으면(is_active=false) 이미 로그인한 기기의 토큰도 다음 요청부터 401 (api.md 2-3·2-8)."""

    async def test_access_token_of_inactive_user_is_401(self) -> None:
        email = "inactive-access@example.com"
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            signup = await client.post("/api/v1/auth/signup", json=make_signup_data(email))
            headers = {"Authorization": f"Bearer {signup.json()['access_token']}"}
            before = await client.get("/api/v1/users/me", headers=headers)
            await User.filter(email=email).update(is_active=False)
            after = await client.get("/api/v1/users/me", headers=headers)
        assert before.status_code == status.HTTP_200_OK
        assert after.status_code == status.HTTP_401_UNAUTHORIZED

    async def test_refresh_token_of_inactive_user_is_401(self) -> None:
        email = "inactive-refresh@example.com"
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            signup = await client.post("/api/v1/auth/signup", json=make_signup_data(email))
            match = re.search(r"refresh_token=([^;]+)", signup.headers.get("set-cookie", ""))
            assert match
            client.cookies["refresh_token"] = match.group(1)
            before = await client.post("/api/v1/auth/token/refresh")
            await User.filter(email=email).update(is_active=False)
            after = await client.post("/api/v1/auth/token/refresh")
        assert before.status_code == status.HTTP_200_OK
        assert after.status_code == status.HTTP_401_UNAUTHORIZED
        # 만료·위조와 같은 문구 (막힌 계정인지 알려 주지 않음)
        assert after.json()["detail"] == "다시 로그인해 주세요."
