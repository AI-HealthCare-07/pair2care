"""식단 챗봇 Tool(meal_record, food_facts)이 읽는 조회. 읽기만 함.

10장 화면용 meal_repository와 따로 둠: 화면은 음식을 고른 식단만 보지만, 챗봇은 분석 중이거나 음식을 안 고른
끼니도 세어서 "분석 중 1끼 빠짐"처럼 알려야 해서 상태와 상관없이 읽음.
"""

from datetime import datetime

from app.models.foods import Food
from app.models.meals import Meal


class MealChatRepository:
    async def list_meals_on_day(self, user_id: int, start: datetime, end: datetime) -> list[Meal]:
        """[start, end)에 먹은 내 식단 전부 (상태 상관없이). (eaten_at, id) 오름차순.

        user_id는 서버가 채운 ToolContext 값만 넘김 (LLM 인자로 받지 않음, #318 IN-4).
        """
        return await Meal.filter(user_id=user_id, eaten_at__gte=start, eaten_at__lt=end).order_by("eaten_at", "id")

    async def list_foods(self) -> list[Food]:
        """foods 전부 (검색용 음식도). 이름 맞추기, 순위, 끼니의 음식 이름에 씀. 순위 범위는 food_rank가 좁힘."""
        return await Food.all().order_by("id")
