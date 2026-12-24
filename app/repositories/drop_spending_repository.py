"""물방울 쓰기 저장소 (api.md 8-16 "쓰기 API가 지킬 것"). 잔액 읽기는 DropTransactionRepository.balance_of."""

from tortoise import BaseDBAsyncClient

from app.models.drop_transactions import DropSource, DropTransaction


class DropSpendingRepository:
    async def amount_of(self, user_id: int, idempotency_key: str, using_db: BaseDBAsyncClient) -> int | None:
        """이미 처리한 요청이면 그때 바뀐 개수(음수), 처음이면 None."""
        row = await DropTransaction.filter(user_id=user_id, idempotency_key=idempotency_key).using_db(using_db).first()
        return row.amount if row else None

    async def add(
        self, user_id: int, source: DropSource, amount: int, idempotency_key: str, using_db: BaseDBAsyncClient
    ) -> None:
        await DropTransaction.create(
            user_id=user_id, source=source, amount=amount, idempotency_key=idempotency_key, using_db=using_db
        )
