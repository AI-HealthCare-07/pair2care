"""정원과 비밀 열매 저장소 (api.md 8-14, 8-15)."""

from tortoise import BaseDBAsyncClient

from app.models.gardens import Garden, GardenFruit


class GardenRepository:
    async def get_or_new(self, user_id: int, using_db: BaseDBAsyncClient) -> Garden:
        """없으면 저장하지 않은 새 정원. 저장할 때는 users 행을 잠근 뒤에 부름 (한 사람에 한 행)."""
        garden = await Garden.filter(user_id=user_id).using_db(using_db).first()
        return garden or Garden(user_id=user_id, water=0, stage=0)

    async def save(self, garden: Garden, using_db: BaseDBAsyncClient) -> None:
        await garden.save(using_db=using_db)

    async def list_by_users(self, user_ids: list[int]) -> dict[int, Garden]:
        return {garden.user_id: garden for garden in await Garden.filter(user_id__in=user_ids)}

    async def lock_by_users(self, user_ids: list[int], using_db: BaseDBAsyncClient) -> dict[int, Garden]:
        """8-15 열렸는지 볼 때. 잠가야 짝꿍이 방금 저장한 단계까지 보임."""
        gardens = Garden.filter(user_id__in=user_ids).using_db(using_db).select_for_update().order_by("user_id")
        return {garden.user_id: garden for garden in await gardens}

    async def list_fruits(self, pair_ids: list[int]) -> dict[int, GardenFruit]:
        return {fruit.pair_id: fruit for fruit in await GardenFruit.filter(pair_id__in=pair_ids)}

    async def get_or_create_fruit(self, pair_id: int, using_db: BaseDBAsyncClient) -> GardenFruit:
        """pairs 행을 잠근 뒤에 부름 (둘이 동시에 숨겨도 한 행)."""
        fruit, _ = await GardenFruit.get_or_create(pair_id=pair_id, using_db=using_db)
        return fruit
