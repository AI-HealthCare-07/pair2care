"""10-8 음식 목록·검색 (api.md 10-8). foods(분류 모델 18종 + 검색용 음식) 안에서 찾음 (정할 것 19번)."""

from typing import Any

from app.models.foods import Food
from app.repositories.food_repository import FoodRepository
from app.services.meal_feedback_rules import NUTRIENT_KEYS
from app.services.meals import food_summary, to_number


class FoodService:
    def __init__(self) -> None:
        self._foods = FoodRepository()

    async def list_foods(self, q: str | None) -> dict[str, Any]:
        """q가 없거나 공백뿐이면 전부, 있으면 앞뒤 공백을 지우고 name·model_label 부분 일치. 커서 없음."""
        keyword = q.strip() if q is not None else ""
        foods = await self._foods.search(keyword or None)
        return {"items": [food_item(food) for food in foods]}


def food_item(food: Food) -> dict[str, Any]:
    """10-8 항목 : 10-4와 같은 요약(food_summary) + 1인분 영양값. mfds_code는 화면에 안 써서 뺌."""
    return {
        "id": food.id,
        **food_summary(food),
        **{key: to_number(getattr(food, key)) for key in NUTRIENT_KEYS},
    }
