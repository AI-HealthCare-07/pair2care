"""정원과 비밀 열매 저장소 (api.md 8-14, 8-15)."""

from tortoise import BaseDBAsyncClient

from app.models.gardens import Garden, GardenFruit


class GardenRepository:
    async def save(self, user_id: int, stage: int, pet: int | None, using_db: BaseDBAsyncClient) -> None:
        await Garden.update_or_create(defaults={"stage": stage, "pet": pet}, using_db=using_db, user_id=user_id)

    async def list_by_users(self, user_ids: list[int], using_db: BaseDBAsyncClient | None = None) -> dict[int, Garden]:
        return {garden.user_id: garden for garden in await Garden.filter(user_id__in=user_ids).using_db(using_db)}

    async def list_fruits(self, pair_ids: list[int]) -> dict[int, GardenFruit]:
        return {fruit.pair_id: fruit for fruit in await GardenFruit.filter(pair_id__in=pair_ids)}

    async def get_or_create_fruit(self, pair_id: int, using_db: BaseDBAsyncClient) -> GardenFruit:
        """pairs 행을 잠근 뒤에 부름 (둘이 동시에 숨겨도 한 행)."""
        fruit, _ = await GardenFruit.get_or_create(pair_id=pair_id, using_db=using_db)
        return fruit
