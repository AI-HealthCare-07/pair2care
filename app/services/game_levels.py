"""미니게임에서 열린 레벨을 계정에 저장 (api.md 8-16)."""

from tortoise.transactions import in_transaction

from app.dtos.game_levels import GameLevelsResponse
from app.models.game_levels import MiniGame
from app.models.users import User
from app.repositories.game_level_repository import GameLevelRepository
from app.services.active_user import lock_active_user


class GameLevelService:
    def __init__(self) -> None:
        self._levels = GameLevelRepository()

    async def read(self, user: User) -> GameLevelsResponse:
        return GameLevelsResponse(levels=await self._levels.list_by_user(user.id))

    # shortcut: 실제로 깼는지는 확인하지 않고 화면이 보낸 레벨을 믿음. 레벨에 보상을 걸면 서버가 확인해야 함
    async def save(self, user: User, game: MiniGame, level: int) -> None:
        async with in_transaction() as conn:
            await lock_active_user(user.id, conn)  # 계정 삭제가 끝난 뒤 기록이 다시 남지 않게
            await self._levels.raise_to(user.id, game, level, using_db=conn)
