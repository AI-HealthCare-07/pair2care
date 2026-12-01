"""명시적 파일 지정과 이중 opt-in으로만 실행하는 유료 Claude smoke test."""

import os

import pytest

from ai_worker.tasks.llm_recommendation import generate_recommendation

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_LIVE_LLM_TESTS") != "1"
    or not os.getenv("ANTHROPIC_API_KEY")
    or os.getenv("CI", "").lower() in {"1", "true"}
    or os.getenv("GITHUB_ACTIONS", "").lower() == "true",
    reason="Requires explicit live opt-in and API key outside CI",
)


@pytest.mark.parametrize(
    ("kind", "facts"),
    [
        ("DAILY_ACTION", {"has_zero_walk_days": True}),
        ("DAILY_ACTION", {"is_hypertension_diagnosed": True}),
        ("MEAL_ALTERNATIVE", {"sodium_mg": 900, "is_broth_dish": True}),
        ("MEAL_ALTERNATIVE", {"sodium_mg": 900, "carbs_g": 80, "is_broth_dish": True}),
    ],
)
async def test_live_selector(kind, facts):
    # 실사용자 데이터 없이 두 추천 유형의 단일/복수 후보를 검증한다.
    result = await generate_recommendation(kind, facts)
    assert result.called_model
    assert len(result.sources) == 1
    assert result.content.endswith(" [1]")
    assert result.input_tokens > 0
    assert result.output_tokens > 0
    if kind == "MEAL_ALTERNATIVE":
        assert result.prompt_version == "llm_meal_verified_actions_v6"
    else:
        assert result.prompt_version == "llm_verified_actions_v6"
