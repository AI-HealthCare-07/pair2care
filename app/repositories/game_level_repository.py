"""미니게임에서 열린 레벨 저장소 (api.md 8-17)."""

from tortoise import BaseDBAsyncClient

from app.models.game_levels import GameLevel, MiniGame


class GameLevelRepository:
    async def list_by_user(self, user_id: int) -> dict[MiniGame, int]:
        return {row.game: row.level for row in await GameLevel.filter(user_id=user_id)}

    async def raise_to(self, user_id: int, game: MiniGame, level: int, using_db: BaseDBAsyncClient) -> None:
        """더 높을 때만 바꿈. users 행을 잠근 뒤에 부름 (두 기기가 동시에 보내도 높은 쪽이 남음)."""
        row, is_created = await GameLevel.get_or_create(
            defaults={"level": level}, using_db=using_db, user_id=user_id, game=game
        )
        if not is_created and row.level < level:
            row.level = level
            await row.save(using_db=using_db, update_fields=["level", "updated_at"])
