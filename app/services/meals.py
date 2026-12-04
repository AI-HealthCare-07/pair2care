"""10장 식단 상세·음식 고르기 (api.md 10-4·10-5, 피드백 10-9)."""

from collections.abc import Mapping
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Final

from fastapi import HTTPException, status

from app.core import default_logger as logger
from app.dtos.meals import MealUpdateRequest
from app.models.foods import Food
from app.models.meals import Meal, MealStatus
from app.repositories.food_repository import FoodRepository
from app.repositories.meal_repository import SELECTABLE_STATUSES, MealRepository
from app.services.health_log_rules import KST
from app.services.meal_feedback_rules import (
    FEEDBACK_BASIS,
    NUTRIENT_KEYS,
    ONE_DECIMAL,
    as_kst,
    feedback_items,
    nutrient_snapshot,
    running_totals,
)
from app.services.prediction.meal_emphasis import meal_emphasis

MEAL_NOT_FOUND_DETAIL: Final = "식단 기록을 찾을 수 없어요."
MEAL_ANALYZING_DETAIL: Final = "사진을 분석하고 있어요. 잠시 후 골라 주세요."
FOOD_NOT_FOUND_DETAIL: Final = "음식을 찾을 수 없어요."
FOOD_NULL_DETAIL: Final = "음식을 골라 주세요."
EATEN_AT_NULL_DETAIL: Final = "먹은 시간을 입력해 주세요."
FUTURE_EATEN_AT_DETAIL: Final = "먹은 시간은 지금 이후로 할 수 없어요."
FOOD_FIRST_DETAIL: Final = "음식을 먼저 골라 주세요."


class MealService:
    def __init__(self) -> None:
        self._meals = MealRepository()
        self._foods = FoodRepository()

    async def get_detail(self, meal: Meal) -> dict[str, Any]:
        """10-4 응답. 소유자 확인은 라우터 의존성(get_owned_meal)이 끝낸 상태로 받음."""
        food = None if meal.food_id is None else await self._foods.get(meal.food_id)
        return {
            "id": meal.id,
            "image_url": meal.image_url,
            "eaten_at": as_kst(meal.eaten_at).isoformat(),
            "category": meal.category,
            "status": meal.status,
            "retry_count": meal.retry_count,
            "model_version": meal.model_version,
            "candidates": await self._candidates(meal),
            "food": None if food is None else {"id": food.id, **food_summary(food)},
            "portion": to_number(meal.portion),
            "nutrients": meal.nutrients,
            "feedback": await self._feedback(meal),
            "created_at": as_kst(meal.created_at).isoformat(),
            "updated_at": as_kst(meal.updated_at).isoformat(),
        }

    async def update(self, meal: Meal, data: MealUpdateRequest) -> dict[str, Any]:
        """10-5 음식·인분 고르기. 분석 중(PENDING·PROCESSING)이면 409. FAILED에서도 직접 고를 수 있음.

        status·retry_count·model_version은 그대로 둠 (직접 고른 FAILED 식단도 FAILED 유지).
        보낸 필드만 바꿈: 보내지 않은 food_id·portion은 기존 값. 음식·인분이 실제로 바뀔 때만
        현재 foods 값으로 스냅샷을 다시 계산하고, eaten_at만 바꾸면 스냅샷은 그대로.
        """
        if meal.status not in SELECTABLE_STATUSES:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=MEAL_ANALYZING_DETAIL)
        eaten_at = requested_eaten_at(data)
        food_id = meal.food_id if data.food_id is None else data.food_id
        if food_id is None and data.portion is not None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=FOOD_FIRST_DETAIL)
        portion = meal.portion if data.portion is None else data.portion.quantize(ONE_DECIMAL)  # 1.50 → 1.5
        changes: dict[str, Any] = {}
        if food_id is not None and (food_id != meal.food_id or portion != meal.portion):
            food = await self._foods.get(food_id)
            if food is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=FOOD_NOT_FOUND_DETAIL)
            food_values = {key: getattr(food, key) for key in NUTRIENT_KEYS}
            snapshot = nutrient_snapshot(food_values, portion)
            changes = {"food_id": food.id, "portion": portion, "nutrients": json_numbers(snapshot)}
        if eaten_at is not None:
            changes["eaten_at"] = eaten_at  # KST로 맞춰 저장 (DB 드라이버가 시간대를 버림)
        if changes and not await self._meals.update_if_selectable(meal.id, meal.user_id, changes):
            await self._raise_not_selectable(meal)
        updated = await self._meals.get_owned(meal.id, meal.user_id)
        if updated is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=MEAL_NOT_FOUND_DETAIL)
        return await self.get_detail(updated)

    async def _raise_not_selectable(self, meal: Meal) -> None:
        """조건부 수정이 0행: 그 사이 지워졌으면 404, 상태가 바뀌었으면(재분류 등) 409."""
        if await self._meals.get_owned(meal.id, meal.user_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=MEAL_NOT_FOUND_DETAIL)
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=MEAL_ANALYZING_DETAIL)

    async def _feedback(self, meal: Meal) -> dict[str, Any] | None:
        """10-9. 음식을 고른 뒤에만. 같은 사용자·같은 KST 날짜의 이 끼니까지 누적."""
        if meal.food_id is None or meal.nutrients is None:
            return None
        start = as_kst(meal.eaten_at).replace(hour=0, minute=0, second=0, microsecond=0)
        day_meals = await self._meals.list_chosen_on_day(meal.user_id, start, start + timedelta(days=1))
        is_missing = all(day_meal.id != meal.id for day_meal in day_meals)
        if is_missing and await self._meals.get_owned(meal.id, meal.user_id) is None:
            # 그 사이 삭제(10-7)된 경우만 404. 남아 있는데 빠졌으면 running_totals의 오류를 그대로 냄
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=MEAL_NOT_FOUND_DETAIL)
        totals = running_totals(day_meals, meal.id)
        emphasis = await meal_emphasis(meal.user_id, meal.eaten_at)
        return {
            "basis": FEEDBACK_BASIS,
            "focus": emphasis.focus,
            "watch": emphasis.watch,
            "notice": emphasis.notice,
            "items": [json_numbers(item) for item in feedback_items(meal.nutrients, totals)],
        }

    async def _candidates(self, meal: Meal) -> list[dict[str, Any]] | None:
        """COMPLETED일 때만 저장 순서대로 foods 1인분 정보를 붙임. foods에 없는 후보는 빼고 경고 로그."""
        if meal.status != MealStatus.COMPLETED or meal.candidates is None:
            return None
        foods = await self._foods.get_many(candidate["food_id"] for candidate in meal.candidates)
        candidates = []
        for candidate in meal.candidates:
            food = foods.get(candidate["food_id"])
            if food is None:
                logger.warning("식단 %s 후보 food_id %s가 foods에 없어 응답에서 뺌", meal.id, candidate["food_id"])
                continue
            candidates.append(
                {"food_id": food.id, "score": candidate["score"], **food_summary(food), "kcal": to_number(food.kcal)}
            )
        return candidates


def requested_eaten_at(data: MealUpdateRequest) -> datetime | None:
    """10-5 요청의 명시적 null(400)·미래 시각(400) 검사 뒤 KST eaten_at (안 보냈으면 None).

    생략과 명시적 null은 model_fields_set으로 구분 (portion null은 DTO에서 422).
    """
    sent = data.model_fields_set
    if "food_id" in sent and data.food_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=FOOD_NULL_DETAIL)
    if "eaten_at" in sent and data.eaten_at is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=EATEN_AT_NULL_DETAIL)
    if data.eaten_at is None:
        return None
    eaten_at = as_kst(data.eaten_at)
    if eaten_at > datetime.now(KST):  # 10-1과 같은 규칙, 여유 시간 없음
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=FUTURE_EATEN_AT_DETAIL)
    return eaten_at


def food_summary(food: Food) -> dict[str, Any]:
    """10-4 후보·food 공통 필드 (후보는 kcal, food는 id를 더 붙임)."""
    return {
        "name": food.name,
        "model_label": food.model_label,
        "serving_size": to_number(food.serving_size),
        "serving_unit": food.serving_unit,
    }


def to_number(value: Decimal | None) -> float | None:
    """Decimal → JSON 숫자 (null은 null)."""
    return None if value is None else float(value)


def json_numbers(values: Mapping[str, Any]) -> dict[str, Any]:
    """Decimal 값만 float로 (JSONField 저장·응답용, Tortoise JSON 인코더는 Decimal을 못 씀)."""
    return {key: float(value) if isinstance(value, Decimal) else value for key, value in values.items()}
