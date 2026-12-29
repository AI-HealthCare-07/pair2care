"""10장 식단 상세·음식 고르기·지우기 API (api.md 10-4·10-5·10-7, 피드백 10-9)."""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.core import default_logger
from app.main import app
from app.models.foods import Food
from app.models.meal_labels import MealLabel
from app.models.meals import Meal, MealStatus
from app.models.users import User
from app.repositories.meal_repository import MealRepository
from app.services.health_log_rules import KST
from app.services.meal_feedback_rules import as_kst
from app.services.prediction.meal_emphasis import MealEmphasis
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data

URL = "/api/v1/meals"
MEAL_NOT_FOUND = "식단 기록을 찾을 수 없어요."
MEAL_ANALYZING = "사진을 분석하고 있어요. 잠시 후 골라 주세요."


def new_client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


class TestMealDetailAPI(TestCase):
    async def login(self, client: AsyncClient, email: str) -> User:
        await client.post("/api/v1/auth/signup", json=make_signup_data(email))
        login = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
        client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        return await User.get(email=email)

    async def make_food(self, label: str = "육개장", kcal: str | None = "126.0") -> Food:
        return await Food.create(
            name=f"{label}_가짜",
            mfds_code=f"FAKE-{label}",
            model_label=label,
            serving_size=Decimal("700"),
            serving_unit="G",
            kcal=None if kcal is None else Decimal(kcal),
            carbs_g=Decimal("6.3"),
            sugar_g=Decimal("3.2"),
            sodium_mg=Decimal("844.2"),
            protein_g=Decimal("15.5"),
            fat_g=Decimal("4.2"),
        )

    async def make_meal(self, user: User, **values: Any) -> Meal:
        defaults: dict[str, Any] = {
            "image_url": f"meals/{user.id}/{'a' * 32}.jpg",  # 저장 키 (10-1 "사진 저장소")
            "eaten_at": datetime(2026, 11, 19, 12, 30, tzinfo=KST),
            "status": MealStatus.COMPLETED,
        }
        return await Meal.create(user=user, **(defaults | values))

    # ---------- 소유자 확인 (라우터 의존성) ----------

    async def test_other_users_or_missing_meal_is_404(self) -> None:
        """남의 식단·없는 식단은 GET·PATCH·DELETE 모두 404, PATCH나 DELETE해도 남의 식단은 그대로."""
        async with new_client() as owner_client:
            owner = await self.login(owner_client, "meal-owner@example.com")
        food = await self.make_food()
        others_meal = await self.make_meal(owner)
        before = await Meal.get(id=others_meal.id).values()

        async with new_client() as client:
            await self.login(client, "meal-other@example.com")
            for meal_id in (others_meal.id, others_meal.id + 1000):
                get_response = await client.get(f"{URL}/{meal_id}")
                patch_response = await client.patch(f"{URL}/{meal_id}", json={"food_id": food.id, "portion": 1.5})
                delete_response = await client.delete(f"{URL}/{meal_id}")
                for response in (get_response, patch_response, delete_response):
                    assert response.status_code == status.HTTP_404_NOT_FOUND
                    assert response.json() == {"detail": MEAL_NOT_FOUND}

        assert await Meal.get(id=others_meal.id).values() == before

    # ---------- 10-7 지우기 ----------

    async def test_delete_removes_meal_label_photo_and_daily_total(self) -> None:
        """분석 중이든 음식을 골랐든 204. 라벨과 사진도 지우고, 다른 기록은 남음. 다시 지우면 404."""
        async with new_client() as client:
            user = await self.login(client, "meal-delete@example.com")
            food = await self.make_food()
            chosen = await self.make_meal(user, food=food, portion=1, nutrients={"kcal": 126.0})
            await MealLabel.create(meal=chosen, name="육개장", food=food)
            analyzing = await self.make_meal(
                user, status=MealStatus.PROCESSING, image_url=f"meals/{user.id}/{'b' * 32}.jpg"
            )
            kept = await self.make_meal(user, image_url=f"meals/{user.id}/{'c' * 32}.jpg")

            with patch("app.services.meals.meal_storage.delete") as delete_photo:
                for meal in (chosen, analyzing):
                    response = await client.delete(f"{URL}/{meal.id}")
                    assert response.status_code == status.HTTP_204_NO_CONTENT
                again = await client.delete(f"{URL}/{chosen.id}")

            day = (await client.get(URL, params={"date": "2026-11-19"})).json()

        assert again.status_code == status.HTTP_404_NOT_FOUND
        assert [call.args[0] for call in delete_photo.call_args_list] == [chosen.image_url, analyzing.image_url]
        assert [item["id"] for item in day["items"]] == [kept.id]
        assert day["daily_total"]["kcal"] == 0
        assert not await MealLabel.exists()

    async def test_delete_succeeds_even_if_photo_cleanup_fails(self) -> None:
        async with new_client() as client:
            user = await self.login(client, "meal-delete-photo@example.com")
            meal = await self.make_meal(user)
            with patch("app.services.meals.meal_storage.delete", side_effect=RuntimeError("R2")):
                response = await client.delete(f"{URL}/{meal.id}")
        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert not await Meal.exists(id=meal.id)

    # ---------- 10-4 고르기 전 ----------

    async def test_detail_before_choosing(self) -> None:
        """COMPLETED: 후보마다 foods 1인분 정보를 붙여 저장 순서대로, food·nutrients·feedback은 null."""
        async with new_client() as client:
            user = await self.login(client, "meal-detail@example.com")
            yuk = await self.make_food("육개장")
            dak = await self.make_food("닭개장", kcal=None)
            meal = await self.make_meal(
                user,
                model_version="food-cls-v1",
                candidates=[{"food_id": dak.id, "score": 0.887}, {"food_id": yuk.id, "score": 0.061}],
            )
            response = await client.get(f"{URL}/{meal.id}")

        assert response.status_code == status.HTTP_200_OK
        saved = await Meal.get(id=meal.id)
        assert response.json() == {
            "id": meal.id,
            "image_url": f"/api/v1/media/meals/{user.id}/{'a' * 32}.jpg",  # 키가 아니라 서명 URL (로컬은 media 주소)
            "eaten_at": "2026-11-19T12:30:00+09:00",
            "category": "MEAL",
            "status": "COMPLETED",
            "retry_count": 0,
            "model_version": "food-cls-v1",
            "candidates": [
                {
                    "food_id": dak.id,
                    "model_label": "닭개장",
                    "name": "닭개장_가짜",
                    "score": 0.887,
                    "serving_size": 700.0,
                    "serving_unit": "G",
                    "kcal": None,
                },
                {
                    "food_id": yuk.id,
                    "model_label": "육개장",
                    "name": "육개장_가짜",
                    "score": 0.061,
                    "serving_size": 700.0,
                    "serving_unit": "G",
                    "kcal": 126.0,
                },
            ],
            "is_food_suspect": False,
            "food": None,
            "portion": 1.0,
            "nutrients": None,
            "extra_foods": [],
            "feedback": None,
            "created_at": as_kst(saved.created_at).isoformat(),
            "updated_at": as_kst(saved.updated_at).isoformat(),
        }

    async def test_candidates_only_when_completed(self) -> None:
        """PENDING·PROCESSING·FAILED면 DB에 후보가 남아 있어도 candidates는 null."""
        async with new_client() as client:
            user = await self.login(client, "meal-status@example.com")
            food = await self.make_food()
            for meal_status in (MealStatus.PENDING, MealStatus.PROCESSING, MealStatus.FAILED):
                meal = await self.make_meal(user, status=meal_status, candidates=[{"food_id": food.id, "score": 0.9}])
                response = await client.get(f"{URL}/{meal.id}")
                assert response.status_code == status.HTTP_200_OK
                assert (response.json()["status"], response.json()["candidates"]) == (meal_status, None)

    async def test_food_suspect_only_when_saved_candidates_are_empty(self) -> None:
        """워커가 빈 배열을 저장한 COMPLETED만 true. 후보가 foods에서 빠져 응답만 비면 false."""
        async with new_client() as client:
            user = await self.login(client, "meal-suspect@example.com")
            food = await self.make_food()
            cases: list[tuple[MealStatus, list[dict[str, Any]] | None, bool]] = [
                (MealStatus.COMPLETED, [], True),
                (MealStatus.COMPLETED, [{"food_id": food.id + 1000, "score": 0.7}], False),
                (MealStatus.COMPLETED, None, False),
                (MealStatus.FAILED, None, False),
                (MealStatus.PROCESSING, [], False),
            ]
            for meal_status, candidates, expected in cases:
                meal = await self.make_meal(user, status=meal_status, candidates=candidates)
                body = (await client.get(f"{URL}/{meal.id}")).json()
                assert body["is_food_suspect"] is expected, (meal_status, candidates)

    async def test_candidate_missing_from_foods_is_skipped_with_warning(self) -> None:
        """foods에 없는 후보만 빼고 경고 로그. 나머지 후보는 순서 그대로."""
        async with new_client() as client:
            user = await self.login(client, "meal-missing@example.com")
            food = await self.make_food()
            missing_food_id = food.id + 1000
            meal = await self.make_meal(
                user,
                candidates=[{"food_id": missing_food_id, "score": 0.7}, {"food_id": food.id, "score": 0.2}],
            )
            with self.assertLogs(default_logger, level="WARNING") as logs:
                response = await client.get(f"{URL}/{meal.id}")

        assert [c["food_id"] for c in response.json()["candidates"]] == [food.id]
        assert any(str(missing_food_id) in line for line in logs.output)

    # ---------- 10-5 ----------

    async def test_patch_while_analyzing_is_409(self) -> None:
        """PENDING·PROCESSING이면 409, DB는 그대로."""
        async with new_client() as client:
            user = await self.login(client, "meal-analyzing@example.com")
            food = await self.make_food()
            for meal_status in (MealStatus.PENDING, MealStatus.PROCESSING):
                meal = await self.make_meal(user, status=meal_status)
                before = await Meal.get(id=meal.id).values()
                response = await client.patch(f"{URL}/{meal.id}", json={"food_id": food.id, "portion": 1.5})
                assert response.status_code == status.HTTP_409_CONFLICT
                assert response.json() == {"detail": MEAL_ANALYZING}
                assert await Meal.get(id=meal.id).values() == before

    async def test_choose_food_on_failed_meal(self) -> None:
        """FAILED에서 직접 고르기: 스냅샷 저장, status·retry_count·model_version 그대로, 같은 날 내 끼니까지 누적."""
        async with new_client() as other_client:
            other = await self.login(other_client, "meal-choose-other@example.com")
        async with new_client() as client:
            user = await self.login(client, "meal-choose@example.com")
            yuk = await self.make_food("육개장")
            yuk_1_0 = {
                "kcal": 126.0,
                "carbs_g": 6.3,
                "sugar_g": 3.2,
                "sodium_mg": 844.2,
                "protein_g": 15.5,
                "fat_g": 4.2,
            }
            await self.make_meal(user, food=yuk, nutrients=yuk_1_0, eaten_at=datetime(2026, 11, 19, 8, tzinfo=KST))
            await self.make_meal(other, food=yuk, nutrients=yuk_1_0, eaten_at=datetime(2026, 11, 19, 7, tzinfo=KST))
            meal = await self.make_meal(
                user,
                status=MealStatus.FAILED,
                retry_count=2,
                model_version="food-cls-v1",
                eaten_at=datetime(2026, 11, 19, 19, tzinfo=KST),
            )
            past = datetime(2026, 11, 19, 19, 1, tzinfo=KST)
            await Meal.filter(id=meal.id).update(updated_at=past)
            emphasis = MealEmphasis(focus=["sodium_mg"], watch=["sugar_g", "carbs_g"], notice=None)

            with patch("app.services.meals.meal_emphasis", new=AsyncMock(return_value=emphasis)):
                response = await client.patch(
                    f"{URL}/{meal.id}",
                    content=f'{{"food_id": {yuk.id}, "portion": 1.50}}',
                    headers={"Content-Type": "application/json"},
                )
                detail = await client.get(f"{URL}/{meal.id}")

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert (body["status"], body["retry_count"], body["model_version"]) == ("FAILED", 2, "food-cls-v1")
        assert body["food"] == {
            "id": yuk.id,
            "name": "육개장_가짜",
            "model_label": "육개장",
            "serving_size": 700.0,
            "serving_unit": "G",
        }
        assert body["portion"] == 1.5
        assert body["nutrients"] == {
            "kcal": 189.0,
            "carbs_g": 9.5,
            "sugar_g": 4.8,
            "sodium_mg": 1266.3,
            "protein_g": 23.3,
            "fat_g": 6.3,
        }
        assert body["feedback"] == {
            "basis": "2,000kcal 기준 · 기록한 끼니 기준",
            "focus": ["sodium_mg"],
            "watch": ["sugar_g", "carbs_g"],
            "notice": None,
            "items": [
                {
                    "key": "sodium_mg",
                    "meal_value": 1266.3,
                    "meal_percent": 63.3,
                    "running_total": 2110.5,
                    "daily_reference": 2000,
                    "percent": 105.5,
                    "level": "DAILY_OVER",
                },
                {
                    "key": "sugar_g",
                    "meal_value": 4.8,
                    "meal_percent": 4.8,
                    "running_total": 8.0,
                    "daily_reference": 100,
                    "percent": 8.0,
                    "level": "OK",
                },
                {
                    "key": "carbs_g",
                    "meal_value": 9.5,
                    "meal_percent": 2.9,
                    "running_total": 15.8,
                    "daily_reference": 324,
                    "percent": 4.9,
                    "level": "OK",
                },
            ],
        }
        assert body["updated_at"] != past.isoformat()
        assert detail.json() == body

        saved = await Meal.get(id=meal.id)
        assert (saved.food_id, saved.portion, saved.status) == (yuk.id, Decimal("1.5"), MealStatus.FAILED)
        assert saved.nutrients == body["nutrients"]

    async def test_partial_update_keeps_or_recalculates_snapshot(self) -> None:
        """보낸 필드만 바꿈. foods 값이 바뀐 뒤에도 음식·인분이 실제로 바뀔 때만 스냅샷을 다시 계산."""
        old_snapshot = {
            "kcal": 189.0,
            "carbs_g": 9.5,
            "sugar_g": 4.8,
            "sodium_mg": 1266.3,
            "protein_g": 23.3,
            "fat_g": 6.3,
        }
        async with new_client() as client:
            user = await self.login(client, "meal-partial@example.com")
            yuk = await self.make_food("육개장")
            galbi = await self.make_food("갈비탕")
            await Food.filter(id=galbi.id).update(sodium_mg=Decimal("518.1"))
            await Food.filter(id=yuk.id).update(sodium_mg=Decimal("900.0"))  # 저장 뒤 foods 값이 바뀐 상황
            cases: list[tuple[dict[str, Any], dict[str, Any]]] = [
                # food_id만: portion 1.5 유지, 새 음식 × 1.5 (518.1 × 1.5 = 777.15 → 777.2)
                ({"food_id": galbi.id}, {"food_id": galbi.id, "portion": 1.5, "sodium_mg": 777.2, "kcal": 189.0}),
                # portion만: 기존 음식의 현재 foods 값 × 1.0
                ({"portion": 1.0}, {"food_id": yuk.id, "portion": 1.0, "sodium_mg": 900.0, "kcal": 126.0}),
                # eaten_at만: 스냅샷 그대로, 피드백은 새 날짜 기준 (그날 이 끼니뿐)
                ({"eaten_at": "2026-11-20T08:00:00+09:00"}, {"food_id": yuk.id, "portion": 1.5, "sodium_mg": 1266.3}),
                # 같은 food_id·portion을 다시 보냄: 실제 변경이 없으니 스냅샷 그대로 (Q4)
                ({"food_id": yuk.id, "portion": 1.5}, {"food_id": yuk.id, "portion": 1.5, "sodium_mg": 1266.3}),
            ]
            for request_body, expected in cases:
                meal = await self.make_meal(
                    user,
                    food=yuk,
                    portion=Decimal("1.5"),
                    nutrients=old_snapshot,
                    eaten_at=datetime(2026, 11, 19, 19, tzinfo=KST),
                )
                response = await client.patch(f"{URL}/{meal.id}", json=request_body)

                assert response.status_code == status.HTTP_200_OK, request_body
                body = response.json()
                actual = {"food_id": body["food"]["id"], "portion": body["portion"]} | {
                    key: body["nutrients"][key] for key in ("sodium_mg", "kcal") if key in expected
                }
                assert actual == expected, request_body
                if "eaten_at" in request_body:
                    assert body["eaten_at"] == "2026-11-20T08:00:00+09:00"
                    assert body["nutrients"] == old_snapshot
                    assert body["feedback"]["items"][0]["running_total"] == 1266.3

    async def test_patch_accepts_five_portions_and_food_without_label(self) -> None:
        """0.5, 1, 1.5, 2, 3인분. 검색용 음식(model_label null)도 고를 수 있고 스냅샷은 1인분 값 × 인분."""
        async with new_client() as client:
            user = await self.login(client, "meal-portions@example.com")
            food = await self.make_food()
            await Food.filter(id=food.id).update(model_label=None, sodium_mg=Decimal("844.2"))
            for portion, sodium in ((0.5, 422.1), (1, 844.2), (1.5, 1266.3), (2, 1688.4), (3, 2532.6)):
                meal = await self.make_meal(user)
                response = await client.patch(f"{URL}/{meal.id}", json={"food_id": food.id, "portion": portion})
                assert response.status_code == status.HTTP_200_OK, portion
                body = response.json()
                assert (body["portion"], body["nutrients"]["sodium_mg"]) == (portion, sodium)
                assert (body["food"]["id"], body["food"]["model_label"]) == (food.id, None)
                assert (await Meal.get(id=meal.id)).portion == Decimal(str(portion))

    async def test_invalid_patch_keeps_meal(self) -> None:
        """잘못된 요청은 DB를 바꾸지 않음. 생략과 명시적 null은 다르게 봄, 빈 요청은 200."""
        async with new_client() as client:
            user = await self.login(client, "meal-invalid@example.com")
            food = await self.make_food()
            future = (datetime.now(KST) + timedelta(minutes=1)).isoformat()
            cases: list[tuple[dict[str, Any], int, str | None]] = [
                ({"food_id": food.id, "portion": 0.7}, status.HTTP_422_UNPROCESSABLE_CONTENT, None),
                ({"food_id": food.id, "portion": 2.5}, status.HTTP_422_UNPROCESSABLE_CONTENT, None),
                ({"food_id": food.id, "portion": 4}, status.HTTP_422_UNPROCESSABLE_CONTENT, None),
                ({"food_id": food.id, "portion": None}, status.HTTP_422_UNPROCESSABLE_CONTENT, None),
                ({"food_id": None}, status.HTTP_400_BAD_REQUEST, "음식을 골라 주세요."),
                ({"eaten_at": None}, status.HTTP_400_BAD_REQUEST, "먹은 시간을 입력해 주세요."),
                ({"food_id": food.id + 1000}, status.HTTP_404_NOT_FOUND, "음식을 찾을 수 없어요."),
                (
                    {"food_id": food.id, "eaten_at": future},
                    status.HTTP_400_BAD_REQUEST,
                    "먹은 시간은 지금 이후로 할 수 없어요.",
                ),
                ({"portion": 1.0}, status.HTTP_400_BAD_REQUEST, "음식을 먼저 골라 주세요."),
                ({}, status.HTTP_200_OK, None),
            ]
            for request_body, expected_status, expected_detail in cases:
                meal = await self.make_meal(user)  # 음식을 아직 안 고른 COMPLETED 식단
                before = await Meal.get(id=meal.id).values()
                response = await client.patch(f"{URL}/{meal.id}", json=request_body)

                assert response.status_code == expected_status, request_body
                if expected_detail is not None:
                    assert response.json() == {"detail": expected_detail}, request_body
                assert await Meal.get(id=meal.id).values() == before, request_body

    async def test_utc_eaten_at_is_saved_as_kst(self) -> None:
        """UTC(Z)로 보낸 eaten_at은 KST 시각으로 저장·응답. KST로 날짜가 넘어가면 다음 날 누적에 들어감."""
        yuk_1_0 = {"kcal": 126.0, "carbs_g": 6.3, "sugar_g": 3.2, "sodium_mg": 844.2, "protein_g": 15.5, "fat_g": 4.2}
        yuk_1_5 = {"kcal": 189.0, "carbs_g": 9.5, "sugar_g": 4.8, "sodium_mg": 1266.3, "protein_g": 23.3, "fat_g": 6.3}
        async with new_client() as client:
            user = await self.login(client, "meal-utc@example.com")
            yuk = await self.make_food()
            await self.make_meal(user, food=yuk, nutrients=yuk_1_0, eaten_at=datetime(2026, 11, 20, 8, tzinfo=KST))
            meal = await self.make_meal(
                user,
                food=yuk,
                portion=Decimal("1.5"),
                nutrients=yuk_1_5,
                eaten_at=datetime(2026, 11, 19, 9, tzinfo=KST),
            )

            same_day = await client.patch(f"{URL}/{meal.id}", json={"eaten_at": "2026-11-19T03:30:00Z"})
            saved_same_day = await Meal.get(id=meal.id)
            next_day = await client.patch(f"{URL}/{meal.id}", json={"eaten_at": "2026-11-19T23:30:00Z"})
            saved_next_day = await Meal.get(id=meal.id)
            detail = await client.get(f"{URL}/{meal.id}")

        # 03:30Z → 같은 날 KST 12:30 (11/19에는 이 끼니뿐)
        assert same_day.json()["eaten_at"] == "2026-11-19T12:30:00+09:00"
        assert as_kst(saved_same_day.eaten_at) == datetime(2026, 11, 19, 12, 30, tzinfo=KST)
        assert same_day.json()["feedback"]["items"][0]["running_total"] == 1266.3
        # 23:30Z → KST 11/20 08:30: 11/20 08:00 끼니까지 더함 (844.2 + 1266.3)
        assert next_day.json()["eaten_at"] == "2026-11-20T08:30:00+09:00"
        assert as_kst(saved_next_day.eaten_at) == datetime(2026, 11, 20, 8, 30, tzinfo=KST)
        assert next_day.json()["feedback"]["items"][0]["running_total"] == 2110.5
        assert detail.json() == next_day.json()

    async def test_meal_changed_after_owner_check(self) -> None:
        """소유자 확인 뒤 조건부 수정 직전에 지워지면 404, 분석 중으로 바뀌면 409. 음식·인분·스냅샷은 그대로."""
        async with new_client() as client:
            user = await self.login(client, "meal-race@example.com")
            food = await self.make_food()
            cases: list[tuple[MealStatus | None, int, str]] = [
                (None, status.HTTP_404_NOT_FOUND, MEAL_NOT_FOUND),  # 그 사이 삭제(10-7)
                (MealStatus.PENDING, status.HTTP_409_CONFLICT, MEAL_ANALYZING),  # 그 사이 재분류(10-6)
                (MealStatus.PROCESSING, status.HTTP_409_CONFLICT, MEAL_ANALYZING),
            ]
            for changed_status, expected_status, expected_detail in cases:
                meal = await self.make_meal(user, status=MealStatus.FAILED)

                async def change_meal_first(*_: Any, meal_id: int = meal.id, new_status: Any = changed_status) -> bool:
                    """다른 요청·워커가 먼저 바꾼 상황: 조건에 안 맞아 0행 수정(False)."""
                    if new_status is None:
                        await Meal.filter(id=meal_id).delete()
                    else:
                        await Meal.filter(id=meal_id).update(status=new_status)
                    return False

                with patch.object(MealRepository, "update_if_selectable", new=AsyncMock(side_effect=change_meal_first)):
                    response = await client.patch(f"{URL}/{meal.id}", json={"food_id": food.id, "portion": 1.5})

                assert response.status_code == expected_status, changed_status
                assert response.json() == {"detail": expected_detail}, changed_status
                saved = await Meal.get_or_none(id=meal.id).values("food_id", "portion", "nutrients")
                expected_row = (
                    None if changed_status is None else {"food_id": None, "portion": Decimal("1.0"), "nutrients": None}
                )
                assert saved == expected_row, changed_status

    async def test_meal_deleted_before_feedback_is_404(self) -> None:
        """피드백 계산 직전 식단이 지워지면 404. 지워지지 않았는데 누적 대상에 없으면 오류를 숨기지 않음."""
        original_list = MealRepository.list_chosen_on_day
        async with new_client() as client:
            user = await self.login(client, "meal-deleted@example.com")
            food = await self.make_food()
            snapshot = {
                "kcal": 126.0,
                "carbs_g": 6.3,
                "sugar_g": 3.2,
                "sodium_mg": 844.2,
                "protein_g": 15.5,
                "fat_g": 4.2,
            }
            deleted = await self.make_meal(user, food=food, nutrients=snapshot)
            kept = await self.make_meal(user, food=food, nutrients=snapshot)

            async def delete_first(user_id: int, start: datetime, end: datetime) -> list[Meal]:
                """10-7 삭제가 먼저 끝난 상황."""
                await Meal.filter(id=deleted.id).delete()
                return await original_list(MealRepository(), user_id, start, end)

            with patch.object(MealRepository, "list_chosen_on_day", new=AsyncMock(side_effect=delete_first)):
                response = await client.get(f"{URL}/{deleted.id}")
            with (
                patch.object(MealRepository, "list_chosen_on_day", new=AsyncMock(return_value=[])),
                self.assertRaises(ValueError),
            ):
                await client.get(f"{URL}/{kept.id}")

        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert response.json() == {"detail": MEAL_NOT_FOUND}
