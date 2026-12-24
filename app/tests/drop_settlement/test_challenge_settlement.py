"""챌린지 보상 자동 정산 기본 (api.md 8-15 "챌린지 보상 지급 규칙").

완료 날짜의 다다음 날 00:10(KST) 뒤 최종 체크마다 SOLO 1, PAIR·GROUP 2. 같은 체크는 한 번만.
"""

from datetime import timedelta

from tortoise.contrib.test import TestCase

from app.models.challenge_checks import ChallengeCheck, RewardMode
from app.models.drop_transactions import DropSource
from app.services.drop_settlement import settle_challenge_rewards
from app.tests.drop_settlement.helpers import DAY, SETTLE_AT, add_check, challenge_rows, make_challenge, make_user


class TestChallengeSettlement(TestCase):
    async def test_final_check_gets_amount_by_reward_mode(self) -> None:
        user = await make_user("settle-basic@example.com")
        solo = await make_challenge(user, "가짜 물 마시기")
        pair = await make_challenge(user, "가짜 짝꿍 걷기")
        group = await make_challenge(user, "가짜 그룹 스트레칭")
        await add_check(user, solo, mode=RewardMode.SOLO)
        await add_check(user, pair, mode=RewardMode.PAIR)
        await add_check(user, group, mode=RewardMode.GROUP)

        assert await settle_challenge_rewards(SETTLE_AT) == 3

        rows = await challenge_rows(user)
        assert [(r.challenge_id, r.amount, r.reward_mode, r.reward_date) for r in rows] == [
            (solo.id, 1, RewardMode.SOLO, DAY),
            (pair.id, 2, RewardMode.PAIR, DAY),
            (group.id, 2, RewardMode.GROUP, DAY),
        ]
        assert rows[0].source == DropSource.CHALLENGE
        assert rows[0].idempotency_key == f"challenge:{solo.id}:2026-12-21"
        assert rows[0].created_at.replace(tzinfo=None) == SETTLE_AT.replace(tzinfo=None)

    async def test_rerun_does_not_settle_same_check_again(self) -> None:
        user = await make_user("settle-rerun@example.com")
        challenge = await make_challenge(user)
        await add_check(user, challenge)

        assert await settle_challenge_rewards(SETTLE_AT) == 1
        assert await settle_challenge_rewards(SETTLE_AT) == 0
        assert await settle_challenge_rewards(SETTLE_AT + timedelta(days=3)) == 0

        assert len(await challenge_rows(user)) == 1

    async def test_check_not_yet_final_is_not_settled(self) -> None:
        """어제·오늘 체크는 아직 고칠 수 있어 안 줌. 00:10 전(여유 10분)에는 다다음 날이어도 안 줌."""
        user = await make_user("settle-early@example.com")
        challenge = await make_challenge(user)
        await add_check(user, challenge, checked_on=DAY)
        await add_check(user, challenge, checked_on=DAY + timedelta(days=1))

        assert await settle_challenge_rewards(SETTLE_AT - timedelta(minutes=1)) == 0
        assert await settle_challenge_rewards(SETTLE_AT) == 1

        assert [r.reward_date for r in await challenge_rows(user)] == [DAY]

    async def test_check_without_reward_mode_is_not_settled(self) -> None:
        """배포 전에 생긴 체크(유형 없음)는 소급하지 않음."""
        user = await make_user("settle-legacy@example.com")
        challenge = await make_challenge(user)
        await add_check(user, challenge, mode=None)

        assert await settle_challenge_rewards(SETTLE_AT) == 0

    async def test_inactive_user_is_not_settled(self) -> None:
        user = await make_user("settle-deleted@example.com", is_active=False)
        challenge = await make_challenge(user)
        await add_check(user, challenge)

        assert await settle_challenge_rewards(SETTLE_AT) == 0

        assert await challenge_rows(user) == []

    async def test_canceled_check_is_not_settled(self) -> None:
        """확정 전에 취소(체크 행 삭제)한 체크는 줄 대상이 없음."""
        user = await make_user("settle-cancel@example.com")
        challenge = await make_challenge(user)
        check = await add_check(user, challenge)
        await ChallengeCheck.filter(id=check.id).delete()

        assert await settle_challenge_rewards(SETTLE_AT) == 0

    async def test_each_user_is_settled_by_own_check(self) -> None:
        """다른 참여자의 완료 여부와 상관없이 개인별로 줌."""
        me = await make_user("settle-me@example.com")
        partner = await make_user("settle-partner@example.com")
        challenge = await make_challenge(me, "가짜 짝꿍 챌린지")
        await add_check(me, challenge, mode=RewardMode.PAIR)

        assert await settle_challenge_rewards(SETTLE_AT) == 1

        assert [r.amount for r in await challenge_rows(me)] == [2]
        assert await challenge_rows(partner) == []
