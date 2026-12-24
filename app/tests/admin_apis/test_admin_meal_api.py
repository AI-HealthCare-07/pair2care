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
    "is_food_suspect",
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

    async def make_user(self, email: str) -> User:
        return await User.create(
            email=email, hashed_password="!", nickname="사진주인", gender="FEMALE", birthday="1970-01-01"
        )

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

    async def test_list_shows_only_test_account_finished_meals_without_user_info(self) -> None:
        """테스트 계정(@example.com, 대소문자 무관)의 COMPLETED, FAILED만. 실제 회원, 분석 중, 사진 없는 행은 빠짐. 회원 정보 필드 없음."""
        yukgaejang, kimbap, ramen, noodle = [await self.make_food(n) for n in ("육개장", "김밥", "라면", "국수")]
        candidates = [
            {"food_id": yukgaejang.id, "score": 0.6},
            {"food_id": kimbap.id, "score": 0.2},
            {"food_id": ramen.id, "score": 0.1},
            {"food_id": noodle.id, "score": 0.05},
        ]
        tester = await self.make_user("tester@example.com")
        upper = await self.make_user("UPPER@EXAMPLE.COM")
        member = await self.make_user("member@gmail.com")
        lookalike = await self.make_user("member@example.com.kr")  # 끝이 다르면 실제 회원
        shown = await self.make_meal(tester, candidates=candidates, food=kimbap, model_version="food-cls-v2")
        failed = await self.make_meal(tester, status=MealStatus.FAILED)
        await self.make_meal(tester, status=MealStatus.PENDING)
        await self.make_meal(tester, image_url="")  # 데모 시드처럼 사진 없는 행
        upper_meal = await self.make_meal(upper)
        await self.make_meal(member, candidates=candidates)
        await self.make_meal(lookalike, candidates=candidates)

        async with new_client() as client:
            await self.login(client, "admin-list@example.com", role=AdminRole.ADMIN)
            response = await client.get(URL)

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert body["next_before_id"] is None
        assert [item["meal_id"] for item in body["items"]] == [upper_meal.id, failed.id, shown.id]  # 최신부터
        item = body["items"][2]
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
        assert body["items"][1]["candidates"] == []
        assert body["items"][1]["mismatch"] is False

    async def test_mismatch_includes_food_wrongly_seen_as_not_food(self) -> None:
        """음식이 아닌 것 같다고 거른 사진인데 음식을 골라 저장함 = 잘못 거른 사진 (#612 리뷰). 목록과 개수가 같은 기준."""
        owner = await self.make_user("owner-gate@example.com")
        kimbap = await self.make_food("김밥")
        gone = {"food_id": kimbap.id + 1000, "score": 0.7}  # foods에서 빠진 후보
        cases: list[tuple[dict[str, Any], bool, bool]] = [
            ({"candidates": [], "food": kimbap}, True, True),
            ({"candidates": []}, True, False),  # 안 고름 : 정말 음식이 아닐 수 있음
            ({"candidates": None, "food": kimbap, "status": MealStatus.FAILED}, False, False),
            ({"candidates": [{"food_id": kimbap.id, "score": 0.9}], "food": kimbap}, False, False),
            ({"candidates": [gone, {"food_id": kimbap.id, "score": 0.2}], "food": kimbap}, False, True),
        ]
        expected = {(await self.make_meal(owner, **values)).id: (gate, miss) for values, gate, miss in cases}

        async with new_client() as client:
            await self.login(client, "admin-gate@example.com", role=AdminRole.ADMIN)
            items = (await client.get(URL)).json()["items"]
            summary = (await client.get("/api/v1/admin/summary")).json()

        assert {i["meal_id"]: (i["is_food_suspect"], i["mismatch"]) for i in items} == expected
        assert summary["mismatch_meals"] == 2

    async def test_food_without_model_label_is_shown_by_name(self) -> None:
        """사용자가 고른 음식이나 이미 연결된 라벨의 음식이 검색용 음식(model_label null)이면 이름은 name으로."""
        owner = await self.make_user("owner-search-food@example.com")
        food = await Food.create(name="가짜콤비네이션피자", mfds_code="FAKE-SEARCH", model_label=None)
        meal = await self.make_meal(owner, food=food)
        await MealLabel.create(meal=meal, name=food.name, food=food)
        async with new_client() as client:
            await self.login(client, "admin-search-food@example.com", role=AdminRole.ADMIN)
            response = await client.get(URL, params={"labeled": "all"})

        expected = {"id": food.id, "name": "가짜콤비네이션피자"}
        item = response.json()["items"][0]
        assert (item["chosen_food"], item["label"]["food"]) == (expected, expected)

    async def test_put_label_does_not_link_food_without_model_label(self) -> None:
        """라벨은 18종(model_label)하고만 연결. 검색용 음식은 이름이 같아도, food_id를 보내도 연결하지 않음."""
        owner = await self.make_user("owner-search-label@example.com")
        food = await Food.create(name="가짜콤비네이션피자", mfds_code="FAKE-SEARCH", model_label=None)
        meal = await self.make_meal(owner, food=food)
        async with new_client() as client:
            await self.login(client, "admin-search-label@example.com", role=AdminRole.ADMIN)
            response = await client.put(f"{URL}/{meal.id}/label", json={"name": food.name, "food_id": food.id})

        assert response.status_code == status.HTTP_200_OK
        assert (response.json()["name"], response.json()["food"]) == ("가짜콤비네이션피자", None)
        assert (await MealLabel.get(meal_id=meal.id)).food_id is None

    async def test_put_label_creates_then_overwrites_and_filters_follow(self) -> None:
        owner = await self.make_user("owner-label@example.com")
        jjondeugi_photo = await self.make_meal(owner)
        other_photo = await self.make_meal(owner)
        kimbap = await self.make_food("김밥")

        async with new_client() as client:
            admin = await self.login(client, "admin-label@example.com", role=AdminRole.ADMIN)
            first = await client.put(
                f"{URL}/{jjondeugi_photo.id}/label", json={"name": "  쫀득이  ", "food_id": kimbap.id}
            )
            second = await client.put(f"{URL}/{jjondeugi_photo.id}/label", json={"name": " 김밥"})
            unlabeled = (await client.get(URL)).json()["items"]
            labeled = (await client.get(URL, params={"labeled": "labeled"})).json()["items"]
            everything = (await client.get(URL, params={"labeled": "all"})).json()["items"]

        assert first.status_code == status.HTTP_200_OK
        assert first.json()["name"] == "쫀득이"  # 앞뒤 공백 뺌, 18종에 없어도 됨
        assert first.json()["food"] is None  # 예전 화면이 보낸 food_id는 무시 (이름과 어긋나면 안 됨)
        assert second.json()["food"] == {"id": kimbap.id, "name": "김밥"}  # food_id는 서버가 이름으로 정함
        label = await MealLabel.get(meal_id=jjondeugi_photo.id)  # 한 행만 (덮어씀)
        assert (label.name, label.food_id, label.labeled_by_id) == ("김밥", kimbap.id, admin.id)
        assert [i["meal_id"] for i in unlabeled] == [other_photo.id]
        assert [i["meal_id"] for i in labeled] == [jjondeugi_photo.id]
        assert labeled[0]["label"]["name"] == "김밥"
        assert len(everything) == 2

    async def test_put_label_rejects_bad_input_and_member_meal(self) -> None:
        owner = await self.make_user("owner-bad@example.com")
        meal = await self.make_meal(owner)
        member = await self.make_user("member-bad@gmail.com")
        member_meal = await self.make_meal(member)
        pending = await self.make_meal(owner, status=MealStatus.PENDING)

        async with new_client() as client:
            await self.login(client, "admin-bad@example.com", role=AdminRole.ADMIN)
            blank = await client.put(f"{URL}/{meal.id}/label", json={"name": "   "})
            too_long = await client.put(f"{URL}/{meal.id}/label", json={"name": "가" * 51})
            slash = await client.put(f"{URL}/{meal.id}/label", json={"name": "김밥/라면"})
            responses_404 = [
                await client.put(f"{URL}/{meal_id}/label", json={"name": "쫀득이"})
                for meal_id in (member_meal.id, pending.id, meal.id + 1000)
            ]

        assert blank.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert too_long.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert slash.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT  # 14-4 주소가 깨지지 않게
        assert all(r.status_code == status.HTTP_404_NOT_FOUND for r in responses_404)
        assert not await MealLabel.exists()

    async def test_invalid_cursor_and_label_filter_are_422(self) -> None:
        async with new_client() as client:
            await self.login(client, "admin-filter@example.com", role=AdminRole.ADMIN)
            for field, value in (("before_id", "0"), ("before_id", "-1"), ("labeled", "invalid")):
                response = await client.get(URL, params={field: value})
                assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
                assert response.json()["detail"][0]["loc"] == ["query", field]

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

    async def test_summary_counts_and_viewer_can_see_it(self) -> None:
        """14-0 : 개수만이라 조회 관리자도 200, 일반 회원은 403. 회원 사진(@example.com 밖)은 안 셈."""
        owner = await self.make_user("owner-sum@example.com")
        member = await self.make_user("member-sum@gmail.com")
        kimbap, ramen = await self.make_food("김밥"), await self.make_food("라면")
        top_ramen = [{"food_id": ramen.id, "score": 0.7}, {"food_id": kimbap.id, "score": 0.2}]
        await self.make_meal(owner, food_id=kimbap.id, candidates=top_ramen)  # 모델 1위와 다름
        await self.make_meal(owner, food_id=ramen.id, candidates=top_ramen)  # 같음
        labeled = await self.make_meal(owner)
        await self.make_meal(owner, image_url="")  # 사진 없는 행은 안 셈
        await self.make_meal(member, food_id=kimbap.id, candidates=top_ramen)  # 회원 사진은 안 셈
        await MealLabel.create(meal_id=labeled.id, name="쫀득이", labeled_by=owner)

        async with new_client() as client:
            await self.login(client, "viewer-sum@example.com", role=AdminRole.VIEWER)
            viewer = await client.get("/api/v1/admin/summary")
        async with new_client() as client:
            await self.login(client, "normal-sum@example.com")
            normal = await client.get("/api/v1/admin/summary")

        assert viewer.status_code == status.HTTP_200_OK
        summary = viewer.json()
        assert "usage" in summary  # 이용 현황 숫자는 test_usage_api.py에서 봄
        assert {key: value for key, value in summary.items() if key != "usage"} == {
            "unlabeled_meals": 2,
            "mismatch_meals": 1,
            "labeled_meals": 1,
            "food_candidates": 1,
            "candidates_without_nutrition": 1,
            "deletion_requests": 0,
            "member_count": 1,  # member만. 테스트 계정과 관리자는 안 셈
            "joined_today_count": 1,
        }
        assert normal.status_code == status.HTTP_403_FORBIDDEN
