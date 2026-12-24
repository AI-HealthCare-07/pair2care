"""물방울 쓰기 저장소 (api.md 8-16 "쓰기 API가 지킬 것"). 잔액 읽기는 DropTransactionRepository.balance_of."""

from uuid import UUID

from tortoise import BaseDBAsyncClient

from app.models.drop_transactions import DropSource, DropTransaction


class DropSpendingRepository:
    async def key_of(self, user_id: int, request_id: UUID, using_db: BaseDBAsyncClient) -> str | None:
        """이 요청 id로 이미 쓴 적이 있으면 그 키 (무엇에 썼는지 들어 있음), 처음이면 None."""
        rows = DropTransaction.filter(user_id=user_id, idempotency_key__endswith=f":{request_id}").using_db(using_db)
        row = await rows.first()
        return row.idempotency_key if row else None

    async def add(
        self, user_id: int, source: DropSource, amount: int, idempotency_key: str, using_db: BaseDBAsyncClient
    ) -> None:
        await DropTransaction.create(
            user_id=user_id, source=source, amount=amount, idempotency_key=idempotency_key, using_db=using_db
        )
