"""10장 식단 목록·상세·음식 고르기 (api.md 10-3·10-4·10-5, 피드백 10-9)."""

from collections.abc import Mapping
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Final

from fastapi import HTTPException, status
from fastapi.exceptions import RequestValidationError
from starlette.concurrency import run_in_threadpool

from app.core import default_logger as logger
from app.dtos.meals import MealUpdateRequest
from app.models.foods import Food
from app.models.meals import Meal, MealStatus
from app.repositories.food_repository import FoodRepository
from app.repositories.meal_repository import SELECTABLE_STATUSES, MealRepository
from app.services import meal_storage
from app.services.health_log_rules import KST
from app.services.meal_feedback_rules import (
    FEEDBACK_BASIS,
    NUTRIENT_KEYS,
    ONE_DECIMAL,
    add_extra_foods,
    as_kst,
    day_totals,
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

    async def list_day(self, user_id: int, day: date) -> dict[str, Any]:
        """10-3 그날(KST) 내 식단 전부 (분석 중·실패·고르기 전 포함), eaten_at·id 순.

        음식 요약은 한 번에 조회(식단마다 조회하지 않음), 사진 주소도 한 번의 스레드 호출로 만듦.
        daily_total은 음식을 고른 식단만 (영양값 6개, null은 0)
        """
        start, end = kst_day_range(day)
        meals = await self._meals.list_on_day(user_id, start, end)
        foods = await self._foods.get_many(meal.food_id for meal in meals if meal.food_id is not None)
        urls = await run_in_threadpool(photo_urls, [(meal.id, meal.image_url) for meal in meals])
        items = []
        for meal, url in zip(meals, urls, strict=True):
            food = foods.get(meal.food_id) if meal.food_id is not None else None
            items.append(
                {
                    "id": meal.id,
                    "image_url": url,
                    "eaten_at": as_kst(meal.eaten_at).isoformat(),
                    "status": meal.status,
                    "food": None
                    if food is None
                    else {"id": food.id, "name": food.name, "model_label": food.model_label},
                    "portion": to_number(meal.portion),
                    "nutrients": meal.nutrients if meal.food_id is not None else None,
                    "extra_foods": extra_food_summaries(meal),
                }
            )
        chosen = [meal.nutrients for meal in meals if meal.food_id is not None and meal.nutrients is not None]
        return {"date": day.isoformat(), "items": items, "daily_total": json_numbers(day_totals(chosen))}

    async def get_detail(self, meal: Meal) -> dict[str, Any]:
        """10-4 응답. 소유자 확인은 라우터 의존성(get_owned_meal)이 끝낸 상태로 받음."""
        food = None if meal.food_id is None else await self._foods.get(meal.food_id)
        return {
            "id": meal.id,
            "image_url": await run_in_threadpool(photo_url, meal.id, meal.image_url),
            "eaten_at": as_kst(meal.eaten_at).isoformat(),
            "category": meal.category,
            "status": meal.status,
            "retry_count": meal.retry_count,
            "model_version": meal.model_version,
            "candidates": await self._candidates(meal),
            # 워커가 음식 사진이 아닌 것 같으면 빈 배열을 저장함 (10-2). 후보가 foods에서 빠져 응답만 비는 경우와 구분
            "is_food_suspect": is_food_suspect(meal.status, meal.candidates),
            "food": None if food is None else {"id": food.id, **food_summary(food)},
            "portion": to_number(meal.portion),
            "nutrients": meal.nutrients,
            "extra_foods": extra_food_summaries(meal),
            "feedback": await self._feedback(meal),
            "created_at": as_kst(meal.created_at).isoformat(),
            "updated_at": as_kst(meal.updated_at).isoformat(),
        }

    async def update(self, meal: Meal, data: MealUpdateRequest) -> dict[str, Any]:
        """10-5 음식·인분 고르기. 분석 중(PENDING·PROCESSING)이면 409. FAILED에서도 직접 고를 수 있음.

        status·retry_count·model_version은 그대로 둠 (직접 고른 FAILED 식단도 FAILED 유지).
        보낸 필드만 바꿈: 보내지 않은 food_id·portion·extra_food_ids는 기존 값. 음식·인분·밥과 반찬이 실제로
        바뀔 때만 스냅샷을 다시 계산하고, eaten_at만 바꾸면 스냅샷은 그대로.
        계산에 쓴 값은 늘 같이 저장 → 동시에 온 요청 둘이 한 행에 섞여 합계와 밥, 반찬이 어긋나지 않게
        """
        if meal.status not in SELECTABLE_STATUSES:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=MEAL_ANALYZING_DETAIL)
        eaten_at = requested_eaten_at(data)
        food_id = meal.food_id if data.food_id is None else data.food_id
        if food_id is None and (data.portion is not None or data.extra_food_ids is not None):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=FOOD_FIRST_DETAIL)
        portion = meal.portion if data.portion is None else data.portion.quantize(ONE_DECIMAL)  # 1.50 → 1.5
        saved_extra_foods = meal.extra_foods or []
        is_extra_changed = data.extra_food_ids is not None and set(data.extra_food_ids) != {
            extra["food_id"] for extra in saved_extra_foods
        }
        changes: dict[str, Any] = {}
        if food_id is not None and (food_id != meal.food_id or portion != meal.portion or is_extra_changed):
            food = await self._foods.get(food_id)
            if food is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=FOOD_NOT_FOUND_DETAIL)
            food_values = {key: getattr(food, key) for key in NUTRIENT_KEYS}
            extra_foods = saved_extra_foods
            if is_extra_changed:
                extra_foods = await self._extra_foods(data.extra_food_ids or [], saved_extra_foods)
            total = add_extra_foods(nutrient_snapshot(food_values, portion), extra_foods)
            changes = {
                "food_id": food.id,
                "portion": portion,
                "nutrients": json_numbers(total),
                "extra_foods": extra_foods or None,
            }
        if eaten_at is not None:
            changes["eaten_at"] = eaten_at  # KST로 맞춰 저장 (DB 드라이버가 시간대를 버림)
        if changes and not await self._meals.update_if_selectable(meal.id, meal.user_id, changes):
            await self._raise_not_selectable(meal)
        updated = await self._meals.get_owned(meal.id, meal.user_id)
        if updated is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=MEAL_NOT_FOUND_DETAIL)
        return await self.get_detail(updated)

    async def _extra_foods(self, food_ids: list[int], saved: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """같이 먹은 밥과 반찬을 저장할 모양으로 (각각 1인분, 보낸 순서). 없는 음식이 있으면 404.

        이미 저장된 음식은 저장할 때 값을 그대로 쓰고, 새로 고른 음식만 foods에서 읽음.
        """
        extra_by_id = {extra["food_id"]: extra for extra in saved}
        new_ids = [food_id for food_id in food_ids if food_id not in extra_by_id]
        foods = await self._foods.get_many(new_ids)
        if len(foods) != len(new_ids):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=FOOD_NOT_FOUND_DETAIL)
        for food in foods.values():
            values = nutrient_snapshot({key: getattr(food, key) for key in NUTRIENT_KEYS}, Decimal(1))
            extra_by_id[food.id] = {"food_id": food.id, "name": food.display_name, "nutrients": json_numbers(values)}
        return [extra_by_id[food_id] for food_id in food_ids]

    async def delete(self, meal: Meal) -> None:
        """10-7 지우기. 분석 중에도 됨 (워커는 행이 없으면 건너뜀). 사진은 행을 지운 뒤에, 실패하면 경고 로그만."""
        if not await self._meals.delete_owned(meal.id, meal.user_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=MEAL_NOT_FOUND_DETAIL)
        try:
            await run_in_threadpool(meal_storage.delete, meal.image_url)
        except Exception as error:  # 저장소 오류 종류가 여럿. 남은 사진은 정리 작업 대상, 키는 로그에 안 남김
            logger.warning("식단 %s 사진 지우기 실패: %s", meal.id, type(error).__name__)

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


def extra_food_summaries(meal: Meal) -> list[dict[str, Any]]:
    """10-3·10-4 응답의 밥과 반찬. 저장할 때 이름과 열량을 그대로 (foods를 다시 조회하지 않음)."""
    return [
        {"food_id": extra["food_id"], "name": extra["name"], "kcal": extra["nutrients"]["kcal"]}
        for extra in meal.extra_foods or []
    ]


def food_summary(food: Food) -> dict[str, Any]:
    """10-4 후보·food 공통 필드 (후보는 kcal, food는 id를 더 붙임)."""
    return {
        "name": food.name,
        "model_label": food.model_label,
        "serving_size": to_number(food.serving_size),
        "serving_unit": food.serving_unit,
    }


def kst_day_range(day: date) -> tuple[datetime, datetime]:
    """10-3 그날 KST 0시 ~ 다음 날 0시. DB는 UTC로 바꿔 비교하므로 두 경계 모두 UTC로 나타낼 수 있어야 함.

    9999-12-31(다음 날 0시를 못 만듦), 0001-01-01(KST 0시가 UTC로는 0년)은 OverflowError → 500이 아니라
    날짜 형식 오류와 같은 FastAPI 기본 422 (10-1 eaten_at과 같은 처리, #391 리뷰)
    """
    try:
        start = datetime.combine(day, time.min, tzinfo=KST)
        end = start + timedelta(days=1)
        start.astimezone(UTC)
        end.astimezone(UTC)
    except OverflowError as error:
        raise RequestValidationError(
            [{"type": "value_error", "loc": ("query", "date"), "msg": "조회할 수 없는 날짜예요.", "input": None}]
        ) from error
    return start, end


def photo_url(meal_id: int, key: str) -> str:
    """응답 image_url (10-3·10-4) : 저장 키로 만든 서명 URL (R2 10분, 로컬은 /api/v1/media/{키}). 동기 함수.

    키 형식이 아니거나 서명에 실패하면 그 식단만 빈 문자열 (image_url은 늘 문자열이라는 프론트 계약 유지,
    MealPhoto는 빈 주소면 사진 자리를 그림). 저장 키·서명 URL·오류 문구는 로그에 남기지 않음 (식단 id와 오류 종류만)
    """
    if not key:
        return ""  # 사진 없이 넣은 식단 (데모 시드, 12/17). 잘못된 키가 아니라서 경고 없이 사진 자리만
    try:
        return meal_storage.signed_url(key)
    except Exception as error:  # noqa: BLE001 - 사진 주소 하나 때문에 목록·상세 전체가 실패하지 않게
        logger.warning("식단 %s 사진 주소를 만들지 못해 빈 주소로 응답 (%s)", meal_id, type(error).__name__)
        return ""


def is_food_suspect(meal_status: MealStatus, candidates: list[dict[str, Any]] | None) -> bool:
    """워커가 음식 사진이 아닌 것 같다고 본 식단인지 (10-4, 14-1). candidates는 DB에 저장된 값"""
    return meal_status == MealStatus.COMPLETED and candidates == []


def photo_urls(meals: list[tuple[int, str]]) -> list[str]:
    """10-3 목록의 사진 주소를 한 번의 스레드 호출로 (식단마다 스레드를 오가지 않게)."""
    return [photo_url(meal_id, key) for meal_id, key in meals]


def to_number(value: Decimal | None) -> float | None:
    """Decimal → JSON 숫자 (null은 null)."""
    return None if value is None else float(value)


def json_numbers(values: Mapping[str, Any]) -> dict[str, Any]:
    """Decimal 값만 float로 (JSONField 저장·응답용, Tortoise JSON 인코더는 Decimal을 못 씀)."""
    return {key: float(value) if isinstance(value, Decimal) else value for key, value in values.items()}
