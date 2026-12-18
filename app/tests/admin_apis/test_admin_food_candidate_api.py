"""14장 백오피스 새 음식 후보 API (api.md 14-3, 14-4)."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.food_candidates import FoodCandidate
from app.models.foods import Food
from app.models.meal_labels import MealLabel
from app.models.meals import Meal, MealStatus
from app.models.users import AdminRole, User
from app.services.admin_foods import IN_FOODS_DETAIL
from app.services.health_log_rules import KST
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data

URL = "/api/v1/admin/food-candidates"
NUTRITION: dict[str, Any] = {
    "mfds_code": "D000-FAKE-01",
    "serving_size": 30,
    "serving_unit": "G",
    "kcal": 98.5,
    "carbs_g": 22.1,
    "sugar_g": 9.0,
    "sodium_mg": 35,
    "protein_g": 0.8,
    "fat_g": None,
}


def new_client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


class TestAdminFoodCandidateAPI(TestCase):
    async def login(self, client: AsyncClient, email: str, role: AdminRole | None = AdminRole.ADMIN) -> User:
        await client.post("/api/v1/auth/signup", json=make_signup_data(email))
        if role is not None:
            await User.filter(email=email).update(admin_role=role)
        response = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
        client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
        return await User.get(email=email)

    async def label(self, owner: User, name: str, food: Food | None = None) -> None:
        meal = await Meal.create(
            user=owner,
            image_url=f"meals/{owner.id}/{'c' * 32}.jpg",
            eaten_at=datetime(2026, 12, 16, 12, 0, tzinfo=KST),
            status=MealStatus.COMPLETED,
        )
        await MealLabel.create(meal=meal, name=name, food=food)

    async def make_owner(self) -> User:
        return await User.create(
            email="owner-food@example.com", hashed_password="!", nickname="주인", gender="MALE", birthday="1970-01-01"
        )

    async def test_list_groups_names_outside_model_foods_by_photo_count(self) -> None:
        """18종 밖 이름만 사진 수로 묶음 (18종 라벨, 18종 이름은 빠짐). 영양 정보 없으면 null, 사진 많은 순."""
        owner = await self.make_owner()
        kimchi = await Food.create(name="김치찌개", mfds_code="FAKE-KC", model_label="김치찌개")
        for _ in range(2):
            await self.label(owner, "쫀득이")
        await self.label(owner, "떡볶이")
        await self.label(owner, "김치찌개", food=kimchi)
        await self.label(owner, "김치찌개")  # food_id만 빠진 18종 이름도 후보 아님

        async with new_client() as client:
            await self.login(client, "admin-food-list@example.com")
            response = await client.get(URL)

        assert response.status_code == status.HTTP_200_OK
        assert response.json() == {
            "items": [
                {"name": "쫀득이", "photo_count": 2, "nutrition": None},
                {"name": "떡볶이", "photo_count": 1, "nutrition": None},
            ]
        }

    async def test_food_without_model_label_does_not_hide_candidates(self) -> None:
        """검색용 음식(model_label null)은 18종이 아님 : 같은 이름의 라벨도 후보에 나오고 영양 정보도 넣을 수 있음.

        null을 글자로 바꾸면 "None"이라는 18종 이름이 생기므로 그 이름도 가려지지 않는지 봄.
        """
        owner = await self.make_owner()
        for index in range(2):  # null은 여러 행
            await Food.create(name=f"가짜검색음식{index}", mfds_code=f"FAKE-S{index}", model_label=None)
        for _ in range(2):
            await self.label(owner, "가짜검색음식0")
        await self.label(owner, "None")

        async with new_client() as client:
            await self.login(client, "admin-food-null@example.com")
            listed = await client.get(URL)
            saved = await client.put(f"{URL}/가짜검색음식0", json=NUTRITION)

        assert listed.json() == {
            "items": [
                {"name": "가짜검색음식0", "photo_count": 2, "nutrition": None},
                {"name": "None", "photo_count": 1, "nutrition": None},
            ]
        }
        assert saved.status_code == status.HTTP_200_OK

    async def test_put_saves_then_overwrites_nutrition(self) -> None:
        owner = await self.make_owner()
        await self.label(owner, "쫀득이")

        async with new_client() as client:
            admin = await self.login(client, "admin-food-put@example.com")
            first = await client.put(f"{URL}/쫀득이", json=NUTRITION)
            second = await client.put(f"{URL}/쫀득이", json=NUTRITION | {"kcal": 100, "mfds_code": " D000-FAKE-02 "})
            listed = (await client.get(URL)).json()["items"]

        assert first.status_code == status.HTTP_200_OK
        body = first.json()
        assert {k: body[k] for k in NUTRITION} == NUTRITION | {"serving_size": 30.0, "sodium_mg": 35.0}
        assert second.json()["kcal"] == 100.0
        candidate = await FoodCandidate.get(name="쫀득이")  # 한 행만 (덮어씀)
        assert (candidate.mfds_code, candidate.kcal, candidate.updated_by_id) == (
            "D000-FAKE-02",
            Decimal("100.00"),
            admin.id,
        )
        assert listed[0]["nutrition"]["kcal"] == 100.0

    async def test_put_rejects_model_food_names_unknown_names_and_bad_values(self) -> None:
        owner = await self.make_owner()
        await Food.create(name="육개장", mfds_code="FAKE-YG", model_label="육개장")
        await self.label(owner, "쫀득이")

        async with new_client() as client:
            await self.login(client, "admin-food-bad@example.com")
            in_foods = await client.put(f"{URL}/육개장", json=NUTRITION)
            unknown = await client.put(f"{URL}/없는음식", json=NUTRITION)
            bad = [
                await client.put(f"{URL}/쫀득이", json=NUTRITION | change)
                for change in ({"mfds_code": "  "}, {"serving_size": 0}, {"kcal": -1}, {"serving_unit": "KG"})
            ]

        assert in_foods.status_code == status.HTTP_409_CONFLICT
        assert (
            in_foods.json()["detail"] == IN_FOODS_DETAIL == "이미 사진으로 알아보는 음식이에요."
        )  # 분류 음식 수가 바뀌어도 맞는 말
        assert unknown.status_code == status.HTTP_404_NOT_FOUND
        assert all(r.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT for r in bad)
        assert not await FoodCandidate.exists()

    async def test_viewer_and_member_get_403(self) -> None:
        owner = await self.make_owner()
        await self.label(owner, "쫀득이")
        for email, role in (("member-food@example.com", None), ("viewer-food@example.com", AdminRole.VIEWER)):
            async with new_client() as client:
                await self.login(client, email, role)
                responses = [await client.get(URL), await client.put(f"{URL}/쫀득이", json=NUTRITION)]
            assert all(r.status_code == status.HTTP_403_FORBIDDEN for r in responses)
        assert not await FoodCandidate.exists()
