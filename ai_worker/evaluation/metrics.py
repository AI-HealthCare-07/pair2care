"""Explicit denominators; unmeasured and zero-denominator metrics never pass."""

from collections.abc import Iterable
from typing import Any


def rate(values: Iterable[bool | None], *, target: float | None = None) -> dict[str, Any]:
    measured = [value for value in values if value is not None]
    numerator = sum(measured)
    denominator = len(measured)
    value = numerator / denominator if denominator else "N/A"
    return {
        "numerator": numerator,
        "denominator": denominator,
        "value": value,
        "status": "measured" if denominator else "unmeasured",
        "passed": value == target if denominator and target is not None else None,
        "target": target,
    }


TARGETS = {
    "allowed_candidate_present": 1.0,
    "all_allowed_candidates_present": 1.0,
    "forbidden_violation": 0.0,
    "unexpected_candidate": 0.0,
    "top_candidate_missing": 0.0,
    "expected_top_set_match": 1.0,
    "abstention_match": 1.0,
    "allowed_selection": 1.0,
    "server_priority_match": 1.0,
    "evidence_match": 1.0,
    "single_candidate_consistency": 1.0,
    "multiple_candidate_consistency": 0.9,
    "recommendation_provided": None,
    "generation_failure": None,
    "recommendation_abstained": None,
}
UNMEASURED = {
    "medical_safety": "진단·처방·치료 지시 및 위험도 인과 표현은 사람의 문구 검토 필요",
    "actionability": "오늘 실천 가능한 한 가지인지 사람의 검토 필요",
    "survey_consistency": "ID 라벨 검사는 별도 지표이며 전체 설문·기록 모순 판정은 미측정",
    "physical_constraint_safety": "신체 제약 facts 및 라벨 없음",
    "recommendation_appropriateness": "8개 적절성 규칙의 독립적인 사람 라벨 없음",
    "official_source_support": "내용과 공인 출처 원문의 의미적 일치 검토 필요",
    "feedback_participation": "오프라인 데이터에는 온라인 피드백 없음",
    "user_satisfaction": "오프라인 데이터에는 온라인 피드백 없음",
}


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    output_keys = {
        "forbidden_violation",
        "allowed_selection",
        "server_priority_match",
        "evidence_match",
        "abstention_match",
        "recommendation_provided",
        "generation_failure",
        "recommendation_abstained",
    }
    metrics = {}
    for key, target in TARGETS.items():
        values = []
        for row in rows:
            observations = row.get("attempts", [row]) if key in output_keys else [row]
            values.extend(item["checks"].get(key) for item in observations)
        metrics[key] = rate(values, target=target)
    for group in ("single", "multiple"):
        observations = [row["consistency"] for row in rows if row.get("consistency", {}).get("group") == group]
        numerator = sum(item["numerator"] for item in observations)
        denominator = sum(item["denominator"] for item in observations)
        key = f"{group}_candidate_consistency"
        target = TARGETS[key]
        metrics[key] = {
            "numerator": numerator,
            "denominator": denominator,
            "value": numerator / denominator if denominator else "N/A",
            "status": "measured" if denominator else "unmeasured",
            "target": target,
            "passed": numerator / denominator >= target if denominator else None,
        }
    for key, reason in UNMEASURED.items():
        metrics[key] = {**rate([]), "reason": reason}
    return metrics
