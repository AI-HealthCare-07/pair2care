"""추천 가드레일 규칙 ID, 금지어, 기록 형식 (새 동작 테스트, 동작 보존 테스트와 분리)."""

from ai_worker.tasks.guardrails import (
    G_IN_FACTS,
    INPUT_RULES,
    OUTPUT_RULES,
    GuardrailCheck,
    find_forbidden_phrases,
    to_record,
)
from ai_worker.tasks.llm_recommendation import load_guides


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
