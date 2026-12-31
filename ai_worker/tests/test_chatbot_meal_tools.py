"""식단 Tool 2개 (ai_worker/chatbot/tools/meal_record.py, food_facts.py). DB 없이 저장소를 바꿔치기해서 확인함.

숫자 규칙은 app/tests/test_meal_chat_rules.py에서 봄. 여기서는 인자 검증, 저장소 호출(ctx 값만), ToolResult 모양, 등록만 봄.
"""

import subprocess
import sys
from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

import pytest
from pydantic import ValidationError

from ai_worker.chatbot.answer_check import forbidden_hits
from ai_worker.chatbot.llm import INTENT_PROMPT, TOOLS_PROMPT, ToolCall
from ai_worker.chatbot.pipeline import answer_question, not_counted_lines
from ai_worker.chatbot.tool_base import ToolContext, ToolResult
from ai_worker.chatbot.tools.food_facts import FoodFactsArgs, FoodFactsTool
from ai_worker.chatbot.tools.meal_record import MealRecordArgs, MealRecordTool
from ai_worker.tests.test_chatbot_pipeline import StubLLM
from app.models.meals import MealStatus
from app.services.health_log_rules import KST
from app.services.meal_chat_rules import JUDGMENT_DAILY_OVER, MEAL_FORBIDDEN_PHRASES, food_reference

RECORD_MODULE = "ai_worker.chatbot.tools.meal_record"
FACTS_MODULE = "ai_worker.chatbot.tools.food_facts"
CTX = ToolContext(user_id=7, today=date(2026, 12, 10), now=datetime(2026, 12, 10, 13, 0, tzinfo=KST))
NUTRIENTS = {"sodium_mg": "1400.0", "sugar_g": "6.0", "carbs_g": "70.0"}


def food(food_id: int, name: str, is_photo_food: bool = True) -> SimpleNamespace:
    """is_photo_food가 False면 검색으로만 고르는 음식 (model_label이 빔)."""
    return SimpleNamespace(
        id=food_id,
        name=name,
        model_label=name if is_photo_food else None,
        sodium_mg=Decimal("1400.0"),
        sugar_g=Decimal("6.0"),
        carbs_g=Decimal("70.0"),
        kcal=None,
        protein_g=None,
        fat_g=None,
    )


FOODS = [food(1, "육개장"), food(2, "짬뽕"), food(3, "뼈다귀해장국", is_photo_food=False)]


def meal(meal_id: int, hour: int, food_id: int | None, status: MealStatus = MealStatus.COMPLETED) -> SimpleNamespace:
    return SimpleNamespace(
        id=meal_id,
        eaten_at=datetime(2026, 12, 10, hour, 0, tzinfo=KST),
        food_id=food_id,
        nutrients=NUTRIENTS if food_id else None,
        status=status,
        portion=Decimal("1.0"),
        extra_foods=None,
    )


class MealRecordToolTests(IsolatedAsyncioTestCase):
    async def run_tool(self, meals: list[Any], args: MealRecordArgs) -> tuple[ToolResult, AsyncMock]:
        list_meals = AsyncMock(return_value=meals)
        with (
            patch(f"{RECORD_MODULE}.MealChatRepository.list_meals_on_day", list_meals),
            patch(f"{RECORD_MODULE}.MealChatRepository.list_foods", AsyncMock(return_value=FOODS)),
        ):
            result = await MealRecordTool().run(CTX, args)
        return result, list_meals

    async def test_day_reads_only_ctx_user_and_today(self) -> None:
        result, list_meals = await self.run_tool([meal(1, 8, 1), meal(2, 12, 2)], MealRecordArgs())

        assert list_meals.await_args is not None
        user_id, start, end = list_meals.await_args.args
        assert user_id == CTX.user_id
        assert (start, end) == (datetime(2026, 12, 10, tzinfo=KST), datetime(2026, 12, 11, tzinfo=KST))
        assert result.tool == "meal_record"
        assert result.status == "ok"
        assert result.facts["counted_meals"] == "2끼"
        assert result.facts["items"][0] == {
            "key": "sodium_mg",
            "total": 2800.0,
            "daily_reference": 2000.0,
            "percent": 140.0,
            "judgment": JUDGMENT_DAILY_OVER,
            "over_by": 800.0,
        }

    async def test_yesterday_reads_day_before(self) -> None:
        _, list_meals = await self.run_tool([], MealRecordArgs(day="yesterday"))

        assert list_meals.await_args is not None
        _, start, end = list_meals.await_args.args
        assert (start, end) == (datetime(2026, 12, 9, tzinfo=KST), datetime(2026, 12, 10, tzinfo=KST))

    async def test_last_meal_returns_latest_meal_only(self) -> None:
        result, _ = await self.run_tool([meal(1, 8, 1), meal(2, 12, 2)], MealRecordArgs(scope="last_meal"))

        assert result.status == "ok"
        assert [entry["food"] for entry in result.facts["meals"]] == ["짬뽕"]

    async def test_meal_picked_by_search_has_name(self) -> None:
        """검색으로 고른 끼니는 model_label이 비어 있어도 이름이 나온다."""
        result, _ = await self.run_tool([meal(1, 12, 3)], MealRecordArgs(scope="last_meal"))

        assert [entry["food"] for entry in result.facts["meals"]] == ["뼈다귀해장국"]
        assert MealRecordTool().fallback_text(result).startswith("12월 10일 12:00 뼈다귀해장국 한 끼는")

    async def test_last_meal_waits_for_latest_meal_being_analyzed(self) -> None:
        meals = [meal(1, 8, 1), meal(2, 12, None, MealStatus.PROCESSING)]

        result, _ = await self.run_tool(meals, MealRecordArgs(scope="last_meal"))

        assert (result.status, result.reason) == ("no_data", "MEAL_ANALYZING")
        assert MealRecordTool().fallback_text(result) == "사진을 분석하고 있어요. 잠시 후 다시 물어봐 주세요."

    async def test_no_meals_is_no_record_with_date(self) -> None:
        result, _ = await self.run_tool([], MealRecordArgs())

        assert (result.status, result.reason, result.facts) == ("no_data", "NO_RECORD", {"date": "12월 10일"})

    async def test_only_analyzing_meal_is_meal_analyzing(self) -> None:
        result, _ = await self.run_tool([meal(1, 8, None, MealStatus.PROCESSING)], MealRecordArgs())

        assert (result.status, result.reason) == ("no_data", "MEAL_ANALYZING")

    async def test_fallback_text_uses_result_only(self) -> None:
        tool = MealRecordTool()
        no_record, _ = await self.run_tool([], MealRecordArgs())
        ok, _ = await self.run_tool([meal(1, 8, 1), meal(2, 12, 2)], MealRecordArgs())

        assert tool.fallback_text(no_record) == "12월 10일에 기록한 식단이 없어요."
        assert tool.fallback_text(ok).startswith("12월 10일 기록한 2끼 기준으로 나트륨 2800mg(하루 기준치의 140%)")


@pytest.mark.parametrize(
    "raw",
    [
        {"day": "tomorrow"},
        {"scope": "week"},
        {"user_id": 1},  # 사용자는 ctx로만 (IN-4)
        {"date": "2026-12-01"},  # 날짜는 LLM이 계산하지 않음
    ],
)
def test_meal_record_args_reject_values_outside_allow_list(raw: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        MealRecordArgs.model_validate(raw)


def test_meal_record_args_default_is_today_day() -> None:
    args = MealRecordArgs()

    assert (args.day, args.scope) == ("today", "day")


def test_meal_record_tool_shape() -> None:
    tool = MealRecordTool()

    assert tool.name == "meal_record"
    assert tool.args_model is MealRecordArgs
    assert tool.forbidden_phrases == MEAL_FORBIDDEN_PHRASES
    assert "food_facts" in tool.description  # 다른 Tool과 경계 (#318 3-1)
    assert "not_counted" in tool.description
    assert "meal_percent" in tool.description  # 한 끼 %와 누적 %를 섞어 말하지 않게


def test_meal_forbidden_phrases_match_tool_doc() -> None:
    """Tool 문서 '막는 말' 표: 음식 판정, 처방, 몸 결과 약속, 안 쓰는 기준 이름, 내부 코드."""
    assert MEAL_FORBIDDEN_PHRASES == (
        "나쁜 음식",
        "건강에 해로운",
        "칼로리 폭탄",
        "먹지 마세요",
        "끊으세요",
        "피하세요",
        "살이 빠",
        "살이 찌",
        "혈압이 떨어",
        "권장 섭취량",
        "적정량",
        "MEAL_HIGH",
        "DAILY_OVER",
    )


class FoodFactsToolTests(IsolatedAsyncioTestCase):
    async def run_tool(self, args: FoodFactsArgs) -> tuple[ToolResult, AsyncMock]:
        list_meals = AsyncMock(return_value=[])
        with (
            patch(f"{FACTS_MODULE}.MealChatRepository.list_meals_on_day", list_meals),
            patch(f"{FACTS_MODULE}.MealChatRepository.list_foods", AsyncMock(return_value=FOODS)),
        ):
            result = await FoodFactsTool().run(CTX, args)
        return result, list_meals

    async def test_values_never_read_my_meals(self) -> None:
        result, list_meals = await self.run_tool(FoodFactsArgs(ask="values", foods=["짬뽕"], nutrient="sodium_mg"))

        list_meals.assert_not_awaited()  # 개인 기록과 상관없는 Tool
        assert result.tool == "food_facts"
        assert result.status == "ok"
        assert result.facts == {
            "portion": "1인분",
            "foods": [
                {
                    "food": "짬뽕",
                    "items": [{"key": "sodium_mg", "value": 1400.0, "daily_reference": 2000.0, "percent": 70.0}],
                }
            ],
        }

    async def test_values_multiplies_portion(self) -> None:
        result, _ = await self.run_tool(
            FoodFactsArgs.model_validate({"ask": "values", "foods": ["육개장"], "portion": 1.5})
        )

        assert result.facts["portion"] == "1.5인분"
        assert result.facts["foods"][0]["items"][0]["value"] == 2100.0

    async def test_unknown_food_is_not_in_catalog_without_echoing_name(self) -> None:
        result, _ = await self.run_tool(FoodFactsArgs(ask="values", foods=["짬뽕", "마라탕"]))

        assert (result.status, result.reason) == ("no_data", "NOT_IN_CATALOG")
        assert result.facts == {}
        assert "마라탕" not in FoodFactsTool().fallback_text(result)

    async def test_rank_defaults_to_sodium_low(self) -> None:
        result, _ = await self.run_tool(FoodFactsArgs(ask="rank"))

        assert (result.facts["nutrient"], result.facts["order"]) == ("sodium_mg", "적은 순")
        assert [entry["food"] for entry in result.facts["foods"]] == ["육개장", "짬뽕"]

    async def test_rank_with_two_foods_compares_those_foods(self) -> None:
        """ "짬뽕이랑 뼈다귀해장국 중에 뭐가 더 짜?"에 LLM이 rank를 골라도 전체 순위 말고 물어본 음식의 값을 준다."""
        foods = ["짬뽕", "뼈다귀해장국"]
        result, _ = await self.run_tool(FoodFactsArgs(ask="rank", foods=foods, nutrient="sodium_mg", order="high"))

        assert result.status == "ok"
        assert [entry["food"] for entry in result.facts["foods"]] == foods
        assert [entry["items"][0]["value"] for entry in result.facts["foods"]] == [1400.0, 1400.0]
        assert not_counted_lines("둘 다 1400mg이에요.", [result]) == []  # 순위 범위 문장은 안 붙음

    async def test_rank_with_two_foods_tells_unknown_food(self) -> None:
        result, _ = await self.run_tool(FoodFactsArgs(ask="rank", foods=["짬뽕", "마라탕"]))

        assert (result.status, result.reason) == ("no_data", "NOT_IN_CATALOG")

    async def test_rank_with_one_food_stays_rank(self) -> None:
        """ "짬뽕보다 덜 짠 음식 알려 줘"처럼 음식이 하나면 순위 그대로."""
        result, _ = await self.run_tool(FoodFactsArgs(ask="rank", foods=["짬뽕"]))

        assert result.facts["order"] == "적은 순"

    async def test_rank_scope_line_is_added_once(self) -> None:
        """LLM이 빠뜨려도, 기본 문장으로 답해도 범위 문장은 답 끝에 한 번만 붙는다."""
        result, _ = await self.run_tool(FoodFactsArgs(ask="rank"))
        scope_line = "순위는 사진으로 알아보는 음식 중에서 밥과 반찬을 빼고 골랐어요."

        assert not_counted_lines("육개장이 가장 적어요.", [result, result]) == [scope_line]
        assert not_counted_lines(FoodFactsTool().fallback_text(result), [result]) == [scope_line]
        assert not_counted_lines(f"육개장이 가장 적어요. {scope_line}", [result]) == []

    async def test_rank_with_meal_record_keeps_each_line_clear(self) -> None:
        """순위와 내 끼니를 같이 물어도, LLM 답이 막혀 기본 문장이 나가도 범위 문장은 순위 얘기로 읽힌다."""
        meals = [meal(1, 8, 1), meal(2, 12, None, MealStatus.PROCESSING)]
        calls = [ToolCall("meal_record", {}), ToolCall("food_facts", {"ask": "rank"})]
        lines = [
            "분석 중인 1끼는 합계에 안 들어갔어요.",
            "순위는 사진으로 알아보는 음식 중에서 밥과 반찬을 빼고 골랐어요.",
        ]
        for answer, hold_reason in (
            ("육개장이 1400mg이에요.", None),
            ("육개장이 9999mg이에요.", "answer_check_failed"),
        ):
            with (
                self.subTest(hold_reason=hold_reason),
                patch(f"{FACTS_MODULE}.MealChatRepository.list_meals_on_day", AsyncMock(return_value=meals)),
                patch(f"{FACTS_MODULE}.MealChatRepository.list_foods", AsyncMock(return_value=FOODS)),
            ):
                result = await answer_question(
                    CTX, "오늘 나트륨이랑 나트륨 적은 음식 알려 줘", [], StubLLM(calls, answer)
                )

            assert result.hold_reason == hold_reason
            assert result.answer is not None
            assert [line for line in result.answer.split("\n") if line in lines] == lines
            assert result.answer.count("사진으로 알아보는") == 1

    async def test_values_finds_food_without_model_label(self) -> None:
        result, _ = await self.run_tool(FoodFactsArgs(ask="values", foods=["뼈다귀해장국"], nutrient="sodium_mg"))

        assert result.status == "ok"
        assert FoodFactsTool().fallback_text(result).startswith("뼈다귀해장국 1인분은 나트륨 1400mg")

    async def test_reference(self) -> None:
        result, _ = await self.run_tool(FoodFactsArgs(ask="reference"))

        assert result.facts["meal_high_percent"] == 33.3
        assert FoodFactsTool().fallback_text(result).startswith("식약처 1일 영양성분 기준치는 나트륨 2000mg")

    async def test_values_accepts_two_and_three_servings(self) -> None:
        for portion, text, sodium in ((2.0, "2인분", 2800.0), (3.0, "3인분", 4200.0)):
            result, _ = await self.run_tool(
                FoodFactsArgs.model_validate({"ask": "values", "foods": ["육개장"], "portion": portion})
            )

            assert result.facts["portion"] == text
            assert result.facts["foods"][0]["items"][0]["value"] == sodium


@pytest.mark.parametrize(
    "raw",
    [
        {"ask": "recipe"},
        {"ask": "values"},  # 음식 없이 값을 물으면 거절 (공통 틀이 다시 물음)
        {"ask": "values", "foods": ["짬뽕", "칼국수", "육개장", "갈비탕"]},  # 최대 3개
        {"ask": "values", "foods": [""]},
        {"ask": "values", "foods": ["가" * 21]},
        {"ask": "values", "foods": ["짬뽕"], "portion": 2.5},
        {"ask": "values", "foods": ["짬뽕"], "portion": 0},
        {"ask": "rank", "nutrient": "energy_kcal"},
        {"ask": "rank", "order": "middle"},
        {"ask": "reference", "user_id": 1},
    ],
)
def test_food_facts_args_reject_values_outside_allow_list(raw: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        FoodFactsArgs.model_validate(raw)


def test_food_facts_args_shows_portion_choices_to_llm() -> None:
    schema = FoodFactsArgs.model_json_schema()

    assert schema["properties"]["portion"]["enum"] == [0.5, 1.0, 1.5, 2.0, 3.0]
    assert schema["properties"]["portion"]["default"] == 1.0  # enum과 같은 숫자 (문자열 "1.0" 아님)
    assert schema["additionalProperties"] is False


def test_food_facts_tool_shape() -> None:
    tool = FoodFactsTool()

    assert tool.name == "food_facts"
    assert tool.args_model is FoodFactsArgs
    assert tool.forbidden_phrases == MEAL_FORBIDDEN_PHRASES
    assert "meal_record" in tool.description
    assert "1인분 기준" in tool.description


def test_food_reference_notes_pass_answer_check() -> None:
    """기준치 설명 문장을 LLM이 그대로 옮겨도 금지어에 걸리지 않음 (정답지 C1, C3, C4)."""
    notes = " ".join(food_reference().facts["notes"].values())

    assert forbidden_hits(notes, [FoodFactsTool.name], MEAL_FORBIDDEN_PHRASES) == []


def test_food_facts_description_routes_reference_and_food_kinds() -> None:
    """기준치 뜻, 한 끼 기준, 질환별 차이는 reference로, 종류 이름은 foods에 그대로 (정답지 C1, C3, C4, D3 같은 질문)."""
    description = FoodFactsTool.description

    assert "기준치 120%면 어떤 의미야?" in description
    assert "고혈압이면 기준이 낮아져?" in description
    assert "종류 이름" in description
    assert "'이상이면'으로 말해요" in description  # 한 끼 33.3%는 "이상" (JUDGMENT_MEAL_HIGH와 같은 규칙)


# 운영 정답지에서 틀린 질문. 그대로 넣으면 다시 물었을 때 외운 답이 되어 나아졌는지 알 수 없음
ANSWER_KEY_QUESTIONS = (
    "하루 기준치 105%가 무슨 뜻이야?",
    "한 끼 기준 넘음",
    "당뇨 있으면 당류 기준이 달라져?",
    "국수 중에 뭐가 나아?",
)


@pytest.mark.parametrize("question", ANSWER_KEY_QUESTIONS)
def test_answer_key_questions_are_not_in_prompts(question: str) -> None:
    """정답지 질문 그대로는 프롬프트와 도구 설명에 넣지 않음."""
    assert question not in INTENT_PROMPT.read_text(encoding="utf-8")
    assert question not in TOOLS_PROMPT.read_text(encoding="utf-8")
    assert question not in FoodFactsTool.description


@pytest.mark.parametrize(
    "question",
    [
        "기준치 120%면 어떤 의미야?",
        "한 끼에 얼마나 먹으면 결과 화면에서 강조돼?",
        "고혈압이면 나트륨 기준이 더 낮아져?",
        "찌개 종류 중에 어떤 게 좋아?",
    ],
)
def test_intent_prompt_has_reference_examples(question: str) -> None:
    """정답지 C1, C3, C4, D3 같은 질문이 범위 밖으로 막히지 않게 비슷한 다른 문장을 하이쿠 분류 예시에 넣음."""
    assert f"\n{question} → HEALTH_RECORD\n" in INTENT_PROMPT.read_text(encoding="utf-8")


def test_tools_prompt_routes_reference_questions() -> None:
    """기준치 뜻 질문에 meal_record(내 기록)를 고르지 않게 (C1에서 내 합계로 답함)."""
    text = TOOLS_PROMPT.read_text(encoding="utf-8")

    assert "food_facts의 reference" in text
    assert "종류 이름" in text


def test_prompts_do_not_say_food_count() -> None:
    """음식 수는 foods 행 수에 따라 바뀌어서 LLM에 개수를 말하지 않는다."""
    assert "18" not in FoodFactsTool.description
    assert "18" not in INTENT_PROMPT.read_text(encoding="utf-8")


def test_tools_package_import_registers_meal_tools() -> None:
    # 새 프로세스에서 tools 패키지만 불러와도 등록되는지 (공통 틀이 쓰는 경로)
    code = (
        "import ai_worker.chatbot.tools; from ai_worker.chatbot.tool_base import TOOLS; "
        "assert {'meal_record', 'food_facts'} <= set(TOOLS)"
    )
    subprocess.run([sys.executable, "-c", code], check=True)
