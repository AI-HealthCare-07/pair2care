"""가드레일 리팩터링 전후로 오늘의 한 가지 동작이 같은지 확인 (평가 세트 v2 33케이스 스냅샷)."""

import json
from pathlib import Path
from typing import Any

import pytest

from ai_worker.tasks.llm_recommendation import (
    clean_facts,
    generate_recommendation,
    load_guides,
    select_recommendation_candidates,
)

DATASET = Path(__file__).resolve().parents[1] / "evaluation" / "datasets" / "daily_action_v2.json"
BASELINE = Path(__file__).resolve().parent / "fixtures" / "guardrail_baseline_daily_v2.json"


class FirstCandidateSelector:
    """Claude 대신 늘 첫 후보를 고름 (돌릴 때마다 결과가 같게)"""

    async def choose(self, prompt: str, allowed_ids: list[str]) -> tuple[str, dict[str, int]]:
        return allowed_ids[0], {}


async def run_one(case: dict[str, Any]) -> dict[str, Any]:
    guides = load_guides()
    candidates = select_recommendation_candidates("DAILY_ACTION", clean_facts(case["facts"]), guides)
    result = await generate_recommendation(
        "DAILY_ACTION", case["facts"], selector=FirstCandidateSelector(), guides=guides
    )
    return {
        "candidates": [guide.id for guide in candidates],
        "content": result.content,
        # summary, reasons(화면용 "왜 나에게?")는 가드레일 동작이 아니라서 기준 비교에서 뺌
        "sources": [{k: v for k, v in s.items() if k not in ("summary", "reasons")} for s in result.sources],
        "called_model": result.called_model,
    }


async def test_daily_cases_match_baseline() -> None:
    if not BASELINE.exists():
        pytest.fail("기준 파일 없음")
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    cases = json.loads(DATASET.read_text(encoding="utf-8"))["cases"]
    assert len(baseline) == len(cases)
    for case in cases:
        got = await run_one(case)
        assert got == baseline[case["case_id"]], case["case_id"]
