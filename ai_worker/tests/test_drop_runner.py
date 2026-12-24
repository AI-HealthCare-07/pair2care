"""AI 워커 물방울 자동 정산 (api.md 8-16). 10분 슬롯마다 빠진 가입 보상 채우기 → 챌린지 보상 정산.

- 워커가 켜지면 첫 바퀴에서 바로 돌아 멈춰 있던 동안 빠진 날짜를 채움 (정산 함수가 확정된 날짜를 모두 찾음)
- 같은 슬롯에서는 다시 돌지 않고, 실패하면 다음 슬롯에 다시 함 (같은 일을 여러 번 해도 결과가 같음)
- 워커가 여러 개여도 원장 키 유니크로 한 번만 들어감 (Redis 슬롯 키 없음, app 정산 동시성 테스트에서 확인)
"""

import asyncio
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from ai_worker import main as worker
from ai_worker.tasks import drop_runner
from shared.tasks import KST

NOW = datetime(2026, 12, 23, 0, 12, tzinfo=KST)
SLOT = datetime(2026, 12, 23, 0, 10, tzinfo=KST)


def run(coro):  # type: ignore[no-untyped-def]
    return asyncio.run(coro)


@pytest.fixture
def jobs():  # type: ignore[no-untyped-def]
    backfill = AsyncMock(return_value=1)
    settle = AsyncMock(return_value=2)
    with (
        patch.object(drop_runner, "_init_db", AsyncMock()),
        patch.object(drop_runner, "backfill_signup_bonus", backfill),
        patch.object(drop_runner, "settle_challenge_rewards", settle),
    ):
        yield backfill, settle


def test_first_call_after_start_runs_both_in_order(jobs) -> None:  # type: ignore[no-untyped-def]
    backfill, settle = jobs
    order: list[tuple[str, datetime]] = []

    async def record_backfill(now: datetime) -> int:
        order.append(("backfill", now))
        return 1

    async def record_settle(now: datetime) -> int:
        order.append(("settle", now))
        return 2

    backfill.side_effect = record_backfill
    settle.side_effect = record_settle

    assert run(drop_runner.run_if_new_slot(NOW, None)) == SLOT

    assert order == [("backfill", NOW), ("settle", NOW)]


def test_same_slot_does_not_run_again_and_next_slot_does(jobs) -> None:  # type: ignore[no-untyped-def]
    backfill, settle = jobs

    slot = run(drop_runner.run_if_new_slot(NOW, None))
    assert run(drop_runner.run_if_new_slot(NOW + timedelta(minutes=5), slot)) == slot
    assert settle.await_count == 1

    run(drop_runner.run_if_new_slot(NOW + timedelta(minutes=10), slot))
    assert (backfill.await_count, settle.await_count) == (2, 2)


def test_backfill_failure_does_not_stop_settlement_and_retries_next_slot(jobs) -> None:  # type: ignore[no-untyped-def]
    backfill, settle = jobs
    backfill.side_effect = [RuntimeError("가짜 DB 오류"), 0]

    slot = run(drop_runner.run_if_new_slot(NOW, None))
    assert settle.await_count == 1

    run(drop_runner.run_if_new_slot(NOW + timedelta(minutes=10), slot))
    assert backfill.await_count == 2


def test_settlement_failure_is_logged_and_retried_next_slot(jobs) -> None:  # type: ignore[no-untyped-def]
    _, settle = jobs
    settle.side_effect = [RuntimeError("가짜 DB 오류"), 3]

    slot = run(drop_runner.run_if_new_slot(NOW, None))  # 예외가 워커 루프로 올라가지 않음
    assert slot == SLOT

    run(drop_runner.run_if_new_slot(NOW + timedelta(minutes=10), slot))
    assert settle.await_count == 2


def test_db_init_failure_is_caught(jobs) -> None:  # type: ignore[no-untyped-def]
    backfill, settle = jobs
    with patch.object(drop_runner, "_init_db", AsyncMock(side_effect=RuntimeError("가짜 연결 실패"))):
        assert run(drop_runner.run_if_new_slot(NOW, None)) == SLOT
    assert (backfill.await_count, settle.await_count) == (0, 0)


class StopLoopError(Exception):
    pass


class FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):  # type: ignore[no-untyped-def,override]
        return NOW


def test_worker_main_loop_runs_drop_settlement_on_start_once_per_slot() -> None:
    redis = MagicMock()
    redis.xreadgroup = AsyncMock(side_effect=[[], [], StopLoopError()])  # 같은 슬롯에서 세 바퀴
    run_drops = AsyncMock(return_value=None)
    with (
        patch.object(worker, "Redis", return_value=redis),
        patch.object(worker, "ensure_group", AsyncMock()),
        patch.object(worker, "preload_sdk"),
        patch.object(worker, "recover_own_pending", AsyncMock()),
        patch.object(worker, "datetime", FixedDatetime),
        patch("ai_worker.tasks.chatbot_runner.purge_old_messages", AsyncMock(return_value=0)),
        patch("ai_worker.tasks.reminder_runner.send_due_reminders", AsyncMock(return_value=0)),
        patch.object(drop_runner, "run_drop_settlement", run_drops),
        pytest.raises(StopLoopError),
    ):
        asyncio.run(worker.main())
    run_drops.assert_awaited_once_with(NOW)
