"""10-8 음식 목록·검색 (api.md 10-8). foods(분류 모델 18종 + 검색용 음식) 안에서 찾음 (정할 것 19번)."""

import unicodedata
from typing import Any

from app.models.foods import Food
from app.repositories.food_repository import FoodRepository
from app.services.meal_chat_rules import respell, squash
from app.services.meal_feedback_rules import NUTRIENT_KEYS
from app.services.meals import food_summary, to_number


class FoodService:
    def __init__(self) -> None:
        self._foods = FoodRepository()

    async def list_foods(self, q: str | None) -> dict[str, Any]:
        """q가 없거나 공백뿐이면 전부, 있으면 name·model_label 부분 일치 (띄어쓰기 무시). 조회 1번, id 순, 커서 없음."""
        wanted = search_key(q or "")
        foods = await self._foods.list_all()
        matched = [food for food in foods if is_food_matched(wanted, food)] if wanted else foods
        return {"items": [food_item(food) for food in matched]}


def search_key(text: str) -> str:
    """비교용 글자: 공백(전각·NBSP 포함)을 모두 지운 뒤 NFC로 맞추고(공백에 끊긴 자모도 합쳐짐), 대소문자를 무시함 (그 전 DB 비교도 대소문자 무시)."""
    return unicodedata.normalize("NFC", squash(text)).casefold()


def is_food_matched(wanted: str, food: Food) -> bool:
    """wanted(search_key를 거친 검색어)가 name이나 model_label 안에 있으면 True.

    그대로 없으면 챗봇과 같은 표기 규칙(respell)으로 바꾼 검색어로 다시 봄 (계란 → 달걀, 돈까스 → 돈가스).
    바꾼 말이 원래 말 안에 들어 있으면(물냉면 → 냉면처럼 글자를 지우기만 함) 검색이 넓어지므로 이름 전체가 같을 때만.
    """
    names = [search_key(food.name)] + ([search_key(food.model_label)] if food.model_label else [])
    if any(wanted in name for name in names):
        return True
    respelled = respell(wanted)
    if respelled == wanted:
        return False
    if respelled in wanted:
        return respelled in names
    return any(respelled in name for name in names)


def food_item(food: Food) -> dict[str, Any]:
    """10-8 항목 : 10-4와 같은 요약(food_summary) + 1인분 영양값. mfds_code는 화면에 안 써서 뺌."""
    return {
        "id": food.id,
        **food_summary(food),
        **{key: to_number(getattr(food, key)) for key in NUTRIENT_KEYS},
    }
