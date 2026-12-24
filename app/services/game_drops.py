"""미니게임에서 물방울 쓰기 (api.md 8-18)."""

from typing import Final

from tortoise import BaseDBAsyncClient

from app.dtos.game_drops import GameDropRequest, GameDropResponse, GameDropUse
from app.models.drop_transactions import DropSource
from app.models.users import User
from app.services.drop_spending import DropSpending, run_locked

GAME_COSTS: Final = {GameDropUse.HEART: 1, GameDropUse.SKIP: 2}  # 화면 GamesPage에 보이는 개수와 같게


class GameDropService:
    # shortcut: 하트가 브라우저에 있어서 정말 다 썼는지는 확인하지 않음. 하트를 서버로 옮기면 여기서 같이 채움
    async def spend(self, user: User, data: GameDropRequest) -> GameDropResponse:
        async def work(conn: BaseDBAsyncClient) -> GameDropResponse:
            spending = DropSpending(
                user.id, DropSource.GAME, data.use.value.lower(), GAME_COSTS[data.use], data.request_id, conn
            )
            if not await spending.is_done():
                await spending.pay()
            return GameDropResponse(balance=await spending.balance())

        return await run_locked(user.id, work)
