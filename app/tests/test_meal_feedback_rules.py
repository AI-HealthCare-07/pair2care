"""10-5 영양 스냅샷 · 10-9 영양 피드백 규칙 (DB 없이 도는 순수 테스트).

근거: api.md 10-5(스냅샷 반올림)·10-9(기준치·level·누적), #143(퍼센트를 먼저 반올림한 뒤 비교·앞 끼니 null은 0),
      #137(갈비탕 나트륨 518.1·감자탕 단백질 18.9). 기대값은 프론트 가짜 API(meals.mock.ts)와 같음.
focus·watch·notice는 meal_emphasis()가 맡음 (test_meal_emphasis.py).

핵심 함정 (#82·#143)
  - 파이썬 round()는 은행가 반올림이라 23.25 → 23.2, 9.45 → 9.4 → Decimal ROUND_HALF_UP 필요
  - float 곱셈은 2.90 × 6.5 = 18.8499…처럼 0.05 경계에서 내림됨 (#137 감자탕 단백질이 18.8로 들어간 원인)
    → Decimal(str(값))로 바꾼 뒤 계산. Decimal(518.1)처럼 float를 바로 넣어도 518.1000…0227이 돼서 안 됨
  - 33.3% 판정은 "퍼센트를 소수 첫째 자리로 만든 뒤" 비교 → 나트륨 665.0mg(33.25%)부터 MEAL_HIGH (667mg 아님)
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest

from app.services.health_log_rules import KST
from app.services.meal_feedback_rules import day_totals, feedback_items, judge_item, nutrient_snapshot, running_totals

D = Decimal

# foods 1인분 값 (foods_seed_20261126.csv, #137 반영)
YUKGAEJANG = {
    "kcal": 126.0,
    "carbs_g": 6.3,
    "sugar_g": 3.2,
    "sodium_mg": 844.2,
    "protein_g": 15.5,
    "fat_g": 4.2,
}
GALBITANG = {
    "kcal": 390.5,
    "carbs_g": 18.0,
    "sugar_g": 1.0,
    "sodium_mg": 518.1,
    "protein_g": 19.9,
    "fat_g": 24.9,
}
GAMJATANG = {
    "kcal": 175.5,
    "carbs_g": 15.3,
    "sugar_g": 2.3,
    "sodium_mg": 708.5,
    "protein_g": 18.9,
    "fat_g": 4.1,
}
DAKGAEJANG = {
    "kcal": 172.2,
    "carbs_g": None,
    "sugar_g": 2.9,
    "sodium_mg": 1503.6,
    "protein_g": 2.5,
    "fat_g": None,
}


# ─────────────────────────────────────────────
# 1. 영양 스냅샷 (10-5): 1인분 값 × portion, 소수 첫째 자리, 0.05는 올림
# ─────────────────────────────────────────────


@pytest.mark.parametrize(
    ("food", "portion", "expected"),
    [
        # api.md 10-5 예시 그대로. carbs 9.45 → 9.5, protein 23.25 → 23.3 (파이썬 round면 9.4·23.2)
        (
            YUKGAEJANG,
            "1.5",
            {
                "kcal": "189.0",
                "carbs_g": "9.5",
                "sugar_g": "4.8",
                "sodium_mg": "1266.3",
                "protein_g": "23.3",
                "fat_g": "6.3",
            },
        ),
        (
            YUKGAEJANG,
            "1.0",
            {
                "kcal": "126.0",
                "carbs_g": "6.3",
                "sugar_g": "3.2",
                "sodium_mg": "844.2",
                "protein_g": "15.5",
                "fat_g": "4.2",
            },
        ),
        # 0.5인분: carbs 3.15 → 3.2, protein 7.75 → 7.8
        (
            YUKGAEJANG,
            "0.5",
            {
                "kcal": "63.0",
                "carbs_g": "3.2",
                "sugar_g": "1.6",
                "sodium_mg": "422.1",
                "protein_g": "7.8",
                "fat_g": "2.1",
            },
        ),
        # 0.05 경계 여러 개: 518.1 × 1.5 = 777.15 → 777.2, 390.5 × 1.5 = 585.75 → 585.8, 24.9 × 1.5 = 37.35 → 37.4
        (
            GALBITANG,
            "1.5",
            {
                "kcal": "585.8",
                "carbs_g": "27.0",
                "sugar_g": "1.5",
                "sodium_mg": "777.2",
                "protein_g": "29.9",
                "fat_g": "37.4",
            },
        ),
        # #137 정정값이 그대로 들어가는지
        (
            GAMJATANG,
            "1.0",
            {
                "kcal": "175.5",
                "carbs_g": "15.3",
                "sugar_g": "2.3",
                "sodium_mg": "708.5",
                "protein_g": "18.9",
                "fat_g": "4.1",
            },
        ),
        # null은 곱하지 않고 null 그대로 (닭개장 탄수화물·지방, 화면은 "정보 없음")
        (
            DAKGAEJANG,
            "1.5",
            {
                "kcal": "258.3",
                "carbs_g": None,
                "sugar_g": "4.4",
                "sodium_mg": "2255.4",
                "protein_g": "3.8",
                "fat_g": None,
            },
        ),
    ],
)
def test_nutrient_snapshot(food: dict[str, float | None], portion: str, expected: dict[str, str | None]) -> None:
    result = nutrient_snapshot(food, D(portion))
    assert result == {k: (None if v is None else D(v)) for k, v in expected.items()}


# ─────────────────────────────────────────────
# 2. 퍼센트·level (10-9 + #143): 퍼센트를 소수 첫째 자리(0.05 올림)로 만든 뒤 비교
#    MEAL_HIGH = meal_percent 33.3 이상 / DAILY_OVER = percent 100.0 초과 / 둘 다면 DAILY_OVER
# ─────────────────────────────────────────────


@pytest.mark.parametrize(
    ("key", "meal_value", "running_total", "meal_percent", "percent", "level"),
    [
        # MEAL_HIGH 경계 (한 끼만 기록 → 누적 = 이 끼니)
        ("sodium_mg", "664.9", "664.9", "33.2", "33.2", "OK"),  # 33.245 → 33.2
        (
            "sodium_mg",
            "665.0",
            "665.0",
            "33.3",
            "33.3",
            "MEAL_HIGH",
        ),  # 33.25 → 33.3 (#143, 667 아님)
        ("sugar_g", "33.2", "33.2", "33.2", "33.2", "OK"),
        ("sugar_g", "33.3", "33.3", "33.3", "33.3", "MEAL_HIGH"),
        ("carbs_g", "107.7", "107.7", "33.2", "33.2", "OK"),  # 33.240… → 33.2
        ("carbs_g", "107.8", "107.8", "33.3", "33.3", "MEAL_HIGH"),  # 33.271… → 33.3
        # DAILY_OVER 경계 (이 끼니는 작고 누적만 큼)
        (
            "sodium_mg",
            "230.0",
            "2000.9",
            "11.5",
            "100.0",
            "OK",
        ),  # 100.045 → 100.0, 초과 아님
        (
            "sodium_mg",
            "230.0",
            "2001.0",
            "11.5",
            "100.1",
            "DAILY_OVER",
        ),  # 100.05 → 100.1
        ("sugar_g", "0.2", "100.0", "0.2", "100.0", "OK"),  # 딱 100%는 초과 아님
        ("sugar_g", "0.2", "100.1", "0.2", "100.1", "DAILY_OVER"),
        ("carbs_g", "1.2", "324.1", "0.4", "100.0", "OK"),  # 100.030… → 100.0
        ("carbs_g", "1.2", "324.2", "0.4", "100.1", "DAILY_OVER"),  # 100.061… → 100.1
        # 둘 다 해당하면 DAILY_OVER (간장게장 1인분 나트륨 2275.0 한 끼)
        (
            "sodium_mg",
            "2275.0",
            "2275.0",
            "113.8",
            "113.8",
            "DAILY_OVER",
        ),  # 113.75 → 113.8
    ],
)
def test_percent_and_level(
    key: str,
    meal_value: str,
    running_total: str,
    meal_percent: str,
    percent: str,
    level: str,
) -> None:
    result = judge_item(key, D(meal_value), D(running_total))
    assert result == {
        "meal_percent": D(meal_percent),
        "percent": D(percent),
        "level": level,
    }


def test_null_value_item_is_all_null() -> None:
    """값이 null(닭개장 탄수화물)이면 그 항목은 level·percent 모두 null (10-9)."""
    assert judge_item("carbs_g", None, None) == {
        "meal_percent": None,
        "percent": None,
        "level": None,
    }


# ─────────────────────────────────────────────
# 3. 누적 running_total (10-9): 같은 날(KST), 음식을 고른 식단만, eaten_at이 이 끼니 이하 (같으면 id 순)
# ─────────────────────────────────────────────


@dataclass(frozen=True)
class MealRow:
    id: int
    eaten_at: datetime
    nutrients: dict[str, Any] | None  # 음식을 안 골랐으면 None (food_id null)


def kst(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=KST)


def saved(sodium: str, sugar: str, carbs: str | None) -> dict[str, Decimal | None]:
    """meals.nutrients에 저장된 스냅샷 (피드백 3개 키만). 누적 테스트가 스냅샷 함수에 기대지 않게 값으로 둠."""
    return {
        "sodium_mg": D(sodium),
        "sugar_g": D(sugar),
        "carbs_g": None if carbs is None else D(carbs),
    }


YUK_1_0 = saved("844.2", "3.2", "6.3")  # 육개장 1인분
YUK_1_5 = saved("1266.3", "4.8", "9.5")  # 육개장 1.5인분 (위 스냅샷 테스트 값)
GALBI_1_0 = saved("518.1", "1.0", "18.0")  # 갈비탕 1인분
DAK_1_0 = saved("1503.6", "2.9", None)  # 닭개장 1인분 (탄수화물 null)


BREAKFAST = MealRow(1, kst(19, 8), YUK_1_0)
DINNER = MealRow(2, kst(19, 19), YUK_1_5)


def test_api_example_breakfast_and_dinner() -> None:
    """api.md 10-9 예시: 아침 육개장 1인분 → 저녁 육개장 1.5인분."""
    meals = [DINNER, BREAKFAST]  # 입력 순서와 상관없이 eaten_at 순

    # 아침을 열면 저녁은 안 더함 (나중 끼니를 기록해도 아침 결과는 그대로)
    assert running_totals(meals, BREAKFAST.id)["sodium_mg"] == D("844.2")
    assert judge_item("sodium_mg", D("844.2"), D("844.2"))["level"] == "MEAL_HIGH"  # 42.2%

    totals = running_totals(meals, DINNER.id)
    assert totals == {
        "sodium_mg": D("2110.5"),
        "sugar_g": D("8.0"),
        "carbs_g": D("15.8"),
    }
    assert judge_item("sodium_mg", D("1266.3"), totals["sodium_mg"]) == {
        "meal_percent": D("63.3"),
        "percent": D("105.5"),
        "level": "DAILY_OVER",
    }
    assert judge_item("sugar_g", D("4.8"), totals["sugar_g"]) == {
        "meal_percent": D("4.8"),
        "percent": D("8.0"),
        "level": "OK",
    }
    assert judge_item("carbs_g", D("9.5"), totals["carbs_g"]) == {
        "meal_percent": D("2.9"),
        "percent": D("4.9"),
        "level": "OK",
    }


def test_same_time_uses_id_order() -> None:
    """같은 시각이면 id 순: 먼저 저장한 끼니는 뒤 끼니를 안 더함."""
    a = MealRow(10, kst(19, 12), YUK_1_0)
    b = MealRow(11, kst(19, 12), GALBI_1_0)
    assert running_totals([b, a], 10)["sodium_mg"] == D("844.2")
    assert running_totals([b, a], 11)["sodium_mg"] == D("1362.3")


def test_earlier_meal_added_later_changes_following_totals() -> None:
    """더 이른 시각 끼니를 나중에 기록하면 그 뒤 끼니 누적이 함께 바뀜 (먹은 순서 기준)."""
    late_record_breakfast = MealRow(99, kst(19, 7), GALBI_1_0)  # id는 크지만 시각이 이름
    assert running_totals([BREAKFAST, DINNER, late_record_breakfast], BREAKFAST.id)["sodium_mg"] == D("1362.3")


def test_only_meals_with_food_chosen() -> None:
    """음식을 안 고른 식단(분석 중·실패 후 미선택)은 누적에서 뺌."""
    not_chosen = MealRow(5, kst(19, 7), None)
    assert running_totals([not_chosen, BREAKFAST], BREAKFAST.id)["sodium_mg"] == D("844.2")


def test_day_boundary_is_kst() -> None:
    """같은 날 = KST 날짜. UTC 11/19 15:30은 KST 11/20 00:30이라 다른 날."""
    late_night = MealRow(20, kst(19, 23, 30), GALBI_1_0)
    after_midnight_utc = MealRow(21, datetime(2026, 11, 19, 15, 30, tzinfo=UTC), YUK_1_0)
    assert running_totals([late_night, after_midnight_utc], 21)["sodium_mg"] == D("844.2")
    assert running_totals([late_night, after_midnight_utc, BREAKFAST], 20)["sodium_mg"] == D("1362.3")


def test_earlier_null_value_counts_as_zero_in_total() -> None:
    """앞 끼니 값이 null(닭개장 탄수화물)이면 누적에는 0으로 더함. 그 끼니 자체 값은 null 그대로 (11/27 지희 님 확인, #143 명세)."""
    dak = MealRow(30, kst(19, 8), DAK_1_0)
    yuk = MealRow(31, kst(19, 12), YUK_1_0)
    assert running_totals([dak, yuk], 31)["carbs_g"] == D("6.3")


def test_naive_time_is_kst_and_mixes_with_aware() -> None:
    """DB에서 읽은 시간대 없는 값(KST로 봄)과 시간대 있는 값이 섞여도 KST 날짜·(eaten_at, id) 순서가 맞음."""
    aware_noon = MealRow(40, datetime(2026, 11, 19, 3, 0, tzinfo=UTC), YUK_1_0)  # KST 11/19 12:00
    naive_noon = MealRow(41, datetime(2026, 11, 19, 12, 0), GALBI_1_0)  # 같은 시각 → id 순
    naive_late = MealRow(42, datetime(2026, 11, 19, 23, 30), GALBI_1_0)
    aware_next_day = MealRow(43, datetime(2026, 11, 19, 15, 30, tzinfo=UTC), YUK_1_0)  # KST 11/20 00:30
    meals = [naive_late, aware_next_day, naive_noon, aware_noon]
    assert running_totals(meals, 40)["sodium_mg"] == D("844.2")
    assert running_totals(meals, 41)["sodium_mg"] == D("1362.3")
    assert running_totals(meals, 42)["sodium_mg"] == D("1880.4")
    assert running_totals(meals, 43)["sodium_mg"] == D("844.2")


# ─────────────────────────────────────────────
# 4. 응답 items (10-9): 나트륨 → 당류 → 탄수화물 순서, 이 끼니 값이 null이면 그 항목은 key·daily_reference 말고 모두 null
# ─────────────────────────────────────────────


def test_feedback_items_api_example() -> None:
    """api.md 10-9 예시 응답의 items 그대로 (저녁 육개장 1.5인분)."""
    totals = running_totals([BREAKFAST, DINNER], DINNER.id)
    assert feedback_items(YUK_1_5, totals) == [
        {
            "key": "sodium_mg",
            "meal_value": D("1266.3"),
            "meal_percent": D("63.3"),
            "running_total": D("2110.5"),
            "daily_reference": D("2000"),
            "percent": D("105.5"),
            "level": "DAILY_OVER",
        },
        {
            "key": "sugar_g",
            "meal_value": D("4.8"),
            "meal_percent": D("4.8"),
            "running_total": D("8.0"),
            "daily_reference": D("100"),
            "percent": D("8.0"),
            "level": "OK",
        },
        {
            "key": "carbs_g",
            "meal_value": D("9.5"),
            "meal_percent": D("2.9"),
            "running_total": D("15.8"),
            "daily_reference": D("324"),
            "percent": D("4.9"),
            "level": "OK",
        },
    ]


def test_feedback_item_with_null_value_is_all_null() -> None:
    """이 끼니 탄수화물이 null(닭개장)이면 앞 끼니 누적이 있어도 running_total까지 null (프론트 meals.ts 타입·mock과 같음)."""
    dak = MealRow(51, kst(19, 12), DAK_1_0)
    totals = running_totals([BREAKFAST, dak], dak.id)
    assert totals["carbs_g"] == D("6.3")  # 누적 계산 자체는 그대로 (앞 끼니만 더해짐)
    carbs = feedback_items(DAK_1_0, totals)[2]
    assert carbs == {
        "key": "carbs_g",
        "meal_value": None,
        "meal_percent": None,
        "running_total": None,
        "daily_reference": D("324"),
        "percent": None,
        "level": None,
    }


# ---------- 10-3 daily_total ----------


def test_day_totals_sums_six_nutrients_null_as_zero_and_rounds() -> None:
    """음식을 고른 식단의 영양값 6개를 더함. null은 0, 소수 첫째 자리 (0.05 올림, 프론트 mock round1과 같음)."""
    totals = day_totals(
        [
            {"kcal": 126.0, "carbs_g": None, "sugar_g": 3.2, "sodium_mg": 844.2, "protein_g": 15.5, "fat_g": 4.2},
            {"kcal": 390.04, "carbs_g": 50.01, "sugar_g": None, "sodium_mg": 0.05, "protein_g": 1, "fat_g": None},
        ]
    )

    assert totals == {
        "kcal": D("516.0"),
        "carbs_g": D("50.0"),
        "sugar_g": D("3.2"),
        "sodium_mg": D("844.3"),  # 844.25 → 844.3
        "protein_g": D("16.5"),
        "fat_g": D("4.2"),
    }
    assert list(totals) == ["kcal", "carbs_g", "sugar_g", "sodium_mg", "protein_g", "fat_g"]


def test_day_totals_without_chosen_meals_is_all_zero() -> None:
    assert day_totals([]) == dict.fromkeys(("kcal", "carbs_g", "sugar_g", "sodium_mg", "protein_g", "fat_g"), D("0.0"))
