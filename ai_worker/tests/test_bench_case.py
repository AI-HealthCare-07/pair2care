"""벤치가 운영 generate_recommendation을 그대로 타는지 (가드레일이 벤치에도 걸리게, Task 6)."""

import json
from unittest.mock import patch

from ai_worker.evaluation.bench.bench_case import FirstCandidateSelector, run_case
from ai_worker.tasks.llm_recommendation import ClaudeCallError, generate_recommendation, load_guides
from ai_worker.tests.test_guardrail_behavior_preserved import DATASET

CASES = {case["case_id"]: case for case in json.loads(DATASET.read_text(encoding="utf-8"))["cases"]}
GUIDES = load_guides()


class RejectingSelector:
    """Claude가 후보 밖 ID를 골라 AnthropicSelector가 막은 상황."""

    async def choose(self, prompt: str, allowed_ids: list[str]) -> tuple[str, dict[str, int]]:
        raise ClaudeCallError("Claude 추천 선택 실패") from ValueError("모델이 허용되지 않은 근거 ID를 선택함")


# 벤치가 진짜 운영 함수를 한 번 부르는지 감시 / 결과 줄에 가드레일 기록이 들어오는지 확인
async def test_bench_calls_production_function() -> None:
    with patch("ai_worker.evaluation.bench.bench_case.generate_recommendation", wraps=generate_recommendation) as spy:
        row = await run_case(CASES["P02"], FirstCandidateSelector(), GUIDES)
    spy.assert_awaited_once()
    assert row["ok"] is True and row["chosen"] == row["candidates"][0]
    assert [record["rule_id"] for record in row["guardrails"]][-3:] == ["G-OUT-1", "G-OUT-2", "G-OUT-3"]
    assert row["hold_reason"] is None


# 근거 없음 케이스(P01, facts가 빔)는 예전처럼 skipped로 남는지 확인
async def test_no_evidence_case_is_skipped() -> None:
    row = await run_case(CASES["P01"], FirstCandidateSelector(), GUIDES)
    assert row["skipped"] == "no_evidence" and row["candidates"] == []
    assert "ok" not in row and row["hold_reason"] == "no_evidence"


# --dry-run은 넘긴 selector 대신 첫 후보 selector로 돎 (일부러 실패하는 selector를 넣어도 성공) / ok, usage가 없어 비용 집계에 안 섞이는지 확인
async def test_dry_run_row_is_not_counted_as_call() -> None:
    row = await run_case(CASES["P02"], RejectingSelector(), GUIDES, dry_run=True)
    assert "ok" not in row and "usage" not in row
    assert row["dry_chosen"] == row["candidates"][0] and row["prompt_chars"] > 0


# 실패 줄의 error가 예전 형식 그대로인지 (bench_table이 이 문구로 "거부"를 셈) / G-OUT-2 가드레일 기록도 같이 남는지 확인
async def test_failure_row_keeps_error_and_guardrails() -> None:
    row = await run_case(CASES["P02"], RejectingSelector(), GUIDES)
    assert row["ok"] is False and "허용되지 않은 근거 ID" in row["error"]
    assert {"rule_id": "G-OUT-2", "stage": "output", "outcome": "blocked", "detail": ["outside_id"]} in row[
        "guardrails"
    ]
