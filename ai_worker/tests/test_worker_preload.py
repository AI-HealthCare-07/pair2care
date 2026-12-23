"""워커가 작업을 받기 전에 anthropic SDK를 미리 불러오는지.

첫 챗봇 질문 때 불러오면 그 시간이 의도 분류 제한 2초에 들어가 하이쿠 대신 규칙으로 갈림 (12/23 반복 시험, 로컬 11초).
"""

import asyncio
import subprocess
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from ai_worker import main as worker

CHECK = """
import sys
from ai_worker.chatbot.llm import preload_sdk
assert "anthropic" not in sys.modules
preload_sdk()
assert "anthropic.resources.messages" in sys.modules
"""


class StopWorkerError(Exception):
    pass


def test_preload_brings_in_messages_module() -> None:
    # client.messages를 처음 쓸 때 불러오는 모듈까지 미리 불러와야 첫 질문이 안 느려짐
    pytest.importorskip("anthropic")  # CI는 app 그룹만 설치해서 SDK가 없음
    subprocess.run([sys.executable, "-c", CHECK], check=True)


def test_worker_preloads_before_taking_tasks() -> None:
    order: list[str] = []

    async def recover(_redis: object) -> None:
        order.append("recover")
        raise StopWorkerError

    with (
        patch.object(worker, "Redis", return_value=MagicMock()),
        patch.object(worker, "ensure_group", AsyncMock()),
        patch.object(worker, "preload_sdk", side_effect=lambda: order.append("preload")),
        patch.object(worker, "recover_own_pending", recover),
        pytest.raises(StopWorkerError),
    ):
        asyncio.run(worker.main())
    assert order == ["preload", "recover"]


def test_worker_starts_when_preload_fails() -> None:
    # SDK를 못 불러와도 식단 분류 같은 다른 작업은 받아야 함 (#606 CodeRabbit, 현지)
    recover = AsyncMock(side_effect=StopWorkerError)
    with (
        patch.object(worker, "Redis", return_value=MagicMock()),
        patch.object(worker, "ensure_group", AsyncMock()),
        patch.object(worker, "preload_sdk", side_effect=ImportError),
        patch.object(worker, "recover_own_pending", recover),
        patch.object(worker.logger, "exception") as log,
        pytest.raises(StopWorkerError),
    ):
        asyncio.run(worker.main())
    recover.assert_awaited_once()
    log.assert_called_once()
