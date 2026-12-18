"""8-7 SOLO 챌린지 생성 API 테스트."""

from datetime import datetime
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.challenges import Challenge
from app.services.challenges import KST
from app.tests.challenge_apis.test_challenge_end_api import FakeClock
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data

URL = "/api/v1/challenges"


def new_client() -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    )


async def login(client: AsyncClient, email: str) -> None:
    signup = await client.post(
        "/api/v1/auth/signup",
        json=make_signup_data(email),
    )
    assert signup.status_code == status.HTTP_201_CREATED

    response = await client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": DEFAULT_PASSWORD,
        },
    )
    assert response.status_code == status.HTTP_200_OK

    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"


class TestChallengeCreateAPI(TestCase):
    async def test_create_solo_challenge(self) -> None:
        """로그인한 사용자는 SOLO 챌린지를 생성할 수 있다."""
        async with new_client() as client:
            await login(client, "chal-create@example.com")

            response = await client.post(
                URL,
                json={
                    "title": "10분 걷기",
                    "times_per_week": 3,
                    "mode": "SOLO",
                },
            )

        assert response.status_code == status.HTTP_201_CREATED
        body = response.json()
        assert body["id"] > 0
        assert body["title"] == "10분 걷기"
        assert body["mode"] == "SOLO"

    async def test_custom_title_length_boundary(self) -> None:
        async with new_client() as client:
            await login(client, "title-boundary@example.com")
            body = {"times_per_week": 3, "mode": "SOLO"}
            title = "가" * 100
            created = await client.post(URL, json={**body, "title": title})
            assert created.status_code == status.HTTP_201_CREATED
            assert created.json()["title"] == title
            for invalid in ("", title + "가"):
                response = await client.post(URL, json={**body, "title": invalid})
                assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
            assert await Challenge.all().count() == 1

    async def test_same_day_challenge_and_missing_template(self) -> None:
        clock = FakeClock(datetime(2026, 12, 18, 0, 0, tzinfo=KST))
        today = clock.current.date().isoformat()
        body = {"times_per_week": 3, "mode": "SOLO", "starts_on": today, "ends_on": today}
        async with new_client() as client:
            await login(client, "same-day@example.com")
            with patch("app.services.challenges.datetime", clock.datetime_class()):
                missing = await client.post(URL, json={**body, "challenge_template_id": 999999})
                assert missing.status_code == status.HTTP_404_NOT_FOUND
                created = await client.post(URL, json={**body, "title": "산책"})
                assert created.status_code == status.HTTP_201_CREATED
            challenge = await Challenge.get(id=created.json()["id"])
            assert challenge.starts_on == challenge.ends_on == clock.current.date()
            assert await Challenge.all().count() == 1

    async def test_invalid_times_per_week(self) -> None:
        """주간 목표 횟수가 1~7을 벗어나면 거부한다."""
        async with new_client() as client:
            await login(client, "chal-invalid@example.com")

            response = await client.post(
                URL,
                json={
                    "title": "10분 걷기",
                    "times_per_week": 8,
                    "mode": "SOLO",
                },
            )

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    async def test_create_requires_login(self) -> None:
        """로그인하지 않은 사용자는 챌린지를 생성할 수 없다."""
        async with new_client() as client:
            response = await client.post(
                URL,
                json={
                    "title": "10분 걷기",
                    "times_per_week": 3,
                    "mode": "SOLO",
                },
            )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    async def test_solo_crisis_title_is_created_with_109_notice(self) -> None:
        """REQ-NFR-015: 혼자 하는 챌린지는 나만 보여서 만들고 109 안내만 붙인다 (12/4 지연 결정)."""
        async with new_client() as client:
            await login(client, "chal-crisis-solo@example.com")
            crisis = await client.post(
                URL, json={"title": "죽고 싶 은 날에도 걷기", "times_per_week": 3, "mode": "SOLO"}
            )
            calm = await client.post(URL, json={"title": "10분 걷기", "times_per_week": 3, "mode": "SOLO"})

        assert crisis.status_code == status.HTTP_201_CREATED
        assert crisis.json()["title"] == "죽고 싶 은 날에도 걷기"  # 막거나 고치지 않음
        assert crisis.json()["crisis_notice"]["phone"] == "109"
        assert calm.json()["crisis_notice"] is None

    async def test_shared_crisis_title_is_422_with_109_notice(self) -> None:
        """PAIR·GROUP은 제목이 짝꿍에게 보여서 만들지 않고 422 + 109 안내 + code (12/4 지연 결정, 12/10 400 → 422)."""
        async with new_client() as client:
            await login(client, "chal-crisis-pair@example.com")
            responses = [
                await client.post(
                    URL,
                    json={"title": "자해 안 하기", "times_per_week": 3, "mode": mode, "invite_user_ids": [999]},
                )
                for mode in ("PAIR", "GROUP")
            ]
            listed = await client.get(URL)

        for response in responses:
            assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
            body = response.json()
            assert body["code"] == "CRISIS_TITLE_SHARED"
            assert body["detail"] == (
                "함께하는 챌린지 이름은 짝꿍에게 보여서 이 표현은 쓸 수 없어요. 혼자 하기로 만들거나 이름을 바꿔 주세요."
            )
            assert body["crisis_notice"]["phone"] == "109"
        assert listed.json()["items"] == []  # 아무것도 만들어지지 않음


class TestHarmfulGoalTitle(TestCase):
    """12/16 직접 만들기 : 굶기, 단식, 약 끊기 같은 목표는 만들지 않음 (api.md 8-7)."""

    async def test_harmful_title_is_400_and_not_saved(self) -> None:
        async with new_client() as client:
            await login(client, "chal-harmful@example.com")
            harmful = await client.post(URL, json={"title": "혈압약 끊어 보기", "times_per_week": 3, "mode": "SOLO"})
            listed = await client.get(URL)

        assert harmful.status_code == status.HTTP_400_BAD_REQUEST
        assert (
            harmful.json()["detail"]
            == "건강에 해로울 수 있는 목표라 만들 수 없어요. 식사량이나 약은 의사와 상의해 주세요."
        )
        assert all(item["title"] != "혈압약 끊어 보기" for item in listed.json()["items"])

    async def test_custom_title_without_template_is_created(self) -> None:
        async with new_client() as client:
            await login(client, "chal-custom@example.com")
            response = await client.post(
                URL,
                json={
                    "challenge_template_id": None,
                    "title": "단 음료 대신 보리차",
                    "times_per_week": 4,
                    "mode": "SOLO",
                },
            )

        assert response.status_code == status.HTTP_201_CREATED
        assert response.json()["title"] == "단 음료 대신 보리차"

    async def test_avoiding_harmful_habit_is_created(self) -> None:
        """해로운 행동을 하지 않겠다는 목표는 만들어짐 (#475 지희 리뷰)."""
        async with new_client() as client:
            await login(client, "chal-not-harmful@example.com")
            response = await client.post(URL, json={"title": "단식하지 않기", "times_per_week": 7, "mode": "SOLO"})

        assert response.status_code == status.HTTP_201_CREATED
        assert response.json()["title"] == "단식하지 않기"

    async def test_crisis_comes_before_harmful_check(self) -> None:
        """위기 표현이 같이 있으면 109 안내가 우선 (SOLO는 만들고 안내)."""
        async with new_client() as client:
            await login(client, "chal-harmful-crisis@example.com")
            response = await client.post(URL, json={"title": "죽고 싶어서 굶기", "times_per_week": 3, "mode": "SOLO"})

        assert response.status_code == status.HTTP_201_CREATED
        assert response.json()["crisis_notice"]["phone"] == "109"
