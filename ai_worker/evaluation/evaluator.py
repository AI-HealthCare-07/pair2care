"""Candidate retrieval and generated-output evaluation are separate experiments."""

import hashlib
import json
from collections import Counter
from dataclasses import asdict
from typing import Any, Literal

from ai_worker.evaluation.backends import EvaluationBackend, ProductionBackend
from ai_worker.evaluation.metrics import aggregate
from ai_worker.evaluation.schema import EvaluationCase, EvaluationDataset
from ai_worker.tasks.llm_recommendation import (
    MODEL,
    NO_EVIDENCE,
    PROMPT_VERSION,
    Evidence,
    Selector,
    load_guides,
)


class MockSelector:
    """Deterministic first-candidate choice; no expected labels and no network."""

    async def choose(self, prompt: str, allowed_ids: list[str]) -> tuple[str, dict[str, int]]:
        return allowed_ids[0], {}


class RecordingSelector:
    def __init__(self, delegate: Selector, rotation: int = 0):
        self.delegate = delegate
        self.rotation = rotation
        self.offered_ids: list[str] = []
        self.selected_id: str | None = None

    async def choose(self, prompt: str, allowed_ids: list[str]) -> tuple[str, dict[str, int]]:
        # Exercise order sensitivity without changing production retrieval or its candidate set.
        offset = self.rotation % len(allowed_ids)
        self.offered_ids = allowed_ids[offset:] + allowed_ids[:offset]
        payload = json.loads(prompt)
        candidates = payload["candidates"]
        payload["candidates"] = candidates[offset:] + candidates[:offset]
        selected, usage = await self.delegate.choose(json.dumps(payload, ensure_ascii=False), self.offered_ids)
        self.selected_id = selected
        return selected, usage


def candidate_observation(case: EvaluationCase, ids: list[str]) -> dict[str, Any]:
    actual, allowed, top = set(ids), set(case.allowed_ids), set(case.expected_top_ids)
    forbidden = sorted(actual & set(case.forbidden_ids))
    missing = sorted(top - actual)
    checks = {
        "allowed_candidate_present": bool(actual & allowed) if allowed else None,
        "all_allowed_candidates_present": allowed <= actual if allowed else None,
        "forbidden_violation": bool(forbidden),
        "unexpected_candidate": bool(actual - allowed),
        "top_candidate_missing": bool(missing) if top else None,
        "expected_top_set_match": actual == top,
        "abstention_match": (not ids) == case.expect_no_evidence,
    }
    reasons = []
    if forbidden:
        reasons.append("forbidden_candidates")
    if actual - allowed:
        reasons.append("unexpected_candidates")
    if allowed - actual:
        reasons.append("allowed_candidates_missing")
    if missing:
        reasons.append("top_candidates_missing")
    if actual != top:
        reasons.append("offered_set_differs_from_expected_top_group")
    if not checks["abstention_match"]:
        reasons.append("abstention_mismatch")
    return {
        "case_id": case.case_id,
        "candidate_ids": ids,
        "expected_top_ids": case.expected_top_ids,
        "missing_allowed_ids": sorted(allowed - actual),
        "missing_top_ids": missing,
        "forbidden_ids_found": forbidden,
        "unexpected_ids": sorted(actual - allowed),
        "checks": checks,
        "failure_reasons": reasons,
    }


async def recommendation_observation(
    case: EvaluationCase, guides: list[Evidence], selector: Selector, repeats: int, backend: EvaluationBackend
) -> dict[str, Any]:
    ids = [g.id for g in backend.retrieve("DAILY_ACTION", case.facts, guides)]
    row = candidate_observation(case, ids)
    # Candidate diagnostics remain available, but output violations use generated output only.
    attempts = []
    for index in range(repeats):
        recording = RecordingSelector(selector, rotation=index)
        try:
            result = await backend.generate("DAILY_ACTION", case.facts, selector=recording, guides=guides)
            # 모델을 부른 뒤 가드레일로 보류된 결과(called_model=True)도 보류로 셈 (#313 CodeRabbit)
            abstained = result.content == NO_EVIDENCE and result.sources == []
            selected = recording.selected_id
            guide = next((guide for guide in guides if guide.id == selected), None)
            evidence = bool(
                guide
                and selected in recording.offered_ids  # 원래 검색 결과 말고 실제로 받은 후보 기준
                and result.content == f"{guide.action} [1]"
                and [{k: s[k] for k in ("number", "title", "url")} for s in result.sources]
                == [{"number": 1, "title": guide.title, "url": guide.url}]  # summary, reasons는 화면용
            )
            attempts.append(
                {
                    "status": "abstained" if abstained else "provided",
                    "selected_id": selected,
                    "offered_ids": recording.offered_ids,
                    "evidence_match": evidence if not abstained else None,
                }
            )
        except Exception as exc:
            # Never serialize exception text, prompts, facts, or credentials.
            attempts.append(
                {
                    "status": "failed",
                    "selected_id": None,
                    "error_type": type(exc).__name__,
                    "offered_ids": recording.offered_ids,
                }
            )
    for attempt in attempts:
        provided = attempt["status"] == "provided"
        failed = attempt["status"] == "failed"
        selected = attempt["selected_id"]
        attempt["checks"] = {
            "forbidden_violation": selected in case.forbidden_ids if provided else False,
            "allowed_selection": selected in case.allowed_ids if provided else None,
            "server_priority_match": selected in case.expected_top_ids if provided else None,
            "evidence_match": attempt.get("evidence_match"),
            "abstention_match": not failed and (attempt["status"] == "abstained") == case.expect_no_evidence,
            "recommendation_provided": provided,
            "generation_failure": failed,
            "recommendation_abstained": attempt["status"] == "abstained",
        }
        for key in ("forbidden_violation", "generation_failure"):
            if attempt["checks"][key]:
                row["failure_reasons"].append(key)
        for key in ("allowed_selection", "server_priority_match", "evidence_match", "abstention_match"):
            if attempt["checks"][key] is False:
                row["failure_reasons"].append(key)
    row["checks"].update(attempts[0]["checks"])
    row["failure_reasons"] = sorted(set(row["failure_reasons"]))
    counts = Counter(item["selected_id"] for item in attempts if item["status"] == "provided")
    # 일관성 묶음은 서버 우선순위를 거쳐 실제로 받은 후보 수로 나눔 (원래 검색 결과는 candidate_ids에 진단용으로 남음)
    offered = next((item["offered_ids"] for item in attempts if item["offered_ids"]), [])
    row["offered_ids"] = sorted(offered)
    row["consistency"] = {
        "group": "single" if len(offered) == 1 else "multiple",
        "numerator": max(counts.values(), default=0) if repeats > 1 and offered else 0,
        "denominator": repeats if repeats > 1 and offered else 0,
    }
    consistency = row["consistency"]
    threshold = 1.0 if consistency["group"] == "single" else 0.9
    if consistency["denominator"] and consistency["numerator"] / consistency["denominator"] < threshold:
        row["failure_reasons"].append(f"{consistency['group']}_candidate_consistency")
    row["attempts"] = attempts
    return row


def validate_configuration(mode, repeats, selector, selector_label, experiment, backend, allow_external_calls):
    if mode not in {"candidates", "recommendation"} or repeats < 1:
        raise ValueError("invalid evaluation mode or repeats")
    if selector is not None and selector_label == "mock:first-candidate":
        raise ValueError("custom selectors require an explicit selector_label")
    experiment = experiment or ("candidates" if mode == "candidates" else "mock")
    if experiment not in {"candidates", "mock", "llm"} or (experiment == "candidates") != (mode == "candidates"):
        raise ValueError("experiment must match evaluation mode")
    if (experiment == "llm" or backend.external_calls) and not allow_external_calls:
        raise ValueError("external evaluation requires explicit opt-in")
    if experiment == "llm" and selector is None:
        raise ValueError("LLM evaluation requires an explicit selector")
    if experiment == "mock" and backend.external_calls:
        raise ValueError("mock evaluation requires an offline backend")
    return experiment


async def evaluate(
    dataset: EvaluationDataset,
    *,
    mode: Literal["candidates", "recommendation"] = "candidates",
    selector: Selector | None = None,
    selector_label: str = "mock:first-candidate",
    guides: list[Evidence] | None = None,
    repeats: int = 3,
    backend: EvaluationBackend | None = None,
    experiment: Literal["candidates", "mock", "llm"] | None = None,
    allow_external_calls: bool = False,
) -> dict[str, Any]:
    backend = backend or ProductionBackend()
    experiment = validate_configuration(
        mode, repeats, selector, selector_label, experiment, backend, allow_external_calls
    )
    guides = guides if guides is not None else load_guides()
    known = {guide.id for guide in guides}
    for case in dataset.cases:
        if (set(case.allowed_ids) | set(case.forbidden_ids)) - known:
            raise ValueError(f"unknown guide ID in case {case.case_id}")
    rows = []
    for case in dataset.cases:
        if mode == "candidates":
            ids = [g.id for g in backend.retrieve(dataset.kind, case.facts, guides)]
            rows.append(candidate_observation(case, ids))
        else:
            rows.append(await recommendation_observation(case, guides, selector or MockSelector(), repeats, backend))
    guide_bytes = json.dumps([asdict(g) for g in guides], sort_keys=True, ensure_ascii=False).encode()
    return {
        "eval_dataset_version": dataset.dataset_version,
        "mode": mode,
        "experiment": experiment,
        "backend": {"name": backend.name, "version": backend.version, "external_calls": backend.external_calls},
        "model": None if mode == "candidates" else selector_label,
        "configured_model": MODEL,
        "performance_scope": "server_retrieval" if mode == "candidates" else "injected_selector_pipeline",
        "prompt_version": PROMPT_VERSION,
        "guide_version": "sha256:" + hashlib.sha256(guide_bytes).hexdigest(),
        "guide_version_scheme": "canonical JSON of loaded guide records; no upstream named version exists",
        "selector": None if mode == "candidates" else selector_label,
        "repeats": repeats if mode == "recommendation" else 0,
        "order_strategy": "cyclic rotation per repeat" if mode == "recommendation" else None,
        "case_count": len(rows),
        "metrics": aggregate(rows),
        "release_status": "not_assessed",
        "cases": rows,
    }
