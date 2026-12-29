"""벤치 케이스 하나를 운영 generate_recommendation 그대로 돌려 벤치 한 줄(row)로 만든다.

워커와 같은 함수를 타서 가드레일(G-IN-1~5, G-OUT-1~3)이 벤치에도 그대로 걸린다.
row 키는 bench_table.py가 읽는 형식(case, candidates, top, no_evidence, skipped, ok, chosen, usage, sec, error)을
그대로 두고 guardrails, hold_reason만 더한다. 옛 jsonl과 지표 v2 계산이 안 깨지게.
"""

import time
from typing import Any

from ai_worker.tasks.guardrails import to_record
from ai_worker.tasks.llm_recommendation import Evidence, Selector, generate_recommendation


class FirstCandidateSelector:
    """Claude 대신 첫 후보를 고름 (--dry-run, 테스트용. 사용량 0)."""

    async def choose(self, prompt: str, allowed_ids: list[str]) -> tuple[str, dict[str, int]]:
        return allowed_ids[0], {}


class _RecordingSelector:
    """넘겨받은 selector를 감싸서 Claude가 받은 후보, 프롬프트 길이, 고른 ID를 기록한다."""

    def __init__(self, inner: Selector) -> None:
        self.inner = inner
        self.allowed: list[str] = []
        self.prompt_chars = 0
        self.chosen: str | None = None

    async def choose(self, prompt: str, allowed_ids: list[str]) -> tuple[str, dict[str, int]]:
        self.allowed = list(allowed_ids)
        self.prompt_chars = len(prompt)
        chosen, usage = await self.inner.choose(prompt, allowed_ids)
        self.chosen = chosen
        return chosen, usage


async def run_case(
    case: dict[str, Any], selector: Selector, guides: list[Evidence], *, dry_run: bool = False
) -> dict[str, Any]:
    """케이스 하나 → 벤치 row. dry_run이면 selector 대신 첫 후보를 골라 ok, usage, sec를 남기지 않는다."""
    recorder = _RecordingSelector(FirstCandidateSelector() if dry_run else selector)
    row: dict[str, Any] = {
        "case": case["case_id"],
        "top": case["expected_top_ids"],
        "no_evidence": case["expect_no_evidence"],
    }
    started = time.perf_counter()
    try:
        result = await generate_recommendation("DAILY_ACTION", case["facts"], selector=recorder, guides=guides)
    except Exception as exc:  # 예전 벤치처럼 모든 실패를 한 줄로 남김 (키 없음 같은 설정 오류 포함)
        cause = exc.__cause__ or exc
        row.update(
            candidates=recorder.allowed,
            guardrails=[to_record(check) for check in getattr(exc, "guardrails", ())],
            hold_reason=None,
            ok=False,
            error=f"{type(cause).__name__}: {str(cause)[:300]}",
            sec=round(time.perf_counter() - started, 2),
        )
        return row
    row.update(
        candidates=recorder.allowed,
        guardrails=[to_record(check) for check in result.guardrails],
        hold_reason=result.hold_reason,
    )
    if not result.called_model:  # G-IN-5 근거 없음: Claude 안 부름
        row["skipped"] = "no_evidence"
        return row
    if dry_run:
        row.update(dry_chosen=recorder.chosen, prompt_chars=recorder.prompt_chars)
        return row
    row.update(
        chosen=recorder.chosen,
        usage={
            "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens,
            "cache_creation_tokens": result.cache_creation_tokens,
            "cache_read_tokens": result.cache_read_tokens,
        },
        ok=True,
        sec=round(time.perf_counter() - started, 2),
    )
    return row
