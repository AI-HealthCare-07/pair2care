"""8-16 잔액과 이력이 같은 시점인지 (api.md 8-16 "잔액과 이력은 한 시점"). 모든 데이터는 가상 값.

이력을 읽은 뒤 잔액을 읽기 전에 다른 연결이 원장 행(쓰기 음수)을 커밋해도, 한 응답 안의 잔액은 그 응답 이력의
합과 같아야 함 (실제 MySQL 트랜잭션이 필요해서 `TruncationTestCase`, 순서는 이벤트로 맞춤).
"""

import asyncio
from collections.abc import Callable, Coroutine
from typing import Any
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TruncationTestCase

from app.main import app
from app.models.drop_transactions import DropSource, DropTransaction
from app.models.users import User
from app.repositories.drop_transaction_repository import DropTransactionRepository
from app.tests.challenge_apis.race_helpers import TIMEOUT_SECONDS
from app.tests.factories import make_signup_data

URL = "/api/v1/drops"
EMAIL = "drops-consistency@example.com"


class TestDropsConsistency(TruncationTestCase):
    async def test_row_committed_between_reads_is_not_half_visible(self) -> None:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            signup = await client.post("/api/v1/auth/signup", json=make_signup_data(EMAIL))
            headers = {"Authorization": f"Bearer {signup.json()['access_token']}"}
            user = await User.get(email=EMAIL)

            history_read = asyncio.Event()
            spent = asyncio.Event()

            async def spend_in_between() -> None:
                # 요청보다 먼저 만든 작업이라 요청의 트랜잭션 밖(다른 연결)에서 바로 커밋됨
                await history_read.wait()
                await DropTransaction.create(
                    user=user, source=DropSource.GARDEN, amount=-3, idempotency_key="garden:between"
                )
                spent.set()

            original = DropTransactionRepository.list_recent

            def pause_after_history(
                read: Callable[..., Coroutine[Any, Any, list[DropTransaction]]],
            ) -> Callable[..., Coroutine[Any, Any, list[DropTransaction]]]:
                async def wrapped(*args: Any, **kwargs: Any) -> list[DropTransaction]:
                    rows = await read(*args, **kwargs)
                    history_read.set()
                    await asyncio.wait_for(spent.wait(), TIMEOUT_SECONDS)
                    return rows

                return wrapped

            competitor = asyncio.create_task(spend_in_between())
            with patch.object(DropTransactionRepository, "list_recent", pause_after_history(original)):
                response = await client.get(URL, headers=headers)
            await asyncio.wait_for(competitor, TIMEOUT_SECONDS)
            after = await client.get(URL, headers=headers)

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert body["balance"] == sum(item["amount"] for item in body["history"]) == 10
        # 다음 요청에서는 쓴 행까지 함께 보임
        assert after.json()["balance"] == sum(item["amount"] for item in after.json()["history"]) == 7
