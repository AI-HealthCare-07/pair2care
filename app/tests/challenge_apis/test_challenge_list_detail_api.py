"""8-9 챌린지 목록·상세 조회 API 테스트."""

from datetime import datetime, timedelta
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.challenge_checks import ChallengeCheck
from app.models.challenge_templates import ChallengeCategory, ChallengeTemplate
from app.models.challenges import Challenge
from app.repositories.challenge_repository import ChallengeRepository
from app.services.challenges import KST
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
        json={"email": email, "password": DEFAULT_PASSWORD},
    )
    assert response.status_code == status.HTTP_200_OK

    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"


async def create_challenge(client: AsyncClient, title: str = "10분 걷기", times_per_week: int = 3) -> int:
    response = await client.post(
        URL,
        json={
            "title": title,
            "times_per_week": times_per_week,
            "mode": "SOLO",
        },
    )
    assert response.status_code == status.HTTP_201_CREATED
    return response.json()["id"]


class TestChallengeListDetailAPI(TestCase):
    async def test_list_active_challenges(self) -> None:
        """내 ACTIVE 챌린지 목록과 주간 목표를 조회한다."""
        async with new_client() as client:
            await login(client, "chal-list@example.com")
            challenge_id = await create_challenge(client)

            response = await client.get(
                URL,
                params={"status": "ACTIVE"},
            )

        assert response.status_code == status.HTTP_200_OK
        items = response.json()["items"]
        assert len(items) == 1

        item = items[0]
        assert item["id"] == challenge_id
        assert item["title"] == "10분 걷기"
        assert item["mode"] == "SOLO"
        assert item["my_times_per_week"] == 3
        assert item["this_week"] == {"checked": 0, "target": 3}
        assert item["total_checked"] == 0
        assert item["is_owner"] is True
        assert item["challenge_template_id"] is None  # 직접 만든 챌린지

    async def test_list_shows_template_id(self) -> None:
        """기본 습관으로 만든 챌린지는 목록에 challenge_template_id가 온다 (S-13에서 진행 중인 습관 빼기)."""
        template = await ChallengeTemplate.create(
            category=ChallengeCategory.WALK,
            title="10분 걷기",
            default_times_per_week=3,
        )
        async with new_client() as client:
            await login(client, "chal-list-template@example.com")
            created = await client.post(
                URL,
                json={"challenge_template_id": template.id, "times_per_week": 3, "mode": "SOLO"},
            )
            assert created.status_code == status.HTTP_201_CREATED

            response = await client.get(URL, params={"status": "ACTIVE"})

        assert response.status_code == status.HTTP_200_OK
        [item] = response.json()["items"]
        assert item["challenge_template_id"] == template.id
        assert item["title"] == "10분 걷기"

    async def test_list_many_challenges_without_per_challenge_queries(self) -> None:
        """챌린지가 여러 개여도 챌린지마다 상세·참여자·체크를 따로 부르지 않고 같은 값을 줌 (#235)."""
        today = datetime.now(KST).date()
        week_start = today - timedelta(days=today.weekday())
        async with new_client() as client:
            await login(client, "chal-many@example.com")
            me = (await client.get("/api/v1/users/me")).json()
            walk_id = await create_challenge(client, "10분 걷기", 2)
            water_id = await create_challenge(client, "물 6잔", 3)
            stretch_id = await create_challenge(client, "5분 스트레칭", 1)

            # 걷기: 3주 전에 시작, 지난 2주 목표(2번) 채움 + 오늘 체크 → 연속 2주
            await Challenge.filter(id=walk_id).update(starts_on=week_start - timedelta(days=21))
            walk_days = [week_start - timedelta(days=d) for d in (14, 13, 7, 6)] + [today]
            # 물: 지난주 1번만(목표 3) → 연속 0주, 누적 1
            await Challenge.filter(id=water_id).update(starts_on=week_start - timedelta(days=7))
            for challenge_id, days in ((walk_id, walk_days), (water_id, [week_start - timedelta(days=7)])):
                for day in days:
                    await ChallengeCheck.create(challenge_id=challenge_id, user_id=me["id"], checked_on=day)

            repo = ChallengeRepository
            with (
                patch.object(repo, "get_participants", side_effect=AssertionError("챌린지마다 조회")),
                patch.object(repo, "get_my_checks", side_effect=AssertionError("챌린지마다 조회")),
                # 묶음 조회도 반복문 안으로 들어가면 실패하게, 챌린지 3개여도 각각 한 번만 불리는지 셈
                patch.object(repo, "list_for_user", autospec=True, side_effect=repo.list_for_user) as list_for_user,
                patch.object(
                    repo,
                    "list_participants_by_challenge",
                    autospec=True,
                    side_effect=repo.list_participants_by_challenge,
                ) as list_participants,
                patch.object(
                    repo, "list_my_checked_days", autospec=True, side_effect=repo.list_my_checked_days
                ) as list_checks,
            ):
                response = await client.get(URL, params={"status": "ACTIVE"})

            assert (list_for_user.call_count, list_participants.call_count, list_checks.call_count) == (1, 1, 1)

            details = {cid: (await client.get(f"{URL}/{cid}")).json() for cid in (walk_id, water_id, stretch_id)}

        assert response.status_code == status.HTTP_200_OK
        items = {item["id"]: item for item in response.json()["items"]}
        assert list(items) == [stretch_id, water_id, walk_id]  # 최근 만든 순 그대로

        walk = items[walk_id]
        assert walk["this_week"] == {"checked": 1, "target": 2}
        assert walk["total_checked"] == 5
        assert walk["streak_weeks"] == 2
        assert walk["checked_today"] is True
        assert items[water_id]["streak_weeks"] == 0 and items[water_id]["total_checked"] == 1
        assert items[stretch_id]["total_checked"] == 0 and items[stretch_id]["checked_today"] is False

        for challenge_id, item in items.items():  # 목록과 상세가 같은 값
            detail = details[challenge_id]
            assert item["mode"] == detail["mode"] == "SOLO"
            assert item["challenge_template_id"] == detail["challenge_template_id"]
            assert item["status"] == detail["status"]
            assert item["is_owner"] is detail["is_owner"] is True
            assert item["my_times_per_week"] == detail["participants"][0]["times_per_week"]
            assert item["total_checked"] == len(detail["my_checks"])
            assert item["my_status"] == detail["participants"][0]["status"] == "JOINED"

    async def test_get_challenge_detail(self) -> None:
        """상세 조회에서 참여자와 체크 기록을 확인한다."""
        async with new_client() as client:
            await login(client, "chal-detail@example.com")
            challenge_id = await create_challenge(client)

            response = await client.get(f"{URL}/{challenge_id}")

        assert response.status_code == status.HTTP_200_OK
        body = response.json()

        assert body["id"] == challenge_id
        assert body["title"] == "10분 걷기"
        assert body["mode"] == "SOLO"
        assert body["times_per_week"] == 3
        assert body["challenge_template_id"] is None  # 직접 만든 챌린지 (다시 도전하기용, #354)
        assert body["my_checks"] == []
        assert len(body["participants"]) == 1
        assert body["participants"][0]["is_me"] is True

    async def test_other_user_cannot_view_challenge(self) -> None:
        """다른 사용자의 챌린지는 목록과 상세에서 숨긴다."""
        async with new_client() as owner:
            await login(owner, "chal-owner@example.com")
            challenge_id = await create_challenge(owner)

        async with new_client() as other:
            await login(other, "chal-other@example.com")

            list_response = await other.get(URL)
            detail_response = await other.get(f"{URL}/{challenge_id}")

        assert list_response.status_code == status.HTTP_200_OK
        assert list_response.json() == {"items": []}
        assert detail_response.status_code == status.HTTP_404_NOT_FOUND

    async def test_requires_login(self) -> None:
        """로그인하지 않으면 목록과 상세를 조회할 수 없다."""
        async with new_client() as client:
            list_response = await client.get(URL)
            detail_response = await client.get(f"{URL}/1")

        assert list_response.status_code == status.HTTP_401_UNAUTHORIZED
        assert detail_response.status_code == status.HTTP_401_UNAUTHORIZED
