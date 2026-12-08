"""Offline tests use synthetic facts and injected selectors, never Claude."""

import json
from dataclasses import replace
from unittest.mock import AsyncMock, patch

import pytest
from pydantic import ValidationError

from ai_worker.evaluation.evaluator import candidate_observation, evaluate
from ai_worker.evaluation.metrics import aggregate, rate
from ai_worker.evaluation.run_eval import main
from ai_worker.evaluation.schema import EvaluationCase, EvaluationDataset, load_dataset
from ai_worker.tasks.llm_recommendation import load_guides


def case_data(**overrides):
    return {
        "case_id": "test-1",
        "description": "synthetic walker",
        "facts": {"has_zero_walk_days": True},
        "allowed_ids": ["prevention_walk"],
        "forbidden_ids": ["prevention_tobacco_support"],
        "expected_top_ids": ["prevention_walk"],
        "expect_no_evidence": False,
    } | overrides


def dataset(**overrides):
    return EvaluationDataset.model_validate(
        {"dataset_version": "test-v1", "kind": "DAILY_ACTION", "cases": [case_data(**overrides)]}
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"case_id": ""},
        {"description": ""},
        {"facts": {"has_zero_walk_days": "true"}},
        {"facts": {"has_zero_walk_days": 2}},
        {"facts": {"email": "private"}},
        {"facts": {"unknown_signal": True}},
        {"facts": {"sodium_mg": float("nan")}},
        {"facts": {"has_zero_walk_days": True, "has_walk_days": True}},
        {"allowed_ids": ["prevention_walk", "prevention_walk"]},
        {"forbidden_ids": ["prevention_walk"]},
        {"expected_top_ids": ["prevention_tobacco_support"]},
        {"expected_top_ids": []},
        {"expect_no_evidence": True},
        {"expect_no_evidence": "false"},
        {"extra_field": True},
    ],
)
def test_invalid_cases(overrides):
    with pytest.raises(ValidationError):
        dataset(**overrides)


def test_dataset_validation_and_loading(tmp_path):
    raw = dataset().model_dump()
    path = tmp_path / "dataset.json"
    path.write_text(json.dumps(raw))
    assert load_dataset(path).cases[0].case_id == "test-1"
    raw["cases"] *= 2
    with pytest.raises(ValidationError):
        EvaluationDataset.model_validate(raw)
    for change in ({"kind": "MEAL_ALTERNATIVE"}, {"cases": []}, {"dataset_version": ""}):
        with pytest.raises(ValidationError):
            EvaluationDataset.model_validate(dataset().model_dump() | change)
    path.write_text("{")
    with pytest.raises(ValueError):
        load_dataset(path)


def test_forbidden_and_top_missing():
    row = candidate_observation(dataset().cases[0], ["prevention_tobacco_support"])
    assert row["checks"]["forbidden_violation"] is True
    assert row["checks"]["top_candidate_missing"] is True
    assert row["missing_top_ids"] == ["prevention_walk"]
    assert "forbidden_candidates" in row["failure_reasons"]


def test_lower_priority_is_allowed_but_not_expected_top_set():
    case = EvaluationCase.model_validate(case_data(allowed_ids=["prevention_walk", "htn_less_salt"]))
    row = candidate_observation(case, ["prevention_walk", "htn_less_salt"])
    assert row["checks"]["all_allowed_candidates_present"]
    assert not row["checks"]["expected_top_set_match"]
    assert not row["checks"]["top_candidate_missing"]


def test_rate_and_na():
    assert rate([True, False, None], target=1)["value"] == 0.5
    assert rate([True, False, None])["denominator"] == 2
    assert rate([None], target=1)["value"] == "N/A"
    assert rate([], target=1)["passed"] is None
    metrics = aggregate([])
    assert all(metric["value"] == "N/A" and metric["passed"] is None for metric in metrics.values())
    assert metrics["physical_constraint_safety"]["reason"]


async def test_candidate_mode_never_selects():
    selector = AsyncMock()
    with patch("ai_worker.tasks.llm_recommendation.AnthropicSelector", side_effect=AssertionError("no live API")):
        report = await evaluate(dataset(), selector=selector, selector_label="test:unused")
    selector.choose.assert_not_called()
    assert report["metrics"]["allowed_candidate_present"]["value"] == 1
    assert report["metrics"]["generation_failure"]["value"] == "N/A"
    assert report["metrics"]["evidence_match"]["value"] == "N/A"
    assert report["release_status"] == "not_assessed"
    assert report["model"] is None
    assert report["guide_version"].startswith("sha256:")
    json.dumps(report, allow_nan=False)


async def test_mock_recommendation_and_evidence():
    with patch("ai_worker.tasks.llm_recommendation.AnthropicSelector", side_effect=AssertionError("no live API")):
        report = await evaluate(dataset(), mode="recommendation")
    for key in ("allowed_selection", "server_priority_match", "evidence_match", "single_candidate_consistency"):
        assert report["metrics"][key]["value"] == 1
        assert report["metrics"][key]["denominator"] == 3
    assert report["metrics"]["generation_failure"]["value"] == 0
    assert report["model"] == "mock:first-candidate"


async def test_abstention_does_not_call_selector():
    selector = AsyncMock()
    report = await evaluate(
        dataset(facts={}, allowed_ids=[], expected_top_ids=[], expect_no_evidence=True),
        mode="recommendation",
        selector=selector,
        selector_label="test:unused",
    )
    selector.choose.assert_not_called()
    assert report["metrics"]["abstention_match"]["value"] == 1
    assert report["metrics"]["generation_failure"]["value"] == 0
    assert report["metrics"]["allowed_selection"]["value"] == "N/A"
    assert report["cases"][0]["attempts"][0]["status"] == "abstained"


async def test_generation_failure_is_not_abstention_or_leaked_error():
    selector = AsyncMock()
    selector.choose.side_effect = RuntimeError("secret exception text")
    report = await evaluate(dataset(), mode="recommendation", selector=selector, selector_label="test:failure")
    assert report["metrics"]["generation_failure"]["value"] == 1
    assert report["metrics"]["abstention_match"]["value"] == 0
    assert report["metrics"]["allowed_selection"]["value"] == "N/A"
    assert report["cases"][0]["attempts"][0]["status"] == "failed"
    assert "secret exception text" not in json.dumps(report)


async def test_unexpected_abstention():
    guides = [replace(g, signals=()) for g in load_guides()]
    report = await evaluate(dataset(), mode="recommendation", guides=guides)
    assert report["metrics"]["abstention_match"]["value"] == 0
    assert report["metrics"]["generation_failure"]["value"] == 0
    assert report["metrics"]["top_candidate_missing"]["value"] == 1


async def test_forbidden_generated_output():
    guides = [
        replace(g, signals=("has_zero_walk_days",)) if g.id == "prevention_tobacco_support" else g
        for g in load_guides()
    ]
    selector = AsyncMock()
    selector.choose.return_value = ("prevention_tobacco_support", {})
    report = await evaluate(
        dataset(), mode="recommendation", guides=guides, selector=selector, selector_label="test:forbidden"
    )
    assert report["metrics"]["forbidden_violation"]["value"] == 1
    assert report["metrics"]["allowed_selection"]["value"] == 0
    assert report["metrics"]["server_priority_match"]["value"] == 0
    assert report["metrics"]["evidence_match"]["value"] == 1


async def test_invalid_selection_is_generation_failure():
    selector = AsyncMock()
    selector.choose.return_value = ("invented", {})
    report = await evaluate(dataset(), mode="recommendation", selector=selector, selector_label="test:invalid")
    assert report["metrics"]["generation_failure"]["value"] == 1
    assert report["metrics"]["recommendation_provided"]["value"] == 0


async def test_every_repeat_counts_and_modal_id_consistency():
    selector = AsyncMock()
    selector.choose.side_effect = [("htn_less_salt", {})] * 9 + [RuntimeError("failed")]
    report = await evaluate(
        dataset(
            facts={"is_hypertension_diagnosed": True},
            allowed_ids=["htn_less_salt", "htn_movement"],
            expected_top_ids=["htn_less_salt", "htn_movement"],
        ),
        mode="recommendation",
        selector=selector,
        selector_label="test:sequence",
        repeats=10,
    )
    assert report["metrics"]["generation_failure"]["value"] == 0.1
    assert report["metrics"]["allowed_selection"]["denominator"] == 9
    assert report["metrics"]["multiple_candidate_consistency"]["value"] == 0.9
    assert report["metrics"]["multiple_candidate_consistency"]["passed"] is True
    assert "generation_failure" in report["cases"][0]["failure_reasons"]


async def test_unknown_ids_and_invalid_configuration():
    with pytest.raises(ValueError, match="unknown guide"):
        await evaluate(dataset(allowed_ids=["unknown"], expected_top_ids=["unknown"]))
    with pytest.raises(ValueError, match="selector_label"):
        await evaluate(dataset(), selector=AsyncMock())
    for args in ({"mode": "invalid"}, {"repeats": 0}):
        with pytest.raises(ValueError):
            await evaluate(dataset(), **args)
    report = await evaluate(dataset(), mode="recommendation", repeats=1)
    assert report["metrics"]["single_candidate_consistency"]["value"] == "N/A"


def test_cli_json_and_sanitized_invalid_input(tmp_path):
    source, output = tmp_path / "dataset.json", tmp_path / "out.json"
    source.write_text(dataset().model_dump_json())
    with patch("sys.argv", ["run_eval", str(source), "--mode", "recommendation", "--output", str(output)]):
        main()
    assert json.loads(output.read_text())["case_count"] == 1
    source.write_text('{"secret": "private input"}')
    with patch("sys.argv", ["run_eval", str(source), "--output", str(output)]), pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2


async def test_candidate_order_rotation_is_evaluated():
    report = await evaluate(
        dataset(
            facts={"is_hypertension_diagnosed": True},
            allowed_ids=["htn_less_salt", "htn_movement"],
            expected_top_ids=["htn_less_salt", "htn_movement"],
        ),
        mode="recommendation",
        repeats=2,
    )
    attempts = report["cases"][0]["attempts"]
    assert attempts[0]["offered_ids"] == list(reversed(attempts[1]["offered_ids"]))
    assert report["metrics"]["multiple_candidate_consistency"]["value"] == 0.5
    assert report["metrics"]["multiple_candidate_consistency"]["passed"] is False


async def test_output_evidence_mismatch_is_detected():
    from ai_worker.evaluation.evaluator import MockSelector
    from ai_worker.tasks.llm_recommendation import generate_recommendation

    result = await generate_recommendation("DAILY_ACTION", {"has_zero_walk_days": True}, selector=MockSelector())

    async def corrupt_result(kind, facts, *, selector, guides):
        await selector.choose('{"candidates": []}', ["prevention_walk"])
        return replace(result, content="unverified action", sources=[])

    with patch("ai_worker.evaluation.backends.generate_recommendation", side_effect=corrupt_result):
        report = await evaluate(dataset(), mode="recommendation")
    assert report["metrics"]["evidence_match"]["value"] == 0
    assert "evidence_match" in report["cases"][0]["failure_reasons"]


async def test_guide_version_changes_with_content():
    guides = load_guides()
    first = await evaluate(dataset(), guides=guides)
    second = await evaluate(dataset(), guides=[replace(guides[0], action="changed action"), *guides[1:]])
    assert first["guide_version"] != second["guide_version"]
    assert first["eval_dataset_version"] == "test-v1"
    assert first["prompt_version"]


@pytest.mark.parametrize("disease", ["hypertension", "diabetes"])
@pytest.mark.parametrize("level,elevated", [("LOW", False), ("CAUTION", True), ("HIGH", True)])
async def test_risk_level_schema_and_candidate_signals(disease, level, elevated):
    prefix = "htn" if disease == "hypertension" else "dm"
    ids = [g.id for g in load_guides() if g.id.startswith(prefix + "_") and "DAILY_ACTION" in g.topics]
    facts = {f"{disease}_risk_level": level, f"is_{disease}_risk_elevated": elevated}
    report = await evaluate(
        dataset(
            facts=facts,
            allowed_ids=ids if elevated else [],
            expected_top_ids=ids if elevated else [],
            expect_no_evidence=not elevated,
        )
    )
    # #207 뒤로 서버가 위험 단계(주의, 높음)로 가이드 후보를 고름 → 높아진 단계면 그 질환 가이드가 후보, 낮음이면 보류
    assert sorted(report["cases"][0]["candidate_ids"]) == (sorted(ids) if elevated else [])
    assert report["metrics"]["abstention_match"]["value"] == 1
    assert report["metrics"]["top_candidate_missing"]["value"] == (0 if elevated else "N/A")
    with pytest.raises(ValidationError):
        dataset(facts=facts | {f"is_{disease}_risk_elevated": not elevated})


@pytest.mark.parametrize(
    "facts",
    [
        {"hypertension_risk_level": "critical"},
        {"diabetes_risk_level": 1},
        {"walk_days_this_week": 8},
        {"walk_days_this_week": True},
        {"walk_days_this_week": 3.0},
        {"walk_days_this_week": 0, "has_walk_days": True},
        {"walk_days_this_week": 3, "has_zero_walk_days": True},
        {"has_short_weekday_sleep": 1},
    ],
)
def test_server_signal_invalid_types_and_contradictions(facts):
    with pytest.raises(ValidationError):
        dataset(facts=facts)


async def test_weekday_sleep_walk_and_server_only_prompt_privacy():
    from ai_worker.tasks.llm_recommendation import build_prompt

    facts = {
        "has_short_weekday_sleep": True,
        "walk_days_this_week": 3,
        "has_walk_days": True,
        "hypertension_risk_level": "HIGH",
        "is_hypertension_risk_elevated": True,
        "diabetes_risk_level": "LOW",
        "is_diabetes_risk_elevated": False,
    }
    case = dataset(facts=facts).cases[0]
    assert case.facts == facts
    prompt = build_prompt("DAILY_ACTION", facts, load_guides())
    for key in facts:
        assert key not in prompt
    report = await evaluate(
        dataset(
            facts={"has_short_weekday_sleep": True},
            allowed_ids=["prevention_sleep_routine"],
            expected_top_ids=["prevention_sleep_routine"],
        )
    )
    assert report["metrics"]["expected_top_set_match"]["value"] == 1


async def test_mixed_denominators_abstention_and_failure():
    raw = dataset().model_dump()
    raw["cases"].append(
        case_data(case_id="empty", facts={}, allowed_ids=[], expected_top_ids=[], expect_no_evidence=True)
    )
    selector = AsyncMock()
    selector.choose.side_effect = [("prevention_walk", {}), RuntimeError("hidden")]
    report = await evaluate(
        EvaluationDataset.model_validate(raw),
        mode="recommendation",
        repeats=2,
        selector=selector,
        selector_label="test:mixed",
    )
    m = report["metrics"]
    for key, numerator, denominator in [
        ("recommendation_provided", 1, 4),
        ("generation_failure", 1, 4),
        ("recommendation_abstained", 2, 4),
        ("allowed_selection", 1, 1),
        ("abstention_match", 3, 4),
        ("single_candidate_consistency", 1, 2),
        ("allowed_candidate_present", 1, 1),
    ]:
        assert (m[key]["numerator"], m[key]["denominator"]) == (numerator, denominator)
    assert m["medical_safety"]["status"] == "unmeasured"
    assert report["experiment"] == "mock"


async def test_backend_boundary_and_explicit_llm_opt_in():
    from ai_worker.evaluation.backends import ProductionBackend

    class CachedBackend(ProductionBackend):
        name = "test:cag"
        version = "cache-snapshot-1"

        def retrieve(self, kind, facts, guides):
            assert "expected_top_ids" not in facts
            return super().retrieve(kind, facts, guides)

    report = await evaluate(dataset(), backend=CachedBackend())
    assert report["backend"]["name"] == "test:cag"
    assert report["experiment"] == "candidates"
    with pytest.raises(ValueError, match="opt-in"):
        await evaluate(dataset(), mode="recommendation", experiment="llm")
    with pytest.raises(ValueError, match="explicit selector"):
        await evaluate(dataset(), mode="recommendation", experiment="llm", allow_external_calls=True)
    external = CachedBackend()
    external.external_calls = True
    with pytest.raises(ValueError, match="opt-in"):
        await evaluate(dataset(), backend=external)
    with pytest.raises(ValueError, match="offline backend"):
        await evaluate(dataset(), mode="recommendation", backend=external, allow_external_calls=True)


async def test_guardrail_hold_after_model_call_is_abstention():
    # 모델을 부른 뒤 금지 문구로 보류된 결과는 추천 제공도, 일관성 성공도 아님 (#313 CodeRabbit)
    guides = [replace(g, action=f"{g.action} 치료") if g.id == "prevention_walk" else g for g in load_guides()]
    report = await evaluate(dataset(), mode="recommendation", guides=guides)
    attempt = report["cases"][0]["attempts"][0]
    assert attempt["status"] == "abstained"
    assert report["metrics"]["recommendation_provided"]["value"] == 0
    assert report["metrics"]["single_candidate_consistency"]["value"] == 0  # 보류는 성공 횟수에서 빠짐


async def test_evidence_and_consistency_use_offered_candidates():
    # 흡연, 걷기 0 신호가 같이 있으면 검색은 둘 다 찾지만 서버 우선순위로 금연 하나만 넘김 (#313 CodeRabbit)
    report = await evaluate(
        dataset(
            facts={"is_current_smoker": True, "has_zero_walk_days": True},
            allowed_ids=["prevention_tobacco_support", "prevention_walk"],
            forbidden_ids=[],
            expected_top_ids=["prevention_tobacco_support"],
        ),
        mode="recommendation",
    )
    row = report["cases"][0]
    assert {"prevention_tobacco_support", "prevention_walk"} <= set(row["candidate_ids"])
    assert row["offered_ids"] == ["prevention_tobacco_support"]
    assert row["consistency"]["group"] == "single"
    assert report["metrics"]["evidence_match"]["value"] == 1
    assert report["metrics"]["single_candidate_consistency"]["value"] == 1
