"""8-9 진행 중 / 지난 챌린지 목록 (api.md 8-9 "진행 중 / 지난 챌린지 나누기", #354)."""

from datetime import date, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.dtos.challenges import ChallengeView
from app.main import app
from app.models.challenge_checks import ChallengeCheck
from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.challenges import Challenge, ChallengeStatus
from app.models.users import User
from app.repositories.challenge_repository import ChallengeRepository
from app.services.challenges import KST, ChallengeService
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data

URL = "/api/v1/challenges"


def new_client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def login(client: AsyncClient, email: str) -> User:
    await client.post("/api/v1/auth/signup", json=make_signup_data(email))
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
    return await User.get(email=email)


def today() -> date:
    return datetime.now(KST).date()


async def make_challenge(
    owner: User,
    title: str,
    *,
    ends_on: date | None = None,
    challenge_status: ChallengeStatus = ChallengeStatus.ACTIVE,
    my_status: ParticipantStatus = ParticipantStatus.JOINED,
    member: User | None = None,
    starts_on: date | None = None,
) -> int:
    """owner가 만든 챌린지. member를 주면 member가 my_status로 들어간 챌린지 (owner는 JOINED). 참여 시각은 시작일 0시"""
    starts_on = starts_on or today() - timedelta(days=30)
    challenge = await Challenge.create(
        created_by=owner, title=title, times_per_week=2, starts_on=starts_on, ends_on=ends_on, status=challenge_status
    )
    joined_at = datetime.combine(starts_on, datetime.min.time(), tzinfo=KST)
    if member is None:
        await ChallengeParticipant.create(challenge=challenge, user=owner, status=my_status, joined_at=joined_at)
    else:
        await ChallengeParticipant.create(
            challenge=challenge, user=owner, status=ParticipantStatus.JOINED, joined_at=joined_at
        )
        await ChallengeParticipant.create(
            challenge=challenge,
            user=member,
            status=my_status,
            joined_at=None if my_status == ParticipantStatus.INVITED else joined_at,
        )
    return challenge.id


async def listed(client: AsyncClient, **params: Any) -> list[str]:
    response = await client.get(URL, params=params)
    assert response.status_code == status.HTTP_200_OK
    return [item["title"] for item in response.json()["items"]]


async def items_by_title(client: AsyncClient, **params: Any) -> dict[str, dict[str, Any]]:
    response = await client.get(URL, params=params)
    assert response.status_code == status.HTTP_200_OK
    return {item["title"]: item for item in response.json()["items"]}


async def check_on(challenge_id: int, user: User, *days: date) -> None:
    for day in days:
        await ChallengeCheck.create(challenge_id=challenge_id, user=user, checked_on=day)


def this_monday() -> date:
    return today() - timedelta(days=today().weekday())


class TestChallengeListViewQuery(TestCase):
    """P2 : view 쿼리 (생략 ACTIVE, ACTIVE·PAST만, 그 밖의 값 422, status=ACTIVE 그대로)."""

    async def test_view_values_other_than_active_or_past_are_422(self) -> None:
        async with new_client() as client:
            await login(client, "view-invalid@example.com")
            for value in ("past", "active", "ENDED", "ALL", ""):  # 소문자도 422 (명세)
                response = await client.get(URL, params={"view": value})
                assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT, value

    async def test_view_is_passed_to_service_and_defaults_to_active(self) -> None:
        listing = AsyncMock(return_value={"items": []})
        with patch.object(ChallengeService, "list_challenges", listing):
            async with new_client() as client:
                await login(client, "view-pass@example.com")
                cases = [
                    ({}, None, ChallengeView.ACTIVE),  # 생략하면 ACTIVE
                    ({"view": "ACTIVE"}, None, ChallengeView.ACTIVE),
                    ({"view": "PAST"}, None, ChallengeView.PAST),
                    # 지금 화면(목록, 홈)이 보내는 status=ACTIVE는 그대로 받고, view는 생략이라 ACTIVE
                    ({"status": "ACTIVE"}, ChallengeStatus.ACTIVE, ChallengeView.ACTIVE),
                ]
                for params, expected_status, expected_view in cases:
                    listing.reset_mock()
                    response = await client.get(URL, params=params)
                    assert response.status_code == status.HTTP_200_OK, params
                    assert listing.await_args is not None, params
                    _, challenge_status, view = listing.await_args.args
                    assert (challenge_status, view) == (expected_status, expected_view), params


class TestChallengeListActiveView(TestCase):
    """P3 : ACTIVE = status ACTIVE 이고 종료일이 없거나 오늘 이후(당일 포함), 내 참여 INVITED·JOINED."""

    async def test_active_keeps_running_challenges_and_drops_finished_ones(self) -> None:
        async with new_client() as client:
            me = await login(client, "active-view@example.com")
            await make_challenge(me, "종료일 없음")
            await make_challenge(me, "오늘 끝남", ends_on=today())  # 당일까지는 진행 중
            await make_challenge(me, "내일 끝남", ends_on=today() + timedelta(days=1))
            await make_challenge(me, "어제 끝남", ends_on=today() - timedelta(days=1))
            await make_challenge(
                me, "직접 끝냄", ends_on=today() + timedelta(days=5), challenge_status=ChallengeStatus.ENDED
            )
            await make_challenge(me, "완료 상태", challenge_status=ChallengeStatus.COMPLETED)

            expected = sorted(["종료일 없음", "오늘 끝남", "내일 끝남"])
            for params in ({}, {"view": "ACTIVE"}, {"status": "ACTIVE"}, {"status": "ACTIVE", "view": "ACTIVE"}):
                assert sorted(await listed(client, **params)) == expected, params

    async def test_active_includes_invited_and_joined_but_not_left(self) -> None:
        async with new_client() as owner_client:
            owner = await login(owner_client, "active-owner@example.com")
        async with new_client() as client:
            me = await login(client, "active-member@example.com")
            await make_challenge(owner, "초대받음", member=me, my_status=ParticipantStatus.INVITED)
            await make_challenge(owner, "참여 중", member=me, my_status=ParticipantStatus.JOINED)
            await make_challenge(owner, "나감", member=me, my_status=ParticipantStatus.LEFT)
            await make_challenge(owner, "남의 챌린지")  # 나는 참여자가 아님

            assert sorted(await listed(client)) == sorted(["초대받음", "참여 중"])

    async def test_status_and_view_are_both_applied(self) -> None:
        # status는 지금처럼 그대로 걸고 view도 함께 검 (#354 "기존 status 쿼리는 그대로 둠")
        async with new_client() as client:
            me = await login(client, "status-view@example.com")
            await make_challenge(me, "진행 중")
            await make_challenge(me, "직접 끝냄", challenge_status=ChallengeStatus.ENDED)
            assert await listed(client, status="ENDED") == []  # ENDED는 ACTIVE view에 없음
            assert await listed(client, status="ENDED", view="PAST") == ["직접 끝냄"]


class TestChallengeListPastView(TestCase):
    """P4 : PAST = ENDED 또는 종료일이 오늘보다 앞, 내 참여 JOINED만, 실제로 끝난 날 늦은 순 (모르면 맨 뒤)."""

    async def test_past_keeps_only_finished_challenges_i_joined_until_the_end(self) -> None:
        async with new_client() as owner_client:
            owner = await login(owner_client, "past-owner@example.com")
        async with new_client() as client:
            me = await login(client, "past-member@example.com")
            yesterday = today() - timedelta(days=1)
            await make_challenge(owner, "끝까지 함", member=me, ends_on=yesterday)
            await make_challenge(owner, "중간에 나감", member=me, my_status=ParticipantStatus.LEFT, ends_on=yesterday)
            await make_challenge(owner, "수락 안 함", member=me, my_status=ParticipantStatus.INVITED, ends_on=yesterday)
            await make_challenge(owner, "남의 지난 챌린지", ends_on=yesterday)
            await make_challenge(me, "오늘 끝남", ends_on=today())  # 당일은 아직 ACTIVE
            await make_challenge(me, "진행 중")
            await make_challenge(me, "완료 상태", challenge_status=ChallengeStatus.COMPLETED)

            assert await listed(client, view="PAST") == ["끝까지 함"]

    async def test_past_is_sorted_by_actual_end_date_latest_first(self) -> None:
        # 끝난 날 = ended_at(8-8, 아직 없음) 없으면 ends_on. 둘 다 없는 ENDED는 끝난 날을 몰라 맨 뒤 (plan 12/14)
        async with new_client() as client:
            me = await login(client, "past-order@example.com")
            await make_challenge(me, "열흘 전", ends_on=today() - timedelta(days=10))
            await make_challenge(me, "끝난 날 모름", challenge_status=ChallengeStatus.ENDED)
            await make_challenge(me, "어제", ends_on=today() - timedelta(days=1))
            await make_challenge(
                me, "종료일 전 직접 끝냄", ends_on=today() + timedelta(days=3), challenge_status=ChallengeStatus.ENDED
            )
            await make_challenge(me, "사흘 전", ends_on=today() - timedelta(days=3))

            assert await listed(client, view="PAST") == [
                "종료일 전 직접 끝냄",
                "어제",
                "사흘 전",
                "열흘 전",
                "끝난 날 모름",
            ]

    async def test_active_and_past_never_share_a_challenge(self) -> None:
        async with new_client() as client:
            me = await login(client, "no-overlap@example.com")
            await make_challenge(me, "종료일 없음")
            await make_challenge(me, "오늘 끝남", ends_on=today())
            await make_challenge(me, "어제 끝남", ends_on=today() - timedelta(days=1))
            await make_challenge(me, "직접 끝냄", challenge_status=ChallengeStatus.ENDED)

            active, past = await listed(client), await listed(client, view="PAST")
            assert not set(active) & set(past)
            assert sorted(active + past) == sorted(["종료일 없음", "오늘 끝남", "어제 끝남", "직접 끝냄"])

    async def test_past_keeps_query_count_fixed(self) -> None:
        # 지난 챌린지가 여러 개여도 목록·참여자·체크 조회는 한 번씩 (N+1 없음, #235와 같은 방식)
        async with new_client() as client:
            me = await login(client, "past-queries@example.com")
            for days_ago in range(1, 6):
                await make_challenge(me, f"{days_ago}일 전", ends_on=today() - timedelta(days=days_ago))
            repo = "app.services.challenges.ChallengeRepository"
            with (
                patch(f"{repo}.list_for_user", wraps=ChallengeRepository().list_for_user) as list_for_user,
                patch(
                    f"{repo}.list_participants_by_challenge",
                    wraps=ChallengeRepository().list_participants_by_challenge,
                ) as list_participants,
                patch(f"{repo}.list_my_checked_days", wraps=ChallengeRepository().list_my_checked_days) as list_checks,
            ):
                assert len(await listed(client, view="PAST")) == 5
            assert (list_for_user.call_count, list_participants.call_count, list_checks.call_count) == (1, 1, 1)


class TestChallengeListCommonFields(TestCase):
    """P5 : 두 view 모두 starts_on, ends_on, my_started_on, total_weeks, achieved_weeks (프론트 #362 계약)."""

    async def test_active_item_has_period_and_weeks_until_last_week(self) -> None:
        async with new_client() as client:
            me = await login(client, "fields-active@example.com")
            monday = this_monday()
            started = monday - timedelta(days=14)
            walk = await make_challenge(me, "걷기", starts_on=started)  # 목표 주 2번
            await check_on(walk, me, started, started + timedelta(days=1))  # 2주 전 주 : 2번 → 채움
            await check_on(walk, me, monday - timedelta(days=7))  # 지난주 : 1번 → 못 채움
            await check_on(walk, me, monday)  # 이번 주 : 진행 중이라 안 셈

            item = (await items_by_title(client))["걷기"]

        assert item["starts_on"] == started.isoformat()
        assert item["ends_on"] is None
        assert item["my_started_on"] == started.isoformat()
        assert (item["total_weeks"], item["achieved_weeks"]) == (2, 1)
        # 기존 ACTIVE 칸은 그대로 (호환)
        assert item["this_week"] == {"checked": 1, "target": 2}
        assert item["checked_today"] is (today() == monday)
        assert item["challenge_template_id"] is None

    async def test_invited_item_has_no_start_and_no_weeks(self) -> None:
        # 수락 전(INVITED)은 joined_at이 없어서 my_started_on null, 참여한 주도 없음
        async with new_client() as owner_client:
            owner = await login(owner_client, "fields-owner@example.com")
        async with new_client() as client:
            me = await login(client, "fields-invited@example.com")
            await make_challenge(owner, "초대받음", member=me, my_status=ParticipantStatus.INVITED)
            item = (await items_by_title(client))["초대받음"]

        assert item["my_started_on"] is None
        assert (item["total_weeks"], item["achieved_weeks"]) == (0, 0)

    async def test_past_item_counts_weeks_including_the_end_week(self) -> None:
        async with new_client() as client:
            me = await login(client, "fields-past@example.com")
            monday = this_monday()
            started = monday - timedelta(days=14)
            ended = monday - timedelta(days=1)  # 지난주 일요일에 끝남 → 지난주까지 2주
            walk = await make_challenge(me, "지난 걷기", starts_on=started, ends_on=ended)
            await check_on(walk, me, started, started + timedelta(days=1), ended)  # 2주 전 2번, 끝난 날(일요일) 1번

            item = (await items_by_title(client, view="PAST"))["지난 걷기"]

        assert item["starts_on"] == started.isoformat()
        assert item["ends_on"] == ended.isoformat()
        assert item["my_started_on"] == started.isoformat()
        assert (item["total_weeks"], item["achieved_weeks"]) == (2, 1)  # 끝난 주(지난주)도 한 주로 셈


class TestChallengeListPastFields(TestCase):
    """P6 : PAST 항목만 ended_at(8-8 전까지 null), end_type, this_week null, checked_today false."""

    async def test_period_over_and_early_end_types(self) -> None:
        async with new_client() as client:
            me = await login(client, "past-fields@example.com")
            started = this_monday() - timedelta(days=14)
            over = await make_challenge(me, "기간 끝남", starts_on=started, ends_on=today() - timedelta(days=1))
            early = await make_challenge(
                me,
                "직접 끝냄",
                starts_on=started,
                ends_on=today() + timedelta(days=5),
                challenge_status=ChallengeStatus.ENDED,
            )
            await check_on(over, me, started)
            await check_on(early, me, started, today())  # ENDED에 오늘 체크가 있어도 지난 챌린지라 checked_today false

            items = await items_by_title(client, view="PAST")

        for title, end_type, total_checked in (("기간 끝남", "PERIOD_OVER", 1), ("직접 끝냄", "EARLY", 2)):
            item = items[title]
            assert item["end_type"] == end_type, title
            assert item["ended_at"] is None, title  # ended_at 저장은 8-8 end 뒤 (지금은 늘 null)
            assert item["this_week"] is None, title  # 지난 챌린지엔 이번 주가 없음
            assert item["checked_today"] is False, title
            assert item["total_checked"] == total_checked, title  # 그대로
            assert isinstance(item["streak_weeks"], int), title  # 그대로

    async def test_active_items_keep_their_shape_without_past_fields(self) -> None:
        # ACTIVE 응답은 지금 화면 계약 그대로 : this_week 객체, end_type·ended_at 없음
        async with new_client() as client:
            me = await login(client, "active-shape@example.com")
            await make_challenge(me, "진행 중")
            item = (await items_by_title(client))["진행 중"]

        assert item["this_week"] == {"checked": 0, "target": 2}
        assert "end_type" not in item
        assert "ended_at" not in item


class TestChallengeDetailPastFields(TestCase):
    """P7 : 상세에 my_started_on(목록과 같은 계산), ended_at(8-8 전까지 null). 기존 칸·권한은 그대로."""

    async def test_detail_has_my_started_on_matching_list_and_null_ended_at(self) -> None:
        async with new_client() as owner_client:
            owner = await login(owner_client, "detail-owner@example.com")
        async with new_client() as client:
            me = await login(client, "detail-member@example.com")
            started = this_monday() - timedelta(days=14)
            challenge_id = await make_challenge(owner, "같이 걷기", member=me, starts_on=started)
            joined = datetime.combine(started + timedelta(days=3), datetime.min.time().replace(hour=21), tzinfo=KST)
            await ChallengeParticipant.filter(challenge_id=challenge_id, user=me).update(joined_at=joined)

            response = await client.get(f"{URL}/{challenge_id}")
            listed_item = (await items_by_title(client))["같이 걷기"]

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        # 시작일보다 늦게 수락 → 내 수락일(KST 날짜)부터
        assert body["my_started_on"] == (started + timedelta(days=3)).isoformat()
        assert body["my_started_on"] == listed_item["my_started_on"]  # 목록과 같은 기준
        assert body["ended_at"] is None  # 8-8 end 전까지 늘 null
        # 기존 칸은 그대로
        assert body["challenge_template_id"] is None
        assert body["starts_on"] == started.isoformat()
        assert {
            "id",
            "title",
            "mode",
            "times_per_week",
            "ends_on",
            "status",
            "participants",
            "my_checks",
        } <= body.keys()

    async def test_detail_of_invited_challenge_has_null_my_started_on(self) -> None:
        async with new_client() as owner_client:
            owner = await login(owner_client, "detail-invite-owner@example.com")
        async with new_client() as client:
            me = await login(client, "detail-invited@example.com")
            challenge_id = await make_challenge(owner, "초대받음", member=me, my_status=ParticipantStatus.INVITED)
            response = await client.get(f"{URL}/{challenge_id}")

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["my_started_on"] is None

    async def test_detail_of_past_challenge_and_other_users_access_unchanged(self) -> None:
        async with new_client() as owner_client:
            owner = await login(owner_client, "detail-past-owner@example.com")
            past_id = await make_challenge(owner, "지난 챌린지", ends_on=today() - timedelta(days=1))
            response = await owner_client.get(f"{URL}/{past_id}")
        async with new_client() as other_client:
            await login(other_client, "detail-stranger@example.com")
            stranger = await other_client.get(f"{URL}/{past_id}")

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["ended_at"] is None  # 기간이 다 된 지난 챌린지도 ended_at은 null (중도 종료만 채움)
        assert stranger.status_code == status.HTTP_404_NOT_FOUND  # 남의 챌린지는 지금처럼 404
