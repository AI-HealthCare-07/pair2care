"""식단 챗봇 Tool(meal_record, food_facts)이 LLM에 넘길 facts 규칙. DB, LLM 없이 쓰는 순수 함수.

숫자는 10-9 피드백과 같은 규칙(meal_feedback_rules)으로 만들어서 화면과 챗봇이 같은 값을 말함.
facts 규칙은 #318 4장: 반올림이 끝난 값만, 계산이 필요한 값은 미리, 판정은 한국어 문장 (12/9 지연 님).
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from itertools import combinations, zip_longest
from typing import Any, Final, Literal, Protocol

from app.models.meals import MealStatus
from app.services.health_log_rules import KST, josa
from app.services.meal_feedback_rules import (
    DAILY_OVER_PERCENT,
    DAILY_REFERENCE,
    FEEDBACK_KEYS,
    MEAL_HIGH_PERCENT,
    NUTRIENT_KEYS,
    ZERO,
    FeedbackItem,
    FeedbackLevel,
    NutrientValue,
    as_kst,
    feedback_items,
    nutrient_snapshot,
    percent_of_daily,
    round_one_decimal,
    running_totals,
    to_decimal,
)

# 판정은 코드(MEAL_HIGH, DAILY_OVER) 대신 한국어로 넘김. 코드를 넘기면 LLM이 그대로 따라 씀 (12/9 지연 님)
JUDGMENT_DAILY_OVER: Final = "하루 기준을 넘음"
JUDGMENT_OK: Final = "하루 기준 안"
# 33.3%는 "이상"이라 "넘음"이라고 쓰지 않음. "넘"이 있으면 LLM이 "넘었어요"로 쓰기 쉬움
JUDGMENT_MEAL_HIGH: Final = "한 끼에 하루 기준의 3분의 1 이상"
JUDGMENT_NO_VALUE: Final = "영양 정보 없음"
LEVEL_JUDGMENTS: Final[dict[FeedbackLevel, str]] = {
    FeedbackLevel.OK: JUDGMENT_OK,
    FeedbackLevel.MEAL_HIGH: JUDGMENT_MEAL_HIGH,
    FeedbackLevel.DAILY_OVER: JUDGMENT_DAILY_OVER,
}

DayArg = Literal["today", "yesterday"]
FeedbackKey = Literal["sodium_mg", "sugar_g", "carbs_g"]
RankOrder = Literal["low", "high"]
# 식단 Tool이 쓰는 no_data 이유. 공통 틀 NoDataReason(ai_worker/chatbot/tool_base.py)의 일부라 그대로 넘김
MealNoDataReason = Literal["NO_RECORD", "MEAL_ANALYZING", "FOOD_NOT_SELECTED", "NOT_IN_CATALOG"]
RANK_LIMIT: Final = 3
# 순위는 model_label이 있는 음식만 셈. 검색용 음식까지 세면 나트륨 적은 음식이 쌀밥, 흑미밥, 식혜가 되어 쓸모가 없음 (12/17)
# 12/31부터 밥과 반찬도 사진으로 알아보지만 같은 이유로 순위에서는 뺌 (한 끼로 먹는 음식끼리 비교)
RANK_EXCLUDED_LABELS: Final = frozenset(
    {
        "깍두기",
        "달걀말이",
        "달걀프라이",
        "두부조림",
        "멸치볶음",
        "배추김치",
        "시금치나물",
        "쌀밥",
        "어묵볶음",
        "잡곡밥",
        "장조림",
        "콩나물무침",
        "콩자반",
    }
)
RANK_SCOPE_TEXT: Final = "순위는 사진으로 알아보는 음식 중에서 밥과 반찬을 빼고 골랐어요."
# 표기만 다른 말 → foods에 쓰인 말. 이름 일부만 바꿔서 "치즈돈까스", "간자장"도 맞음 (떡만둣국은 운영 확인 12/14)
FOOD_WORD_SPELLINGS: Final[dict[str, str]] = {
    "까스": "가스",
    "자장": "짜장",
    "순댓": "순대",
    "만둣": "만두",
    "북엇": "북어",
    "쭈꾸미": "주꾸미",
    "계란": "달걀",
    "물냉면": "냉면",
    "후라이": "프라이",
    "쇠고기": "소고기",
    "찌게": "찌개",
    "떡볶기": "떡볶이",
}
# 모르는 이름이 들어 있는 음식 이름을 알려 줄 때. 한 글자("밥", "국")는 너무 많이 걸려서 안 봄
SIMILAR_NAME_MIN_LENGTH: Final = 2
SIMILAR_FOODS_LIMIT: Final = 5
ORDER_TEXTS: Final[dict[str, str]] = {"low": "적은 순", "high": "많은 순"}

# 기본 문장 (LLM 없이 공통 틀이 바로 보냄, #319 7절)
NUTRIENT_LABELS: Final[dict[str, tuple[str, str]]] = {
    "sodium_mg": ("나트륨", "mg"),
    "sugar_g": ("당류", "g"),
    "carbs_g": ("탄수화물", "g"),
}
NO_DATA_TEXTS: Final[dict[str, str]] = {
    "MEAL_ANALYZING": "사진을 분석하고 있어요. 잠시 후 다시 물어봐 주세요.",
    "FOOD_NOT_SELECTED": "음식을 고르면 영양을 알려 드릴 수 있어요.",
    # 아는 음식 이름은 나열하지 않음 (검색용 음식까지 268개). 물어본 이름도 다시 쓰지 않음
    "NOT_IN_CATALOG": "물어본 음식 중에 아직 영양 정보가 없는 음식이 있어요. 다른 음식 이름으로 물어봐 주세요.",
}

# 비슷한 이름이 있을 때. 물어본 이름이 아니라 foods 이름만 들어감
SIMILAR_FOODS_TEXT: Final = "물어본 음식 중에 아직 영양 정보가 없는 음식이 있어요. {names} 같은 이름으로 물어봐 주세요."

# 식단 Tool 답에만 더 막는 말 (Tool 문서 "막는 말" 표). 공통 금지(진단, 원인 단정 등)는 공통 틀이 따로 검사
MEAL_FORBIDDEN_PHRASES: Final[tuple[str, ...]] = (
    # 음식 판정
    "나쁜 음식",
    "건강에 해로운",
    "칼로리 폭탄",
    # 처방
    "먹지 마세요",
    "끊으세요",
    "피하세요",
    # 몸 결과 약속 ("살이 빠져요", "살이 빠질"을 다 잡으려고 어간까지만)
    "살이 빠",
    "살이 찌",
    "혈압이 떨어",
    # 우리가 안 쓰는 기준 이름 (기준치는 식약처 1일 영양성분 기준치)
    "권장 섭취량",
    "적정량",
    # 내부 판정 코드 (facts엔 한국어 판정만 넣지만 안전망으로)
    "MEAL_HIGH",
    "DAILY_OVER",
)

# 음식이 없는 끼니 중 아직 워커가 보는 상태 (나머지 COMPLETED, FAILED는 사용자가 음식을 안 고른 끼니)
ANALYZING_STATUSES: Final = frozenset({MealStatus.PENDING, MealStatus.PROCESSING})


class ChatMeal(Protocol):
    """챗봇이 보는 식단 한 건. food_id가 있으면 음식을 고른 끼니 (상태와 상관없이 셈, 10-3, 10-9와 같음)."""

    @property
    def id(self) -> int: ...

    @property
    def eaten_at(self) -> datetime: ...

    @property
    def food_id(self) -> int | None: ...

    @property
    def nutrients(self) -> Mapping[str, NutrientValue] | None: ...

    @property
    def status(self) -> MealStatus: ...

    @property
    def portion(self) -> Decimal: ...

    @property
    def extra_foods(self) -> list[dict[str, Any]] | None: ...


@dataclass(frozen=True)
class ChatFacts:
    """Tool 결과의 알맹이. 공통 틀 ToolResult가 생기면 Tool이 이 값을 그대로 옮겨 담음."""

    status: Literal["ok", "no_data"]
    facts: dict[str, Any] = field(default_factory=dict)
    reason: MealNoDataReason | None = None


class FactsResult(Protocol):
    """기본 문장이 읽는 결과 모양. ChatFacts와 공통 틀 ToolResult가 둘 다 맞음 (읽기만)."""

    @property
    def status(self) -> str: ...

    @property
    def facts(self) -> dict[str, Any]: ...

    @property
    def reason(self) -> str | None: ...


def resolve_day(today: date, day: DayArg) -> date:
    """LLM은 today, yesterday만 고르고 날짜 계산은 서버가 함."""
    return today - timedelta(days=1) if day == "yesterday" else today


def day_window(day: date) -> tuple[datetime, datetime]:
    """그날 KST 자정부터 다음 날 자정 전까지 [start, end)."""
    start = datetime.combine(day, time.min, tzinfo=KST)
    return start, start + timedelta(days=1)


def meal_record_day(meals: Sequence[ChatMeal], food_names: Mapping[int, str], day: date) -> ChatFacts:
    """그날 고른 끼니의 나트륨, 당류, 탄수화물 합계와 하루 기준치 대비 퍼센트.

    셀 끼니는 음식을 고른 끼니 (10-3, 10-9와 같음). 빠진 끼니가 있으면 합계가 하루 전체가 아니라서
    not_counted 문장을 같이 넣음 (12/9 지연 님). 셀 끼니가 없으면 no_data + reason.
    """
    counted = counted_meals(meals)
    if not counted:
        return no_data(meals, day)

    totals = running_totals(counted, counted[-1].id)
    valued = valued_keys(counted)
    facts = {
        "date": korean_date(day),
        "meals": [meal_entry(meal, food_names) for meal in counted],
        **count_facts(meals, counted),
        "items": [day_item(key, totals[key]) if key in valued else no_value_item(key) for key in FEEDBACK_KEYS],
    }
    return ChatFacts("ok", facts)


def meal_record_last_meal(meals: Sequence[ChatMeal], food_names: Mapping[int, str], day: date) -> ChatFacts:
    """그날 가장 최근 끼니 하나. 숫자와 판정은 화면 10-9 피드백과 같음.

    가장 최근 끼니가 아직 음식이 없으면(분석 중, 음식 안 고름) 그 전 끼니로 답하지 않고 no_data.
    "방금 먹은 거"를 물었는데 앞 끼니 얘기가 나가지 않게.
    """
    counted = counted_meals(meals)
    latest = max(meals, key=lambda meal: (as_kst(meal.eaten_at), meal.id), default=None)
    if latest is None or latest.food_id is None:
        return no_data_for_latest(latest, day)

    last_meal = counted[-1]
    nutrients = last_meal.nutrients or {}
    items = feedback_items(nutrients, running_totals(counted, last_meal.id))
    # total, percent는 그날 누적이라 빠진 앞 끼니를 같이 알림. counted_meals는 넣지 않음 (기본 문장이 하루 합계로 바뀜)
    facts = {
        "date": korean_date(day),
        "meals": [meal_entry(last_meal, food_names)],
        **not_counted_facts(meals),
        "items": [last_meal_item(item) for item in items],
    }
    return ChatFacts("ok", facts)


def no_data_for_latest(latest: ChatMeal | None, day: date) -> ChatFacts:
    """가장 최근 끼니만 보고 이유를 고름. 끼니가 없으면 NO_RECORD."""
    reason: MealNoDataReason
    if latest is None:
        reason = "NO_RECORD"
    elif latest.status in ANALYZING_STATUSES:
        reason = "MEAL_ANALYZING"
    else:
        reason = "FOOD_NOT_SELECTED"
    return ChatFacts("no_data", {"date": korean_date(day)}, reason)


def counted_meals(meals: Sequence[ChatMeal]) -> list[ChatMeal]:
    """음식을 고른 끼니, (eaten_at, id) 순. 마지막이 가장 최근 (10-9 누적 순서와 같음)."""
    counted = [meal for meal in meals if meal.food_id is not None]
    return sorted(counted, key=lambda meal: (as_kst(meal.eaten_at), meal.id))


def no_data(meals: Sequence[ChatMeal], day: date) -> ChatFacts:
    """facts의 날짜는 기본 문장용 ("12월 9일에 기록한 식단이 없어요"). no_data라 LLM에는 안 감."""
    analyzing_count = sum(1 for meal in meals if meal.status in ANALYZING_STATUSES)
    return ChatFacts("no_data", {"date": korean_date(day)}, no_data_reason(len(meals), analyzing_count))


def count_facts(meals: Sequence[ChatMeal], counted: Sequence[ChatMeal]) -> dict[str, Any]:
    """센 끼니 수와, 있을 때만 빠진 끼니 문장."""
    return {"counted_meals": f"{len(counted)}끼", **not_counted_facts(meals)}


def not_counted_facts(meals: Sequence[ChatMeal]) -> dict[str, Any]:
    """음식이 없어 합계에서 빠진 끼니가 있을 때만 {"not_counted": [문장, ...]}."""
    uncounted = [meal for meal in meals if meal.food_id is None]
    analyzing_count = sum(1 for meal in uncounted if meal.status in ANALYZING_STATUSES)
    not_counted = not_counted_texts(analyzing_count, len(uncounted) - analyzing_count)
    return {"not_counted": not_counted} if not_counted else {}


def korean_date(day: date) -> str:
    return f"{day.month}월 {day.day}일"


def meal_entry(meal: ChatMeal, food_names: Mapping[int, str]) -> dict[str, Any]:
    """끼니 하나는 시간, 음식 이름, 양만. 사진 주소, 메모는 넣지 않음 (#318 4장 5번).

    밥과 반찬을 같이 골랐을 때만 extra_foods를 넣음 (영양값이 모두 더한 값이라 이름을 같이 말하게, 12/24).
    """
    food_id = meal.food_id
    entry: dict[str, Any] = {
        "time": as_kst(meal.eaten_at).strftime("%H:%M"),
        "food": food_names[food_id] if food_id is not None else None,
        "portion": float(meal.portion),
    }
    if meal.extra_foods:
        entry["extra_foods"] = [{"food": extra["name"], "portion": 1.0} for extra in meal.extra_foods]
    return entry


def last_meal_item(item: FeedbackItem) -> dict[str, Any]:
    """10-9 피드백 항목을 facts로. 이 끼니 값이 없으면 숫자 없이 "영양 정보 없음"."""
    level = item["level"]
    if level is None or item["meal_value"] is None:
        return no_value_item(item["key"])
    return {
        "key": item["key"],
        "meal_value": float(item["meal_value"]),
        "meal_percent": float(item["meal_percent"] or ZERO),
        "total": float(item["running_total"] or ZERO),
        "daily_reference": float(item["daily_reference"]),
        "percent": float(item["percent"] or ZERO),
        "judgment": LEVEL_JUDGMENTS[level],
    }


def no_data_reason(meal_count: int, analyzing_count: int) -> MealNoDataReason:
    """셀 끼니가 없을 때 이유. 식단이 아예 없음 > 분석 중인 끼니가 있음 > 음식을 안 고름."""
    if meal_count == 0:
        return "NO_RECORD"
    if analyzing_count > 0:
        return "MEAL_ANALYZING"
    return "FOOD_NOT_SELECTED"


def not_counted_texts(analyzing_count: int, not_selected_count: int) -> list[str]:
    """합계에서 빠진 끼니 문장. 0끼는 안 넣음.

    답에 그대로 쓸 수 있는 문장으로 넣음: LLM이 말을 바꾸면 공통 틀이 답 끝에 이 문장을 또 붙임 (#331).
    """
    texts = []
    if analyzing_count:
        texts.append(f"분석 중인 {analyzing_count}끼는 합계에 안 들어갔어요.")
    if not_selected_count:
        texts.append(f"음식을 안 고른 {not_selected_count}끼는 합계에 안 들어갔어요.")
    return texts


def valued_keys(meals: Sequence[ChatMeal]) -> set[str]:
    """한 끼라도 값이 있는 영양소. 모두 null이면 합계 0을 "0g, 기준 안"으로 말하지 않으려고 씀 (#332 지희 님 리뷰)."""
    return {key for meal in meals for key in FEEDBACK_KEYS if (meal.nutrients or {}).get(key) is not None}


def no_value_item(key: str) -> dict[str, Any]:
    return {"key": key, "judgment": JUDGMENT_NO_VALUE}


def day_item(key: str, total: Decimal) -> dict[str, Any]:
    """하루 합계 항목 하나. 하루 합계라 한 끼 3분의 1 판정(judge_item의 MEAL_HIGH)은 쓰지 않음.

    넘은 양, 남은 양은 판정으로 고르고 부호 없이 넣음 (#318 4장 3번).
    퍼센트를 반올림한 뒤 판정해서 2000.4mg은 100.0%로 "기준 안" → 남은 양이 음수가 되지 않게 0에서 멈춤.
    """
    reference = DAILY_REFERENCE[key]
    percent = percent_of_daily(key, total)
    item: dict[str, Any] = {
        "key": key,
        "total": float(total),
        "daily_reference": float(reference),
        "percent": float(percent),
    }
    if percent > DAILY_OVER_PERCENT:
        item["judgment"] = JUDGMENT_DAILY_OVER
        item["over_by"] = float(total - reference)
    else:
        item["judgment"] = JUDGMENT_OK
        item["remaining"] = float(max(reference - total, ZERO))
    return item


@dataclass(frozen=True)
class CatalogFood:
    """foods 한 줄. nutrients는 1인분 값, 키는 foods 컬럼명 (NUTRIENT_KEYS).

    name은 식약처 행 이름(게장_간장 등), model_label은 사진 분류 모델 이름(간장게장 등). 이름 맞추기는 둘 다 받음.
    검색으로만 고르는 음식은 model_label이 None. 답에 쓰는 이름은 display_name.
    """

    name: str
    model_label: str | None
    nutrients: Mapping[str, NutrientValue]


class NamedFood(Protocol):
    """이름 두 개를 가진 음식 (foods 행, CatalogFood)."""

    @property
    def name(self) -> str: ...

    @property
    def model_label(self) -> str | None: ...


class FoodRow(NamedFood, Protocol):
    """foods 한 줄에서 챗봇이 쓰는 칸 (Food 모델이 맞춤). 영양 칸 이름은 NUTRIENT_KEYS와 같음."""

    @property
    def id(self) -> int: ...


def display_name(food: NamedFood) -> str:
    """답에 쓰는 이름. 사진으로 알아보는 음식은 분류 모델 이름, 검색으로만 고르는 음식(model_label이 빔)은 foods.name."""
    return food.model_label or food.name


def catalog_from_foods(foods: Iterable[FoodRow]) -> list[CatalogFood]:
    """foods 행을 1인분 값 그대로 CatalogFood로."""
    return [
        CatalogFood(
            name=food.name,
            model_label=food.model_label,
            nutrients={key: getattr(food, key) for key in NUTRIENT_KEYS},
        )
        for food in foods
    ]


def food_names_by_id(foods: Iterable[FoodRow]) -> dict[int, str]:
    """끼니의 food_id → 답에 쓰는 이름 (display_name). 검색으로 고른 음식도 내 기록이라 빠짐없이 넣음."""
    return {food.id: display_name(food) for food in foods}


def food_values(
    names: Sequence[str], portion: Decimal, nutrient: FeedbackKey | None, catalog: Sequence[CatalogFood]
) -> ChatFacts:
    """이름으로 고른 음식의 영양 값 × portion과 하루 기준치 퍼센트. nutrient가 없으면 3개 다.

    이름이 하나라도 foods에 없으면 NOT_IN_CATALOG. LLM이 넘긴 이름은 facts에 다시 넣지 않음 (자유 입력 금지, #318 4장 5번).
    비슷한 foods 이름이 있으면 similar_foods로 이름만 알려 줌 (no_data라 LLM에는 안 가고 기본 문장에만 씀).
    """
    foods = [find_food(name, catalog) for name in names]
    matched = [food for food in foods if food is not None]
    if not matched or len(matched) != len(foods):
        unknown_names = [name for name, food in zip(names, foods, strict=True) if food is None]
        similar = similar_food_names(unknown_names, catalog)
        return ChatFacts("no_data", {"similar_foods": similar} if similar else {}, "NOT_IN_CATALOG")

    keys = (nutrient,) if nutrient else FEEDBACK_KEYS
    entries = []
    unique = {display_name(food): food for food in matched}  # 같은 음식을 두 번 넘겨도 한 번만 (넘긴 순서 유지)
    for food in unique.values():
        snapshot = nutrient_snapshot(food.nutrients, portion)
        entries.append({"food": display_name(food), "items": [value_item(key, snapshot[key]) for key in keys]})
    facts: dict[str, Any] = {"portion": f"{portion.normalize()}인분", "foods": entries}
    if comparison := food_comparison(entries):
        facts["comparison"] = comparison
    if difference := food_difference(entries):
        facts["difference"] = difference
    return ChatFacts("ok", facts)


def food_comparison(entries: Sequence[Mapping[str, Any]]) -> list[str]:
    """음식이 2개 이상이면 영양소마다 많은 순서 한 문장. 사용자가 반대로 우기면 LLM이 비교를 뒤집어 말해서 서버가 정함 (12/25 멘토링).

    값이 없거나 같은 음식이 있는 영양소는 순서를 말할 수 없어 뺌.
    """
    lines = []
    for items in zip(*(entry["items"] for entry in entries), strict=True):
        values = {item.get("value"): entry["food"] for item, entry in zip(items, entries, strict=True)}
        if len(entries) < 2 or None in values or len(values) != len(entries):
            continue
        ordered = [values[value] for value in sorted(values, reverse=True)]
        lines.append(f"많은 순서({NUTRIENT_LABELS[items[0]['key']][0]}) : {', '.join(ordered)}")
    return lines


def food_difference(entries: Sequence[Mapping[str, Any]]) -> list[str]:
    """음식 둘씩 얼마나 차이 나는지. LLM이 직접 빼면 facts에 없는 숫자라 숫자 대조에 막혀서 서버가 계산함 (12/26 QA 01, 08).

    답에 보이는 값(소수 첫째로 반올림한 값)끼리 빼서, 사용자가 두 값을 빼 봐도 같은 숫자가 나옴.
    """
    lines = []
    for first, second in combinations(entries, 2):
        for a, b in zip(first["items"], second["items"], strict=True):
            if a.get("value") is None or b.get("value") is None:
                continue
            label, unit = NUTRIENT_LABELS[a["key"]]
            gap = Decimal(str(a["value"])) - Decimal(str(b["value"]))
            more, less = (first["food"], second["food"]) if gap > 0 else (second["food"], first["food"])
            if gap == 0:
                lines.append(f"{josa(label, '은', '는')} {josa(less, '과', '와')} {josa(more, '이', '가')} 같아요.")
            else:
                text = f"{josa(more, '이', '가')} {less}보다 {number(float(abs(gap)))}{unit} 많아요."
                lines.append(f"{josa(label, '은', '는')} {text}")
    return lines


def food_rank(nutrient: FeedbackKey, order: RankOrder, catalog: Sequence[CatalogFood]) -> ChatFacts:
    """사진으로 알아보는 음식(밥과 반찬은 뺌)의 1인분 기준 상위 3개. 값이 없는 음식은 빼고, 값이 같으면 이름 순.

    범위 문장은 not_counted에 넣음: 공통 틀이 LLM 답에도 기본 문장에도 끝에 한 번 붙여 줌.
    """
    ranked_foods = [food for food in catalog if food.model_label and food.model_label not in RANK_EXCLUDED_LABELS]
    valued = [(to_amount(food.nutrients.get(nutrient)), food.model_label) for food in ranked_foods]
    ranked = sorted(
        ((value, name) for value, name in valued if value is not None),
        key=lambda pair: (pair[0] if order == "low" else -pair[0], pair[1]),
    )[:RANK_LIMIT]
    # 넣는 값은 values(nutrient_snapshot)처럼 소수 첫째로 반올림하고 퍼센트도 그 값으로 (#318 4장 2번)
    rounded = [(round_one_decimal(value), name) for value, name in ranked]
    foods = [
        {"rank": rank, "food": name, "value": float(value), "percent": float(percent_of_daily(nutrient, value))}
        for rank, (value, name) in enumerate(rounded, start=1)
    ]
    # 순위는 늘 1인분 기준 (LLM이 넘긴 portion은 안 씀). 기준을 facts에 같이 넣어서 다른 양으로 말하지 않게
    facts = {
        "nutrient": nutrient,
        "order": ORDER_TEXTS[order],
        "portion": "1인분",
        "foods": foods,
        "not_counted": [RANK_SCOPE_TEXT],
    }
    return ChatFacts("ok", facts)


def food_reference() -> ChatFacts:
    """하루 기준치 3개와 한 끼 3분의 1 기준 (10-9 근거), 그 뜻을 설명하는 문장 (notes)."""
    items = [{"key": key, "daily_reference": float(DAILY_REFERENCE[key])} for key in FEEDBACK_KEYS]
    facts = {
        "basis": "식약처 1일 영양성분 기준치",
        "items": items,
        "meal_high_percent": float(MEAL_HIGH_PERCENT),
        "notes": reference_notes(),
    }
    return ChatFacts("ok", facts)


def reference_notes() -> dict[str, str]:
    """기준치의 뜻 (운영 정답지 C1, C3, C4에서 비어 있던 것). LLM이 그대로 옮겨도 되게 금지어("진단" 등) 없이 씀.

    - percent_meaning : 105% 같은 값의 뜻. 하루 넘음은 누적 % 초과 (10-9 DAILY_OVER)
    - meal_high : 한 끼 3분의 1 이상이면 결과 화면 강조. "이상"이라 "넘"을 안 씀 (JUDGMENT_MEAL_HIGH와 같은 이유)
    - same_for_everyone : 질환별 값 차이 없음, 강조는 설문 진단 "예"만, 임신 중이면 강조 없음 (api.md 정할 것 17)
    기본 문장(food_facts_fallback)에 셋 다 붙어도 답 길이 300자(OUT-1) 안이 되게 짧게 씀
    """
    return {
        "percent_meaning": (
            "내 식단의 하루 기준치 %는 기록한 끼니 합을 하루 기준치와 비교한 값이에요. "
            f"{number(float(DAILY_OVER_PERCENT))}%보다 크면 기준치를 넘었다는 뜻이고, 병을 가리는 값은 아니에요."
        ),
        "meal_high": f"한 끼 값이 하루 기준치의 {number(float(MEAL_HIGH_PERCENT))}% 이상이면 결과 화면에서 강조해요.",
        "same_for_everyone": (
            "기준치는 모든 사용자에게 같은 값이에요. 설문에서 고혈압이 있다고 답하면 나트륨, "
            "당뇨는 당류와 탄수화물을 먼저 강조할 뿐이에요(임신 중이면 강조 안 함)."
        ),
    }


def find_food(name: str, catalog: Sequence[CatalogFood]) -> CatalogFood | None:
    """공백을 모두 지우고 식약처 이름(name) 또는 분류 모델 이름(model_label)과 정확히 같으면 그 음식.

    없을 때만 표기를 바꿔(FOOD_WORD_SPELLINGS) 다시 맞춤. 바꾼 뒤에도 이름 전체가 같아야 해서 다른 음식으로 답하지 않음.
    """
    wanted = squash(name)
    return food_named(wanted, catalog) or food_named(respell(wanted), catalog)


def food_named(wanted: str, catalog: Sequence[CatalogFood]) -> CatalogFood | None:
    return next((food for food in catalog if wanted in (squash(food.name), squash(display_name(food)))), None)


def similar_food_names(unknown_names: Sequence[str], catalog: Sequence[CatalogFood]) -> list[str]:
    """모르는 이름이 들어 있는 음식 이름, 최대 SIMILAR_FOODS_LIMIT개. 이름이 여럿이면 번갈아 넣어 한 이름이 다 차지하지 않게."""
    matches = [names_containing(squash(name), catalog) for name in unknown_names]
    alternated = [name for names in zip_longest(*matches) for name in names if name is not None]
    return list(dict.fromkeys(alternated))[:SIMILAR_FOODS_LIMIT]


def names_containing(wanted: str, catalog: Sequence[CatalogFood]) -> list[str]:
    """wanted(표기를 바꾼 말도)가 들어 있는 음식 이름. 그 말로 끝나는 이름이 같은 종류라 먼저 (김치 → 배추김치)."""
    if len(wanted) < SIMILAR_NAME_MIN_LENGTH:
        return []
    spellings = (wanted, respell(wanted))
    names = [display_name(food) for food in catalog]
    found = [name for name in names if any(spelling in squash(name) for spelling in spellings)]
    return sorted(found, key=lambda name: not squash(name).endswith(spellings))


def respell(name: str) -> str:
    """표기만 다른 말을 foods에 쓰인 말로 바꿈."""
    for spelling, word in FOOD_WORD_SPELLINGS.items():
        name = name.replace(spelling, word)
    return name


def squash(text: str) -> str:
    return "".join(text.split())


def to_amount(value: NutrientValue) -> Decimal | None:
    return None if value is None else to_decimal(value)


def value_item(key: str, value: Decimal | None) -> dict[str, Any]:
    if value is None:
        return no_value_item(key)
    return {
        "key": key,
        "value": float(value),
        "daily_reference": float(DAILY_REFERENCE[key]),
        "percent": float(percent_of_daily(key, value)),
    }


def meal_record_fallback(result: FactsResult) -> str:
    """meal_record 기본 문장. no_data면 reason별, ok면 facts 숫자만으로 만듦 (숫자 대조에 다시 걸리지 않게)."""
    facts = result.facts
    if result.status == "no_data":
        if result.reason == "NO_RECORD":
            return f"{facts['date']}에 기록한 식단이 없어요."
        return NO_DATA_TEXTS[str(result.reason)]
    if len(facts["meals"]) == 1 and "counted_meals" not in facts:
        meal = facts["meals"][0]
        names = ", ".join([meal["food"], *(extra["food"] for extra in meal.get("extra_foods", []))])
        head = f"{facts['date']} {meal['time']} {names} 한 끼는"
        value_key = "meal_value"
    else:
        head = f"{facts['date']} 기록한 {facts['counted_meals']} 기준으로"
        value_key = "total"
    parts = nutrient_parts(facts["items"], value_key)
    # 빠진 끼니 문장(not_counted)은 넣지 않음: 공통 틀이 fallback 답에도 붙여서 넣으면 두 번 나감 (#331)
    return f"{head} {', '.join(parts)}이에요."


def food_facts_fallback(result: FactsResult) -> str:
    """food_facts 기본 문장."""
    facts = result.facts
    if result.status == "no_data":
        if facts.get("similar_foods"):
            return SIMILAR_FOODS_TEXT.format(names=", ".join(facts["similar_foods"]))
        return NO_DATA_TEXTS[str(result.reason)]
    if "order" in facts:  # rank (values와 rank 둘 다 foods, portion이 있어서 order로 가름)
        label, unit = NUTRIENT_LABELS[facts["nutrient"]]
        ranked = ", ".join(f"{food['food']} {number(food['value'])}{unit}" for food in facts["foods"])
        return f"{facts['portion']} 기준 {label} {facts['order']}으로 {ranked}이에요."
    if "foods" in facts:  # values
        lines = []
        for food in facts["foods"]:
            parts = nutrient_parts(food["items"], "value")
            lines.append(f"{food['food']} {facts['portion']}은 {', '.join(parts)}이에요.")
        if len(facts["foods"][0]["items"]) == 1:  # 영양소를 하나만 물었을 때. 셋 다면 문장이 너무 길어짐
            lines += facts.get("difference", [])
        return " ".join(lines)
    references = ", ".join(
        f"{NUTRIENT_LABELS[item['key']][0]} {number(item['daily_reference'])}{NUTRIENT_LABELS[item['key']][1]}"
        for item in facts["items"]
    )
    # 뜻 문장도 붙임 : "105%가 무슨 뜻이야?"에 LLM이 질문 속 105를 쓰면 숫자 대조에 걸려 여기로 옴
    return " ".join([f"{facts['basis']}는 {references}이에요.", *facts["notes"].values()])


def nutrient_parts(items: Sequence[Mapping[str, Any]], value_key: str) -> list[str]:
    """항목 문장들. "하루 기준치의"는 값이 있는 첫 항목에만 붙임 (첫 항목이 정보 없음이어도 한 번은 나오게)."""
    first_valued = next((index for index, item in enumerate(items) if value_key in item), None)
    return [nutrient_text(item, value_key, index == first_valued) for index, item in enumerate(items)]


def nutrient_text(item: Mapping[str, Any], value_key: str, is_first: bool) -> str:
    """ "나트륨 2794.2mg(하루 기준치의 139.7%)". 첫 항목만 "하루 기준치의"를 붙임. 값이 없으면 "정보 없음"."""
    label, unit = NUTRIENT_LABELS[item["key"]]
    if value_key not in item:
        return f"{label} 정보 없음"
    prefix = "하루 기준치의 " if is_first else ""
    # 한 끼 값 옆에는 한 끼 퍼센트 (누적 퍼센트를 붙이면 한 끼가 139.7%인 것처럼 읽힘)
    percent = item["meal_percent"] if value_key == "meal_value" else item["percent"]
    return f"{label} {number(item[value_key])}{unit}({prefix}{number(percent)}%)"


def number(value: float) -> str:
    """48.0 → "48", 2794.2 → "2794.2". 화면처럼 소수 첫째가 0이면 뺌."""
    return str(int(value)) if value == int(value) else str(value)
