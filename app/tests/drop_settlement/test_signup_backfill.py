"""빠진 가입 보상 채우기 (api.md 8-15 "가입 보상", 워커 정산 슬롯마다).

배포 중 옛 앱으로 가입해 가입 보상도 26번 마이그레이션도 놓친 활성 계정에 SIGNUP 10개를 같은 키로 한 번 넣음.
"""

import asyncio
from datetime import datetime
from unittest.mock import AsyncMock, patch

from tortoise.contrib.test import TestCase, TruncationTestCase
from tortoise.transactions import in_transaction

from app.models.drop_transactions import DropSource, DropTransaction
from app.models.users import User
from app.repositories.drop_transaction_repository import DropTransactionRepository
from app.services.account_deletion import erase_rows
from app.services.drop_settlement import backfill_signup_bonus
from app.services.health_log_rules import KST
from app.tests.challenge_apis.race_helpers import Gate, race
from app.tests.drop_settlement.helpers import (
    SETTLE_AT,
    add_check,
    challenge_total,
    make_challenge,
    make_user,
    signup_rows,
)


class TestSignupBackfill(TestCase):
    async def test_active_user_without_signup_row_gets_ten(self) -> None:
        user = await make_user("fill-gap@example.com")

        assert await backfill_signup_bonus(SETTLE_AT) == 1

        rows = await signup_rows(user)
        assert [(r.amount, r.idempotency_key, r.challenge_id, r.reward_date) for r in rows] == [
            (10, "signup", None, None)
        ]
        # created_at은 KST 시각 그대로 (앱 저장 방식과 같음)
        assert rows[0].created_at.replace(tzinfo=None) == SETTLE_AT.replace(tzinfo=None)

    async def test_user_with_signup_row_is_untouched_and_rerun_adds_nothing(self) -> None:
        user = await make_user("fill-has@example.com")
        await DropTransaction.create(user=user, source=DropSource.SIGNUP, amount=10, idempotency_key="signup")
        missing = await make_user("fill-missing@example.com")

        assert await backfill_signup_bonus(SETTLE_AT) == 1
        assert await backfill_signup_bonus(SETTLE_AT) == 0

        assert len(await signup_rows(user)) == 1
        assert len(await signup_rows(missing)) == 1

    async def test_spent_balance_does_not_trigger_refill(self) -> None:
        """잔액이 0이 돼도 signup 행이 있으면 다시 주지 않음 (잔액이 아니라 키로 판단)."""
        user = await make_user("fill-spent@example.com")
        await DropTransaction.create(user=user, source=DropSource.SIGNUP, amount=10, idempotency_key="signup")
        await DropTransaction.create(user=user, source=DropSource.GAME, amount=-10, idempotency_key="game:fake-1")

        assert await backfill_signup_bonus(SETTLE_AT) == 0

    async def test_inactive_user_is_skipped(self) -> None:
        user = await make_user("fill-deleted@example.com", is_active=False)

        assert await backfill_signup_bonus(SETTLE_AT) == 0

        assert await signup_rows(user) == []

    async def test_stale_candidate_does_not_make_second_row(self) -> None:
        """후보를 읽은 뒤 다른 워커·가입이 먼저 넣어도 유니크 (user_id, idempotency_key)로 한 행 그대로."""
        user = await make_user("fill-stale@example.com")
        await DropTransaction.create(user=user, source=DropSource.SIGNUP, amount=10, idempotency_key="signup")
        stale = AsyncMock(return_value=[user.id])

        with patch.object(DropTransactionRepository, "list_missing_signup_user_ids", stale):
            assert await backfill_signup_bonus(SETTLE_AT) == 0

        assert len(await signup_rows(user)) == 1

    async def test_signup_bonus_is_not_counted_in_daily_challenge_cap(self) -> None:
        """같은 날 SIGNUP 10이 있어도 챌린지 한도는 챌린지 보상만 셈."""
        user = await make_user("fill-cap@example.com")
        challenge = await make_challenge(user)
        await add_check(user, challenge)

        await backfill_signup_bonus(SETTLE_AT)

        assert len(await signup_rows(user)) == 1
        assert await challenge_total(user, SETTLE_AT.date()) == 0


class TestSignupBackfillRace(TruncationTestCase):
    async def test_backfill_waits_for_account_deletion_and_skips_erased_user(self) -> None:
        """삭제 처리가 users 행을 잠근 동안 채우기는 FOR SHARE에서 기다리고, 커밋 뒤 비활성을 보고 넣지 않음."""
        user = await make_user("fill-race-delete@example.com")
        gate = Gate()

        async def erase_holding() -> None:
            async with in_transaction() as conn:
                await User.filter(id=user.id).using_db(conn).select_for_update().get()
                gate.entered.set()
                await gate.release.wait()
                await erase_rows(user.id, datetime.now(KST), conn)

        results = await race(erase_holding(), gate, lambda: backfill_signup_bonus(SETTLE_AT), "users", "FOR SHARE")

        assert results == [200, 200]
        assert await signup_rows(user) == []
        assert not (await User.get(id=user.id)).is_active

    async def test_two_backfills_at_once_make_one_row(self) -> None:
        """워커 둘이 같은 슬롯에 동시에 돌아도 한 사람에 한 행."""
        users = [await make_user(f"fill-race-{i}@example.com") for i in range(3)]

        counts = await asyncio.gather(backfill_signup_bonus(SETTLE_AT), backfill_signup_bonus(SETTLE_AT))

        assert sum(counts) == 3
        for user in users:
            assert len(await signup_rows(user)) == 1
