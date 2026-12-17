"""8-8 챌린지 종료 POST /api/v1/challenges/{id}/end (SOLO 먼저, 정할 것 35)."""

import asyncio
from datetime import date, datetime, timedelta
from typing import Any
from unittest.mock import patch

from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase, TruncationTestCase

from app.main import app
from app.models.challenge_checks import ChallengeCheck
from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.challenges import Challenge, ChallengeStatus
from app.models.users import Gender, User
from app.repositories.challenge_repository import ChallengeRepository
from app.services.challenges import KST, ChallengeService
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data

URL = "/api/v1/challenges"


async def make_user(email: str) -> User:
    return await User.create(
        email=email, hashed_password="x", nickname="테스터", gender=Gender.MALE, birthday=date(1990, 1, 1)
    )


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
    *,
    ends_on: date | None = None,
    challenge_status: ChallengeStatus = ChallengeStatus.ACTIVE,
    members: tuple[tuple[User, ParticipantStatus], ...] = (),
) -> int:
    """owner(호스트, JOINED)가 만든 챌린지. members는 (사용자, 참여 상태)."""
    starts_on = today() - timedelta(days=7)
    challenge = await Challenge.create(
        created_by=owner, title="걷기", times_per_week=2, starts_on=starts_on, ends_on=ends_on, status=challenge_status
    )
    joined_at = datetime.combine(starts_on, datetime.min.time(), tzinfo=KST)
    await ChallengeParticipant.create(
        challenge=challenge, user=owner, status=ParticipantStatus.JOINED, joined_at=joined_at
    )
    for member, member_status in members:
        await ChallengeParticipant.create(
            challenge=challenge,
            user=member,
            status=member_status,
            joined_at=None if member_status == ParticipantStatus.INVITED else joined_at,
        )
    return challenge.id


async def end(client: AsyncClient, challenge_id: int) -> Any:
    return await client.post(f"{URL}/{challenge_id}/end")


class TestChallengeEndedAtColumn(TestCase):
    async def test_ended_at_is_saved_and_nullable(self) -> None:
        user = await make_user("ended-at-column@example.com")
        starts_on = datetime.now(KST).date() - timedelta(days=7)
        ended_at = datetime(2026, 12, 10, 21, 30, tzinfo=KST)

        ended = await Challenge.create(
            created_by=user,
            title="끝냄",
            times_per_week=2,
            starts_on=starts_on,
            status=ChallengeStatus.ENDED,
            ended_at=ended_at,
        )
        running = await Challenge.create(created_by=user, title="진행 중", times_per_week=2, starts_on=starts_on)

        saved = await Challenge.get(id=ended.id)
        # DB는 시간대 없이 KST로 저장 (timezone Asia/Seoul, use_tz False)
        assert saved.ended_at is not None
        assert saved.ended_at.replace(tzinfo=KST) == ended_at
        assert (await Challenge.get(id=running.id)).ended_at is None


class TestChallengeEndAPI(TestCase):
    """E4 : 정상 종료, 권한, 중복, 기간 만료, 함께하는 사람, 기록 보존, 끝낸 뒤 체크."""

    async def test_host_alone_ends_challenge_and_gets_detail_body(self) -> None:
        async with new_client() as client:
            me = await login(client, "end-ok@example.com")
            ends_on = today() + timedelta(days=10)
            challenge_id = await make_challenge(me, ends_on=ends_on)
            await ChallengeCheck.create(challenge_id=challenge_id, user=me, checked_on=today() - timedelta(days=1))
            before = datetime.now(KST)

            response = await end(client, challenge_id)
            detail = await client.get(f"{URL}/{challenge_id}")

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert body == detail.json()  # 성공 본문은 상세(8-9)와 같은 구조 (구현 제안)
        assert body["status"] == "ENDED"
        assert body["ends_on"] == ends_on.isoformat()  # 종료 예정일은 그대로
        assert body["my_checks"] == [(today() - timedelta(days=1)).isoformat()]  # 체크 기록 보존
        ended_at = datetime.fromisoformat(body["ended_at"])
        assert ended_at.utcoffset() == timedelta(hours=9)  # KST ISO (+09:00)
        assert before - timedelta(seconds=1) <= ended_at <= datetime.now(KST)
        saved = await Challenge.get(id=challenge_id)
        assert (saved.status, saved.ends_on) == (ChallengeStatus.ENDED, ends_on)

    async def test_check_after_end_is_rejected_and_records_stay(self) -> None:
        async with new_client() as client:
            me = await login(client, "end-then-check@example.com")
            challenge_id = await make_challenge(me)
            assert (await end(client, challenge_id)).status_code == status.HTTP_200_OK

            check = await client.post(f"{URL}/{challenge_id}/checks", json={})
            uncheck = await client.delete(f"{URL}/{challenge_id}/checks/{today().isoformat()}")

        # 기존 8-10 규칙(ACTIVE 아님) 그대로 거절. 상태 코드는 지금 8-10 구현 그대로 둠
        assert check.status_code == status.HTTP_400_BAD_REQUEST
        assert check.json() == {"detail": "진행 중인 챌린지만 체크할 수 있어요."}
        assert uncheck.status_code == status.HTTP_400_BAD_REQUEST
        assert await ChallengeCheck.filter(challenge_id=challenge_id).count() == 0

    async def test_not_my_challenge_is_404(self) -> None:
        owner = await make_user("end-404-owner@example.com")
        challenge_id = await make_challenge(owner)
        async with new_client() as client:
            await login(client, "end-404-stranger@example.com")
            response = await end(client, challenge_id)
            missing = await end(client, 999_999)

        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert response.json() == {"detail": "챌린지를 찾을 수 없어요."}
        assert missing.status_code == status.HTTP_404_NOT_FOUND
        assert (await Challenge.get(id=challenge_id)).status == ChallengeStatus.ACTIVE

    async def test_member_who_is_not_host_gets_403(self) -> None:
        owner = await make_user("end-403-owner@example.com")
        async with new_client() as client:
            me = await login(client, "end-403-member@example.com")
            challenge_id = await make_challenge(owner, members=((me, ParticipantStatus.JOINED),))
            response = await end(client, challenge_id)

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert response.json() == {"detail": "호스트만 끝낼 수 있어요."}

    async def test_already_ended_or_expired_is_409(self) -> None:
        async with new_client() as client:
            me = await login(client, "end-409-ended@example.com")
            ended_id = await make_challenge(me, challenge_status=ChallengeStatus.ENDED)
            expired_id = await make_challenge(me, ends_on=today() - timedelta(days=1))
            running_id = await make_challenge(me)

            ended = await end(client, ended_id)
            expired = await end(client, expired_id)
            first, second = await end(client, running_id), await end(client, running_id)

        for response in (ended, expired, second):
            assert response.status_code == status.HTTP_409_CONFLICT
            assert response.json() == {"detail": "이미 끝난 챌린지예요."}
        assert first.status_code == status.HTTP_200_OK
        assert (await Challenge.get(id=expired_id)).ended_at is None  # 기간 만료는 ended_at을 채우지 않음

    async def test_cannot_end_while_someone_else_has_joined(self) -> None:
        member = await make_user("end-409-member@example.com")
        async with new_client() as client:
            me = await login(client, "end-409-host@example.com")
            challenge_id = await make_challenge(me, members=((member, ParticipantStatus.JOINED),))
            response = await end(client, challenge_id)

        assert response.status_code == status.HTTP_409_CONFLICT
        assert response.json() == {"detail": "함께하는 분이 있어서 끝낼 수 없어요."}
        assert (await Challenge.get(id=challenge_id)).status == ChallengeStatus.ACTIVE

    async def test_solo_creation_never_leaves_pending_invites(self) -> None:
        # SOLO는 초대를 받지 않아 INVITED가 생기지 않음. 거절된 만들기 요청도 INVITED를 남기지 않음
        # (8-7 : SOLO에 초대 대상 422, 짝꿍이 아닌 사람을 PAIR로 초대 409)
        async with new_client() as client:
            me = await login(client, "end-solo-premise@example.com")
            other = await make_user("end-solo-premise-other@example.com")
            created = await client.post(URL, json={"title": "걷기", "times_per_week": 2, "mode": "SOLO"})
            solo_with_invite = await client.post(
                URL, json={"title": "혼자 걷기", "times_per_week": 2, "mode": "SOLO", "invite_user_ids": [other.id]}
            )
            not_my_pair = await client.post(
                URL, json={"title": "같이 걷기", "times_per_week": 2, "mode": "PAIR", "invite_user_ids": [other.id]}
            )

        assert created.status_code == status.HTTP_201_CREATED
        assert solo_with_invite.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert not_my_pair.status_code == status.HTTP_409_CONFLICT
        assert await Challenge.filter(created_by_id=me.id).count() == 1  # 거절된 두 요청은 아무것도 만들지 않음
        participants = await ChallengeParticipant.filter(challenge_id=created.json()["id"]).values_list(
            "user_id", "status"
        )
        assert participants == [(me.id, ParticipantStatus.JOINED)]
        assert not await ChallengeParticipant.filter(status=ParticipantStatus.INVITED).exists()


HOLD_SECONDS = 0.3  # 잠금을 쥔 쪽이 이만큼 머무는 동안 다른 쪽이 들어오게 해서 겹침을 확실히 만듦


def slow(original: Any) -> Any:
    """원래 저장소 함수를 부르기 전에 잠깐 쉼 (그 사이 다른 요청이 같은 챌린지 행 잠금을 기다리게)."""

    async def wrapped(*args: Any, **kwargs: Any) -> Any:
        await asyncio.sleep(HOLD_SECONDS)
        return await original(*args, **kwargs)

    return wrapped


async def outcome(coroutine: Any) -> int:
    """서비스 호출 결과를 상태 코드로 (성공 200, HTTPException은 그 코드)."""
    try:
        await coroutine
    except HTTPException as error:
        return error.status_code
    return 200


class TestChallengeEndConcurrency(TruncationTestCase):
    """E5 : 실제 DB 잠금 (테스트 전체를 감싸는 트랜잭션이 없어야 두 연결이 진짜로 겨룸 → TruncationTestCase)."""

    async def test_two_ends_at_once_only_one_succeeds(self) -> None:
        me = await make_user("end-twice@example.com")
        challenge_id = await make_challenge(me)
        service = ChallengeService()
        repo = ChallengeRepository
        with patch.object(repo, "end_challenge", slow(repo.end_challenge)):
            results = await asyncio.gather(
                outcome(service.end(me, challenge_id)), outcome(service.end(me, challenge_id))
            )

        assert sorted(results) == [200, 409]  # 뒤에 온 요청은 잠금을 기다렸다가 ENDED를 보고 409

    async def test_end_first_then_check_is_rejected_without_new_record(self) -> None:
        me = await make_user("end-then-check-race@example.com")
        challenge_id = await make_challenge(me)
        service = ChallengeService()
        repo = ChallengeRepository
        with patch.object(repo, "end_challenge", slow(repo.end_challenge)):
            ending = asyncio.create_task(outcome(service.end(me, challenge_id)))
            await asyncio.sleep(HOLD_SECONDS / 3)  # 종료가 먼저 잠금을 쥠
            checking = asyncio.create_task(outcome(service.check(me, challenge_id)))
            end_result, check_result = await asyncio.gather(ending, checking)

        assert end_result == 200
        assert check_result == 400  # 종료가 커밋된 뒤 잠금을 얻어 ENDED를 봄 → 8-10 기존 거절
        assert await ChallengeCheck.filter(challenge_id=challenge_id).count() == 0  # 종료 뒤 체크가 끼어들지 않음

    async def test_check_first_then_end_keeps_the_check(self) -> None:
        me = await make_user("check-then-end-race@example.com")
        challenge_id = await make_challenge(me)
        service = ChallengeService()
        repo = ChallengeRepository
        with patch.object(repo, "get_or_create_check", slow(repo.get_or_create_check)):
            checking = asyncio.create_task(outcome(service.check(me, challenge_id)))
            await asyncio.sleep(HOLD_SECONDS / 3)  # 체크가 먼저 잠금을 쥠
            ending = asyncio.create_task(outcome(service.end(me, challenge_id)))
            check_result, end_result = await asyncio.gather(checking, ending)

        assert (check_result, end_result) == (200, 200)  # 종료는 체크가 끝나길 기다렸다가 끝냄
        assert await ChallengeCheck.filter(challenge_id=challenge_id).count() == 1  # 종료보다 먼저 끝난 체크는 남음
        assert (await Challenge.get(id=challenge_id)).status == ChallengeStatus.ENDED


class TestEndedAtInPastList(TestCase):
    """E6 : 지난 챌린지 목록·상세가 실제 종료 시각(ended_at)으로 정렬·주 계산 (#395 함수 재사용)."""

    async def test_list_and_detail_return_same_ended_at_after_end(self) -> None:
        async with new_client() as client:
            me = await login(client, "ended-at-list@example.com")
            challenge_id = await make_challenge(me, ends_on=today() + timedelta(days=10))
            ended = (await end(client, challenge_id)).json()["ended_at"]
            past = (await client.get(URL, params={"view": "PAST"})).json()["items"]

        [item] = past
        assert item["ended_at"] == ended  # 목록과 상세가 같은 KST ISO 값
        assert item["end_type"] == "EARLY"

    async def test_sort_and_weeks_use_actual_end_not_planned_end(self) -> None:
        async with new_client() as client:
            me = await login(client, "ended-at-sort@example.com")
            monday = today() - timedelta(days=today().weekday())
            # 종료 예정일은 10일 뒤지만 2주 전 월요일에 일찍 끝냄
            early_id = await make_challenge(
                me, ends_on=today() + timedelta(days=10), challenge_status=ChallengeStatus.ENDED
            )
            early_end = datetime.combine(monday - timedelta(days=14), datetime.min.time().replace(hour=20), tzinfo=KST)
            await Challenge.filter(id=early_id).update(
                title="일찍 끝냄", starts_on=monday - timedelta(days=28), ended_at=early_end
            )
            await ChallengeParticipant.filter(challenge_id=early_id).update(
                joined_at=datetime.combine(monday - timedelta(days=28), datetime.min.time(), tzinfo=KST)
            )
            expired_id = await make_challenge(me, ends_on=today() - timedelta(days=1))
            await Challenge.filter(id=expired_id).update(title="어제 기간 끝남")

            items = (await client.get(URL, params={"view": "PAST"})).json()["items"]

        # 실제로 끝난 날 : 어제 > 2주 전 (ends_on 10일 뒤로 봤다면 "일찍 끝냄"이 먼저였음)
        assert [item["title"] for item in items] == ["어제 기간 끝남", "일찍 끝냄"]
        early = items[1]
        assert early["ended_at"] == early_end.isoformat()
        # 4주 전 월요일 시작 ~ 2주 전 월요일 끝 → 3주 (예정일까지 셌다면 5주 넘음)
        assert early["total_weeks"] == 3


class FakeClock:
    """서비스의 datetime.now(KST)를 바꿔 끼움. 잠금을 얻는 동안 시계를 넘겨 '잠금 대기 중 시간이 흐름'을 만듦."""

    def __init__(self, start: datetime) -> None:
        self.current = start

    def datetime_class(self) -> type[datetime]:
        clock = self

        class FakeDatetime(datetime):
            @classmethod
            def now(cls, tz: Any = None) -> datetime:  # type: ignore[override]
                # 진짜 datetime으로 돌려줌 : DB 드라이버(asyncmy)는 정확히 datetime 타입만 시간대를 떼고 보내고,
                # 하위 클래스는 str()로 '+09:00'을 붙여 보내서 MySQL이 서버 시간대(CI는 UTC)로 바꿔 9시간 어긋남
                return datetime.fromtimestamp(clock.current.timestamp(), tz)

        return FakeDatetime


class TestEndTimeIsTakenAfterLock(TestCase):
    """end의 '지금'은 챌린지 행 잠금을 얻은 뒤의 시각 (잠금 대기 중 시간이 흐르거나 자정을 넘을 수 있음)."""

    async def end_with_clock_moving_during_lock(
        self, challenge_id: int, user: User, before: datetime, after: datetime
    ) -> tuple[int, Any]:
        clock = FakeClock(before)
        original_lock = ChallengeRepository.lock_challenge

        async def lock_then_time_passes(repo: ChallengeRepository, *args: Any, **kwargs: Any) -> Any:
            locked = await original_lock(repo, *args, **kwargs)
            clock.current = after  # 잠금을 기다리는 동안 시간이 흐른 것처럼
            return locked

        with (
            patch("app.services.challenges.datetime", clock.datetime_class()),
            patch.object(ChallengeRepository, "lock_challenge", lock_then_time_passes),
        ):
            try:
                body = await ChallengeService().end(user, challenge_id)
            except HTTPException as error:
                return error.status_code, error.detail
        return 200, body

    async def test_end_date_crossing_midnight_while_waiting_for_lock_is_409(self) -> None:
        me = await make_user("end-midnight@example.com")
        last_day = date(2030, 1, 1)
        challenge_id = await make_challenge(me, ends_on=last_day)
        await Challenge.filter(id=challenge_id).update(starts_on=date(2029, 12, 1))

        result = await self.end_with_clock_moving_during_lock(
            challenge_id,
            me,
            before=datetime(2030, 1, 1, 23, 59, 59, tzinfo=KST),  # 요청은 종료일 당일 밤에 들어옴
            after=datetime(2030, 1, 2, 0, 0, 1, tzinfo=KST),  # 잠금을 얻었을 땐 다음 날 → 이미 끝난 챌린지
        )

        assert result == (409, "이미 끝난 챌린지예요.")
        saved = await Challenge.get(id=challenge_id)
        assert (saved.status, saved.ended_at) == (ChallengeStatus.ACTIVE, None)

    async def test_ended_at_is_time_after_lock(self) -> None:
        me = await make_user("end-time-after-lock@example.com")
        challenge_id = await make_challenge(me)
        before = datetime.now(KST).replace(microsecond=0)
        after = before + timedelta(seconds=5)

        status_code, body = await self.end_with_clock_moving_during_lock(challenge_id, me, before, after)

        assert status_code == 200
        assert body["ended_at"] == after.isoformat()  # 잠금 전 시각이 아니라 실제로 끝낸(잠금 뒤) 시각
