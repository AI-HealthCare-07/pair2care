"""14장 백오피스 식단 사진 라벨링 API (api.md 14-1, 14-2)."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.foods import Food
from app.models.meal_labels import MealLabel
from app.models.meals import Meal, MealStatus
from app.models.user_consents import Agreement, UserConsent
from app.models.users import AdminRole, User
from app.services import admin_meals
from app.services.health_log_rules import KST
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data

URL = "/api/v1/admin/meals"
ITEM_FIELDS = {
    "meal_id",
    "image_url",
    "eaten_at",
    "status",
    "model_version",
    "candidates",
    "chosen_food",
    "mismatch",
    "label",
}


def new_client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


class TestAdminMealAPI(TestCase):
    async def login(self, client: AsyncClient, email: str, *, role: AdminRole | None = None) -> User:
        await client.post("/api/v1/auth/signup", json=make_signup_data(email))
        if role is not None:
            await User.filter(email=email).update(admin_role=role)
        response = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
        client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
        return await User.get(email=email)

    async def make_user(self, email: str, *, agreed: bool | None = True) -> User:
        user = await User.create(
            email=email, hashed_password="!", nickname="사진주인", gender="FEMALE", birthday="1970-01-01"
        )
        if agreed is not None:
            await self.consent(user, agreed)
        return user

    async def consent(self, user: User, agreed: bool) -> None:
        await UserConsent.create(user=user, agreement=Agreement.MODEL_IMPROVEMENT, version="v1.0", is_agreed=agreed)

    async def make_food(self, label: str) -> Food:
        return await Food.create(
            name=f"{label}_가짜", mfds_code=f"FAKE-{label}", model_label=label, kcal=Decimal("100")
        )

    async def make_meal(self, user: User, **values: Any) -> Meal:
        defaults: dict[str, Any] = {
            "image_url": f"meals/{user.id}/{'b' * 32}.jpg",
            "eaten_at": datetime(2026, 12, 16, 12, 0, tzinfo=KST),
            "status": MealStatus.COMPLETED,
        }
        return await Meal.create(user=user, **(defaults | values))

    async def test_member_and_viewer_get_403(self) -> None:
        """일반 회원과 조회 관리자(집계만)는 사진 목록, 라벨 모두 403 (12/17 권한 개편안)."""
        owner = await self.make_user("owner-403@example.com")
        meal = await self.make_meal(owner)
        for email, role in (("normal@example.com", None), ("viewer@example.com", AdminRole.VIEWER)):
            async with new_client() as client:
                await self.login(client, email, role=role)
                list_response = await client.get(URL)
                put_response = await client.put(f"{URL}/{meal.id}/label", json={"name": "쫀득이"})
            for response in (list_response, put_response):
                assert response.status_code == status.HTTP_403_FORBIDDEN
                assert response.json() == {"detail": "이 기능을 쓸 권한이 없어요."}
        assert not await MealLabel.exists()

    async def test_super_admin_can_label_and_revoked_role_is_blocked_next_request(self) -> None:
        """총괄도 라벨을 달 수 있음. 역할을 회수하면 같은 로그인(토큰)으로도 다음 요청부터 403."""
        owner = await self.make_user("owner-super@example.com")
        meal = await self.make_meal(owner)
        async with new_client() as client:
            admin = await self.login(client, "super@example.com", role=AdminRole.SUPER_ADMIN)
            first = await client.put(f"{URL}/{meal.id}/label", json={"name": "쫀득이"})
            await User.filter(id=admin.id).update(admin_role=None)
            after_revoke = await client.get(URL)
        assert first.status_code == status.HTTP_200_OK
        assert after_revoke.status_code == status.HTTP_403_FORBIDDEN

    async def test_list_shows_only_consented_finished_meals_without_user_info(self) -> None:
        """동의 켠 사람의 COMPLETED, FAILED만. 동의 안 함, 철회, 분석 중은 빠짐. 회원 정보 필드 없음."""
        yukgaejang, kimbap, ramen, noodle = [await self.make_food(n) for n in ("육개장", "김밥", "라면", "국수")]
        candidates = [
            {"food_id": yukgaejang.id, "score": 0.6},
            {"food_id": kimbap.id, "score": 0.2},
            {"food_id": ramen.id, "score": 0.1},
            {"food_id": noodle.id, "score": 0.05},
        ]
        agreed = await self.make_user("agreed@example.com")
        withdrawn = await self.make_user("withdrawn@example.com")
        await self.consent(withdrawn, False)  # 나중 행이 철회
        never = await self.make_user("never@example.com", agreed=None)
        shown = await self.make_meal(agreed, candidates=candidates, food=kimbap, model_version="food-cls-v2")
        failed = await self.make_meal(agreed, status=MealStatus.FAILED)
        await self.make_meal(agreed, status=MealStatus.PENDING)
        await self.make_meal(withdrawn, candidates=candidates)
        await self.make_meal(never, candidates=candidates)

        async with new_client() as client:
            await self.login(client, "admin-list@example.com", role=AdminRole.ADMIN)
            response = await client.get(URL)

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert body["next_before_id"] is None
        assert [item["meal_id"] for item in body["items"]] == [failed.id, shown.id]  # 최신부터
        item = body["items"][1]
        assert set(item) == ITEM_FIELDS
        assert item["image_url"]
        assert item["model_version"] == "food-cls-v2"
        assert item["candidates"] == [
            {"food_id": yukgaejang.id, "name": "육개장", "score": 0.6},
            {"food_id": kimbap.id, "name": "김밥", "score": 0.2},
            {"food_id": ramen.id, "name": "라면", "score": 0.1},
        ]
        assert item["chosen_food"] == {"id": kimbap.id, "name": "김밥"}
        assert item["mismatch"] is True  # 사용자는 김밥, 모델 1위는 육개장
        assert item["label"] is None
        assert body["items"][0]["candidates"] == []
        assert body["items"][0]["mismatch"] is False

    async def test_put_label_creates_then_overwrites_and_filters_follow(self) -> None:
        owner = await self.make_user("owner-label@example.com")
        jjondeugi_photo = await self.make_meal(owner)
        other_photo = await self.make_meal(owner)
        kimbap = await self.make_food("김밥")

        async with new_client() as client:
            admin = await self.login(client, "admin-label@example.com", role=AdminRole.ADMIN)
            first = await client.put(f"{URL}/{jjondeugi_photo.id}/label", json={"name": "  쫀득이  "})
            second = await client.put(f"{URL}/{jjondeugi_photo.id}/label", json={"name": "김밥", "food_id": kimbap.id})
            unlabeled = (await client.get(URL)).json()["items"]
            labeled = (await client.get(URL, params={"labeled": "labeled"})).json()["items"]
            everything = (await client.get(URL, params={"labeled": "all"})).json()["items"]

        assert first.status_code == status.HTTP_200_OK
        assert first.json()["name"] == "쫀득이"  # 앞뒤 공백 뺌, 18종에 없어도 됨
        assert first.json()["food"] is None
        assert second.json()["food"] == {"id": kimbap.id, "name": "김밥"}
        label = await MealLabel.get(meal_id=jjondeugi_photo.id)  # 한 행만 (덮어씀)
        assert (label.name, label.food_id, label.labeled_by_id) == ("김밥", kimbap.id, admin.id)
        assert [i["meal_id"] for i in unlabeled] == [other_photo.id]
        assert [i["meal_id"] for i in labeled] == [jjondeugi_photo.id]
        assert labeled[0]["label"]["name"] == "김밥"
        assert len(everything) == 2

    async def test_put_label_rejects_bad_input_and_unconsented_meal(self) -> None:
        owner = await self.make_user("owner-bad@example.com")
        meal = await self.make_meal(owner)
        never = await self.make_user("never-bad@example.com", agreed=None)
        unconsented = await self.make_meal(never)
        pending = await self.make_meal(owner, status=MealStatus.PENDING)

        async with new_client() as client:
            await self.login(client, "admin-bad@example.com", role=AdminRole.ADMIN)
            blank = await client.put(f"{URL}/{meal.id}/label", json={"name": "   "})
            too_long = await client.put(f"{URL}/{meal.id}/label", json={"name": "가" * 51})
            no_food = await client.put(f"{URL}/{meal.id}/label", json={"name": "쫀득이", "food_id": 999999})
            responses_404 = [
                await client.put(f"{URL}/{meal_id}/label", json={"name": "쫀득이"})
                for meal_id in (unconsented.id, pending.id, meal.id + 1000)
            ]

        assert blank.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert too_long.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert no_food.status_code == status.HTTP_404_NOT_FOUND
        assert all(r.status_code == status.HTTP_404_NOT_FOUND for r in responses_404)
        assert not await MealLabel.exists()

    async def test_list_pages_with_before_id(self) -> None:
        owner = await self.make_user("owner-page@example.com")
        meals = [await self.make_meal(owner) for _ in range(3)]
        with patch.object(admin_meals, "PAGE_SIZE", 2):
            async with new_client() as client:
                await self.login(client, "admin-page@example.com", role=AdminRole.ADMIN)
                first = (await client.get(URL)).json()
                second = (await client.get(URL, params={"before_id": first["next_before_id"]})).json()

        assert [i["meal_id"] for i in first["items"]] == [meals[2].id, meals[1].id]
        assert first["next_before_id"] == meals[1].id
        assert [i["meal_id"] for i in second["items"]] == [meals[0].id]
        assert second["next_before_id"] is None
