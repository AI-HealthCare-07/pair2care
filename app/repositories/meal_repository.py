"""10장 식단 상세·음식 고르기(10-4·10-5)용 식단 저장소."""

from datetime import datetime
from typing import Any, Final

from app.core import config
from app.models.meals import Meal, MealStatus

# 음식을 고를 수 있는 상태 (PENDING·PROCESSING은 워커가 쓰는 중이라 409)
SELECTABLE_STATUSES: Final = (MealStatus.COMPLETED, MealStatus.FAILED)


class MealRepository:
    def __init__(self) -> None:
        self._model = Meal

    async def get_owned(self, meal_id: int, user_id: int) -> Meal | None:
        """내 식단만. 없거나 남의 id면 None → 404."""
        return await self._model.get_or_none(id=meal_id, user_id=user_id)

    async def list_chosen_on_day(self, user_id: int, start: datetime, end: datetime) -> list[Meal]:
        """[start, end)에 먹은, 음식을 고른 식단 (10-9 누적용). (eaten_at, id) 오름차순."""
        return await self._model.filter(
            user_id=user_id, food_id__isnull=False, eaten_at__gte=start, eaten_at__lt=end
        ).order_by("eaten_at", "id")

    async def update_if_selectable(self, meal_id: int, user_id: int, changes: dict[str, Any]) -> bool:
        """COMPLETED·FAILED일 때만 바꿈 (워커·재분류와 경쟁 방지). 바뀐 행이 없으면 False.

        QuerySet.update()는 auto_now가 돌지 않아 updated_at을 직접 넣음.
        """
        updated_count = await self._model.filter(id=meal_id, user_id=user_id, status__in=SELECTABLE_STATUSES).update(
            **changes, updated_at=datetime.now(config.TIMEZONE)
        )
        return updated_count > 0
