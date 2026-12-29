"""음식·식단 모델(foods·meals)이 ERD(docs/erd.dbml)와 같고, DB 제약이 실제로 동작하는지 확인.

모든 데이터는 가상 값 (가짜 이메일·식품코드·이미지 주소).
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import pytest
from tortoise.contrib.test import TestCase
from tortoise.exceptions import IntegrityError, ValidationError
from tortoise.fields import DecimalField

from app.models.foods import Food, ServingUnit
from app.models.meals import Meal, MealCategory, MealStatus
from app.models.users import Gender, User

KST = timezone(timedelta(hours=9))
NUTRIENT_FIELDS = ("kcal", "carbs_g", "sugar_g", "sodium_mg", "protein_g", "fat_g")


def _nullable(model: type, name: str) -> bool:
    return bool(model._meta.fields_map[name].null)  # type: ignore[attr-defined]


async def make_user(email: str = "meal-model@example.com") -> User:
    return await User.create(
        email=email,
        hashed_password="not-a-real-hash",
        nickname="식단테스터",
        gender=Gender.FEMALE,
        birthday=date(1990, 1, 1),
    )


async def make_food(code: str = "FAKE-0001", label: str = "가짜육개장", **overrides: Any) -> Food:
    values: dict[str, Any] = {
        "name": label,
        "serving_size": Decimal("700.00"),
        "serving_unit": ServingUnit.G,
        "mfds_code": code,
        "model_label": label,
        "kcal": Decimal("126.00"),
        "carbs_g": Decimal("6.30"),
        "sugar_g": Decimal("3.20"),
        "sodium_mg": Decimal("844.20"),
        "protein_g": Decimal("15.50"),
        "fat_g": Decimal("4.20"),
    }
    values.update(overrides)
    return await Food.create(**values)


async def make_meal(user: User, food: Food | None = None, **overrides: Any) -> Meal:
    values: dict[str, Any] = {
        "user": user,
        "food": food,
        "image_url": "https://example.com/fake/meal.jpg",
        "eaten_at": datetime(2026, 11, 19, 12, 30, tzinfo=KST),
    }
    values.update(overrides)
    return await Meal.create(**values)


# ─────────────────────────────────────────────
# 메타데이터 (DB 없이): ERD의 null·enum·정밀도·인덱스
# ─────────────────────────────────────────────


def test_food_nullable_fields_match_erd() -> None:
    nullable = {name for name in Food._meta.db_fields if _nullable(Food, name)}
    assert nullable == {"serving_size", "serving_unit", "model_label", *NUTRIENT_FIELDS}


def test_food_codes_are_unique_and_only_mfds_code_is_required() -> None:
    """model_label은 분류 모델 클래스가 있는 음식만 (검색용 음식은 null, 12/17)."""
    for name, is_nullable in (("mfds_code", False), ("model_label", True)):
        field = Food._meta.fields_map[name]
        assert field.null is is_nullable
        assert field.unique


def test_food_display_name_prefers_model_label() -> None:
    assert Food(name="게장_간장", model_label="간장게장").display_name == "간장게장"
    assert Food(name="가짜콤비네이션피자", model_label=None).display_name == "가짜콤비네이션피자"


def test_meal_nullable_fields_match_erd() -> None:
    nullable = {name for name in Meal._meta.db_fields if _nullable(Meal, name)}
    assert nullable == {"food_id", "task_id", "model_version", "candidates", "nutrients", "extra_foods"}


def test_meal_portion_precision_and_index() -> None:
    portion = Meal._meta.fields_map["portion"]
    assert isinstance(portion, DecimalField)
    assert (portion.max_digits, portion.decimal_places) == (2, 1)
    assert Meal._meta.indexes == (("user_id", "eaten_at"),)


def test_enum_values_match_erd() -> None:
    assert {u.value for u in ServingUnit} == {"G", "ML"}
    assert {c.value for c in MealCategory} == {"MEAL", "DRINK", "DESSERT"}
    assert {s.value for s in MealStatus} == {"PENDING", "PROCESSING", "COMPLETED", "FAILED"}


# ─────────────────────────────────────────────
# DB 동작: 테스트마다 트랜잭션을 되돌려서 서로 영향 없음
# ─────────────────────────────────────────────


class TestFoodModel(TestCase):
    async def test_create_and_get(self) -> None:
        food = await make_food()
        saved = await Food.get(id=food.id)
        assert saved.model_label == "가짜육개장"
        assert saved.serving_unit == ServingUnit.G
        assert saved.serving_size == Decimal("700.00")
        assert saved.sodium_mg == Decimal("844.20")
        assert saved.created_at is not None

    async def test_nullable_nutrients_stay_null(self) -> None:
        """닭개장처럼 식약처 값이 없는 영양소는 null 그대로 (화면 "정보 없음")."""
        food = await make_food(carbs_g=None, fat_g=None, serving_size=None, serving_unit=None)
        saved = await Food.get(id=food.id)
        assert saved.carbs_g is None
        assert saved.fat_g is None
        assert saved.serving_size is None
        assert saved.serving_unit is None
        assert saved.kcal == Decimal("126.00")

    async def test_missing_codes_are_rejected_by_orm(self) -> None:
        with pytest.raises(ValidationError):
            await Food.create(name="코드없음", model_label="코드없음")

    async def test_missing_codes_are_rejected_by_db(self) -> None:
        """ORM을 거치지 않는 raw SQL(시드 스크립트 등)도 DB의 NOT NULL에서 막힘."""
        db = Food._meta.db
        with pytest.raises(IntegrityError, match="cannot be null"):
            await db.execute_query("INSERT INTO foods (name, mfds_code, model_label) VALUES ('코드없음', NULL, 'x')")

    async def test_mfds_code_is_unique(self) -> None:
        await make_food(code="FAKE-DUP", label="가짜A")
        with pytest.raises(IntegrityError):
            await make_food(code="FAKE-DUP", label="가짜B")

    async def test_model_label_is_unique(self) -> None:
        await make_food(code="FAKE-A", label="가짜중복")
        with pytest.raises(IntegrityError):
            await make_food(code="FAKE-B", label="가짜중복")

    async def test_many_foods_can_have_no_model_label(self) -> None:
        """UNIQUE여도 null은 여러 행 가능 (검색용 음식 250종)."""
        for code in ("FAKE-S1", "FAKE-S2"):
            await make_food(code=code, name="가짜검색음식", model_label=None)
        assert await Food.filter(model_label__isnull=True).count() == 2


class TestMealModel(TestCase):
    async def test_defaults_before_food_is_chosen(self) -> None:
        """사진만 올린 직후(10-1): 음식 미선택, 상태·인분·분류 결과는 기본값."""
        user = await make_user()
        meal = await make_meal(user)
        saved = await Meal.get(id=meal.id)
        assert saved.food_id is None
        assert saved.category == MealCategory.MEAL
        assert saved.status == MealStatus.PENDING
        assert saved.retry_count == 0
        assert saved.portion == Decimal("1.0")
        assert saved.model_version is None
        assert saved.candidates is None
        assert saved.nutrients is None
        assert saved.created_at is not None
        assert saved.updated_at is not None

    async def test_food_foreign_key(self) -> None:
        user = await make_user()
        food = await make_food()
        meal = await make_meal(user, food, portion=Decimal("1.5"))
        saved = await Meal.get(id=meal.id).prefetch_related("food", "user")
        assert saved.food_id == food.id
        assert saved.food is not None
        assert saved.food.model_label == "가짜육개장"
        assert saved.user.id == user.id
        assert saved.portion == Decimal("1.5")
        assert await Meal.filter(food_id=food.id).values_list("id", flat=True) == [meal.id]
        assert await Meal.filter(user_id=user.id).values_list("id", flat=True) == [meal.id]

    async def test_food_with_meals_cannot_be_deleted(self) -> None:
        """RESTRICT: 고른 기록이 있는 음식은 지우지 못함 (스냅샷과 음식 연결 보호)."""
        user = await make_user()
        food = await make_food()
        await make_meal(user, food)
        with pytest.raises(IntegrityError):
            await food.delete()
        assert await Food.filter(id=food.id).exists()

    async def test_food_without_meals_can_be_deleted(self) -> None:
        food = await make_food()
        await food.delete()
        assert not await Food.filter(id=food.id).exists()

    async def test_user_delete_cascades_to_meals(self) -> None:
        user = await make_user()
        food = await make_food()
        await make_meal(user, food)
        await make_meal(user)
        other = await make_user("meal-model-other@example.com")
        kept = await make_meal(other, food)

        await user.delete()

        assert await Meal.filter(user_id=user.id).count() == 0
        assert await Meal.filter(id=kept.id).exists()
        assert await Food.filter(id=food.id).exists()  # 음식은 그대로

    async def test_candidates_and_nutrients_json_round_trip(self) -> None:
        user = await make_user()
        food = await make_food()
        candidates = [{"food_id": food.id, "score": 0.887}, {"food_id": food.id + 1, "score": 0.061}]
        # 저장 형식: 숫자는 float, 값이 없는 영양소는 null (닭개장 탄수화물)
        nutrients = {
            "kcal": 189.0,
            "carbs_g": None,
            "sugar_g": 4.8,
            "sodium_mg": 1266.3,
            "protein_g": 23.3,
            "fat_g": 6.3,
        }
        meal = await make_meal(
            user,
            food,
            status=MealStatus.COMPLETED,
            model_version="food-cls-v1",
            candidates=candidates,
            nutrients=nutrients,
        )
        saved = await Meal.get(id=meal.id)
        assert saved.candidates == candidates
        assert saved.nutrients == nutrients
        assert saved.nutrients is not None
        assert saved.nutrients["carbs_g"] is None
        assert saved.status == MealStatus.COMPLETED
        assert saved.model_version == "food-cls-v1"
