"""물방울 원장 읽기·쓰기 (api.md 8-15, erd.md "물방울 원장 결정").

원장에 쓰는 쪽은 같은 트랜잭션에서 그 사용자의 users 행을 먼저 잠금 (api.md 8-15 "잠금 규칙").
막 만든 users 행에 넣는 가입 보상만 잠그지 않음.
"""

from app.models.drop_transactions import DropSource, DropTransaction


class DropTransactionRepository:
    def __init__(self) -> None:
        self._model = DropTransaction

    async def add(self, *, user_id: int, source: DropSource, amount: int, idempotency_key: str) -> DropTransaction:
        """챌린지 칸이 없는 행 하나 (가입 보상, 쓰기). 같은 키가 이미 있으면 IntegrityError (유니크)."""
        return await self._model.create(user_id=user_id, source=source, amount=amount, idempotency_key=idempotency_key)
