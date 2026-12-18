"""웹 푸시 발송 (api.md 12장 공통 원칙, 12-5)과 챌린지 알림 (12-0)."""

from datetime import date, datetime, time, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from pydantic import SecretStr
from pywebpush import WebPushException  # type: ignore[import-untyped]
from tortoise.contrib.test import TestCase

from app.core import config
from app.dtos.push_subscriptions import is_push_endpoint
from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.push_subscriptions import PushSubscription
from app.models.users import Gender, User
from app.services.challenge_notifications import notify_after_check, partner_title
from app.services.push import as_time, is_quiet, send_push
from app.tests.challenge_apis.test_challenge_invite_api import body, login, make_pair, make_user, new_client

KEYS = {
    "VAPID_PUBLIC_KEY": "fake-public",
    "VAPID_PRIVATE_KEY": SecretStr("fake-private"),
    "VAPID_SUBJECT": "mailto:x@example.com",
}


def with_vapid():
    return patch.multiple(config, **KEYS)


async def subscribe(user: User, endpoint: str) -> PushSubscription:
    return await PushSubscription.create(user=user, endpoint=endpoint, p256dh="p", auth="a")


def gone(status_code: int) -> WebPushException:
    return WebPushException("gone", response=MagicMock(status_code=status_code))


def test_is_quiet_wraps_midnight() -> None:
    assert is_quiet(time(23, 0), time(22, 0), time(7, 0))
    assert is_quiet(time(6, 59), time(22, 0), time(7, 0))
    assert not is_quiet(time(7, 0), time(22, 0), time(7, 0))
    assert is_quiet(time(13, 0), time(12, 0), time(14, 0))
    assert not is_quiet(time(13, 0), None, None)
    assert as_time(timedelta(hours=22, minutes=30)) == time(22, 30)  # DB에서 읽은 TIME


class TestSendPush(TestCase):
    async def test_sends_to_every_device_and_deletes_gone(self) -> None:
        user = await User.create(
            email="send@example.com",
            hashed_password="x",
            nickname="민수",
            gender=Gender.MALE,
            birthday=date(1980, 1, 1),
        )
        ok = await subscribe(user, "https://fcm.googleapis.com/fcm/send/ok")
        await subscribe(user, "https://fcm.googleapis.com/fcm/send/gone")
        calls = []

        def fake_webpush(subscription_info, **kwargs):
            calls.append(subscription_info["endpoint"])
            if subscription_info["endpoint"].endswith("gone"):
                raise gone(410)

        with with_vapid(), patch("app.services.push.webpush", side_effect=fake_webpush):
            sent = await send_push(user.id, "제목", "본문", "/home")

        assert sent == 1
        assert sorted(calls) == ["https://fcm.googleapis.com/fcm/send/gone", "https://fcm.googleapis.com/fcm/send/ok"]
        assert not await PushSubscription.filter(endpoint="https://fcm.googleapis.com/fcm/send/gone").exists()
        assert (await PushSubscription.get(id=ok.id)).last_used_at is not None

    async def test_skips_quiet_hours_and_missing_keys(self) -> None:
        user = await User.create(
            email="quiet@example.com",
            hashed_password="x",
            nickname="민수",
            gender=Gender.MALE,
            birthday=date(1980, 1, 1),
            quiet_start=time(0, 0),
            quiet_end=time(23, 59, 59),
        )
        await subscribe(user, "https://fcm.googleapis.com/fcm/send/quiet")
        webpush = MagicMock()
        with with_vapid(), patch("app.services.push.webpush", webpush):
            assert await send_push(user.id, "제목", None, "/home") == 0
        with patch.object(config, "VAPID_PRIVATE_KEY", SecretStr("")), patch("app.services.push.webpush", webpush):
            await User.filter(id=user.id).update(quiet_start=None, quiet_end=None)
            assert await send_push(user.id, "제목", None, "/home") == 0
        webpush.assert_not_called()


class TestChallengeNotifications(TestCase):
    async def test_pair_invite_and_check_notify_partner_without_numbers(self) -> None:
        send = AsyncMock(return_value=1)
        with patch("app.services.challenge_notifications.send_push", send):
            async with new_client() as client:
                me = await login(client, "noti-host@example.com")
                partner = await make_user("noti-partner@example.com")
                await make_pair(me, partner)
                created = await client.post("/api/v1/challenges", json=body("PAIR", [partner.id], times_per_week=1))
                challenge_id = created.json()["id"]
                invite_call = send.await_args_list[-1]
                await ChallengeParticipant.filter(challenge_id=challenge_id, user_id=partner.id).update(
                    status=ParticipantStatus.JOINED
                )
                send.reset_mock()
                first = await client.post(f"/api/v1/challenges/{challenge_id}/checks", json={})
                again = await client.post(f"/api/v1/challenges/{challenge_id}/checks", json={})

        assert created.status_code == 201
        assert invite_call.args[0] == partner.id and "초대" in invite_call.args[1]
        assert first.status_code == 201 and again.status_code == 200
        targets = {call.args[0]: call.args for call in send.await_args_list}
        assert set(targets) == {me.id, partner.id}  # 본인 목표 달성(1회 목표) + 짝꿍 체크, 두 번째 누름은 안 보냄
        assert send.await_count == 2
        partner_title, partner_body = targets[partner.id][1], targets[partner.id][2]
        assert not any(ch.isdigit() for ch in partner_title + (partner_body or ""))  # 짝꿍 알림엔 수치 없음


def test_is_push_endpoint_allows_only_browser_push_services() -> None:
    for ok in (
        "https://fcm.googleapis.com/fcm/send/abc",
        "https://updates.push.services.mozilla.com/wpush/v2/abc",
        "https://web.push.apple.com/abc",
        "https://wns2-sg2p.notify.windows.com/w/?token=abc",
    ):
        assert is_push_endpoint(ok), ok
    for bad in (
        "http://fcm.googleapis.com/fcm/send/abc",  # https 아님
        "https://evil.example/fcm.googleapis.com",
        "https://fcm.googleapis.com.evil.example/x",  # 도메인 뒤에 붙임
        "https://notfcm.googleapis.com/x",  # 하위 도메인이 아님
        "https://fcm.googleapis.com:8443/x",
        "https://user@fcm.googleapis.com/x",
        "https://fcm.googleapis.com:abc/x",
    ):
        assert not is_push_endpoint(bad), bad


def test_partner_title_says_yesterday_for_backfilled_check() -> None:
    today = date(2026, 12, 18)
    assert partner_title("민수", today, today) == "민수님이 오늘 챌린지를 완료했어요"
    assert partner_title("민수", today - timedelta(days=1), today) == "민수님이 어제 챌린지를 완료했어요"


class TestSendPushFailures(TestCase):
    async def test_cleanup_error_keeps_count_and_next_device(self) -> None:
        user = await User.create(
            email="cleanup@example.com",
            hashed_password="x",
            nickname="민수",
            gender=Gender.MALE,
            birthday=date(1980, 1, 1),
        )
        await subscribe(user, "https://fcm.googleapis.com/fcm/send/one")
        await subscribe(user, "https://fcm.googleapis.com/fcm/send/two")
        await subscribe(user, "https://evil.example/old-row")  # 검사 전에 저장된 행 : 안 보내고 지움
        webpush = MagicMock()
        with (
            with_vapid(),
            patch("app.services.push.webpush", webpush),
            patch(
                "app.repositories.push_subscription_repository.PushSubscriptionRepository.touch",
                side_effect=RuntimeError,
            ),
        ):
            sent = await send_push(user.id, "제목", None, "/home")

        assert sent == 2
        assert webpush.call_count == 2
        assert not await PushSubscription.filter(endpoint="https://evil.example/old-row").exists()

    async def test_lookup_error_returns_zero(self) -> None:
        with with_vapid(), patch("app.repositories.user_repository.UserRepository.get_user", side_effect=RuntimeError):
            assert await send_push(1, "제목", None, "/home") == 0


class TestCheckNotificationDay(TestCase):
    async def test_last_week_check_does_not_send_this_week_goal(self) -> None:
        challenge = MagicMock(title="걷기", pair_id=None)
        send = AsyncMock(return_value=1)
        monday = date(2026, 12, 21)
        with (
            patch("app.services.challenge_notifications.send_push", send),
            patch(
                "app.services.challenge_notifications.ChallengeRepository.get_challenge",
                AsyncMock(return_value=challenge),
            ),
            patch("app.services.challenge_notifications.datetime") as clock,
        ):
            clock.now.return_value = datetime(2026, 12, 21, 9, 0)
            await notify_after_check(1, "민수", 7, monday - timedelta(days=1), {"checked": 3, "target": 3}, True)
            assert send.await_count == 0  # 일요일 몫 = 지난주 횟수
            await notify_after_check(1, "민수", 7, monday, {"checked": 3, "target": 3}, True)
            assert send.await_count == 1
