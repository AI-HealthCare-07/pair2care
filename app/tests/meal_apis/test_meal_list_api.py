"""10-3 하루 식단 목록 API + 10-3·10-4 응답 image_url 서명 URL (api.md 10-3, 10-1 "사진 저장소")."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.core import default_logger
from app.main import app
from app.models.foods import Food
from app.models.meals import Meal, MealStatus
from app.models.users import User
from app.repositories.food_repository import FoodRepository
from app.services.health_log_rules import KST
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data

URL = "/api/v1/meals"
NUTRIENTS = {"kcal": 126.0, "carbs_g": 6.3, "sugar_g": 3.2, "sodium_mg": 844.2, "protein_g": 15.5, "fat_g": 4.2}
ZERO_TOTAL = dict.fromkeys(("kcal", "carbs_g", "sugar_g", "sodium_mg", "protein_g", "fat_g"), 0.0)


def new_client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def photo_key(user: User, number: int) -> str:
    """meal_storage 키 형식 (meals/{user_id}/{uuid hex 32}.jpg)."""
    return f"meals/{user.id}/{number:032x}.jpg"


class TestMealListAPI(TestCase):
    async def login(self, client: AsyncClient, email: str) -> User:
        await client.post("/api/v1/auth/signup", json=make_signup_data(email))
        login = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
        client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        return await User.get(email=email)

    async def make_food(self, label: str) -> Food:
        return await Food.create(
            name=f"{label}_가짜",
            mfds_code=f"FAKE-{label}",
            model_label=label,
            serving_size=Decimal("700"),
            serving_unit="G",
        )

    async def make_meal(self, user: User, number: int, eaten_at: datetime, **values: Any) -> Meal:
        defaults: dict[str, Any] = {"image_url": photo_key(user, number), "status": MealStatus.COMPLETED}
        return await Meal.create(user=user, eaten_at=eaten_at, **(defaults | values))

    async def test_lists_all_statuses_of_my_kst_day_in_order(self) -> None:
        """그날(KST) 내 식단 전부 (분석 중·실패·고르기 전 포함), eaten_at·id 순. 남의 식단·앞뒤 날짜는 빠짐."""
        async with new_client() as client, new_client() as other_client:
            me = await self.login(client, "meal-list@example.com")
            other = await self.login(other_client, "meal-list-other@example.com")
            yuk = await self.make_food("육개장")
            noon = datetime(2026, 11, 19, 12, 30, tzinfo=KST)
            chosen = await self.make_meal(me, 1, noon, food=yuk, portion=Decimal("1.5"), nutrients=NUTRIENTS)
            same_time = await self.make_meal(me, 2, noon, status=MealStatus.FAILED)  # 같은 시각은 id 순
            first = await self.make_meal(me, 3, datetime(2026, 11, 19, 0, 0, tzinfo=KST), status=MealStatus.PENDING)
            last = await self.make_meal(me, 4, datetime(2026, 11, 19, 23, 59, tzinfo=KST), status=MealStatus.PROCESSING)
            await self.make_meal(me, 5, datetime(2026, 11, 18, 23, 59, tzinfo=KST))  # 전날
            await self.make_meal(me, 6, datetime(2026, 11, 20, 0, 0, tzinfo=KST))  # 다음 날 0시
            await self.make_meal(other, 7, noon, food=yuk, nutrients=NUTRIENTS)  # 남의 식단

            response = await client.get(URL, params={"date": "2026-11-19"})

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert body["date"] == "2026-11-19"
        assert [item["id"] for item in body["items"]] == [first.id, chosen.id, same_time.id, last.id]
        assert [item["status"] for item in body["items"]] == ["PENDING", "COMPLETED", "FAILED", "PROCESSING"]
        assert body["items"][1] == {
            "id": chosen.id,
            "image_url": f"/api/v1/media/{photo_key(me, 1)}",  # 로컬 저장소 주소 (저장 키를 그대로 내보내지 않음)
            "eaten_at": "2026-11-19T12:30:00+09:00",
            "status": "COMPLETED",
            "food": {"id": yuk.id, "name": "육개장_가짜", "model_label": "육개장"},
            "portion": 1.5,
            "nutrients": NUTRIENTS,
            "extra_foods": [],
        }
        not_chosen = body["items"][2]
        assert (not_chosen["food"], not_chosen["nutrients"], not_chosen["portion"]) == (None, None, 1.0)
        # 음식을 고른 식단만 합산 (남의 식단·다른 날은 빠짐)
        assert body["daily_total"] == NUTRIENTS

    async def test_daily_total_adds_chosen_meals_with_null_as_zero(self) -> None:
        async with new_client() as client:
            me = await self.login(client, "meal-total@example.com")
            yuk = await self.make_food("육개장")
            dak = await self.make_food("닭개장")
            at = datetime(2026, 11, 19, 8, 0, tzinfo=KST)
            await self.make_meal(me, 1, at, food=yuk, nutrients=NUTRIENTS)
            await self.make_meal(me, 2, at, food=dak, nutrients=NUTRIENTS | {"carbs_g": None, "fat_g": 0.05})
            await self.make_meal(me, 3, at, status=MealStatus.FAILED)
            with patch.object(FoodRepository, "get_many", wraps=FoodRepository().get_many) as get_many:
                response = await client.get(URL, params={"date": "2026-11-19"})

        assert response.json()["daily_total"] == {
            "kcal": 252.0,
            "carbs_g": 6.3,
            "sugar_g": 6.4,
            "sodium_mg": 1688.4,
            "protein_g": 31.0,
            "fat_g": 4.3,  # 4.25 → 4.3
        }
        assert get_many.call_count == 1  # 음식 요약은 한 번에 (식단마다 조회하지 않음)

    async def test_empty_day_has_zero_total(self) -> None:
        async with new_client() as client:
            await self.login(client, "meal-empty@example.com")
            response = await client.get(URL, params={"date": "2026-11-19"})

        assert response.status_code == status.HTTP_200_OK
        assert response.json() == {"date": "2026-11-19", "items": [], "daily_total": ZERO_TOTAL}

    async def test_date_is_required_and_must_be_a_date(self) -> None:
        async with new_client() as client:
            await self.login(client, "meal-date@example.com")
            responses = [
                await client.get(URL),
                await client.get(URL, params={"date": "2026-13-01"}),
                await client.get(URL, params={"date": "어제"}),
            ]

        assert [response.status_code for response in responses] == [422, 422, 422]

    async def test_edge_dates_that_cannot_make_a_day_range_are_422(self) -> None:
        """9999-12-31은 다음 날 0시를 만들 수 없고, 0001-01-01은 KST 0시를 UTC로 바꿀 수 없음 → 500이 아니라 422."""
        async with new_client() as client:
            await self.login(client, "meal-edge-date@example.com")
            responses = [await client.get(URL, params={"date": day}) for day in ("9999-12-31", "0001-01-01")]

        for response in responses:
            assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
            assert response.json()["detail"][0]["loc"] == ["query", "date"]

    async def test_list_requires_login(self) -> None:
        async with new_client() as client:
            response = await client.get(URL, params={"date": "2026-11-19"})

        assert response.status_code == status.HTTP_401_UNAUTHORIZED


class TestMealImageUrl(TestCase):
    """10-3·10-4 image_url = 조회할 때마다 만든 서명 URL. DB에는 저장 키 그대로, 응답엔 키를 내보내지 않음."""

    async def login(self, client: AsyncClient, email: str) -> User:
        await client.post("/api/v1/auth/signup", json=make_signup_data(email))
        login = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
        client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        return await User.get(email=email)

    async def test_list_and_detail_use_signed_url(self) -> None:
        signed = "https://r2.example/meals/signed?X-Amz-Signature=abc"
        async with new_client() as client:
            me = await self.login(client, "meal-signed@example.com")
            key = photo_key(me, 1)
            meal = await Meal.create(user=me, image_url=key, eaten_at=datetime(2026, 11, 19, 9, 0, tzinfo=KST))
            with patch("app.services.meal_storage.signed_url", return_value=signed) as signed_url:
                listed = await client.get(URL, params={"date": "2026-11-19"})
                detail = await client.get(f"{URL}/{meal.id}")

        assert listed.json()["items"][0]["image_url"] == signed
        assert detail.json()["image_url"] == signed
        assert [call.args for call in signed_url.call_args_list] == [(key,), (key,)]
        assert (await Meal.get(id=meal.id)).image_url == key  # DB는 저장 키 그대로

    async def test_bad_key_or_signing_failure_gives_empty_url_without_leaking(self) -> None:
        """키 형식이 아니거나 서명에 실패하면 그 식단만 빈 문자열 (프론트 MealPhoto가 빈 주소면 사진 자리 표시).

        목록 전체를 실패시키지 않고, 저장 키·서명 URL은 응답·로그에 남기지 않음 (경고 로그엔 식단 id와 오류 종류만)
        """
        bad_key = "https://example.com/meals/old.jpg"
        async with new_client() as client:
            me = await self.login(client, "meal-bad-key@example.com")
            at = datetime(2026, 11, 19, 9, 0, tzinfo=KST)
            bad = await Meal.create(user=me, image_url=bad_key, eaten_at=at)
            good = await Meal.create(user=me, image_url=photo_key(me, 2), eaten_at=at)
            with self.assertLogs(default_logger, level="WARNING") as logs:
                listed = await client.get(URL, params={"date": "2026-11-19"})
            with (
                patch("app.services.meal_storage.signed_url", side_effect=RuntimeError("r2 down")),
                self.assertLogs(default_logger, level="WARNING") as failed_logs,
            ):
                detail = await client.get(f"{URL}/{good.id}")

        items = {item["id"]: item["image_url"] for item in listed.json()["items"]}
        assert items == {bad.id: "", good.id: f"/api/v1/media/{photo_key(me, 2)}"}
        assert detail.status_code == status.HTTP_200_OK
        assert detail.json()["image_url"] == ""
        joined = "\n".join(logs.output + failed_logs.output)
        assert str(bad.id) in joined and str(good.id) in joined
        assert bad_key not in joined and photo_key(me, 2) not in joined and "r2 down" not in joined

    async def test_meal_without_photo_gives_empty_url_without_warning(self) -> None:
        """사진 없이 넣은 식단(데모 시드, 12/17)은 빈 주소로 답하고 경고 로그를 남기지 않음 (조회마다 경고가 쌓이지 않게)."""
        async with new_client() as client:
            me = await self.login(client, "meal-no-photo@example.com")
            meal = await Meal.create(user=me, image_url="", eaten_at=datetime(2026, 11, 19, 12, 0, tzinfo=KST))
            with self.assertNoLogs(default_logger, level="WARNING"):
                listed = await client.get(URL, params={"date": "2026-11-19"})
                detail = await client.get(f"{URL}/{meal.id}")

        assert listed.json()["items"][0]["image_url"] == "" and detail.json()["image_url"] == ""
