"""8-11 함께 채운 칸 API `GET /api/v1/challenges/{id}/progress?week_start=` (api.md 8-11)."""

from datetime import date, datetime
from typing import Any
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise import connections
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.challenge_checks import ChallengeCheck
from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.challenges import Challenge
from app.models.users import Gender, User
from app.services.challenges import KST
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data

URL = "/api/v1/challenges"
MONDAY = "2026-11-23"


def new_client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def login(client: AsyncClient, email: str) -> User:
    await client.post("/api/v1/auth/signup", json=make_signup_data(email))
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
    return await User.get(email=email)


async def make_user(email: str, nickname: str) -> User:
    return await User.create(
        email=email, hashed_password="x", nickname=nickname, gender=Gender.FEMALE, birthday=date(1990, 1, 1)
    )


async def make_challenge(host: User, times_per_week: int = 3) -> Challenge:
    return await Challenge.create(
        created_by=host, title="걷기", times_per_week=times_per_week, starts_on=date(2026, 11, 16)
    )


async def join(challenge: Challenge, user: User, hour: int, **values: Any) -> ChallengeParticipant:
    return await ChallengeParticipant.create(
        challenge=challenge,
        user=user,
        status=values.pop("status", ParticipantStatus.JOINED),
        joined_at=datetime(2026, 11, 16, hour, tzinfo=KST),
        **values,
    )


async def check(challenge: Challenge, user: User, *days: int) -> None:
    for day in days:
        await ChallengeCheck.create(challenge=challenge, user=user, checked_on=date(2026, 11, day))


class TestTeamProgressAPI(TestCase):
    async def test_joined_members_only_me_first_with_capped_filled(self) -> None:
        """JOINED만 (INVITED·LEFT 빼고, 나간 사람의 체크 행은 그대로), 나 먼저 → 수락 순, 목표 넘긴 체크는 칸에 안 더함."""
        async with new_client() as client:
            me = await login(client, "tp-me@example.com")
            host = await make_user("tp-host@example.com", "호스트")
            invited = await make_user("tp-invited@example.com", "초대중")
            left = await make_user("tp-left@example.com", "나감")
            challenge = await make_challenge(host, times_per_week=2)
            await join(challenge, host, 8)
            await join(challenge, me, 10, times_per_week=3)
            await join(challenge, invited, 11, status=ParticipantStatus.INVITED)
            await join(challenge, left, 9, status=ParticipantStatus.LEFT)
            await check(challenge, me, 23, 24, 25, 26, 22)  # 11/22는 지난주
            await check(challenge, host, 27)
            await check(challenge, left, 23)

            response = await client.get(f"{URL}/{challenge.id}/progress", params={"week_start": MONDAY})

        assert response.status_code == status.HTTP_200_OK
        assert response.json() == {
            "week_start": MONDAY,
            "filled": 4,
            "total": 5,
            "members": [
                {
                    "nickname": make_signup_data("tp-me@example.com")["nickname"],
                    "is_me": True,
                    "filled": 3,  # 4번 체크, 개인 목표 3
                    "target": 3,
                    "checked_days": ["MON", "TUE", "WED", "THU"],
                },
                {"nickname": "호스트", "is_me": False, "filled": 1, "target": 2, "checked_days": ["FRI"]},
            ],
        }
        assert await ChallengeCheck.filter(challenge_id=challenge.id, user_id=left.id).count() == 1

    async def test_solo_has_same_shape(self) -> None:
        async with new_client() as client:
            me = await login(client, "tp-solo@example.com")
            challenge = await make_challenge(me)
            await join(challenge, me, 9)
            response = await client.get(f"{URL}/{challenge.id}/progress", params={"week_start": MONDAY})

        body = response.json()
        assert (body["filled"], body["total"], len(body["members"])) == (0, 3, 1)
        assert body["members"][0]["is_me"] is True

    async def test_only_joined_participants_can_read(self) -> None:
        """JOINED만 (12/16 팀장 확정). 수락 전 INVITED·나간 챌린지·남의 챌린지·없는 챌린지는 같은 404 (있는지도 모르게).

        INVITED의 8-9 상세 조회는 그대로 200 (상세 권한은 바꾸지 않음)."""
        async with new_client() as client:
            me = await login(client, "tp-perm@example.com")
            host = await make_user("tp-perm-host@example.com", "호스트")
            joined_to = await make_challenge(host)
            await join(joined_to, host, 8)
            await join(joined_to, me, 9)
            invited_to = await make_challenge(host)
            await join(invited_to, host, 8)
            await join(invited_to, me, 9, status=ParticipantStatus.INVITED)
            left_from = await make_challenge(host)
            await join(left_from, me, 9, status=ParticipantStatus.LEFT)
            others = await make_challenge(host)
            await join(others, host, 8)

            ok = await client.get(f"{URL}/{joined_to.id}/progress", params={"week_start": MONDAY})
            denied = [
                await client.get(f"{URL}/{challenge_id}/progress", params={"week_start": MONDAY})
                for challenge_id in (invited_to.id, left_from.id, others.id, 999999)
            ]
            invited_detail = await client.get(f"{URL}/{invited_to.id}")

        assert ok.status_code == status.HTTP_200_OK
        assert [m["is_me"] for m in ok.json()["members"]] == [True, False]
        for response in denied:
            assert response.status_code == status.HTTP_404_NOT_FOUND
            assert response.json() == {"detail": "챌린지를 찾을 수 없어요."}
        assert invited_detail.status_code == status.HTTP_200_OK
        assert next(p for p in invited_detail.json()["participants"] if p["is_me"])["status"] == "INVITED"

    async def test_week_outside_challenge_period_is_200(self) -> None:
        """챌린지 기간 밖의 주도 200 (12/16 확정). 시작 전 주는 그 주 체크만 세서 0."""
        async with new_client() as client:
            me = await login(client, "tp-outside@example.com")
            challenge = await make_challenge(me)  # 11/16 시작
            await join(challenge, me, 9)
            await check(challenge, me, 17)
            before_start = await client.get(f"{URL}/{challenge.id}/progress", params={"week_start": "2026-11-09"})

        assert before_start.status_code == status.HTTP_200_OK
        assert (before_start.json()["filled"], before_start.json()["total"]) == (0, 3)
        assert before_start.json()["members"][0]["checked_days"] == []

    async def test_week_start_is_required_monday(self) -> None:
        async with new_client() as client:
            me = await login(client, "tp-week@example.com")
            challenge = await make_challenge(me)
            await join(challenge, me, 9)
            responses = [
                await client.get(f"{URL}/{challenge.id}/progress"),
                await client.get(f"{URL}/{challenge.id}/progress", params={"week_start": "2026-11-24"}),  # 화요일
                await client.get(f"{URL}/{challenge.id}/progress", params={"week_start": "2026-13-01"}),
                await client.get(f"{URL}/{challenge.id}/progress", params={"week_start": "9999-12-27"}),  # 끝 월요일
            ]

        assert [response.status_code for response in responses] == [422] * 4
        for response in responses[1:2] + responses[3:]:
            assert response.json()["detail"][0]["loc"] == ["query", "week_start"]

    async def test_requires_login(self) -> None:
        async with new_client() as client:
            response = await client.get(f"{URL}/1/progress", params={"week_start": MONDAY})

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    async def test_query_count_does_not_grow_with_members(self) -> None:
        """참여자·체크를 사람마다 따로 읽지 않음 (N+1 없음) : 1명일 때와 4명일 때 쿼리 수가 같음."""
        async with new_client() as client:
            me = await login(client, "tp-n1@example.com")
            solo = await make_challenge(me)
            await join(solo, me, 9)
            group = await make_challenge(me)
            await join(group, me, 9)
            for index in range(3):
                friend = await make_user(f"tp-n1-{index}@example.com", f"친구{index}")
                await join(group, friend, 10 + index)
                await check(group, friend, 23, 24)

            counts = []
            for challenge in (solo, group):
                connection = connections.get("models")
                with patch.object(
                    type(connection), "execute_query", autospec=True, side_effect=type(connection).execute_query
                ) as spy:
                    response = await client.get(f"{URL}/{challenge.id}/progress", params={"week_start": MONDAY})
                assert response.status_code == status.HTTP_200_OK
                counts.append(spy.call_count)

        assert counts[0] > 0  # 쿼리를 실제로 세고 있는지 (0 == 0으로 통과하지 않게)
        assert counts[0] == counts[1]
