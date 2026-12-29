"""7-3 요약용 식단 영양 조회 (대시보드 전용, 읽기만).

식단 저장·조회 API(10장)는 지희 님 담당이라 그쪽 저장소와 겹치지 않게 요약에 필요한 열만 따로 읽음.
"""

from datetime import datetime
from typing import Any

from app.models.meals import Meal


class MealSummaryRepository:
    async def list_chosen_nutrients(self, user_id: int, start: datetime, end: datetime) -> list[tuple[datetime, Any]]:
        """[start, end)에 먹은, 음식을 고른 식단의 (eaten_at, nutrients). 10-3 daily_total과 같은 대상."""
        rows = await Meal.filter(
            user_id=user_id, food_id__isnull=False, eaten_at__gte=start, eaten_at__lt=end
        ).values_list("eaten_at", "nutrients")
        return [(eaten_at, nutrients) for eaten_at, nutrients in rows]
