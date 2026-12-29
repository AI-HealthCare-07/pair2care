"""8-16 물방울 잔액과 이력 (api.md 8-16, REQ-CHAL-005). 읽기만 함 (정산은 AI 워커, drop_settlement)."""

from tortoise.transactions import in_transaction

from app.dtos.drops import DropHistoryItem, DropsResponse
from app.models.users import User
from app.repositories.drop_transaction_repository import DropTransactionRepository
from app.services.challenge_title_rules import title_for


class DropService:
    def __init__(self) -> None:
        self.repo = DropTransactionRepository()

    async def get(self, user: User, limit: int) -> DropsResponse:
        # 이력과 잔액을 한 읽기 트랜잭션에서 읽음 : MySQL 기본 격리(REPEATABLE READ)라 두 조회가 같은 시점을 봄.
        # 따로 읽으면 사이에 커밋된 정산·쓰기 행이 잔액에만 보여 한 응답 안에서 잔액과 이력이 어긋남. 잠금은 잡지 않음
        async with in_transaction() as conn:
            rows = await self.repo.list_recent(user.id, limit, conn)
            balance = await self.repo.balance_of(user.id, conn)
        history = [
            DropHistoryItem(
                source=row.source,
                amount=row.amount,
                reward_date=row.reward_date,
                challenge_id=row.challenge_id,
                challenge_title=title_for(row.challenge, user.id) if row.challenge else None,
                reward_mode=row.reward_mode,
                created_at=row.created_at,
            )
            for row in rows
        ]
        return DropsResponse(balance=balance, history=history)
