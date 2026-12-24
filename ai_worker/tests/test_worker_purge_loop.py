"""워커 main 루프가 30일 지난 대화 지우기를 하루 1번만 부르는지 (api.md 13-3, #447)."""

import asyncio
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from ai_worker import main as worker
from shared.tasks import KST


class StopLoopError(Exception):
    pass


class FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):  # type: ignore[no-untyped-def,override]
        return datetime(2026, 12, 16, 5, 0, tzinfo=KST)


def test_main_loop_purges_once_per_day() -> None:
    redis = MagicMock()
    redis.xreadgroup = AsyncMock(side_effect=[[], StopLoopError()])  # 두 바퀴 돈 뒤 멈춤
    purge = AsyncMock(return_value=0)
    usage_purge = AsyncMock(return_value=0)
    drops = AsyncMock()
    with (
        patch.object(worker, "Redis", return_value=redis),
        patch.object(worker, "ensure_group", AsyncMock()),
        patch.object(worker, "preload_sdk"),  # CI에는 anthropic SDK가 없음
        patch.object(worker, "recover_own_pending", AsyncMock()),
        patch.object(worker, "datetime", FixedDatetime),
        patch("ai_worker.tasks.chatbot_runner.purge_old_messages", purge),
        patch("app.services.usage.purge_old_usage", usage_purge),
        patch(
            "ai_worker.tasks.reminder_runner.send_due_reminders", AsyncMock(return_value=0)
        ),  # 리마인더는 따로 테스트
        patch(
            "ai_worker.tasks.drop_runner.run_drop_settlement", drops
        ),  # 물방울 정산은 따로 테스트, 실제 DB에 지급하지 않게
        pytest.raises(StopLoopError),
    ):
        asyncio.run(worker.main())
    purge.assert_awaited_once()
    usage_purge.assert_awaited_once()
    drops.assert_awaited_once()  # 두 바퀴가 같은 10분 슬롯이라 한 번만
