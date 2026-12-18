"""10장 음식(foods) 조회 저장소 (10-4 후보 정보 붙이기 · 10-5 음식 고르기 · 10-8 목록·검색)."""

from collections.abc import Iterable

from tortoise.expressions import Q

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

    async def search(self, keyword: str | None) -> list[Food]:
        """10-8 keyword가 없으면 전부, 있으면 name·model_label 부분 일치. id 순, 한 번에 조회.

        contains는 %·_를 이스케이프해서 글자 그대로 찾음 (LIKE 와일드카드로 쓰이지 않음).
        """
        query = self._model.all()
        if keyword:
            query = query.filter(Q(name__contains=keyword) | Q(model_label__contains=keyword))
        return await query.order_by("id")
