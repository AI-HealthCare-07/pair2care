"""식단 챗봇 Tool이 읽는 조회 (그날 식단, 18종 음식). meal_record, food_facts의 2층."""

from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from tortoise.contrib.test import TestCase

from app.models.foods import Food
from app.models.meals import Meal, MealStatus
from app.models.users import Gender, User
from app.repositories.meal_chat_repository import MealChatRepository
from app.services.health_log_rules import KST
from app.services.meal_chat_rules import ChatMeal, catalog_from_foods, day_window, food_names_by_id

DAY = date(2026, 12, 9)


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=KST)


class TestMealChatRepository(TestCase):
    async def make_user(self, email: str) -> User:
        return await User.create(
            email=email,
            hashed_password="not-a-real-hash",
            nickname="챗봇",
            gender=Gender.FEMALE,
            birthday=date(1990, 1, 1),
        )

    async def make_food(self, label: str) -> Food:
        return await Food.create(
            name=label,
            mfds_code=f"FAKE-{label}",
            model_label=label,
            sodium_mg=Decimal("844.2"),
            sugar_g=Decimal("3.2"),
            carbs_g=None,
        )

    async def make_meal(self, user: User, eaten_at: datetime, **values: Any) -> Meal:
        return await Meal.create(user=user, image_url="meals/fake.jpg", eaten_at=eaten_at, **values)

    async def test_list_meals_on_day_reads_only_my_meals_in_kst_day_in_order(self) -> None:
        me = await self.make_user("me@example.com")
        other = await self.make_user("other@example.com")
        food = await self.make_food("육개장")
        late = await self.make_meal(me, at(9, 23, 59), status=MealStatus.PENDING)
        early = await self.make_meal(me, at(9, 0, 0), food=food)
        same_time = await self.make_meal(me, at(9, 0, 0), status=MealStatus.FAILED)
        await self.make_meal(me, at(8, 23, 59))
        await self.make_meal(me, at(10, 0, 0))
        await self.make_meal(other, at(9, 12))

        meals: Sequence[ChatMeal] = await MealChatRepository().list_meals_on_day(me.id, *day_window(DAY))

        assert [meal.id for meal in meals] == [early.id, same_time.id, late.id]

    async def test_list_foods_reads_all_foods_by_id(self) -> None:
        jjamppong = await self.make_food("짬뽕")
        yukgaejang = await self.make_food("육개장")

        foods = await MealChatRepository().list_foods()

        assert [food.id for food in foods] == [jjamppong.id, yukgaejang.id]
        assert [food.name for food in catalog_from_foods(foods)] == ["짬뽕", "육개장"]
        assert food_names_by_id(foods) == {jjamppong.id: "짬뽕", yukgaejang.id: "육개장"}
