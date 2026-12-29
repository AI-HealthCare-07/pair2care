"""체크 취소·다시 체크와 물방울 정산 (api.md 8-10, 8-16 "챌린지 보상 지급 규칙").

체크·취소는 어제 날짜까지 바뀌므로 완료 날짜의 다다음 날 00:10 뒤 최종 상태 한 번만 정산함.
유형(reward_mode)은 체크 행을 새로 만들 때 정해져서, 취소 뒤 다시 체크하면 그때 기준으로 다시 정해짐.
"""

from datetime import date, datetime, timedelta
from typing import Any
from unittest.mock import patch

from fastapi import HTTPException
from tortoise.contrib.test import TestCase

from app.models.challenge_checks import RewardMode
from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.challenges import Challenge, ChallengeStatus
from app.models.users import User
from app.services.challenges import ChallengeService
from app.services.drop_settlement import settle_challenge_rewards
from app.services.health_log_rules import KST
from app.tests.clock_helpers import FakeClock
from app.tests.drop_settlement.helpers import DAY, SETTLE_AT, challenge_rows, make_user

MORNING = datetime.combine(DAY, datetime.min.time(), tzinfo=KST) + timedelta(hours=9)  # D 09:00
NEXT_MORNING = MORNING + timedelta(days=1)  # D+1 09:00 (D는 "어제"라 아직 고칠 수 있음)


async def make_active_challenge(host: User, others: list[tuple[User, ParticipantStatus]] | None = None) -> Challenge:
    joined_at = datetime(2026, 12, 1, tzinfo=KST)
    challenge = await Challenge.create(
        created_by=host, title="가짜 걷기", times_per_week=3, starts_on=date(2026, 12, 1), status=ChallengeStatus.ACTIVE
    )
    await ChallengeParticipant.create(
        challenge=challenge, user=host, status=ParticipantStatus.JOINED, joined_at=joined_at
    )
    for user, status in others or []:
        await ChallengeParticipant.create(
            challenge=challenge,
            user=user,
            status=status,
            joined_at=joined_at if status == ParticipantStatus.JOINED else None,
        )
    return challenge


async def at(now: datetime, action: Any) -> Any:
    """서비스의 지금 시각을 now로 고정하고 부름."""
    with patch("app.services.challenges.datetime", FakeClock(now).datetime_class()):
        return await action()


class TestUncheckRecheckSettlement(TestCase):
    async def test_check_then_cancel_same_day_gets_nothing(self) -> None:
        user = await make_user("re-cancel@example.com")
        challenge = await make_active_challenge(user)
        service = ChallengeService()
        await at(MORNING, lambda: service.check(user, challenge.id, DAY))
        await at(MORNING, lambda: service.uncheck(user, challenge.id, DAY))

        assert await settle_challenge_rewards(SETTLE_AT) == 0
        assert await challenge_rows(user) == []

    async def test_cancel_next_day_then_recheck_is_rewarded_once(self) -> None:
        """D에 체크 → D+1에 취소 → D+1에 D를 다시 체크 : 최종 상태(체크 있음) 한 번만 1개."""
        user = await make_user("re-recheck@example.com")
        challenge = await make_active_challenge(user)
        service = ChallengeService()
        await at(MORNING, lambda: service.check(user, challenge.id, DAY))
        for _ in range(2):  # 여러 번 오가도 결과는 마지막 상태 하나
            await at(NEXT_MORNING, lambda: service.uncheck(user, challenge.id, DAY))
            await at(NEXT_MORNING, lambda: service.check(user, challenge.id, DAY))

        assert await settle_challenge_rewards(SETTLE_AT) == 1
        assert await settle_challenge_rewards(SETTLE_AT + timedelta(days=1)) == 0
        assert [(r.reward_date, r.amount) for r in await challenge_rows(user)] == [(DAY, 1)]

    async def test_recheck_after_partner_joined_uses_new_mode(self) -> None:
        """혼자일 때 체크(SOLO) → 취소 → 짝꿍 수락 뒤 다시 체크(PAIR) : 다시 만든 체크의 유형으로 2개."""
        me = await make_user("re-mode@example.com")
        partner = await make_user("re-mode-partner@example.com")
        challenge = await make_active_challenge(me, [(partner, ParticipantStatus.INVITED)])
        service = ChallengeService()
        await at(MORNING, lambda: service.check(me, challenge.id, DAY))
        await at(NEXT_MORNING, lambda: service.uncheck(me, challenge.id, DAY))
        await ChallengeParticipant.filter(challenge=challenge, user=partner).update(
            status=ParticipantStatus.JOINED, joined_at=NEXT_MORNING
        )
        await at(NEXT_MORNING, lambda: service.check(me, challenge.id, DAY))

        await settle_challenge_rewards(SETTLE_AT)

        rows = await challenge_rows(me)
        assert [(r.reward_mode, r.amount) for r in rows] == [(RewardMode.GROUP, 2)]

    async def test_repeat_check_keeps_first_mode(self) -> None:
        """이미 있는 체크를 다시 눌러도(200) 유형은 처음 그대로 → 정산 금액도 처음 기준."""
        me = await make_user("re-repeat@example.com")
        partner = await make_user("re-repeat-partner@example.com")
        challenge = await make_active_challenge(me, [(partner, ParticipantStatus.INVITED)])
        service = ChallengeService()
        await at(MORNING, lambda: service.check(me, challenge.id, DAY))
        await ChallengeParticipant.filter(challenge=challenge, user=partner).update(
            status=ParticipantStatus.JOINED, joined_at=MORNING
        )
        await at(MORNING, lambda: service.check(me, challenge.id, DAY))

        await settle_challenge_rewards(SETTLE_AT)

        assert [(r.reward_mode, r.amount) for r in await challenge_rows(me)] == [(RewardMode.SOLO, 1)]

    async def test_cannot_cancel_after_settlement(self) -> None:
        """정산하는 D+2에는 D를 취소할 수 없음(400) → 이미 준 물방울을 되돌릴 일이 없음."""
        user = await make_user("re-after@example.com")
        challenge = await make_active_challenge(user)
        service = ChallengeService()
        await at(MORNING, lambda: service.check(user, challenge.id, DAY))
        await settle_challenge_rewards(SETTLE_AT)

        with self.assertRaises(HTTPException) as caught:
            await at(SETTLE_AT, lambda: service.uncheck(user, challenge.id, DAY))

        assert caught.exception.status_code == 400
        assert [r.amount for r in await challenge_rows(user)] == [1]
