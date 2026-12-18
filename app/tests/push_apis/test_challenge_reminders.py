"""12-3 정한 시각 챌린지 리마인더 (워커 주기 작업, 정할 것 28번)."""

from datetime import date, datetime, time, timedelta
from unittest.mock import AsyncMock, patch

from tortoise.contrib.test import TestCase

from ai_worker.tasks.reminder_runner import send_due_reminders
from app.models.challenge_checks import ChallengeCheck
from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.challenges import Challenge, ChallengeStatus
from app.models.notification_settings import NotificationSetting, NotificationType
from app.models.push_subscriptions import PushSubscription
from app.models.users import Gender, User
from app.services.challenge_reminders import needs_reminder, slot_of
from shared.tasks import KST

TODAY = date(2026, 12, 18)
AT_19 = datetime(2026, 12, 18, 19, 7, tzinfo=KST)


class FakeRedis:
    """SET NX EX만 흉내 (키가 있으면 None)."""

    def __init__(self) -> None:
        self.keys: set[str] = set()

    async def set(self, key: str, value: str, nx: bool, ex: int) -> bool | None:
        if key in self.keys:
            return None
        self.keys.add(key)
        return True

    async def delete(self, key: str) -> None:
        self.keys.discard(key)


async def make_user(email: str, *, is_subscribed: bool = True) -> User:
    user = await User.create(
        email=email, hashed_password="x", nickname="민수", gender=Gender.MALE, birthday=date(1980, 1, 1)
    )
    if is_subscribed:
        await PushSubscription.create(
            user=user, endpoint=f"https://fcm.googleapis.com/fcm/send/{email}", p256dh="p", auth="a"
        )
    return user


async def join_challenge(user: User, *, checked_today: bool = False) -> Challenge:
    challenge = await Challenge.create(
        created_by=user,
        title="걷기",
        times_per_week=3,
        starts_on=TODAY - timedelta(days=3),
        status=ChallengeStatus.ACTIVE,
    )
    await ChallengeParticipant.create(challenge=challenge, user=user, status=ParticipantStatus.JOINED)
    if checked_today:
        await ChallengeCheck.create(challenge=challenge, user=user, checked_on=TODAY)
    return challenge


def test_slot_of_floors_to_ten_minutes() -> None:
    assert slot_of(AT_19) == datetime(2026, 12, 18, 19, 0, tzinfo=KST)


class TestReminders(TestCase):
    async def test_sends_once_only_to_due_users_with_unchecked_challenge(self) -> None:
        due = await make_user("rem-due@example.com")  # 기본 19:00, 오늘 안 함 → 보냄
        await join_challenge(due)
        done = await make_user("rem-done@example.com")  # 오늘 다 함 → 안 보냄
        await join_challenge(done, checked_today=True)
        other_time = await make_user("rem-other@example.com")  # 08:00으로 바꿈 → 이 슬롯 아님
        await join_challenge(other_time)
        await NotificationSetting.create(
            user=other_time, noti_type=NotificationType.CHALLENGE_REMINDER, notify_at=time(8, 0)
        )
        turned_off = await make_user("rem-off@example.com")  # 끔 → 안 보냄
        await join_challenge(turned_off)
        await NotificationSetting.create(
            user=turned_off, noti_type=NotificationType.CHALLENGE_REMINDER, is_enabled=False
        )
        no_push = await make_user("rem-nopush@example.com", is_subscribed=False)
        await join_challenge(no_push)
        await make_user("rem-nochallenge@example.com")  # 챌린지 없음 → 안 보냄

        send = AsyncMock(return_value=1)
        redis = FakeRedis()
        with patch("ai_worker.tasks.reminder_runner.send_push", send):
            first = await send_due_reminders(redis, AT_19)
            same_slot = await send_due_reminders(redis, AT_19 + timedelta(minutes=2))  # 다른 워커, 같은 슬롯
            redis.keys = {key for key in redis.keys if key.startswith("reminder:sent")}  # 슬롯 키만 지워도
            again = await send_due_reminders(redis, AT_19)

        assert first == 1 and same_slot == 0 and again == 0  # 같은 날 두 번 안 감
        assert [call.args[0] for call in send.await_args_list] == [due.id]


def test_needs_reminder_skips_week_goal_met() -> None:
    monday = TODAY - timedelta(days=TODAY.weekday())
    # 1번 : 이번 주 3회 목표를 이미 채움 → 오늘 안 해도 됨. 2번 : 오늘 함
    checks = [(1, monday), (1, monday + timedelta(days=1)), (1, monday + timedelta(days=2)), (2, TODAY)]
    assert not needs_reminder({1: 3, 2: 3}, checks, TODAY)
    assert needs_reminder({1: 3, 2: 3, 3: 1}, checks, TODAY)  # 3번은 아직
    assert needs_reminder({1: 4}, checks, TODAY)  # 목표 4회면 1번도 아직
    assert needs_reminder(
        {1: 1}, [(1, monday - timedelta(days=1))], monday + timedelta(days=6)
    )  # 지난주 체크는 이번 주 횟수가 아님


class TestReminderFailures(TestCase):
    async def test_one_user_error_does_not_stop_others_and_zero_sent_releases_key(self) -> None:
        broken = await make_user("rem-broken@example.com")
        await join_challenge(broken)
        unreachable = await make_user("rem-unreachable@example.com")
        await join_challenge(unreachable)
        ok = await make_user("rem-ok@example.com")
        await join_challenge(ok)

        async def fake_send(user_id: int, *args: object) -> int:
            if user_id == broken.id:
                raise RuntimeError("db down")
            return 0 if user_id == unreachable.id else 1

        redis = FakeRedis()
        with patch("ai_worker.tasks.reminder_runner.send_push", side_effect=fake_send):
            sent = await send_due_reminders(redis, AT_19)

        assert sent == 1  # broken에서 멈추지 않고 ok까지 감
        assert f"reminder:sent:{ok.id}:2026-12-18" in redis.keys
        assert f"reminder:sent:{unreachable.id}:2026-12-18" not in redis.keys  # 한 기기도 못 받았으면 풂
