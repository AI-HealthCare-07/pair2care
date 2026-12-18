from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.core import config
from app.main import app
from app.models.push_subscriptions import PushSubscription
from app.tests.factories import make_signup_data

URL = "/api/v1/push-subscriptions"
ENDPOINT = "https://fcm.googleapis.com/fcm/send/fake-1"


def subscription(endpoint: str = ENDPOINT, p256dh: str = "BN-fake", auth: str = "k8-fake") -> dict:
    return {"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}, "expirationTime": None}


async def signup(client: AsyncClient, email: str) -> dict[str, str]:
    response = await client.post("/api/v1/auth/signup", json=make_signup_data(email))
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


class TestPushSubscriptionAPI(TestCase):
    async def test_vapid_public_key(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            with patch.object(config, "VAPID_PUBLIC_KEY", "fake-public"):
                ready = await client.get(f"{URL}/vapid-public-key")
            with patch.object(config, "VAPID_PUBLIC_KEY", ""):
                not_ready = await client.get(f"{URL}/vapid-public-key")

        assert ready.status_code == status.HTTP_200_OK
        assert ready.json() == {"public_key": "fake-public"}
        assert not_ready.status_code == status.HTTP_503_SERVICE_UNAVAILABLE

    async def test_subscribe_creates_then_updates(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            minsu = await signup(client, "push-a@example.com")
            jiyeon = await signup(client, "push-b@example.com")
            created = await client.post(URL, json=subscription(), headers={**minsu, "User-Agent": "iPhone Safari"})
            # 같은 기기에서 다른 계정으로 로그인해 다시 켜면 주인과 키가 바뀜 (ERD upsert)
            updated = await client.post(URL, json=subscription(p256dh="BN-new"), headers=jiyeon)

        assert created.status_code == status.HTTP_201_CREATED
        assert updated.status_code == status.HTTP_200_OK
        row = await PushSubscription.get(endpoint=ENDPOINT).prefetch_related("user")
        assert row.user.email == "push-b@example.com"
        assert row.p256dh == "BN-new"
        assert await PushSubscription.all().count() == 1

    async def test_subscribe_rejects_non_https_and_no_login(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = await signup(client, "push-c@example.com")
            bad = await client.post(URL, json=subscription(endpoint="http://evil.example/x"), headers=headers)
            no_login = await client.post(URL, json=subscription())

        assert bad.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert no_login.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)

    async def test_delete_only_mine(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            owner = await signup(client, "push-d@example.com")
            other = await signup(client, "push-e@example.com")
            await client.post(URL, json=subscription(), headers=owner)
            others_try = await client.request("DELETE", URL, json={"endpoint": ENDPOINT}, headers=other)
            assert await PushSubscription.filter(endpoint=ENDPOINT).exists()
            mine = await client.request("DELETE", URL, json={"endpoint": ENDPOINT}, headers=owner)

        assert others_try.status_code == status.HTTP_204_NO_CONTENT
        assert mine.status_code == status.HTTP_204_NO_CONTENT
        assert not await PushSubscription.filter(endpoint=ENDPOINT).exists()

    async def test_logout_deletes_this_device_subscription(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = await signup(client, "push-f@example.com")
            await client.post(URL, json=subscription(), headers=headers)
            # 토큰 없이 endpoint만 보내면 지우지 않음 (남의 구독 보호)
            anonymous = await client.post("/api/v1/auth/logout", json={"push_endpoint": ENDPOINT})
            assert await PushSubscription.filter(endpoint=ENDPOINT).exists()
            logged_in = await client.post("/api/v1/auth/logout", json={"push_endpoint": ENDPOINT}, headers=headers)

        assert anonymous.status_code == status.HTTP_204_NO_CONTENT
        assert logged_in.status_code == status.HTTP_204_NO_CONTENT
        assert not await PushSubscription.filter(endpoint=ENDPOINT).exists()


class TestPushSubscriptionGuards(TestCase):
    async def test_rejects_non_push_service_endpoint(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = await signup(client, "push-ssrf@example.com")
            bad = await client.post(URL, json=subscription("https://evil.example/fcm/send/x"), headers=headers)
        assert bad.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    async def test_logout_clears_cookie_even_if_unsubscribe_fails(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = await signup(client, "push-logout-err@example.com")
            with patch("app.services.push_subscriptions.PushSubscriptionService.unsubscribe", side_effect=RuntimeError):
                response = await client.post("/api/v1/auth/logout", json={"push_endpoint": ENDPOINT}, headers=headers)
        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert "refresh_token" in response.headers.get("set-cookie", "")
