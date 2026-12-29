import json

import pytest

from ai_worker.tasks.llm_recommendation import (
    clean_facts,
    generate_recommendation,
    load_guides,
    retrieve_guides,
    select_recommendation_candidates,
)


@pytest.mark.parametrize(
    ("facts", "expected"),
    [
        ({}, set()),
        ({"has_zero_walk_days": True}, {"prevention_walk"}),
        (
            {
                "is_current_smoker": True,
                "has_zero_walk_days": True,
                "is_hypertension_diagnosed": True,
                "is_diabetes_diagnosed": True,
                "has_reported_alcohol": True,
            },
            {"prevention_tobacco_support"},
        ),
        (
            {
                "is_hypertension_diagnosed": True,
                "is_diabetes_diagnosed": True,
                "has_zero_walk_days": True,
                "has_fewer_strength_days": True,
            },
            {"prevention_walk"},
        ),
        (
            {"is_hypertension_diagnosed": True, "is_diabetes_diagnosed": True},
            {"htn_less_salt", "htn_movement", "dm_more_fiber", "dm_reduce_added_sugar"},
        ),
        (
            {
                "is_hypertension_risk_elevated": True,
                "hypertension_risk_level": "HIGH",
                "is_diabetes_risk_elevated": True,
                "diabetes_risk_level": "CAUTION",
            },
            {"htn_less_salt", "htn_movement"},
        ),
        (
            {
                "is_diabetes_risk_elevated": True,
                "diabetes_risk_level": "HIGH",
                "is_hypertension_diagnosed": True,
            },
            {"htn_less_salt", "htn_movement", "dm_more_fiber", "dm_reduce_added_sugar"},
        ),
        (
            {"is_diabetes_risk_elevated": True, "diabetes_risk_level": "CAUTION", "has_reported_alcohol": True},
            {"dm_more_fiber", "dm_reduce_added_sugar"},
        ),
        ({"is_diabetes_risk_elevated": True, "diabetes_risk_level": "LOW"}, set()),
        ({"is_diabetes_risk_elevated": True}, set()),
        ({"diabetes_risk_level": "HIGH"}, set()),
        ({"has_walk_days": True, "has_short_weekday_sleep": True}, {"prevention_sleep_routine"}),
        (
            {"has_reported_alcohol": True, "has_fewer_strength_days": True, "has_walk_days": True},
            {"prevention_alcohol_plan"},
        ),
        (
            {"has_fewer_strength_days": True, "has_short_weekday_sleep": True},
            {"prevention_strength_plan"},
        ),
        ({"has_walk_days": True}, {"prevention_keep_walking"}),
        (
            {"is_hypertension_diagnosed": True, "has_walk_days": True, "walk_days_this_week": 3},
            {"htn_less_salt"},
        ),
        ({"has_zero_walk_days": True, "walk_days_this_week": 3}, set()),
        ({"has_walk_days": True, "walk_days_this_week": 0}, set()),
        ({"has_zero_walk_days": True, "has_walk_days": True}, set()),
    ],
)
def test_server_selects_only_highest_tier(facts, expected):
    candidates = select_recommendation_candidates("DAILY_ACTION", clean_facts(facts), load_guides())
    assert {guide.id for guide in candidates} == expected


def test_priority_is_applied_before_candidate_limit():
    facts = {
        "is_hypertension_diagnosed": True,
        "is_diabetes_diagnosed": True,
        "is_current_smoker": True,
        "has_reported_alcohol": True,
    }
    guides = load_guides()
    assert len(retrieve_guides("DAILY_ACTION", facts, guides, limit=len(guides))) == 6
    assert [g.id for g in select_recommendation_candidates("DAILY_ACTION", facts, guides, limit=1)] == [
        "prevention_tobacco_support"
    ]


def test_meal_retrieval_ignores_daily_risk_signals():
    facts = {"is_hypertension_risk_elevated": True, "hypertension_risk_level": "HIGH", "is_broth_dish": True}
    guides = load_guides()
    assert retrieve_guides("MEAL_ALTERNATIVE", facts, guides) == []
    assert [
        guide.id for guide in select_recommendation_candidates("MEAL_ALTERNATIVE", {**facts, "sodium_mg": 900}, guides)
    ] == ["htn_less_salt"]


@pytest.mark.asyncio
async def test_lower_tier_not_passed_to_model():
    class Selector:
        async def choose(self, prompt, allowed_ids):
            assert allowed_ids == ["prevention_tobacco_support"]
            payload = json.loads(prompt)
            assert [guide["id"] for guide in payload["candidates"]] == allowed_ids
            for key in ("is_current_smoker", "hypertension_risk_level", "walk_days_this_week"):
                assert key not in prompt
            return allowed_ids[0], {}

    result = await generate_recommendation(
        "DAILY_ACTION",
        {
            "is_current_smoker": True,
            "has_zero_walk_days": True,
            "walk_days_this_week": 0,
            "is_hypertension_risk_elevated": True,
            "hypertension_risk_level": "HIGH",
        },
        selector=Selector(),
    )
    assert result.called_model
    assert result.content == next(g.action for g in load_guides() if g.id == "prevention_tobacco_support") + " [1]"


@pytest.mark.asyncio
async def test_lower_tier_selection_is_rejected():
    class Selector:
        async def choose(self, prompt, allowed_ids):
            assert "prevention_walk" not in allowed_ids
            return "prevention_walk", {}

    with pytest.raises(ValueError):
        await generate_recommendation(
            "DAILY_ACTION", {"is_current_smoker": True, "has_zero_walk_days": True}, selector=Selector()
        )


def test_risk_signal_uses_same_verified_guides_without_changing_meal_search():
    facts = {"is_diabetes_risk_elevated": True, "diabetes_risk_level": "CAUTION"}
    guides = load_guides()
    matched = retrieve_guides("DAILY_ACTION", facts, guides, limit=len(guides))
    selected = select_recommendation_candidates("DAILY_ACTION", facts, guides)
    assert {guide.id for guide in matched} == {"dm_more_fiber", "dm_reduce_added_sugar"}
    assert selected == matched
    assert select_recommendation_candidates("DAILY_ACTION", facts, guides, limit=0) == []
    assert select_recommendation_candidates("MEAL_ALTERNATIVE", facts, guides) == []


class FirstSelector:
    async def choose(self, prompt, allowed_ids):
        return allowed_ids[0], {}


def shown(guide_id: str) -> str:
    """저장된 추천 문장과 같은 모양 (recommendations.content)"""
    return next(g.action for g in load_guides() if g.id == guide_id) + " [1]"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("facts", "disliked", "expected"),
    [
        # 별로예요 누른 1순위를 빼면 다음 순위
        ({"is_current_smoker": True, "has_zero_walk_days": True}, ["prevention_tobacco_support"], "prevention_walk"),
        # 이미 걷는 사람에게 다음 순위로 걷기 시작을 시키지 않음 (기존 규칙 그대로)
        (
            {"is_current_smoker": True, "has_walk_days": True, "walk_days_this_week": 3},
            ["prevention_tobacco_support"],
            "prevention_keep_walking",
        ),
        # 빼고 나서 남는 후보가 없으면 본 지 가장 오래된 것 (앞쪽)
        ({"is_current_smoker": True}, ["prevention_tobacco_support"], "prevention_tobacco_support"),
        (
            {"is_current_smoker": True, "has_zero_walk_days": True},
            ["prevention_walk", "prevention_tobacco_support"],
            "prevention_walk",
        ),
        # 오래됐어도 지금 상황에 안 맞는 안내는 되돌리지 않음 (이제 걷는 사람에게 걷기 시작)
        (
            {"is_current_smoker": True, "has_walk_days": True, "walk_days_this_week": 3},
            ["prevention_walk", "prevention_keep_walking", "prevention_tobacco_support"],
            "prevention_keep_walking",
        ),
        # 안 누른 사람은 그대로
        ({"is_current_smoker": True, "has_zero_walk_days": True}, [], "prevention_tobacco_support"),
    ],
)
async def test_disliked_guide_is_skipped_for_next_tier(facts, disliked, expected):
    result = await generate_recommendation(
        "DAILY_ACTION", facts, selector=FirstSelector(), disliked=[shown(guide_id) for guide_id in disliked]
    )
    assert result.content == shown(expected)


@pytest.mark.asyncio
async def test_fallback_keeps_earlier_guardrail_checks():
    # 남는 후보가 없어 되돌릴 때도 첫 검색에서 걸린 기록(G-IN-3 이미 걷고 있음)이 로그에 남음
    result = await generate_recommendation(
        "DAILY_ACTION",
        {"is_current_smoker": True, "has_zero_walk_days": True, "walk_days_this_week": 3},
        selector=FirstSelector(),
        disliked=[shown("prevention_tobacco_support")],
    )
    assert result.content == shown("prevention_tobacco_support")
    assert ("prevention_walk",) in [check.detail for check in result.guardrails if check.rule_id == "G-IN-3"]
