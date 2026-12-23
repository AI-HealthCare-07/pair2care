"""정원 저장소 (api.md 8-14)."""

from tortoise import BaseDBAsyncClient

from app.models.gardens import Garden


class GardenRepository:
    async def save(self, user_id: int, stage: int, pet: int | None, using_db: BaseDBAsyncClient) -> None:
        await Garden.update_or_create(defaults={"stage": stage, "pet": pet}, using_db=using_db, user_id=user_id)

    async def list_by_users(self, user_ids: list[int]) -> dict[int, Garden]:
        return {garden.user_id: garden for garden in await Garden.filter(user_id__in=user_ids)}
