"""추천 가드레일 규칙 ID, 금지어, 기록 형식 (새 동작 테스트, 동작 보존 테스트와 분리)."""

from ai_worker.tasks.guardrails import (
    G_IN_FACTS,
    G_IN_NO_EVIDENCE,
    HOLD_NO_EVIDENCE,
    INPUT_RULES,
    OUTPUT_RULES,
    GuardrailCheck,
    find_forbidden_phrases,
    to_record,
)
from ai_worker.tasks.llm_recommendation import generate_recommendation, load_guides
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
