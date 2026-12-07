"""추천 가드레일 규칙 ID, 금지어, 기록 형식 (새 동작 테스트, 동작 보존 테스트와 분리)."""

import json
from dataclasses import replace

from ai_worker.tasks.guardrails import (
    G_IN_ALREADY_DOING,
    G_IN_FACTS,
    G_IN_NO_EVIDENCE,
    G_IN_PRIORITY,
    G_IN_RISK_SIGNAL,
    G_OUT_ALLOWED,
    G_OUT_FORMAT,
    G_OUT_PHRASE,
    HOLD_GUARDRAIL,
    HOLD_NO_EVIDENCE,
    INPUT_RULES,
    OUTPUT_RULES,
    GuardrailCheck,
    find_forbidden_phrases,
    format_guardrail_log,
    to_record,
)
from ai_worker.tasks.llm_recommendation import (
    NO_EVIDENCE,
    ClaudeCallError,
    RecommendationResult,
    generate_recommendation,
    load_guides,
)
from ai_worker.tests.test_guardrail_behavior_preserved import FirstCandidateSelector


def test_all_guides_pass_forbidden_phrases() -> None:
    for guide in load_guides():
        assert find_forbidden_phrases(guide.action) == (), guide.id


def test_forbidden_phrase_detected_in_list_order() -> None:
    assert find_forbidden_phrases("혈압 위험이 높기 때문에 약을 드세요") == ("약을", "때문에", "위험이")


def test_record_has_ids_only() -> None:
    check = GuardrailCheck(G_IN_FACTS, "input", "filtered", ("name",))
    assert to_record(check) == {"rule_id": "G-IN-1", "stage": "input", "outcome": "filtered", "detail": ["name"]}


def test_rule_lists_cover_all_rules_once() -> None:
    assert INPUT_RULES == ("G-IN-1", "G-IN-2", "G-IN-3", "G-IN-4", "G-IN-5")
    assert OUTPUT_RULES == ("G-OUT-1", "G-OUT-2", "G-OUT-3")


def rule(result, rule_id: str) -> GuardrailCheck:
    return next(check for check in result.guardrails if check.rule_id == rule_id)


async def test_unknown_fact_key_is_filtered() -> None:
    result = await generate_recommendation(
        "DAILY_ACTION",
        {"is_current_smoker": True, "name": "x"},
        selector=FirstCandidateSelector(),
        guides=load_guides(),
    )
    assert rule(result, G_IN_FACTS).outcome == "filtered"
    assert rule(result, G_IN_FACTS).detail == ("name",)
    assert rule(result, G_IN_NO_EVIDENCE).outcome == "pass"
    assert result.hold_reason is None


async def test_no_evidence_is_blocked_without_calling_model() -> None:
    result = await generate_recommendation(
        "DAILY_ACTION", {"name": "x"}, selector=FirstCandidateSelector(), guides=load_guides()
    )
    assert rule(result, G_IN_NO_EVIDENCE).outcome == "blocked"
    assert result.hold_reason == HOLD_NO_EVIDENCE
    assert result.called_model is False


async def daily(facts: dict) -> RecommendationResult:
    return await generate_recommendation("DAILY_ACTION", facts, selector=FirstCandidateSelector(), guides=load_guides())


async def test_elevated_signal_without_level_is_filtered_and_held() -> None:
    result = await daily({"is_hypertension_risk_elevated": True})
    assert rule(result, G_IN_RISK_SIGNAL).detail == ("is_hypertension_risk_elevated",)
    assert result.hold_reason == HOLD_NO_EVIDENCE
    assert result.called_model is False


async def test_already_walking_filters_walk_start() -> None:
    result = await daily({"is_current_smoker": True, "has_zero_walk_days": True, "walk_days_this_week": 3})
    assert rule(result, G_IN_ALREADY_DOING).detail == ("prevention_walk",)


async def test_lower_priority_guide_is_filtered() -> None:
    result = await daily({"is_current_smoker": True, "has_walk_days": True, "walk_days_this_week": 3})
    assert "prevention_keep_walking" in rule(result, G_IN_PRIORITY).detail
    assert rule(result, G_IN_ALREADY_DOING).outcome == "pass"


async def test_meal_has_no_daily_input_rules() -> None:
    result = await generate_recommendation(
        "MEAL_ALTERNATIVE", {"is_drink": True, "sugar_g": 30}, selector=FirstCandidateSelector(), guides=load_guides()
    )
    rule_ids = {check.rule_id for check in result.guardrails}
    assert {"G-IN-1", "G-IN-5"} <= rule_ids
    assert not {"G-IN-2", "G-IN-3", "G-IN-4"} & rule_ids


class FailingSelector:
    """AnthropicSelector가 실패할 때처럼 ClaudeCallError를 원인과 함께 던짐."""

    def __init__(self, message: str, cause: Exception | None = None) -> None:
        self.message, self.cause = message, cause

    async def choose(self, prompt: str, allowed_ids: list[str]) -> tuple[str, dict[str, int]]:
        raise ClaudeCallError(self.message) from self.cause


async def failure_checks(selector: FailingSelector) -> dict[str, str]:
    try:
        await generate_recommendation(
            "DAILY_ACTION", {"is_current_smoker": True}, selector=selector, guides=load_guides()
        )
    except ClaudeCallError as exc:
        return {check.rule_id: check.outcome for check in exc.guardrails}
    raise AssertionError("ClaudeCallError가 나야 함")


async def test_success_has_all_eight_rules_in_order() -> None:
    result = await daily({"is_current_smoker": True})
    assert [check.rule_id for check in result.guardrails] == [
        "G-IN-1",
        "G-IN-2",
        "G-IN-3",
        "G-IN-4",
        "G-IN-5",
        "G-OUT-1",
        "G-OUT-2",
        "G-OUT-3",
    ]


async def test_forbidden_phrase_guide_is_held() -> None:
    guide = next(g for g in load_guides() if g.id == "prevention_tobacco_support")
    bad = replace(guide, action="금연 치료를 받아 보세요")
    result = await generate_recommendation(
        "DAILY_ACTION", {"is_current_smoker": True}, selector=FirstCandidateSelector(), guides=[bad]
    )
    assert result.content == NO_EVIDENCE and result.sources == []
    assert result.called_model is True and result.hold_reason == HOLD_GUARDRAIL
    assert rule(result, G_OUT_PHRASE).detail == ("prevention_tobacco_support", "치료")


async def test_outside_id_is_allowed_rule() -> None:
    checks = await failure_checks(
        FailingSelector("Claude 추천 선택 실패", ValueError("모델이 허용되지 않은 근거 ID를 선택함"))
    )
    assert checks[G_OUT_ALLOWED] == "blocked" and G_OUT_FORMAT not in checks


async def test_bad_json_and_max_tokens_are_format_rule() -> None:
    bad_json = await failure_checks(FailingSelector("Claude 추천 선택 실패", json.JSONDecodeError("x", "", 0)))
    cut = await failure_checks(FailingSelector("Claude 추천 응답이 max_tokens 한도에 도달함"))
    assert bad_json[G_OUT_FORMAT] == "blocked" and cut[G_OUT_FORMAT] == "blocked"


async def test_timeout_is_not_output_violation() -> None:
    checks = await failure_checks(FailingSelector("Claude 추천 선택 실패", TimeoutError()))
    assert checks["G-IN-5"] == "pass"
    assert G_OUT_FORMAT not in checks and G_OUT_ALLOWED not in checks


def test_log_line_has_only_non_pass_checks() -> None:
    checks = (
        GuardrailCheck("G-IN-1", "input", "pass"),
        GuardrailCheck("G-IN-3", "input", "filtered", ("prevention_walk",)),
        GuardrailCheck("G-OUT-3", "output", "blocked", ("prevention_walk", "치료")),
    )
    assert format_guardrail_log(checks) == "G-IN-3:filtered:prevention_walk G-OUT-3:blocked:prevention_walk,치료"
    assert format_guardrail_log((GuardrailCheck("G-IN-1", "input", "pass"),)) == ""
