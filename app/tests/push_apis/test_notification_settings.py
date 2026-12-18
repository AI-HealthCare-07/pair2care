"""12-2 알림 설정 (요일 없이 시각 하나, 12/18 결정)."""

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.main import app
from app.tests.factories import make_signup_data

URL = "/api/v1/notification-settings"


async def signup(client: AsyncClient, email: str) -> None:
    response = await client.post("/api/v1/auth/signup", json=make_signup_data(email))
    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"


def reminder_of(body: dict) -> dict:
    return next(item for item in body["settings"] if item["noti_type"] == "CHALLENGE_REMINDER")


class TestNotificationSettingsAPI(TestCase):
    async def test_get_defaults_all_five(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await signup(client, "noti-set-a@example.com")
            response = await client.get(URL)

        body = response.json()
        assert response.status_code == status.HTTP_200_OK
        assert [item["noti_type"] for item in body["settings"]] == [
            "CHALLENGE_REMINDER", "PARTNER_ACTIVITY", "STREAK_ACHIEVED", "WEEKLY_REPORT", "CUSTOM_REMINDER",
        ]  # fmt: skip
        assert reminder_of(body) == {"noti_type": "CHALLENGE_REMINDER", "is_enabled": True, "notify_at": "19:00"}
        assert body["quiet_start"] is None and body["quiet_end"] is None
        assert "warnings" not in body

    async def test_put_changes_only_sent_and_warns_in_quiet_hours(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await signup(client, "noti-set-b@example.com")
            first = await client.put(
                URL, json={"settings": [{"noti_type": "CHALLENGE_REMINDER", "notify_at": "08:30"}]}
            )
            quiet = await client.put(URL, json={"quiet_start": "22:00", "quiet_end": "09:00"})
            off = await client.put(URL, json={"settings": [{"noti_type": "CHALLENGE_REMINDER", "is_enabled": False}]})
            after = await client.get(URL)

        assert first.status_code == status.HTTP_200_OK
        assert reminder_of(first.json())["notify_at"] == "08:30"
        assert first.json()["warnings"] == []
        assert quiet.json()["quiet_start"] == "22:00"
        assert quiet.json()["warnings"] == ["방해 금지 시간이라 이 시각엔 푸시가 가지 않아요."]
        assert reminder_of(off.json()) == {"noti_type": "CHALLENGE_REMINDER", "is_enabled": False, "notify_at": "08:30"}
        assert after.json()["quiet_end"] == "09:00"

    async def test_put_rejects_bad_values(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await signup(client, "noti-set-c@example.com")
            event_time = await client.put(
                URL, json={"settings": [{"noti_type": "PARTNER_ACTIVITY", "notify_at": "08:00"}]}
            )
            not_ten = await client.put(
                URL, json={"settings": [{"noti_type": "CHALLENGE_REMINDER", "notify_at": "08:05"}]}
            )
            half_quiet = await client.put(URL, json={"quiet_start": "22:00"})

        assert event_time.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert not_ten.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert half_quiet.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


class TestNotificationSettingsNull(TestCase):
    async def test_null_is_enabled_is_422(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            signup = await client.post("/api/v1/auth/signup", json=make_signup_data("noti-null@example.com"))
            headers = {"Authorization": f"Bearer {signup.json()['access_token']}"}
            response = await client.put(
                URL, json={"settings": [{"noti_type": "CHALLENGE_REMINDER", "is_enabled": None}]}, headers=headers
            )
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
