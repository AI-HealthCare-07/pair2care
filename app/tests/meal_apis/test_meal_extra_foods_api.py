"""10-5 같이 먹은 밥과 반찬 (extra_food_ids), 10-3·10-4 응답의 extra_foods."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.foods import Food
from app.models.meals import Meal, MealStatus
from app.models.users import User
from app.repositories.meal_repository import MealRepository
from app.services.health_log_rules import KST
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data

URL = "/api/v1/meals"
KEYS = ("kcal", "carbs_g", "sugar_g", "sodium_mg", "protein_g", "fat_g")
SOUP = ("12.5", "1.2", "0.2", "230.0", "1.8", "0.4")
RICE = ("332.0", "74.7", "0.0", "0.0", "6.7", "0.6")
KIMCHI = ("19.0", "3.2", "1.2", "275.5", "1.0", "0.2")
SOUP_ALONE = dict(zip(KEYS, map(float, SOUP), strict=True))
SOUP_RICE_KIMCHI = {
    "kcal": 363.5,
    "carbs_g": 79.1,
    "sugar_g": 1.4,
    "sodium_mg": 505.5,
    "protein_g": 9.5,
    "fat_g": 1.2,
}


class TestMealExtraFoodsAPI(TestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.client = await self.enterAsyncContext(
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        )
        email = "meal-extra@example.com"
        await self.client.post("/api/v1/auth/signup", json=make_signup_data(email))
        login = await self.client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
        self.client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        self.user = await User.get(email=email)
        self.soup = await self.make_food("콩나물국", SOUP, model_label="콩나물국")
        self.rice = await self.make_food("쌀밥", RICE)
        self.kimchi = await self.make_food("배추김치", KIMCHI)

    async def make_food(self, name: str, values: tuple[str | None, ...], model_label: str | None = None) -> Food:
        nutrients: dict[str, Any] = {
            key: None if value is None else Decimal(value) for key, value in zip(KEYS, values, strict=True)
        }
        return await Food.create(name=name, mfds_code=f"FAKE-{name}", model_label=model_label, **nutrients)

    async def make_meal(self, **values: Any) -> Meal:
        defaults: dict[str, Any] = {
            "image_url": f"meals/{self.user.id}/{'a' * 32}.jpg",
            "eaten_at": datetime(2026, 11, 19, 12, 30, tzinfo=KST),
            "status": MealStatus.COMPLETED,
        }
        return await Meal.create(user=self.user, **(defaults | values))

    async def save(self, meal: Meal, **body: Any) -> dict[str, Any]:
        response = await self.client.patch(f"{URL}/{meal.id}", json=body)
        assert response.status_code == status.HTTP_200_OK, response.text
        return response.json()

    async def meal_with_rice_and_kimchi(self) -> Meal:
        meal = await self.make_meal()
        await self.save(meal, food_id=self.soup.id, portion=1, extra_food_ids=[self.rice.id, self.kimchi.id])
        return meal

    async def test_extra_foods_are_added_to_meal_and_day_total(self) -> None:
        meal = await self.meal_with_rice_and_kimchi()

        body = (await self.client.get(f"{URL}/{meal.id}")).json()
        assert body["food"]["id"] == self.soup.id
        assert body["nutrients"] == SOUP_RICE_KIMCHI
        assert body["extra_foods"] == [
            {"food_id": self.rice.id, "name": "쌀밥", "kcal": 332.0},
            {"food_id": self.kimchi.id, "name": "배추김치", "kcal": 19.0},
        ]
        assert body["feedback"]["items"][0]["meal_value"] == 505.5
        day = (await self.client.get(URL, params={"date": "2026-11-19"})).json()
        assert day["items"][0]["extra_foods"] == body["extra_foods"]
        assert day["daily_total"] == SOUP_RICE_KIMCHI

    async def test_portion_applies_only_to_chosen_food(self) -> None:
        body = await self.save(
            await self.make_meal(), food_id=self.soup.id, portion=1.5, extra_food_ids=[self.rice.id, self.kimchi.id]
        )
        assert body["nutrients"]["sodium_mg"] == 620.5  # 230 × 1.5 + 275.5
        assert body["nutrients"]["kcal"] == 369.8  # 12.5 × 1.5 = 18.75 → 18.8

    async def test_without_extra_foods_is_same_as_before(self) -> None:
        """안 보내거나 []를 보내면 음식 값만 저장하고 칸은 비워 둠."""
        cases: list[dict[str, Any]] = [{}, {"extra_food_ids": []}]
        for extra in cases:
            meal = await self.make_meal()
            body = await self.save(meal, food_id=self.soup.id, portion=1, **extra)
            assert (body["nutrients"], body["extra_foods"]) == (SOUP_ALONE, [])
            assert (await Meal.get(id=meal.id)).extra_foods is None

    async def test_old_record_keeps_snapshot_when_nothing_changes(self) -> None:
        """extra_foods가 null인 예전 기록. foods 값이 바뀐 뒤 같은 내용을 다시 저장해도 그대로."""
        old = SOUP_ALONE | {"sodium_mg": 111.1}
        meal = await self.make_meal(food=self.soup, nutrients=old)
        assert (await self.client.get(f"{URL}/{meal.id}")).json()["extra_foods"] == []
        body = await self.save(meal, food_id=self.soup.id, portion=1, extra_food_ids=[])
        assert body["nutrients"] == old

    async def test_missing_value_makes_only_that_nutrient_null(self) -> None:
        dak = await self.make_food("닭개장", ("172.0", None, "2.9", "1503.6", "20.0", None))
        body = await self.save(await self.make_meal(), food_id=dak.id, portion=1, extra_food_ids=[self.rice.id])
        assert body["nutrients"] == {
            "kcal": 504.0,
            "carbs_g": None,
            "sugar_g": 2.9,
            "sodium_mg": 1503.6,
            "protein_g": 26.7,
            "fat_g": None,
        }

    async def test_partial_update_recalculates_total(self) -> None:
        """음식, 인분, 밥과 반찬 중 하나만 바꿔도 합계를 다시 계산. 생략한 밥과 반찬은 저장할 때 값 그대로."""
        beef = await self.make_food("갈비탕", ("189.0", "9.5", "4.8", "600.0", "23.3", "6.3"))
        both = [self.rice.id, self.kimchi.id]
        cases: list[tuple[dict[str, Any], float, list[int]]] = [
            ({"portion": 2}, 735.5, both),
            ({"food_id": beef.id}, 875.5, both),
            ({"extra_food_ids": [self.rice.id]}, 230.0, [self.rice.id]),
            ({"extra_food_ids": []}, 230.0, []),
            ({"extra_food_ids": both[::-1]}, 505.5, both),  # 순서만 다르면 같은 것
            ({"eaten_at": "2026-11-20T08:00:00+09:00"}, 505.5, both),
        ]
        for request_body, sodium, extra_ids in cases:
            meal = await self.meal_with_rice_and_kimchi()
            await Food.filter(id=self.kimchi.id).update(sodium_mg=Decimal("999.0"))
            body = await self.save(meal, **request_body)
            await Food.filter(id=self.kimchi.id).update(sodium_mg=Decimal("275.5"))
            assert body["nutrients"]["sodium_mg"] == sodium, request_body
            assert [extra["food_id"] for extra in body["extra_foods"]] == extra_ids, request_body

    async def test_adding_extra_food_keeps_saved_values(self) -> None:
        """반찬을 더해도 이미 저장된 밥은 저장할 때 값 그대로. 값이 없는 반찬이면 그 영양소만 null."""
        meal = await self.make_meal()
        await self.save(meal, food_id=self.soup.id, portion=1, extra_food_ids=[self.rice.id])
        await Food.filter(id=self.rice.id).update(kcal=Decimal("999.0"))
        body = await self.save(meal, extra_food_ids=[self.rice.id, self.kimchi.id])
        assert body["nutrients"] == SOUP_RICE_KIMCHI
        unknown = await self.make_food("값없는반찬", ("10.0", "1.0", "1.0", None, "1.0", "1.0"))
        body = await self.save(meal, extra_food_ids=[self.rice.id, unknown.id])
        assert (body["nutrients"]["sodium_mg"], body["nutrients"]["kcal"]) == (None, 354.5)

    async def test_total_and_extra_foods_are_saved_together(self) -> None:
        """동시에 저장해도 합계와 밥, 반찬이 다른 요청 것으로 섞이지 않게 늘 같이 저장."""
        meal = await self.meal_with_rice_and_kimchi()
        with patch.object(
            MealRepository, "update_if_selectable", autospec=True, side_effect=MealRepository.update_if_selectable
        ) as update:
            await self.save(meal, portion=2)
        assert set(update.call_args.args[3]) == {"food_id", "portion", "nutrients", "extra_foods"}

    async def test_invalid_extra_foods_keep_meal(self) -> None:
        soup = {"food_id": self.soup.id, "portion": 1}
        others = [(await self.make_food(f"반찬{n}", KIMCHI)).id for n in range(5)]
        cases: list[tuple[dict[str, Any], int, str | None]] = [
            (soup | {"extra_food_ids": None}, 422, None),
            (soup | {"extra_food_ids": [self.rice.id, self.rice.id]}, 422, None),
            (soup | {"extra_food_ids": [self.rice.id, self.kimchi.id, *others]}, 422, None),
            (soup | {"extra_food_ids": [self.rice.id, 999_999]}, 404, "음식을 찾을 수 없어요."),
            ({"extra_food_ids": [self.rice.id]}, 400, "음식을 먼저 골라 주세요."),
        ]
        for request_body, expected_status, detail in cases:
            meal = await self.make_meal()
            before = await Meal.get(id=meal.id).values()
            response = await self.client.patch(f"{URL}/{meal.id}", json=request_body)
            assert response.status_code == expected_status, request_body
            if detail is not None:
                assert response.json() == {"detail": detail}
            assert await Meal.get(id=meal.id).values() == before

    async def test_analyzing_meal_is_409(self) -> None:
        meal = await self.make_meal(status=MealStatus.PROCESSING)
        response = await self.client.patch(
            f"{URL}/{meal.id}", json={"food_id": self.soup.id, "extra_food_ids": [self.rice.id]}
        )
        assert response.status_code == status.HTTP_409_CONFLICT
