"""챌린지가 지워진 뒤 물방울 지급 이력과 잔액 보존 (api.md 8-16, erd.md "물방울 원장 결정", 12/23 지희 결정).

drop_transactions.challenge_id는 ON DELETE SET NULL : 이미 준 행은 남고 challenge_id만 null. 체크 행은 CASCADE로 같이
지워지고 원장 키(challenge:{id}:{날짜})가 남아 있어 다시 정산해도 새 행이 생기지 않음.
"""

from datetime import timedelta

from tortoise.contrib.test import TestCase

from app.models.challenge_checks import RewardMode
from app.models.drop_transactions import DropTransaction
from app.repositories.drop_transaction_repository import DropTransactionRepository
from app.services.drop_settlement import settle_challenge_rewards
from app.tests.drop_settlement.helpers import DAY, SETTLE_AT, add_check, challenge_total, make_challenge, make_user


class TestChallengeDeleteKeepsDrops(TestCase):
    async def test_rows_and_balance_survive_and_resettle_adds_nothing(self) -> None:
        user = await make_user("del-challenge@example.com")
        deleted = await make_challenge(user, "가짜 지울 챌린지")
        kept = await make_challenge(user, "가짜 남길 챌린지")
        await add_check(user, deleted, mode=RewardMode.PAIR)
        await add_check(user, kept, mode=RewardMode.SOLO)
        await add_check(user, deleted, checked_on=DAY + timedelta(days=1), mode=RewardMode.PAIR)
        assert await settle_challenge_rewards(SETTLE_AT) == 2
        repo = DropTransactionRepository()
        assert await repo.balance_of(user.id) == 3

        await deleted.delete()

        rows = await DropTransaction.filter(user_id=user.id).order_by("id")
        assert [(r.challenge_id, r.amount, r.reward_date) for r in rows] == [(None, 2, DAY), (kept.id, 1, DAY)]
        assert rows[0].idempotency_key == f"challenge:{deleted.id}:2026-12-21"
        assert await repo.balance_of(user.id) == 3
        assert await challenge_total(user, DAY) == 3  # 하루 한도 계산에도 그대로 들어감
        # 다음 날 확정 슬롯 : 지운 챌린지의 D+1 체크는 같이 지워져 줄 대상이 없음, 앞날도 다시 안 줌
        assert await settle_challenge_rewards(SETTLE_AT + timedelta(days=1)) == 0
        assert await DropTransaction.filter(user_id=user.id).count() == 2
