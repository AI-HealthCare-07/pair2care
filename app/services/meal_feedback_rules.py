"""10장 식단 영양 규칙 (api.md 10-5 스냅샷 · 10-9 피드백, 11/20 확정). DB 없이 쓰는 순수 함수.

반올림은 전부 Decimal ROUND_HALF_UP 소수 첫째 자리 (#82·#143).
  - 파이썬 round()는 은행가 반올림이라 23.25 → 23.2가 됨
  - float 곱셈·Decimal(float)은 518.1 × 1.5처럼 0.05 경계에서 내림될 수 있음 → Decimal(str(값))로 바꿔 계산
  - level 판정은 퍼센트를 먼저 소수 첫째 자리로 만든 뒤 비교 (나트륨 665.0mg = 33.25% → 33.3% → MEAL_HIGH)
"""

from collections.abc import Iterable, Mapping
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Any, Final, Protocol, TypedDict

from app.services.health_log_rules import KST

ONE_DECIMAL: Final = Decimal("0.1")
ZERO: Final = Decimal("0")

NUTRIENT_KEYS: Final = ("kcal", "carbs_g", "sugar_g", "sodium_mg", "protein_g", "fat_g")
FEEDBACK_KEYS: Final = ("sodium_mg", "sugar_g", "carbs_g")  # 응답 items 순서

# 식약처 1일 영양성분 기준치 (2,000kcal 기준, 질환별 차이 없음)
DAILY_REFERENCE: Final[dict[str, Decimal]] = {
    "sodium_mg": Decimal("2000"),
    "sugar_g": Decimal("100"),
    "carbs_g": Decimal("324"),
}
MEAL_HIGH_PERCENT: Final = Decimal("33.3")  # 이 끼니가 하루 기준치의 1/3 이상
DAILY_OVER_PERCENT: Final = Decimal("100.0")  # 이 끼니까지 누적이 이 값 초과
FEEDBACK_BASIS: Final = "2,000kcal 기준 · 기록한 끼니 기준"

NutrientValue = Decimal | float | int | None


class FeedbackLevel(StrEnum):
    OK = "OK"
    MEAL_HIGH = "MEAL_HIGH"
    DAILY_OVER = "DAILY_OVER"


class ItemJudgement(TypedDict):
    meal_percent: Decimal | None
    percent: Decimal | None
    level: FeedbackLevel | None


class FeedbackItem(TypedDict):
    key: str
    meal_value: Decimal | None
    meal_percent: Decimal | None
    running_total: Decimal | None
    daily_reference: Decimal
    percent: Decimal | None
    level: FeedbackLevel | None


class MealNutrients(Protocol):
    """누적 계산에 필요한 식단 한 건. nutrients가 None이면 음식을 고르지 않은 식단."""

    @property
    def id(self) -> int: ...

    @property
    def eaten_at(self) -> datetime: ...

    @property
    def nutrients(self) -> Mapping[str, NutrientValue] | None: ...


def as_kst(value: datetime) -> datetime:
    """KST 시각. 시간대가 없는 값(DB에서 읽은 값, timezone=Asia/Seoul)은 KST로 보고, 있는 값은 KST로 바꿈."""
    if value.tzinfo is None:
        return value.replace(tzinfo=KST)
    return value.astimezone(KST)


def round_one_decimal(value: Decimal) -> Decimal:
    """소수 첫째 자리, 0.05는 올림."""
    return value.quantize(ONE_DECIMAL, rounding=ROUND_HALF_UP)


def to_decimal(value: Decimal | float | int) -> Decimal:
    """float를 Decimal(x)로 바로 바꾸면 518.1이 518.0999…가 되므로 str을 거침."""
    return Decimal(str(value))


def nutrient_snapshot(food: Mapping[str, NutrientValue], portion: Decimal) -> dict[str, Decimal | None]:
    """10-5 저장용 nutrients = foods 1인분 값 × portion. null은 null 그대로."""
    snapshot: dict[str, Decimal | None] = {}
    for key in NUTRIENT_KEYS:
        value = food[key]
        snapshot[key] = None if value is None else round_one_decimal(to_decimal(value) * portion)
    return snapshot


def add_extra_foods(
    nutrients: Mapping[str, NutrientValue], extra_foods: Iterable[Mapping[str, Any]]
) -> dict[str, Decimal | None]:
    """고른 음식 값에 밥과 반찬을 더한 끼니 합계. 하나라도 null인 영양소는 null (적은 값을 맞는 값처럼 보이지 않게)."""
    extras = list(extra_foods)
    return {
        key: _combine(nutrients.get(key), [extra["nutrients"].get(key) for extra in extras], 1) for key in nutrients
    }


def chosen_food_nutrients(
    total: Mapping[str, NutrientValue], extra_foods: Iterable[Mapping[str, Any]] | None
) -> dict[str, Decimal | None]:
    """끼니 합계에서 밥과 반찬을 뺀, 고른 음식 하나의 값. 예전 기록(extra_foods가 null)은 합계 그대로."""
    extras = list(extra_foods or [])
    return {key: _combine(total.get(key), [extra["nutrients"].get(key) for extra in extras], -1) for key in total}


def _combine(value: NutrientValue, others: list[NutrientValue], sign: int) -> Decimal | None:
    if value is None:
        return None
    result = to_decimal(value)
    for other in others:
        if other is None:
            return None
        result += sign * to_decimal(other)
    return result


def percent_of_daily(key: str, value: Decimal) -> Decimal:
    """하루 기준치 대비 퍼센트 (소수 첫째 자리)."""
    return round_one_decimal(value / DAILY_REFERENCE[key] * 100)


def judge_item(key: str, meal_value: Decimal | None, running_total: Decimal | None) -> ItemJudgement:
    """10-9 항목 하나의 meal_percent·percent·level. 값이 null이면 셋 다 null."""
    if meal_value is None or running_total is None:
        return {"meal_percent": None, "percent": None, "level": None}
    meal_percent = percent_of_daily(key, meal_value)
    percent = percent_of_daily(key, running_total)
    level: FeedbackLevel
    if percent > DAILY_OVER_PERCENT:
        level = FeedbackLevel.DAILY_OVER
    elif meal_percent >= MEAL_HIGH_PERCENT:
        level = FeedbackLevel.MEAL_HIGH
    else:
        level = FeedbackLevel.OK
    return {"meal_percent": meal_percent, "percent": percent, "level": level}


def day_totals(chosen_nutrients: Iterable[Mapping[str, Any]]) -> dict[str, Decimal]:
    """10-3 daily_total : 음식을 고른 식단들의 영양값 6개 합. null은 0, 소수 첫째 자리 (프론트 meals.mock.ts와 같음).

    고른 식단이 없으면 모두 0.0 (프론트 계약상 daily_total은 늘 객체). 고른 식단만 넘기는 건 부르는 쪽 몫
    """
    totals = dict.fromkeys(NUTRIENT_KEYS, ZERO)
    for nutrients in chosen_nutrients:
        for key in NUTRIENT_KEYS:
            value = nutrients.get(key)
            if value is not None:
                totals[key] += to_decimal(value)
    return {key: round_one_decimal(total) for key, total in totals.items()}


def running_totals(meals: Iterable[MealNutrients], target_meal_id: int) -> dict[str, Decimal]:
    """10-9 이 끼니까지 누적. 같은 KST 날짜·음식을 고른 식단 중 (eaten_at, id)가 이 끼니 이하만 더함.

    앞 끼니 값이 null이면 0으로 더함 (프론트 meals.mock.ts와 같음).
    """
    meal_list = list(meals)
    target = next((meal for meal in meal_list if meal.id == target_meal_id), None)
    if target is None:
        raise ValueError(f"meal {target_meal_id} is not in meals")
    target_eaten_at = as_kst(target.eaten_at)
    target_day = target_eaten_at.date()
    target_order = (target_eaten_at, target.id)

    totals = dict.fromkeys(FEEDBACK_KEYS, ZERO)
    for meal in meal_list:
        nutrients = meal.nutrients
        if nutrients is None:
            continue
        eaten_at = as_kst(meal.eaten_at)
        if eaten_at.date() != target_day or (eaten_at, meal.id) > target_order:
            continue
        for key in FEEDBACK_KEYS:
            value = nutrients.get(key)
            if value is not None:
                totals[key] += to_decimal(value)
    return {key: round_one_decimal(total) for key, total in totals.items()}


def feedback_items(nutrients: Mapping[str, NutrientValue], totals: Mapping[str, Decimal]) -> list[FeedbackItem]:
    """10-9 응답 items (나트륨 → 당류 → 탄수화물). totals는 running_totals() 결과.

    이 끼니 값이 null이면 key·daily_reference 말고 모두 null (프론트 meals.ts 타입·mock과 같음).
    """
    items: list[FeedbackItem] = []
    for key in FEEDBACK_KEYS:
        value = nutrients.get(key)
        meal_value = None if value is None else to_decimal(value)
        running_total = None if meal_value is None else totals[key]
        judgement = judge_item(key, meal_value, running_total)
        items.append(
            {
                "key": key,
                "meal_value": meal_value,
                "meal_percent": judgement["meal_percent"],
                "running_total": running_total,
                "daily_reference": DAILY_REFERENCE[key],
                "percent": judgement["percent"],
                "level": judgement["level"],
            }
        )
    return items
