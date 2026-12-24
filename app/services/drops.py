"""8-16 물방울 잔액과 이력 (api.md 8-16, REQ-CHAL-005). 읽기만 함 (정산은 AI 워커, drop_settlement)."""

from app.dtos.drops import DropHistoryItem, DropsResponse
from app.models.users import User
from app.repositories.drop_transaction_repository import DropTransactionRepository


class DropService:
    def __init__(self) -> None:
        self.repo = DropTransactionRepository()

    async def get(self, user: User, limit: int) -> DropsResponse:
        rows = await self.repo.list_recent(user.id, limit)
        history = [
            DropHistoryItem(
                source=row.source,
                amount=row.amount,
                reward_date=row.reward_date,
                challenge_id=row.challenge_id,
                challenge_title=row.challenge.title if row.challenge else None,
                reward_mode=row.reward_mode,
                created_at=row.created_at,
            )
            for row in rows
        ]
        return DropsResponse(balance=await self.repo.balance_of(user.id), history=history)
