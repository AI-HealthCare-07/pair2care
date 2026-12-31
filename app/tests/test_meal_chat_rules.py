"""식단 챗봇 Tool(meal_record, food_facts)이 넘길 facts 규칙 (DB, LLM 없이 도는 순수 테스트).

근거: #318 Tool 계약 4장 facts 규칙, #319 공통 틀 4절 숫자 대조, api.md 10-9, 식단 Tool 문서(12/9 지연 님 의견 반영).
음식 1인분 값은 foods_seed_20261126.csv와 같음.
"""

import re
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pytest

from app.models.meals import MealStatus
from app.services.health_log_rules import KST
from app.services.meal_chat_rules import (
    RANK_EXCLUDED_LABELS,
    CatalogFood,
    FeedbackKey,
    RankOrder,
    catalog_from_foods,
    day_window,
    food_facts_fallback,
    food_names_by_id,
    food_rank,
    food_reference,
    food_values,
    meal_record_day,
    meal_record_fallback,
    meal_record_last_meal,
    resolve_day,
)
from scripts.seed_foods import EXPECTED_MODEL_LABELS

YUKGAEJANG_ID = 1
JJAMPPONG_ID = 2
FOOD_NAMES = {YUKGAEJANG_ID: "육개장", JJAMPPONG_ID: "짬뽕"}

YUKGAEJANG = {"sodium_mg": 844.2, "sugar_g": 3.2, "carbs_g": 6.3}
JJAMPPONG = {"sodium_mg": 1950.0, "sugar_g": 9.6, "carbs_g": 149.2}

DAY = date(2026, 12, 9)


@dataclass
class FakeMeal:
    id: int
    eaten_at: datetime
    food_id: int | None = None
    nutrients: dict[str, Any] | None = None
    status: MealStatus = MealStatus.COMPLETED
    portion: Decimal = field(default_factory=lambda: Decimal("1.0"))
    extra_foods: list[dict[str, Any]] | None = None


def at(hour: int, minute: int = 0, day: date = DAY) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=KST)


def test_day_totals_with_reference_and_percent() -> None:
    """하루 합계는 고른 끼니를 더해 기준치와 퍼센트를 같이 준다."""
    meals = [
        FakeMeal(1, at(8), YUKGAEJANG_ID, YUKGAEJANG),
        FakeMeal(2, at(12, 30), JJAMPPONG_ID, JJAMPPONG),
    ]

    result = meal_record_day(meals, FOOD_NAMES, DAY)

    assert result.status == "ok"
    totals = [(item["key"], item["total"], item["daily_reference"], item["percent"]) for item in result.facts["items"]]
    assert totals == [
        ("sodium_mg", 2794.2, 2000.0, 139.7),
        ("sugar_g", 12.8, 100.0, 12.8),
        ("carbs_g", 155.5, 324.0, 48.0),
    ]


def item_of(result: Any, key: str) -> dict[str, Any]:
    return next(item for item in result.facts["items"] if item["key"] == key)


def test_day_over_by_or_remaining_without_sign() -> None:
    """하루 기준을 넘으면 넘은 양을 안 넘으면 남은 양을 부호 없이 준다."""
    meals = [
        FakeMeal(1, at(8), YUKGAEJANG_ID, YUKGAEJANG),
        FakeMeal(2, at(12, 30), JJAMPPONG_ID, JJAMPPONG),
    ]

    result = meal_record_day(meals, FOOD_NAMES, DAY)

    sodium = item_of(result, "sodium_mg")
    assert sodium["judgment"] == "하루 기준을 넘음"
    assert sodium["over_by"] == 794.2
    assert "remaining" not in sodium
    sugar = item_of(result, "sugar_g")
    assert sugar["judgment"] == "하루 기준 안"
    assert sugar["remaining"] == 87.2
    assert "over_by" not in sugar


def test_day_never_uses_meal_high_judgment() -> None:
    """하루 합계에는 한 끼 문장을 쓰지 않는다."""
    # 짬뽕 한 끼만: 나트륨 97.5%는 한 끼로는 3분의 1 이상이지만 하루 합계 판정은 "기준 안"
    meals = [FakeMeal(2, at(12, 30), JJAMPPONG_ID, JJAMPPONG)]

    result = meal_record_day(meals, FOOD_NAMES, DAY)

    assert item_of(result, "sodium_mg")["judgment"] == "하루 기준 안"


def test_day_rounded_100_percent_is_ok_with_zero_remaining() -> None:
    """반올림하면 100퍼센트인 경계는 기준 안이고 남은 양은 0이다."""
    # 2000.4mg = 100.02% → 소수 첫째 100.0% → 넘지 않음. 기준치 − 합계를 그대로 빼면 −0.4가 됨
    meals = [FakeMeal(1, at(8), YUKGAEJANG_ID, {"sodium_mg": 2000.4, "sugar_g": 0, "carbs_g": 0})]

    result = meal_record_day(meals, FOOD_NAMES, DAY)

    sodium = item_of(result, "sodium_mg")
    assert sodium["percent"] == 100.0
    assert sodium["judgment"] == "하루 기준 안"
    assert sodium["remaining"] == 0.0


def test_day_null_nutrient_adds_zero() -> None:
    """영양값이 없는 항목은 0으로 더한다."""
    # 닭개장 탄수화물처럼 null인 값 (10-9 running_totals와 같음)
    meals = [
        FakeMeal(1, at(8), YUKGAEJANG_ID, YUKGAEJANG),
        FakeMeal(2, at(12), JJAMPPONG_ID, {"sodium_mg": 1503.6, "sugar_g": 2.9, "carbs_g": None}),
    ]

    result = meal_record_day(meals, FOOD_NAMES, DAY)

    assert item_of(result, "carbs_g")["total"] == 6.3


def test_day_nutrient_null_in_every_meal_has_no_numbers() -> None:
    """센 끼니 모두 값이 없는 영양소는 0g, 기준 안으로 말하지 않고 정보 없음으로 준다 (#332 지희 님 리뷰)."""
    meals = [
        FakeMeal(1, at(8), YUKGAEJANG_ID, {"sodium_mg": 844.2, "sugar_g": 3.2, "carbs_g": None}),
        FakeMeal(2, at(12), JJAMPPONG_ID, {"sodium_mg": 1950.0, "sugar_g": 9.6, "carbs_g": None}),
    ]

    result = meal_record_day(meals, FOOD_NAMES, DAY)

    assert item_of(result, "carbs_g") == {"key": "carbs_g", "judgment": "영양 정보 없음"}
    assert item_of(result, "sodium_mg")["total"] == 2794.2
    assert meal_record_fallback(result).endswith("탄수화물 정보 없음이에요.")


def test_day_counts_meal_with_food_while_reanalyzing() -> None:
    """음식을 고른 채 다시 분석 중인 끼니도 합계에 센다."""
    # 10-6 다시 분류로 food가 있는 채 PENDING이 될 수 있음. 10-3, 10-9는 상태를 안 보고 food만 봄
    meals = [
        FakeMeal(1, at(8), YUKGAEJANG_ID, YUKGAEJANG),
        FakeMeal(2, at(12), JJAMPPONG_ID, JJAMPPONG, status=MealStatus.PENDING),
    ]

    result = meal_record_day(meals, FOOD_NAMES, DAY)

    assert item_of(result, "sodium_mg")["total"] == 2794.2
    assert result.facts["counted_meals"] == "2끼"
    assert "not_counted" not in result.facts


def test_day_reports_not_counted_meals() -> None:
    """분석 중이거나 음식을 안 고른 끼니는 빠졌다고 같이 알린다."""
    meals = [
        FakeMeal(1, at(8), YUKGAEJANG_ID, YUKGAEJANG),
        FakeMeal(2, at(12), status=MealStatus.PROCESSING),
        FakeMeal(3, at(13), status=MealStatus.PENDING),
        FakeMeal(4, at(19), status=MealStatus.FAILED),
    ]

    result = meal_record_day(meals, FOOD_NAMES, DAY)

    assert result.facts["counted_meals"] == "1끼"
    # 답에 그대로 쓸 수 있는 문장 (LLM이 바꿔 쓰면 공통 틀이 끝에 또 붙여서, #331)
    assert result.facts["not_counted"] == [
        "분석 중인 2끼는 합계에 안 들어갔어요.",
        "음식을 안 고른 1끼는 합계에 안 들어갔어요.",
    ]
    assert item_of(result, "sodium_mg")["total"] == 844.2


@pytest.mark.parametrize(
    ("statuses", "reason"),
    [
        ([], "NO_RECORD"),
        ([MealStatus.PENDING, MealStatus.COMPLETED], "MEAL_ANALYZING"),
        ([MealStatus.COMPLETED, MealStatus.FAILED], "FOOD_NOT_SELECTED"),
    ],
)
def test_day_without_counted_meal_is_no_data(statuses: list[MealStatus], reason: str) -> None:
    """셀 끼니가 없으면 이유를 골라 no data로 준다."""
    meals = [FakeMeal(index, at(8 + index), status=meal_status) for index, meal_status in enumerate(statuses)]

    result = meal_record_day(meals, FOOD_NAMES, DAY)

    assert result.status == "no_data"
    assert result.reason == reason
    assert "items" not in result.facts


def test_day_date_and_meal_entries() -> None:
    """날짜와 끼니는 단위 붙은 문자열과 시간 음식 이름 양만 넣는다."""
    meals = [
        FakeMeal(2, at(12, 30), JJAMPPONG_ID, JJAMPPONG, portion=Decimal("0.5")),
        FakeMeal(1, at(8), YUKGAEJANG_ID, YUKGAEJANG),
        FakeMeal(3, at(19), status=MealStatus.PENDING),
    ]

    result = meal_record_day(meals, FOOD_NAMES, DAY)

    assert result.facts["date"] == "12월 9일"
    assert result.facts["meals"] == [
        {"time": "08:00", "food": "육개장", "portion": 1.0},
        {"time": "12:30", "food": "짬뽕", "portion": 0.5},
    ]


def test_resolve_day_and_kst_window() -> None:
    """어제는 오늘에서 하루 전이고 범위는 KST 자정부터 다음 자정 전까지다."""
    assert resolve_day(DAY, "today") == DAY
    assert resolve_day(date(2027, 1, 1), "yesterday") == date(2026, 12, 31)
    assert day_window(DAY) == (at(0), at(0, day=date(2026, 12, 10)))


def test_last_meal_matches_feedback_screen() -> None:
    """가장 최근 끼니는 화면 10 9와 같은 한 끼 퍼센트와 누적 판정을 준다. 그 전의 분석 중 끼니는 셈에서 빠짐."""
    meals = [
        FakeMeal(3, at(7), status=MealStatus.PENDING),
        FakeMeal(1, at(8), YUKGAEJANG_ID, YUKGAEJANG),
        FakeMeal(2, at(12, 30), JJAMPPONG_ID, JJAMPPONG),
    ]

    result = meal_record_last_meal(meals, FOOD_NAMES, DAY)

    assert result.status == "ok"
    assert result.facts["meals"] == [{"time": "12:30", "food": "짬뽕", "portion": 1.0}]
    sodium = item_of(result, "sodium_mg")
    assert (sodium["meal_value"], sodium["meal_percent"], sodium["total"], sodium["percent"]) == (
        1950.0,
        97.5,
        2794.2,
        139.7,
    )
    assert sodium["judgment"] == "하루 기준을 넘음"
    carbs = item_of(result, "carbs_g")
    assert (carbs["meal_percent"], carbs["percent"]) == (46.0, 48.0)
    assert carbs["judgment"] == "한 끼에 하루 기준의 3분의 1 이상"
    assert item_of(result, "sugar_g")["judgment"] == "하루 기준 안"


def test_extra_foods_are_named_with_the_meal() -> None:
    """같이 먹은 밥과 반찬도 이름을 준다. 값은 합계라서 음식 하나의 값처럼 말하지 않게 (12/24 지연 님)."""
    extra_foods = [
        {"food_id": 30, "name": "쌀밥", "nutrients": {}},
        {"food_id": 41, "name": "배추김치", "nutrients": {}},
    ]
    meals = [FakeMeal(1, at(8), YUKGAEJANG_ID, YUKGAEJANG, extra_foods=extra_foods)]

    result = meal_record_last_meal(meals, FOOD_NAMES, DAY)

    assert result.facts["meals"][0]["extra_foods"] == [
        {"food": "쌀밥", "portion": 1.0},
        {"food": "배추김치", "portion": 1.0},
    ]
    assert meal_record_fallback(result).startswith("12월 9일 08:00 육개장, 쌀밥, 배추김치 한 끼는")
    assert meal_record_day(meals, FOOD_NAMES, DAY).facts["meals"] == result.facts["meals"]


def test_last_meal_reports_not_counted_meals_in_running_total() -> None:
    """가장 최근 끼니도 누적(total, percent)을 주니까, 누적에서 빠진 앞 끼니를 같이 알린다 (#332 지연 님 리뷰)."""
    meals = [
        FakeMeal(1, at(8), status=MealStatus.PROCESSING),
        FakeMeal(2, at(10), status=MealStatus.FAILED),
        FakeMeal(3, at(12, 30), JJAMPPONG_ID, JJAMPPONG),
    ]

    result = meal_record_last_meal(meals, FOOD_NAMES, DAY)

    assert result.facts["not_counted"] == [
        "분석 중인 1끼는 합계에 안 들어갔어요.",
        "음식을 안 고른 1끼는 합계에 안 들어갔어요.",
    ]
    assert item_of(result, "sodium_mg")["total"] == 1950.0
    # 하루 합계 문장으로 바뀌지 않게 counted_meals는 넣지 않음. not_counted는 공통 틀이 붙임 (#331)
    assert "counted_meals" not in result.facts
    assert meal_record_fallback(result).startswith("12월 9일 12:30 짬뽕 한 끼는")


def test_last_meal_without_uncounted_meal_has_no_not_counted() -> None:
    """빠진 끼니가 없으면 not_counted 키를 넣지 않는다."""
    meals = [FakeMeal(1, at(8), YUKGAEJANG_ID, YUKGAEJANG), FakeMeal(2, at(12), JJAMPPONG_ID, JJAMPPONG)]

    result = meal_record_last_meal(meals, FOOD_NAMES, DAY)

    assert "not_counted" not in result.facts


def test_last_meal_tie_breaks_by_id() -> None:
    """같은 시각이면 id가 큰 끼니가 가장 최근이다."""
    meals = [
        FakeMeal(5, at(12), JJAMPPONG_ID, JJAMPPONG),
        FakeMeal(4, at(12), YUKGAEJANG_ID, YUKGAEJANG),
    ]

    result = meal_record_last_meal(meals, FOOD_NAMES, DAY)

    assert result.facts["meals"][0]["food"] == "짬뽕"


def test_last_meal_null_nutrient_has_no_numbers() -> None:
    """가장 최근 끼니에 없는 영양값은 숫자 없이 정보 없음으로 준다."""
    meals = [FakeMeal(1, at(8), YUKGAEJANG_ID, {"sodium_mg": 1503.6, "sugar_g": 2.9, "carbs_g": None})]

    result = meal_record_last_meal(meals, FOOD_NAMES, DAY)

    assert item_of(result, "carbs_g") == {"key": "carbs_g", "judgment": "영양 정보 없음"}


@pytest.mark.parametrize(
    ("latest_status", "reason"),
    [
        (MealStatus.PENDING, "MEAL_ANALYZING"),
        (MealStatus.PROCESSING, "MEAL_ANALYZING"),
        (MealStatus.COMPLETED, "FOOD_NOT_SELECTED"),
        (MealStatus.FAILED, "FOOD_NOT_SELECTED"),
    ],
)
def test_last_meal_latest_meal_without_food_is_no_data(latest_status: MealStatus, reason: str) -> None:
    """가장 최근 끼니가 아직 음식이 없으면 그 전 끼니로 답하지 않는다 (점심을 물었는데 아침 얘기가 나가지 않게)."""
    meals = [
        FakeMeal(1, at(8), YUKGAEJANG_ID, YUKGAEJANG),
        FakeMeal(2, at(12, 30), status=latest_status),
    ]

    result = meal_record_last_meal(meals, FOOD_NAMES, DAY)

    assert (result.status, result.reason) == ("no_data", reason)
    assert "meals" not in result.facts


def test_last_meal_without_counted_meal_is_no_data() -> None:
    """가장 최근 끼니도 셀 끼니가 없으면 no data다."""
    result = meal_record_last_meal([FakeMeal(1, at(8), status=MealStatus.PROCESSING)], FOOD_NAMES, DAY)

    assert (result.status, result.reason) == ("no_data", "MEAL_ANALYZING")


def catalog_food(
    label: str, sodium: float | None, sugar: float | None, carbs: float | None, mfds_name: str = ""
) -> CatalogFood:
    """label은 분류 모델 이름(화면 이름), mfds_name은 식약처 행 이름 (운영 foods.name, 4종이 다름)."""
    nutrients = {
        "kcal": None,
        "protein_g": None,
        "fat_g": None,
        "sodium_mg": sodium,
        "sugar_g": sugar,
        "carbs_g": carbs,
    }
    return CatalogFood(name=mfds_name or label, model_label=label, nutrients=nutrients)


def search_food(name: str, sodium: float | None, sugar: float | None, carbs: float | None) -> CatalogFood:
    """검색으로만 고르는 음식. 사진으로 못 알아봐서 model_label이 비어 있음."""
    return replace(catalog_food(name, sodium, sugar, carbs), model_label=None)


CATALOG = [
    catalog_food("짬뽕", 1950.0, 9.6, 149.2),
    catalog_food("칼국수", 947.2, 1.1, 103.1),
    catalog_food("콩나물국", 230.0, 0.2, 1.2),
    catalog_food("순두부찌개", 515.7, 1.9, 4.5, mfds_name="김치순두부_해물"),
    catalog_food("갈비탕", 518.1, 1.0, 18.0),
    catalog_food("닭개장", 1503.6, 2.9, None, mfds_name="육개장_간편조리세트_닭개장"),
]
# 순위에 끼면 바로 드러나게 가장 낮은 값, 가장 높은 값, 빈 값을 섞음
MIXED_CATALOG = [
    search_food("흰쌀밥", 0.0, 0.0, 0.0),
    *CATALOG,
    search_food("뼈다귀해장국", 2472.0, 120.0, 400.0),
    search_food("부대찌개", 1700.0, None, None),
]


def food_item(food: dict[str, Any], key: str) -> dict[str, Any]:
    return next(item for item in food["items"] if item["key"] == key)


def test_food_values_compare_named_foods() -> None:
    """음식 이름으로 1인분 값과 하루 기준치 퍼센트를 준다."""
    result = food_values(["짬뽕", "칼국수"], Decimal("1.0"), None, CATALOG)

    assert result.status == "ok"
    assert result.facts["portion"] == "1인분"
    jjamppong, kalguksu = result.facts["foods"]
    assert jjamppong["food"] == "짬뽕"
    assert food_item(jjamppong, "sodium_mg") == {
        "key": "sodium_mg",
        "value": 1950.0,
        "daily_reference": 2000.0,
        "percent": 97.5,
    }
    assert food_item(kalguksu, "sodium_mg")["percent"] == 47.4


def test_food_values_say_which_food_is_higher() -> None:
    """음식이 둘 이상이면 많은 순서를 서버가 문장으로 정함. 하나뿐이거나 값이 없거나 같으면 말하지 않음 (12/25 멘토링)."""
    result = food_values(["칼국수", "짬뽕"], Decimal("1.0"), "sodium_mg", CATALOG)
    assert result.facts["comparison"] == ["많은 순서(나트륨) : 짬뽕, 칼국수"]

    assert "comparison" not in food_values(["짬뽕"], Decimal("1.0"), "sodium_mg", CATALOG).facts
    assert "comparison" not in food_values(["닭개장", "짬뽕"], Decimal("1.0"), "carbs_g", CATALOG).facts
    same = replace(next(food for food in CATALOG if food.name == "짬뽕"), name="짬뽕2", model_label="짬뽕2")
    assert "comparison" not in food_values(["짬뽕", "짬뽕2"], Decimal("1.0"), "sodium_mg", [*CATALOG, same]).facts


def test_food_values_say_how_much_they_differ() -> None:
    """차이는 답에 보이는 값끼리 서버가 뺌. 순서를 바꿔 물어도 같고, 값이 없으면 말하지 않음 (12/26 QA 01, 08)."""
    ask = lambda *names, key="sodium_mg", foods=CATALOG: food_values(names, Decimal("1.0"), key, foods)  # noqa: E731
    result = ask("칼국수", "짬뽕")
    assert result.facts["difference"] == ask("짬뽕", "칼국수").facts["difference"]
    jjamppong, kalguksu = (food_item(food, "sodium_mg")["value"] for food in ask("짬뽕", "칼국수").facts["foods"])
    assert result.facts["difference"] == [f"나트륨은 짬뽕이 칼국수보다 {round(jjamppong - kalguksu, 1):g}mg 많아요."]
    assert food_facts_fallback(result).endswith(result.facts["difference"][0])

    assert "difference" not in ask("짬뽕").facts
    assert "difference" not in ask("닭개장", "짬뽕", key="carbs_g").facts
    same = replace(next(food for food in CATALOG if food.name == "짬뽕"), name="짬뽕2", model_label="짬뽕2")
    assert len(ask("짬뽕", "짬뽕2", foods=[*CATALOG, same]).facts["difference"]) == 1
    assert "같아요" in ask("짬뽕", "짬뽕2", foods=[*CATALOG, same]).facts["difference"][0]
    assert len(ask("짬뽕", "칼국수", "갈비탕").facts["difference"]) == 3  # 셋이면 둘씩


def test_food_values_portion_matches_saved_snapshot() -> None:
    """양을 곱한 값은 10-5 저장값과 같은 반올림 (갈비탕 518.1 x 1.5 = 777.2)."""
    result = food_values(["갈비탕"], Decimal("1.5"), "sodium_mg", CATALOG)

    galbitang = result.facts["foods"][0]
    assert result.facts["portion"] == "1.5인분"
    assert galbitang["items"] == [{"key": "sodium_mg", "value": 777.2, "daily_reference": 2000.0, "percent": 38.9}]


def test_food_values_null_nutrient_has_no_numbers() -> None:
    """값이 없는 영양소는 숫자 없이 정보 없음."""
    result = food_values(["닭개장"], Decimal("1.0"), "carbs_g", CATALOG)

    assert result.facts["foods"][0]["items"] == [{"key": "carbs_g", "judgment": "영양 정보 없음"}]


@pytest.mark.parametrize("name", ["칼 국수", " 칼국수 ", "김치순두부_해물"])
def test_food_values_match_ignores_spaces_and_accepts_mfds_name(name: str) -> None:
    """공백이 달라도, 식약처 이름으로 불러도 같은 음식."""
    result = food_values([name], Decimal("1.0"), None, CATALOG)

    assert result.status == "ok"


@pytest.mark.parametrize(
    ("asked", "found"),
    [
        ("돈까스", "돈가스"),
        ("치즈 돈까스", "치즈돈가스"),
        ("자장면", "짜장면"),
        ("간자장", "간짜장"),
        ("순댓국밥", "순대국밥"),
        ("떡만둣국", "떡만두국"),
        ("북엇국", "북어국"),
        ("쭈꾸미볶음", "주꾸미볶음"),
        ("계란말이", "달걀말이"),
        ("물냉면", "냉면"),
        ("계란후라이", "달걀프라이"),
        ("쇠고기국밥", "소고기국밥"),
        ("김치찌게", "김치찌개"),
        ("떡볶기", "떡볶이"),
    ],
)
def test_food_values_accepts_other_spellings(asked: str, found: str) -> None:
    """표기만 다른 이름도 찾고, 답에는 foods 이름을 넣는다 ("떡만둣국"은 운영 확인 12/14)."""
    names = ["돈가스", "치즈돈가스", "짜장면", "간짜장", "순대국밥", "북어국", "주꾸미볶음", "달걀말이"]
    names += ["달걀프라이", "소고기국밥", "김치찌개", "떡볶이"]
    catalog = [search_food(name, 100.0, 1.0, 1.0) for name in names]
    catalog += [catalog_food("떡만두국", 1306.5, 2.0, 80.4), catalog_food("냉면", 1000.0, 1.0, 1.0, "냉면_물냉면")]

    result = food_values([asked], Decimal("1.0"), "sodium_mg", catalog)

    assert result.status == "ok"
    assert result.facts["foods"][0]["food"] == found


def test_food_values_prefers_exact_name_over_other_spelling() -> None:
    """쓴 이름 그대로 있는 음식이 먼저. 표기를 바꾼 이름은 없을 때만 본다."""
    catalog = [search_food("달걀빵", 100.0, 1.0, 1.0), search_food("계란빵", 200.0, 1.0, 1.0)]

    result = food_values(["계란빵"], Decimal("1.0"), "sodium_mg", catalog)

    assert result.facts["foods"][0]["food"] == "계란빵"


def test_food_values_other_spelling_still_needs_whole_name() -> None:
    """표기를 바꾼 뒤에도 이름이 똑같아야 한다. 일부만 같은 다른 음식 값으로 답하지 않는다."""
    result = food_values(["계란찜"], Decimal("1.0"), None, [search_food("달걀말이", 100.0, 1.0, 1.0)])

    assert (result.status, result.reason) == ("no_data", "NOT_IN_CATALOG")


def test_food_values_unknown_name_is_not_in_catalog_without_echoing_input() -> None:
    """모르는 이름이 하나라도 있으면 NOT_IN_CATALOG. 입력 이름은 facts에 다시 넣지 않음 (#318 4장 5번)."""
    result = food_values(["짬뽕", "마라탕 010-1234"], Decimal("1.0"), None, CATALOG)

    assert (result.status, result.reason) == ("no_data", "NOT_IN_CATALOG")
    assert result.facts == {}


def test_food_rank_top_three_skipping_null_and_ties_by_name() -> None:
    """적은 순, 많은 순 상위 3개. 값이 없는 음식은 빼고 같으면 이름 순."""
    low = food_rank("carbs_g", "low", CATALOG)
    high = food_rank("sodium_mg", "high", CATALOG)

    assert [food["food"] for food in low.facts["foods"]] == ["콩나물국", "순두부찌개", "갈비탕"]
    assert low.facts["order"] == "적은 순"
    assert high.facts["foods"][0] == {"rank": 1, "food": "짬뽕", "value": 1950.0, "percent": 97.5}
    assert [food["food"] for food in high.facts["foods"]] == ["짬뽕", "닭개장", "칼국수"]


@pytest.mark.parametrize("nutrient", ["sodium_mg", "sugar_g", "carbs_g"])
@pytest.mark.parametrize("order", ["low", "high"])
def test_food_rank_counts_only_foods_with_model_label(nutrient: FeedbackKey, order: RankOrder) -> None:
    """검색용 음식이 섞여도 사진으로 알아보는 음식만 셀 때와 순위가 똑같다."""
    assert food_rank(nutrient, order, MIXED_CATALOG) == food_rank(nutrient, order, CATALOG)


def test_food_rank_leaves_out_rice_and_side_dishes() -> None:
    """밥과 반찬도 사진으로 알아보지만 순위에는 안 나온다. 나트륨 적은 음식이 쌀밥, 나물이 되지 않게 (12/31)."""
    extras = [catalog_food(label, 0, 0, 0) for label in sorted(RANK_EXCLUDED_LABELS)]

    assert RANK_EXCLUDED_LABELS <= EXPECTED_MODEL_LABELS
    assert food_rank("sodium_mg", "low", [*CATALOG, *extras]) == food_rank("sodium_mg", "low", CATALOG)


def test_food_rank_tells_scope_in_not_counted_only() -> None:
    """범위 문장은 not_counted에만 넣는다. 공통 틀이 답 끝에 붙여서 기본 문장에도 넣으면 두 번 나간다."""
    result = food_rank("sodium_mg", "low", MIXED_CATALOG)

    assert result.facts["not_counted"] == ["순위는 사진으로 알아보는 음식 중에서 밥과 반찬을 빼고 골랐어요."]
    assert "사진으로" not in food_facts_fallback(result)


def test_food_rank_rounds_value_like_values() -> None:
    """순위 값도 1인분 조회(values)처럼 소수 첫째로 반올림하고, 퍼센트는 반올림한 값으로 낸다 (#332 CodeRabbit)."""
    catalog = [catalog_food("짬뽕", 2274.99, 9.6, 149.2)]

    ranked = food_rank("sodium_mg", "high", catalog).facts["foods"][0]
    valued = food_values(["짬뽕"], Decimal("1.0"), "sodium_mg", catalog).facts["foods"][0]["items"][0]

    assert (ranked["value"], ranked["percent"]) == (2275.0, 113.8)
    assert (ranked["value"], ranked["percent"]) == (valued["value"], valued["percent"])


def test_food_rank_says_one_serving_basis() -> None:
    """순위는 늘 1인분 기준이라 facts에 기준을 같이 넣는다 (LLM이 1.5인분으로 말하지 않게)."""
    result = food_rank("sodium_mg", "low", CATALOG)

    assert result.facts["portion"] == "1인분"


def test_food_values_answer_with_model_label_not_mfds_name() -> None:
    """식약처 이름으로 불러도 답에는 화면과 같은 분류 모델 이름을 넣는다."""
    result = food_values(["김치순두부_해물", "닭개장"], Decimal("1.0"), "sodium_mg", CATALOG)

    assert [entry["food"] for entry in result.facts["foods"]] == ["순두부찌개", "닭개장"]


def test_food_values_finds_food_without_model_label_by_name() -> None:
    """검색용 음식도 name으로 값을 물을 수 있고, 둘을 비교해도 하나로 합쳐지지 않는다."""
    result = food_values(["뼈다귀 해장국", "부대찌개", "짬뽕"], Decimal("1.0"), "sodium_mg", MIXED_CATALOG)

    assert result.status == "ok"
    assert [(entry["food"], entry["items"][0]["value"]) for entry in result.facts["foods"]] == [
        ("뼈다귀해장국", 2472.0),
        ("부대찌개", 1700.0),
        ("짬뽕", 1950.0),
    ]


def test_food_values_same_food_twice_is_listed_once() -> None:
    """같은 음식을 두 번 넘겨도(공백만 달라도) 한 번만 준다."""
    result = food_values(["짬뽕", "짬 뽕"], Decimal("1.0"), "sodium_mg", CATALOG)

    assert [entry["food"] for entry in result.facts["foods"]] == ["짬뽕"]


def test_food_reference_gives_daily_references_and_meal_share() -> None:
    """기준치 3개와 한 끼 3분의 1 기준."""
    result = food_reference()

    assert result.facts["items"] == [
        {"key": "sodium_mg", "daily_reference": 2000.0},
        {"key": "sugar_g", "daily_reference": 100.0},
        {"key": "carbs_g", "daily_reference": 324.0},
    ]
    assert result.facts["meal_high_percent"] == 33.3


def test_food_reference_explains_percent_meal_share_and_same_value() -> None:
    """정답지 C1, C3, C4 : %의 뜻, 한 끼 기준이 화면에 주는 것, 질환과 상관없이 같은 기준치를 문장으로 넘김 (api.md 10-9)."""
    notes = food_reference().facts["notes"]

    assert "기록한 끼니" in notes["percent_meaning"] and "100%" in notes["percent_meaning"]
    assert "33.3%" in notes["meal_high"] and "강조" in notes["meal_high"]
    # 33.3%는 "이상"이라 "넘었어요"로 읽히지 않게 (JUDGMENT_MEAL_HIGH와 같은 이유)
    assert "넘" not in notes["meal_high"]
    assert "모든 사용자에게 같은 값" in notes["same_for_everyone"]
    assert "임신 중이면 강조 안 함" in notes["same_for_everyone"]  # 진단 "예"여도 임신 중이면 강조 없음 (10-9)


def test_food_reference_fallback_says_notes() -> None:
    """LLM 답이 질문 속 숫자(105%)로 숫자 대조에 걸려도 기본 문장이 뜻을 답함."""
    result = food_reference()

    text = food_facts_fallback(result)

    assert all(note in text for note in result.facts["notes"].values())
    assert len(text) <= 300  # 답 확인 실패 경로는 기본 문장 길이를 다시 보지 않음 (OUT-1 300자)


def test_food_values_with_food_kind_name_lists_similar_foods() -> None:
    """정답지 D3 "국수 중에 뭐가 나아?" : 종류 이름은 음식이 아니라서 비슷한 음식 이름을 알려 줌."""
    result = food_values(["국수"], Decimal("1.0"), None, CATALOG)

    assert result.status == "no_data"
    assert "칼국수" in result.facts["similar_foods"]
    assert "칼국수" in food_facts_fallback(result)


def numbers_in(value: Any) -> set[Decimal]:
    """facts 안 숫자 전부 (문자열 속 숫자도, #318 4장 1번). 공통 틀 숫자 대조를 흉내 냄."""
    if isinstance(value, bool):
        return set()
    if isinstance(value, int | float):
        return {Decimal(str(value)).normalize()}
    if isinstance(value, str):
        return {Decimal(text).normalize() for text in re.findall(r"\d+(?:\.\d+)?", value)}
    if isinstance(value, dict):
        return set().union(*(numbers_in(item) for item in value.values())) if value else set()
    if isinstance(value, list):
        return set().union(*(numbers_in(item) for item in value)) if value else set()
    return set()


def test_meal_record_no_data_fallback_by_reason() -> None:
    """LLM 없이 reason별 기본 문장. 기록 없음은 그날 날짜를 넣음."""
    no_record = meal_record_day([], FOOD_NAMES, DAY)
    analyzing = meal_record_day([FakeMeal(1, at(8), status=MealStatus.PENDING)], FOOD_NAMES, DAY)
    not_selected = meal_record_day([FakeMeal(1, at(8), status=MealStatus.FAILED)], FOOD_NAMES, DAY)

    assert meal_record_fallback(no_record) == "12월 9일에 기록한 식단이 없어요."
    assert meal_record_fallback(analyzing) == "사진을 분석하고 있어요. 잠시 후 다시 물어봐 주세요."
    assert meal_record_fallback(not_selected) == "음식을 고르면 영양을 알려 드릴 수 있어요."


@pytest.mark.parametrize("names", [["마라탕"], ["짬뽕", "마라탕"], ["마라탕", "뼈다귀해장국"]])
def test_food_facts_not_in_catalog_fallback_does_not_list_foods(names: list[str]) -> None:
    """모르는 음식이 하나라도 있으면 음식 이름을 나열하지 않는다 (268개면 1,600자가 넘음)."""
    result = food_values(names, Decimal("1.0"), None, MIXED_CATALOG)

    assert food_facts_fallback(result) == (
        "물어본 음식 중에 아직 영양 정보가 없는 음식이 있어요. 다른 음식 이름으로 물어봐 주세요."
    )


SIMILAR_CATALOG = [
    catalog_food("짬뽕", 1950.0, 9.6, 149.2),
    *[search_food(f"{kind}국밥", 900.0, 1.0, 60.0) for kind in ("순대", "돼지", "콩나물", "소고기", "굴", "황태")],
    search_food("치즈돈가스", 900.0, 1.0, 60.0),
]


def test_food_facts_not_in_catalog_tells_similar_names() -> None:
    """모르는 이름이 다른 음식 이름에 들어 있으면 그 이름을 최대 5개까지 알려 준다. 값은 말하지 않는다."""
    result = food_values(["국밥"], Decimal("1.0"), None, SIMILAR_CATALOG)

    assert (result.status, result.reason) == ("no_data", "NOT_IN_CATALOG")
    assert result.facts == {"similar_foods": ["순대국밥", "돼지국밥", "콩나물국밥", "소고기국밥", "굴국밥"]}
    assert food_facts_fallback(result) == (
        "물어본 음식 중에 아직 영양 정보가 없는 음식이 있어요. "
        "순대국밥, 돼지국밥, 콩나물국밥, 소고기국밥, 굴국밥 같은 이름으로 물어봐 주세요."
    )


@pytest.mark.parametrize(
    ("names", "similar"),
    [
        (["돈까스"], ["치즈돈가스"]),  # 표기를 바꾼 뒤에 찾음
        (["짬뽕", "돈가스"], ["치즈돈가스"]),  # 아는 음식은 빼고 모르는 이름만 봄
        (["국밥", "돈가스"], ["순대국밥", "치즈돈가스", "돼지국밥", "콩나물국밥", "소고기국밥"]),  # 이름마다 하나씩
        (["국밥", "국 밥"], ["순대국밥", "돼지국밥", "콩나물국밥", "소고기국밥", "굴국밥"]),  # 같은 이름은 한 번만
    ],
)
def test_food_values_similar_names_by_unknown_name(names: list[str], similar: list[str]) -> None:
    """표기를 바꿔서 찾고, 모르는 이름이 여럿이면 한 이름이 5개를 다 차지하지 않게 번갈아 넣는다."""
    result = food_values(names, Decimal("1.0"), None, SIMILAR_CATALOG)

    assert result.facts == {"similar_foods": similar}


def test_food_values_similar_names_put_same_kind_first() -> None:
    """물어본 말로 끝나는 이름이 같은 종류라 먼저 나온다 (김치 → 김치찌개보다 배추김치)."""
    catalog = [search_food(name, 100.0, 1.0, 1.0) for name in ("김치찌개", "김치만두", "배추김치", "파김치")]

    result = food_values(["김치"], Decimal("1.0"), None, catalog)

    assert result.facts == {"similar_foods": ["배추김치", "파김치", "김치찌개", "김치만두"]}


def test_food_values_similar_names_check_name_as_asked_too() -> None:
    """foods 이름이 바꾸기 전 표기여도 찾는다."""
    result = food_values(["계란"], Decimal("1.0"), None, [search_food("계란빵", 100.0, 1.0, 1.0)])

    assert result.facts == {"similar_foods": ["계란빵"]}


@pytest.mark.parametrize("name", ["밥", "마라탕", " "])
def test_food_values_no_similar_names_for_short_or_unrelated_name(name: str) -> None:
    """한 글자는 너무 많이 걸려서 보지 않는다. 비슷한 이름이 없으면 지금 문장 그대로."""
    assert food_values([name], Decimal("1.0"), None, SIMILAR_CATALOG).facts == {}


def test_meal_record_ok_fallback_reads_day_totals() -> None:
    """숫자 대조에 걸렸을 때 쓰는 기본 문장. 빠진 끼니 문장은 공통 틀이 붙이므로 넣지 않음 (#331)."""
    meals = [
        FakeMeal(1, at(8), YUKGAEJANG_ID, YUKGAEJANG),
        FakeMeal(2, at(12, 30), JJAMPPONG_ID, JJAMPPONG),
        FakeMeal(3, at(19), status=MealStatus.PENDING),
    ]

    text = meal_record_fallback(meal_record_day(meals, FOOD_NAMES, DAY))

    assert text == (
        "12월 9일 기록한 2끼 기준으로 나트륨 2794.2mg(하루 기준치의 139.7%), 당류 12.8g(12.8%), "
        "탄수화물 155.5g(48%)이에요."
    )


def test_last_meal_fallback_puts_meal_percent_next_to_meal_value() -> None:
    """가장 최근 끼니 문장은 한 끼 값 옆에 한 끼 퍼센트."""
    meals = [
        FakeMeal(1, at(8), YUKGAEJANG_ID, YUKGAEJANG),
        FakeMeal(2, at(12, 30), JJAMPPONG_ID, {"sodium_mg": 1950.0, "sugar_g": 9.6, "carbs_g": None}),
    ]

    text = meal_record_fallback(meal_record_last_meal(meals, FOOD_NAMES, DAY))

    assert (
        text
        == "12월 9일 12:30 짬뽕 한 끼는 나트륨 1950mg(하루 기준치의 97.5%), 당류 9.6g(9.6%), 탄수화물 정보 없음이에요."
    )


def test_last_meal_fallback_puts_daily_reference_on_first_item_with_value() -> None:
    """첫 항목(나트륨)이 비어 있으면 "하루 기준치의"를 값이 있는 첫 항목에 붙인다."""
    meals = [FakeMeal(1, at(8), YUKGAEJANG_ID, {"sodium_mg": None, "sugar_g": 3.2, "carbs_g": 6.3})]

    text = meal_record_fallback(meal_record_last_meal(meals, FOOD_NAMES, DAY))

    assert (
        text
        == "12월 9일 08:00 육개장 한 끼는 나트륨 정보 없음, 당류 3.2g(하루 기준치의 3.2%), 탄수화물 6.3g(1.9%)이에요."
    )


def all_ok_results() -> list[Any]:
    meals = [
        FakeMeal(3, at(7), status=MealStatus.FAILED),
        FakeMeal(1, at(8), YUKGAEJANG_ID, YUKGAEJANG),
        FakeMeal(2, at(12, 30), JJAMPPONG_ID, {"sodium_mg": 1950.0, "sugar_g": 9.6, "carbs_g": None}),
    ]
    return [
        (meal_record_fallback, meal_record_day(meals, FOOD_NAMES, DAY)),
        (meal_record_fallback, meal_record_last_meal(meals, FOOD_NAMES, DAY)),
        (food_facts_fallback, food_values(["짬뽕", "닭개장"], Decimal("1.5"), None, CATALOG)),
        (food_facts_fallback, food_rank("sodium_mg", "low", CATALOG)),
        (food_facts_fallback, food_reference()),
    ]


@pytest.mark.parametrize("index", range(5))
def test_ok_fallback_numbers_all_come_from_facts(index: int) -> None:
    """기본 문장이 다시 숫자 대조에 걸리지 않게 문장 속 숫자는 모두 facts 안 숫자."""
    fallback, result = all_ok_results()[index]

    text = fallback(result)

    assert text
    assert numbers_in(text) <= numbers_in(result.facts), text


@dataclass
class FakeFood:
    id: int
    name: str
    model_label: str | None
    kcal: Decimal | None = None
    carbs_g: Decimal | None = None
    sugar_g: Decimal | None = None
    sodium_mg: Decimal | None = None
    protein_g: Decimal | None = None
    fat_g: Decimal | None = None


def test_catalog_from_foods_keeps_names_and_one_serving_nutrients() -> None:
    """foods 행을 1인분 값 그대로 CatalogFood로, 끼니용 {id: 화면 이름(분류 모델 이름)}도."""
    foods = [
        FakeFood(1, "갈비탕", "갈비탕", sodium_mg=Decimal("518.10"), carbs_g=None),
        FakeFood(2, "게장_간장", "간장게장"),
    ]

    catalog = catalog_from_foods(foods)

    assert catalog[0].name == "갈비탕"
    assert catalog[0].nutrients["sodium_mg"] == Decimal("518.10")
    assert catalog[0].nutrients["carbs_g"] is None
    assert set(catalog[0].nutrients) == {"kcal", "carbs_g", "sugar_g", "sodium_mg", "protein_g", "fat_g"}
    assert food_names_by_id(foods) == {1: "갈비탕", 2: "간장게장"}


def test_food_names_by_id_uses_name_when_model_label_is_empty() -> None:
    """검색으로 고른 음식은 분류 모델 이름이 없어서 foods.name이 끼니 이름으로 나온다."""
    foods = [FakeFood(2, "게장_간장", "간장게장"), FakeFood(30, "뼈다귀해장국", None)]
    meals = [FakeMeal(1, at(12, 30), 30, {"sodium_mg": 2472.0, "sugar_g": 1.0, "carbs_g": 10.0})]

    result = meal_record_last_meal(meals, food_names_by_id(foods), DAY)

    assert food_names_by_id(foods) == {2: "간장게장", 30: "뼈다귀해장국"}
    assert meal_record_fallback(result).startswith("12월 9일 12:30 뼈다귀해장국 한 끼는")
