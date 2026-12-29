"""10장 음식(foods) 조회 저장소 (10-4 후보 정보 붙이기 · 10-5 음식 고르기 · 10-8 목록·검색)."""

from collections.abc import Iterable

from app.models.foods import Food


class FoodRepository:
    def __init__(self) -> None:
        self._model = Food

    async def get(self, food_id: int) -> Food | None:
        """없는 id면 None → 404."""
        return await self._model.get_or_none(id=food_id)

    async def get_by_model_label(self, model_label: str) -> Food | None:
        """18종 이름(model_label)이 같은 음식, 없으면 None."""
        return await self._model.get_or_none(model_label=model_label)

    async def get_many(self, food_ids: Iterable[int]) -> dict[int, Food]:
        """여러 id를 한 번에 조회해 {id: Food}. 순서는 부르는 쪽(candidates 순서)에서 맞춤."""
        unique_ids = set(food_ids)
        if not unique_ids:
            return {}
        foods = await self._model.filter(id__in=unique_ids)
        return {food.id: food for food in foods}

    async def list_all(self) -> list[Food]:
        """10-8 foods 전부, id 순, 한 번에 조회. 검색어 거르기는 띄어쓰기·표기 차이 때문에 서비스(foods.py)에서 함."""
        return await self._model.all().order_by("id")
