"""챌린지 보상 하루 한도 (api.md 8-16, 정할 것 38번 ④).

사용자별 같은 완료 날짜(KST)에 챌린지로 받는 합은 최대 5개. 체크 id 순으로 채우고 남은 만큼만, 다 찼으면 0개 행.
가입 보상과 쓰기(음수)는 한도에 세지 않음 → 물방울을 써도 그날 한도가 다시 생기지 않음.
"""

from datetime import timedelta

from tortoise.contrib.test import TestCase

from app.models.challenge_checks import RewardMode
from app.models.challenges import Challenge
from app.models.drop_transactions import DropSource, DropTransaction
from app.models.users import User
from app.services.drop_settlement import settle_challenge_rewards
from app.tests.drop_settlement.helpers import (
    DAY,
    SETTLE_AT,
    add_check,
    challenge_rows,
    challenge_total,
    make_challenge,
    make_user,
)


async def make_challenges(user: User, count: int) -> list[Challenge]:
    return [await make_challenge(user, f"가짜 챌린지 {i}") for i in range(count)]


class TestDailyCap(TestCase):
    async def test_same_day_fills_in_check_order_with_partial_grant(self) -> None:
        """같은 날 함께하는 챌린지 3개(2, 2, 2) → 체크를 먼저 만든 순서로 2, 2, 1 (챌린지 id 순서가 아님)."""
        user = await make_user("cap-partial@example.com")
        challenges = await make_challenges(user, 3)
        check_order = list(reversed(challenges))  # 체크 id 순서를 챌린지 id 순서와 반대로
        for challenge in check_order:
            await add_check(user, challenge, mode=RewardMode.PAIR)

        assert await settle_challenge_rewards(SETTLE_AT) == 3

        amount_by_challenge = {r.challenge_id: r.amount for r in await challenge_rows(user)}
        assert [amount_by_challenge[c.id] for c in check_order] == [2, 2, 1]
        assert await challenge_total(user, DAY) == 5

    async def test_over_cap_check_gets_zero_row_and_is_not_settled_again(self) -> None:
        """한도가 다 찬 뒤 체크는 amount 0 행. 다시 돌려도 0개 행을 다시 계산하지 않음."""
        user = await make_user("cap-zero@example.com")
        challenges = await make_challenges(user, 6)
        for challenge in challenges:
            await add_check(user, challenge, mode=RewardMode.SOLO)

        assert await settle_challenge_rewards(SETTLE_AT) == 6
        assert await settle_challenge_rewards(SETTLE_AT) == 0
        assert await settle_challenge_rewards(SETTLE_AT + timedelta(days=1)) == 0

        rows = await challenge_rows(user)
        assert [r.amount for r in rows] == [1, 1, 1, 1, 1, 0]
        zero = rows[-1]
        assert (zero.challenge_id, zero.reward_mode, zero.reward_date) == (challenges[-1].id, RewardMode.SOLO, DAY)
        assert zero.idempotency_key == f"challenge:{challenges[-1].id}:2026-12-21"

    async def test_remaining_cap_after_earlier_settlement_is_partial(self) -> None:
        """그날 이미 4개를 받았으면 2개짜리 체크는 1개."""
        user = await make_user("cap-remaining@example.com")
        earlier = await make_challenges(user, 2)
        for challenge in earlier:
            await add_check(user, challenge, mode=RewardMode.PAIR)
        await settle_challenge_rewards(SETTLE_AT)
        assert await challenge_total(user, DAY) == 4
        later = await make_challenge(user, "가짜 늦게 정산된 챌린지")
        await add_check(user, later, mode=RewardMode.PAIR)

        assert await settle_challenge_rewards(SETTLE_AT) == 1

        assert [r.amount for r in await challenge_rows(user)] == [2, 2, 1]
        assert await challenge_total(user, DAY) == 5

    async def test_each_date_has_its_own_cap(self) -> None:
        user = await make_user("cap-days@example.com")
        challenges = await make_challenges(user, 3)
        for day in (DAY, DAY + timedelta(days=1)):
            for challenge in challenges:
                await add_check(user, challenge, checked_on=day, mode=RewardMode.PAIR)

        await settle_challenge_rewards(SETTLE_AT + timedelta(days=1))

        assert await challenge_total(user, DAY) == 5
        assert await challenge_total(user, DAY + timedelta(days=1)) == 5

    async def test_cap_is_per_user(self) -> None:
        me = await make_user("cap-me@example.com")
        partner = await make_user("cap-partner@example.com")
        challenges = await make_challenges(me, 3)
        for challenge in challenges:
            await add_check(me, challenge, mode=RewardMode.PAIR)
            await add_check(partner, challenge, mode=RewardMode.PAIR)

        await settle_challenge_rewards(SETTLE_AT)

        assert await challenge_total(me, DAY) == 5
        assert await challenge_total(partner, DAY) == 5

    async def test_signup_bonus_does_not_use_daily_cap(self) -> None:
        """SIGNUP 10이 있어도 챌린지 5개는 다 받음."""
        user = await make_user("cap-signup@example.com")
        await DropTransaction.create(user=user, source=DropSource.SIGNUP, amount=10, idempotency_key="signup")
        challenges = await make_challenges(user, 5)
        for challenge in challenges:
            await add_check(user, challenge, mode=RewardMode.SOLO)

        await settle_challenge_rewards(SETTLE_AT)

        assert await challenge_total(user, DAY) == 5

    async def test_spending_does_not_restore_daily_cap(self) -> None:
        """정원·게임에서 물방울을 써도(음수 행) 그날 받은 챌린지 보상 합은 그대로 → 한도가 다시 생기지 않음."""
        user = await make_user("cap-spend@example.com")
        challenges = await make_challenges(user, 5)
        for challenge in challenges:
            await add_check(user, challenge, mode=RewardMode.SOLO)
        await settle_challenge_rewards(SETTLE_AT)
        await DropTransaction.create(user=user, source=DropSource.GARDEN, amount=-3, idempotency_key="garden:fake-1")
        await DropTransaction.create(user=user, source=DropSource.GAME, amount=-2, idempotency_key="game:fake-1")
        late = await make_challenge(user, "가짜 늦은 챌린지")
        await add_check(user, late, mode=RewardMode.PAIR)

        assert await settle_challenge_rewards(SETTLE_AT) == 1

        assert [r.amount for r in await challenge_rows(user)] == [1, 1, 1, 1, 1, 0]
        assert await challenge_total(user, DAY) == 5

    async def test_missed_days_are_all_settled_after_downtime(self) -> None:
        """워커가 며칠 멈췄다 켜지면 확정된 날짜를 한꺼번에, 날짜마다 따로 한도를 셈."""
        user = await make_user("cap-downtime@example.com")
        challenges = await make_challenges(user, 3)
        days = [DAY + timedelta(days=i) for i in range(4)]
        for day in days:
            for challenge in challenges:
                await add_check(user, challenge, checked_on=day, mode=RewardMode.PAIR)

        # 12/21~12/24 체크, 12/27 00:10에 처음 다시 켜짐 → 12/25까지 확정 → 4일 모두
        assert await settle_challenge_rewards(SETTLE_AT + timedelta(days=4)) == 12

        for day in days:
            assert await challenge_total(user, day) == 5
        assert await settle_challenge_rewards(SETTLE_AT + timedelta(days=4)) == 0
