"""정원과 미니게임에서 물방울 쓰기 (api.md 8-14, 8-16 "쓰기 API가 지킬 것", 8-18)."""

from collections.abc import Awaitable, Callable
from typing import Final
from uuid import UUID

from fastapi import HTTPException, status
from tortoise import BaseDBAsyncClient
from tortoise.exceptions import OperationalError
from tortoise.transactions import in_transaction

from app.models.drop_transactions import DropSource
from app.repositories.drop_spending_repository import DropSpendingRepository
from app.repositories.drop_transaction_repository import DropTransactionRepository
from app.services.active_user import lock_active_user

NOT_ENOUGH_DETAIL: Final = "물방울이 모자라요."
KEY_REUSED_DETAIL: Final = "다른 요청에 쓴 번호예요. 다시 눌러 주세요."


async def run_locked[Result](user_id: int, work: Callable[[BaseDBAsyncClient], Awaitable[Result]]) -> Result:
    """users 행을 잠근 트랜잭션에서 work를 돌림. 잠그기 전에 원장을 읽으면 옛 잔액이 보여서 꼭 먼저 잠금.

    교착(1213)이나 같은 키 유니크 오류(1062)는 모두 되돌려진 뒤라 한 번만 다시 돌림 (같은 키면 두 번째에 "이미 처리함"으로 끝남).
    """

    async def run() -> Result:
        async with in_transaction() as conn:
            await lock_active_user(user_id, conn)
            return await work(conn)

    try:
        return await run()
    except OperationalError:  # IntegrityError 포함
        return await run()


class DropSpending:
    """run_locked 안에서만 부름."""

    def __init__(
        self, user_id: int, source: DropSource, use: str, cost: int, request_id: UUID, conn: BaseDBAsyncClient
    ) -> None:
        """use : 무엇에 쓰는지. 값이 같은 다른 일(물 주기, 1개짜리 펫, 하트)을 키로 구분함."""
        self._user_id = user_id
        self._source = source
        self._cost = cost
        self._request_id = request_id
        self._key = f"{source.value.lower()}:{use}:{request_id}"
        self._conn = conn
        self._spending = DropSpendingRepository()
        self._ledger = DropTransactionRepository()

    async def is_done(self) -> bool:
        """같은 요청을 이미 처리했는지. 잔액이나 나무 상태보다 먼저 봐야, 응답을 못 받고 다시 보낸 요청이 거절되지 않음."""
        used_key = await self._spending.key_of(self._user_id, self._request_id, self._conn)
        if used_key not in (None, self._key):
            raise HTTPException(status.HTTP_409_CONFLICT, KEY_REUSED_DETAIL)
        return used_key is not None

    async def pay(self) -> None:
        if await self.balance() < self._cost:
            raise HTTPException(status.HTTP_409_CONFLICT, NOT_ENOUGH_DETAIL)
        await self._spending.add(self._user_id, self._source, -self._cost, self._key, self._conn)

    async def balance(self) -> int:
        return await self._ledger.balance_of(self._user_id, self._conn)
