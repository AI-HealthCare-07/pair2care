"""영양소 건강 정보 Tool (ai_worker/chatbot/tools/nutrient_guide.py). DB, LLM 없이 확인함."""

import subprocess
import sys
from datetime import date, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from ai_worker.chatbot.answer_check import allowed_numbers, forbidden_hits, unknown_numbers
from ai_worker.chatbot.intent import classify_intent
from ai_worker.chatbot.tool_base import ToolContext
from ai_worker.chatbot.tools.nutrient_guide import GUIDES_BY_NUTRIENT, NutrientGuideArgs, NutrientGuideTool
from app.services.health_log_rules import KST
from app.services.meal_chat_rules import MEAL_FORBIDDEN_PHRASES

CTX = ToolContext(user_id=7, today=date(2026, 12, 17), now=datetime(2026, 12, 17, 13, 0, tzinfo=KST))


@pytest.mark.parametrize(
    ("nutrient", "name", "reference", "unit"),
    [("sodium_mg", "나트륨", 2000.0, "mg"), ("sugar_g", "당류", 100.0, "g"), ("carbs_g", "탄수화물", 324.0, "g")],
)
async def test_returns_reference_and_official_guides_only(
    nutrient: str, name: str, reference: float, unit: str
) -> None:
    result = await NutrientGuideTool().run(CTX, NutrientGuideArgs(nutrient=nutrient))  # type: ignore[arg-type]

    assert result.status == "ok"
    assert (result.facts["nutrient"], result.facts["daily_reference"], result.facts["unit"]) == (name, reference, unit)
    assert result.facts["guides"]  # 영양소마다 공식 가이드가 하나 이상 있어야 함
    for guide in result.facts["guides"]:
        assert set(guide) == {"summary", "action", "source"}  # url, id, signals는 안 넘김
        assert guide["source"].startswith("질병관리청")


def test_guides_come_from_health_guides_signals() -> None:
    assert [g.id for g in GUIDES_BY_NUTRIENT["sodium_mg"]] == ["htn_less_salt", "meal_less_salty_seasoning"]
    assert [g.id for g in GUIDES_BY_NUTRIENT["sugar_g"]] == ["dm_reduce_added_sugar"]
    assert [g.id for g in GUIDES_BY_NUTRIENT["carbs_g"]] == ["dm_more_fiber"]


@pytest.mark.parametrize("nutrient", ["sodium_mg", "sugar_g", "carbs_g"])
async def test_fallback_passes_answer_check(nutrient: str) -> None:
    tool = NutrientGuideTool()
    result = await tool.run(CTX, NutrientGuideArgs(nutrient=nutrient))  # type: ignore[arg-type]
    text = tool.fallback_text(result)

    assert "하루 기준치는" in text and "출처 : 질병관리청" in text
    assert unknown_numbers(text, allowed_numbers([result.facts])) == []
    assert forbidden_hits(text, [tool.name], tool.forbidden_phrases) == []


@pytest.mark.parametrize("raw", [{}, {"nutrient": "kcal"}, {"nutrient": "sodium_mg", "user_id": 1}])
def test_args_reject_values_outside_allow_list(raw: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        NutrientGuideArgs.model_validate(raw)


def test_tool_shape() -> None:
    tool = NutrientGuideTool()

    assert tool.name == "nutrient_guide"
    assert tool.forbidden_phrases == (*MEAL_FORBIDDEN_PHRASES, "오늘의 한 가지", "뇌졸중", "심장병", "심혈관", "비만")
    assert "food_facts" in tool.description and "meal_record" in tool.description


@pytest.mark.parametrize("question", ["소금 많이 먹으면 왜 안 좋아?", "설탕 줄이는 법 알려 줘", "염분 줄이려면?"])
async def test_rule_fallback_keeps_salt_and_sugar_questions_in_scope(question: str) -> None:
    assert await classify_intent(question) == "HEALTH_RECORD"


def test_tools_package_import_registers_nutrient_guide() -> None:
    code = "import ai_worker.chatbot.tools; from ai_worker.chatbot.tool_base import TOOLS; assert 'nutrient_guide' in TOOLS"
    subprocess.run([sys.executable, "-c", code], check=True)


@pytest.mark.parametrize(
    "answer",
    ["당류를 많이 먹으면 비만과 당뇨병 위험이 커져요.", "나트륨을 많이 먹으면 심장병과 뇌졸중으로 이어질 수 있어요."],
)
def test_disease_claims_outside_guides_are_blocked(answer: str) -> None:
    # 가이드에 없는 이유를 하이쿠가 채우면 답 검사에서 막힘 → fallback (#485 현지 리뷰)
    tool = NutrientGuideTool()
    assert forbidden_hits(answer, [tool.name], tool.forbidden_phrases) != []


async def test_guides_never_contain_blocked_phrases() -> None:
    # 금지어가 가이드 글 자체에 있으면 fallback도 막힘
    tool = NutrientGuideTool()
    for nutrient in ("sodium_mg", "sugar_g", "carbs_g"):
        result = await tool.run(CTX, NutrientGuideArgs(nutrient=nutrient))  # type: ignore[arg-type]
        texts = [text for guide in result.facts["guides"] for text in guide.values()]  # 가이드 글만 (키 이름은 내부 말)
        assert forbidden_hits(" ".join(texts), [tool.name], tool.forbidden_phrases) == []
