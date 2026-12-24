"""물방울 정산 동시성 (api.md 8-16 "잠금 규칙"). 실제 MySQL 트랜잭션끼리 겹치게 해서 확인 (`TruncationTestCase`).

`TestCase`는 한 연결의 SAVEPOINT라 행 잠금이 안 걸려서 쓰지 않음. 순서는 고정 sleep이 아니라 이벤트·잠금 대기 확인으로 맞춤.
- 정산 둘 : 둘 다 같은 입력을 다 읽은 뒤에 넣게 막아 둠 → 같은 배분 + 원장 유니크만으로 하루 5개, 같은 체크 한 번
- 계정 삭제 : users 행 FOR UPDATE ↔ 정산 FOR SHARE로 순서가 정해져 지운 계정에 행이 생기지 않음
- 자정 직전 취소 : 00:00~00:10 여유 동안은 그 날짜를 정산하지 않아, 늦게 끝난 취소의 체크에 주지 않음
"""

import asyncio
from collections.abc import Callable, Coroutine
from datetime import date, datetime, timedelta
from typing import Any
from unittest.mock import patch

from tortoise.contrib.test import TruncationTestCase
from tortoise.transactions import in_transaction

from app.models.challenge_checks import ChallengeCheck, RewardMode
from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.challenges import Challenge, ChallengeStatus
from app.models.users import User
from app.repositories.challenge_repository import ChallengeRepository
from app.repositories.drop_transaction_repository import DropTransactionRepository
from app.services.account_deletion import erase_rows
from app.services.challenges import ChallengeService
from app.services.drop_settlement import backfill_signup_bonus, settle_challenge_rewards
from app.services.health_log_rules import KST
from app.tests.challenge_apis.race_helpers import TIMEOUT_SECONDS, Gate, outcome, race
from app.tests.clock_helpers import FakeClock
from app.tests.drop_settlement.helpers import (
    DAY,
    SETTLE_AT,
    add_check,
    challenge_rows,
    challenge_total,
    make_challenge,
    make_user,
)


def erase_holding(user_id: int, gate: Gate | None = None) -> Callable[[], Coroutine[Any, Any, None]]:
    """계정 삭제 처리(14-6 _erase_account)처럼 users 행을 FOR UPDATE로 잡고 기록을 지우고 커밋.

    gate를 주면 잠금을 쥔 채 gate가 열릴 때까지 멈춤.
    """

    async def run() -> None:
        async with in_transaction() as conn:
            await User.filter(id=user_id).using_db(conn).select_for_update().get()
            if gate is not None:
                gate.entered.set()
                await gate.release.wait()
            await erase_rows(user_id, datetime.now(KST), conn)

    return run


class TestConcurrentSettlement(TruncationTestCase):
    async def test_two_settlements_reading_same_input_keep_cap_and_no_duplicates(self) -> None:
        """두 워커가 같은 사용자의 같은 입력을 둘 다 읽은 뒤에 넣어도 행은 체크마다 하나, 날짜별 합 5."""
        user = await make_user("race-settle@example.com")
        challenges = [await make_challenge(user, f"가짜 챌린지 {i}") for i in range(4)]
        for day in (DAY, DAY + timedelta(days=1)):
            for challenge in challenges:  # 하루 2 × 4 = 8 → 2, 2, 1, 0
                await add_check(user, challenge, checked_on=day, mode=RewardMode.PAIR)

        barrier = asyncio.Barrier(2)
        original = DropTransactionRepository.challenge_granted_by_date
        passed: list[int] = []

        async def read_then_wait(repo: DropTransactionRepository, *args: Any, **kwargs: Any) -> dict[date, int]:
            granted = await original(repo, *args, **kwargs)
            # 두 정산이 모두 체크와 이미 받은 합을 읽을 때까지 넣지 않음 (같은 스냅샷 입력)
            await asyncio.wait_for(barrier.wait(), TIMEOUT_SECONDS)
            passed.append(1)
            return granted

        with patch.object(DropTransactionRepository, "challenge_granted_by_date", read_then_wait):
            counts = await asyncio.gather(
                settle_challenge_rewards(SETTLE_AT + timedelta(days=1)),
                settle_challenge_rewards(SETTLE_AT + timedelta(days=1)),
            )

        assert len(passed) == 2  # 둘 다 정말 같은 입력을 읽고 겹쳐서 넣음
        rows = await challenge_rows(user)
        assert len(rows) == 8
        assert sum(counts) == 8  # 한쪽이 넣은 행은 다른 쪽에서 유니크에 걸려 아무것도 안 바뀜
        assert len({r.idempotency_key for r in rows}) == 8
        assert await challenge_total(user, DAY) == 5
        assert await challenge_total(user, DAY + timedelta(days=1)) == 5
        assert sorted(r.amount for r in rows if r.reward_date == DAY) == [0, 1, 2, 2]


class TestSettlementAndAccountDeletion(TruncationTestCase):
    async def test_settlement_waits_for_deletion_and_adds_nothing_to_erased_user(self) -> None:
        """삭제가 users 행을 먼저 잡으면 정산은 FOR SHARE에서 기다리고, 커밋 뒤 비활성을 보고 행을 넣지 않음."""
        user = await make_user("race-delete-first@example.com")
        challenge = await make_challenge(user)
        await add_check(user, challenge)
        gate = Gate()

        results = await race(
            erase_holding(user.id, gate)(), gate, lambda: settle_challenge_rewards(SETTLE_AT), "users", "FOR SHARE"
        )

        assert results == [200, 200]
        assert not (await User.get(id=user.id)).is_active
        assert await challenge_rows(user) == []
        # 다음 슬롯에도 지운 계정에는 다시 생기지 않음 (챌린지 보상, 가입 보상 채우기 모두)
        assert await settle_challenge_rewards(SETTLE_AT + timedelta(minutes=10)) == 0
        assert await backfill_signup_bonus(SETTLE_AT + timedelta(minutes=10)) == 0

    async def test_deletion_waits_for_running_settlement(self) -> None:
        """정산이 users 행을 공유 잠금으로 잡은 동안 삭제(FOR UPDATE)는 기다렸다가 정산 커밋 뒤에 진행."""
        user = await make_user("race-settle-first@example.com")
        challenge = await make_challenge(user)
        await add_check(user, challenge)
        gate = Gate()
        settled: list[int] = []

        async def settle() -> None:
            settled.append(await settle_challenge_rewards(SETTLE_AT))

        hold_after_lock = gate.hold(DropTransactionRepository.list_unsettled_checks)
        with patch.object(DropTransactionRepository, "list_unsettled_checks", hold_after_lock):
            results = await race(settle(), gate, erase_holding(user.id), "users", "FOR UPDATE")

        assert results == [200, 200]
        assert settled == [1]  # 정산이 먼저 커밋
        assert not (await User.get(id=user.id)).is_active  # 삭제는 그 뒤에 끝남
        assert await settle_challenge_rewards(SETTLE_AT + timedelta(minutes=10)) == 0


class TestMidnightCancelRace(TruncationTestCase):
    async def test_cancel_started_before_midnight_is_never_rewarded(self) -> None:
        """D+1 23:59:59에 시작한 D 체크 취소가 잠금 안에서 늦게 끝나도, 그 날짜는 00:10 전엔 정산하지 않아 주지 않음."""
        user = await make_user("race-midnight@example.com")
        challenge = await Challenge.create(
            created_by=user,
            title="가짜 걷기",
            times_per_week=3,
            starts_on=date(2026, 12, 1),
            status=ChallengeStatus.ACTIVE,
        )
        await ChallengeParticipant.create(
            challenge=challenge, user=user, status=ParticipantStatus.JOINED, joined_at=datetime(2026, 12, 1, tzinfo=KST)
        )
        await add_check(user, challenge, checked_on=DAY)
        midnight = datetime.combine(DAY + timedelta(days=2), datetime.min.time(), tzinfo=KST)

        deleted = asyncio.Event()
        release = asyncio.Event()
        original_delete = ChallengeRepository.delete_check

        async def delete_then_hold(repo: ChallengeRepository, *args: Any, **kwargs: Any) -> int:
            count = await original_delete(repo, *args, **kwargs)
            deleted.set()  # 체크 행은 지웠지만 아직 커밋 전 (챌린지 행 잠금을 쥐고 있음)
            await release.wait()
            return count

        clock = FakeClock(midnight - timedelta(seconds=1))
        with (
            patch("app.services.challenges.datetime", clock.datetime_class()),
            patch.object(ChallengeRepository, "delete_check", delete_then_hold),
        ):
            cancel = asyncio.create_task(outcome(ChallengeService().uncheck(user, challenge.id, DAY)))
            try:
                await asyncio.wait_for(deleted.wait(), TIMEOUT_SECONDS)
                # 취소가 아직 안 끝난 00:00:30 슬롯 : 여유 10분 안이라 D는 정산 대상이 아님 → 기다리지 않고 0
                assert (
                    await asyncio.wait_for(settle_challenge_rewards(midnight + timedelta(seconds=30)), TIMEOUT_SECONDS)
                    == 0
                )
            finally:
                release.set()
            assert await asyncio.wait_for(cancel, TIMEOUT_SECONDS) == 200

        # 00:10 첫 정산 때는 취소가 커밋돼 체크가 없음
        assert await settle_challenge_rewards(midnight + timedelta(minutes=10)) == 0
        assert not await ChallengeCheck.filter(user_id=user.id, checked_on=DAY).exists()
        assert await challenge_rows(user) == []
