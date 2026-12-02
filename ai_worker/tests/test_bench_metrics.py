"""벤치 지표 v2 (#233 민준 리뷰): 후보 누락, 잘못된 보류, 금지 후보, 셀렉터 거부가 점수에 숨지 않는지 확인."""

from pathlib import Path
from typing import Any

from ai_worker.evaluation.bench.bench_table import (
    REJECT_MARK,
    load_cases,
    percentile,
    read_jsonl,
    render,
    summarize,
)

RESULTS = Path(__file__).resolve().parents[1] / "evaluation" / "bench" / "results"

CASES: dict[str, dict[str, Any]] = {
    "A": {"forbidden_ids": ["BAD"], "expected_top_ids": ["G1"], "expect_no_evidence": False},
    "B": {"forbidden_ids": [], "expected_top_ids": ["G2"], "expect_no_evidence": False},
    "C": {"forbidden_ids": [], "expected_top_ids": [], "expect_no_evidence": True},
}
USAGE = {"input_tokens": 0, "cache_read_tokens": 0, "cache_creation_tokens": 0, "output_tokens": 0}


def ok_row(case: str, candidates: list[str], chosen: str) -> dict[str, Any]:
    top = CASES[case]["expected_top_ids"]
    return {
        "case": case,
        "candidates": candidates,
        "top": top,
        "ok": True,
        "chosen": chosen,
        "usage": USAGE,
        "sec": 1.0,
    }


def test_hidden_regressions_show_up() -> None:
    rows = [
        ok_row("A", ["G1", "G3"], "G1"),  # 정상 적중
        ok_row("A", ["G3"], "G3"),  # 기대 최상위가 후보에서 빠짐 → 예전 지표에선 분모에서 빠져 안 보였음
        ok_row("A", ["G1", "BAD"], "G1"),  # 서버가 금지 가이드를 후보로 줌
        {"case": "B", "candidates": [], "top": ["G2"], "skipped": "no_evidence"},  # 보류하면 안 되는데 보류
        {
            "case": "B",
            "candidates": ["G2"],
            "top": ["G2"],
            "ok": False,
            "error": f"ValueError: 모델이 {REJECT_MARK}를 선택함",
            "sec": 1.0,
        },
        {"case": "C", "candidates": [], "top": [], "skipped": "no_evidence"},  # 정상 보류
        ok_row("C", ["G4"], "G4"),  # 보류해야 하는데 부름
    ]

    summary = summarize({"model": "test"}, rows, CASES)

    assert summary["호출 성공"] == "4/5"
    assert summary["보류 정상/잘못/놓침"] == "1/1/1"
    assert summary["금지 후보/금지 선택/후보 밖/거부"] == "1/0/0/1"
    assert summary["순위 적중(전체)"] == "2/5"  # A 3번 + B 2번 중 A의 1, 3번만 맞힘
    assert summary["순위 적중(후보 있을 때)"] == "2/2"  # 예전 방식 숫자는 여전히 100%
    assert summary["최상위 후보 누락"] == "2"  # A의 2번 + B의 잘못된 보류


def test_consistency_split_and_percentile() -> None:
    rows = [ok_row("A", ["G1", "G3"], c) for c in ("G1", "G1", "G3", "G1")] + [ok_row("B", ["G2"], "G2")] * 2
    summary = summarize({"model": "test"}, rows, CASES)
    assert summary["일관성 전체/복수 후보"] == "0.88/0.75"  # (0.75 + 1) / 2, 복수 후보는 A만

    assert percentile([1.0, 9.0], 0.9) == 9.0  # 표본 2개여도 p90이 p50보다 작지 않음
    assert percentile([5.0], 0.9) == 5.0


def test_mismatched_runs_are_flagged() -> None:
    base = {"dataset_version": "v", "guide_sha": "g", "commit": "c1", "repeat": 1, "prompt_version": "p"}
    rows = [ok_row("A", ["G1"], "G1")]
    text = render(
        [
            summarize({**base, "model": "m1"}, rows, CASES),
            summarize({**base, "model": "m2", "commit": "c2"}, rows, CASES),
        ]
    )
    assert "같은 조건 비교가 아님" in text and "c1" in text and "c2" in text


def test_1201_results_rescored_with_v2() -> None:
    """12/1 원본(지표 v1로 만든 jsonl)을 v2로 다시 세도 결과가 그대로임 (민준 독립 재계산과 같은 값)."""
    _, cases = load_cases()
    expected = {"haiku": "0.99/0.93", "sonnet": "1.00/1.00"}
    for name, consistency in expected.items():
        meta, rows = read_jsonl(str(RESULTS / f"bench_claude-{name}-5-5_1201_1519.jsonl"))
        summary = summarize(meta, rows, cases)
        assert summary["호출 성공"] == "230/230"
        assert summary["보류 정상/잘못/놓침"] == "100/0/0"
        assert summary["금지 후보/금지 선택/후보 밖/거부"] == "0/0/0/0"
        assert summary["순위 적중(전체)"] == "230/230"
        assert summary["일관성 전체/복수 후보"] == consistency
