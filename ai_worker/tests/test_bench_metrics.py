"""벤치 지표 v2 (#233 민준 리뷰), v3 (#247 민준 리뷰): 후보 누락, 잘못된 보류, 금지 후보, 셀렉터 거부가 점수에 숨지 않는지 확인."""

from pathlib import Path
from typing import Any

import pytest

from ai_worker.evaluation.bench.bench_table import (
    REJECT_MARK,
    input_rule_counts,
    load_cases,
    percentile,
    read_jsonl,
    reject_dry_run,
    render,
    rule_verdicts,
    summarize,
    summarize_cost,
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
    assert summary["선택 적중(전체)"] == "2/5"  # A 3번 + B 2번 중 A의 1, 3번만 맞힘
    assert summary["선택 적중(후보 있을 때)"] == "2/2"  # 예전 방식 숫자는 여전히 100%
    assert summary["추천 전달"] == "3/5"  # 추천이 나가야 하는 A 3번 + B 2번 중 A 3번만 감
    assert summary["전달 적중(전체)"] == "2/5"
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
        assert summary["선택 적중(전체)"] == "230/230"
        assert summary["추천 전달"] == "230/230" and summary["전달 적중(전체)"] == "230/230"
        assert summary["일관성 전체/복수 후보"] == consistency


# 지표 v3 (12/3, 가드레일): 규칙별 O/X/N/A, 가드레일 보류 따로, 비용과 속도는 다른 표
OUT_PASS = [
    {"rule_id": "G-OUT-1", "stage": "output", "outcome": "pass", "detail": []},
    {"rule_id": "G-OUT-2", "stage": "output", "outcome": "pass", "detail": []},
    {"rule_id": "G-OUT-3", "stage": "output", "outcome": "pass", "detail": []},
]


def hold_row(case: str) -> dict[str, Any]:
    return {
        "case": case,
        "candidates": [],
        "top": [],
        "skipped": "no_evidence",
        "hold_reason": "no_evidence",
        "guardrails": [{"rule_id": "G-IN-5", "stage": "input", "outcome": "blocked", "detail": []}],
    }


def test_rule_verdicts_with_na() -> None:
    rows = [hold_row("C"), {**ok_row("A", ["G1"], "G1"), "guardrails": OUT_PASS, "hold_reason": None}]
    verdicts = rule_verdicts(rows, CASES)
    assert verdicts == {"G-IN-5": "O", "G-OUT-1": "O", "G-OUT-2": "O", "G-OUT-3": "O", "서버 순위": "O"}
    # Claude를 한 번도 안 부른 결과면 출력 규칙은 적용 대상이 없어 N/A (분모에서 뺌)
    only_hold = rule_verdicts([hold_row("C")], CASES)
    assert only_hold["G-OUT-1"] == "N/A" and only_hold["G-OUT-3"] == "N/A"


def test_guardrail_hold_counted_apart_from_no_evidence() -> None:
    blocked = [*OUT_PASS[:2], {"rule_id": "G-OUT-3", "stage": "output", "outcome": "blocked", "detail": ["G1", "치료"]}]
    rows = [{**ok_row("A", ["G1"], "G1"), "guardrails": blocked, "hold_reason": "guardrail_blocked"}]
    summary = summarize({"model": "test"}, rows, CASES)
    assert summary["보류 정상/잘못/놓침"] == "0/0/0" and summary["가드레일 보류"] == "1"
    assert rule_verdicts(rows, CASES)["G-OUT-3"] == "X"


def test_input_rule_counts() -> None:
    walk = {"rule_id": "G-IN-3", "stage": "input", "outcome": "filtered", "detail": ["prevention_walk"]}
    rows = [{**ok_row("A", ["G1"], "G1"), "guardrails": [walk, *OUT_PASS]}, hold_row("C")]
    assert input_rule_counts(rows) == {"G-IN-1": 0, "G-IN-2": 0, "G-IN-3": 1, "G-IN-4": 0}


def test_old_jsonl_has_no_rule_record_and_cost_table_is_separate() -> None:
    _, cases = load_cases()
    meta, rows = read_jsonl(str(RESULTS / "bench_claude-haiku-5-5_1201_1519.jsonl"))
    assert rule_verdicts(rows, cases) is None and input_rule_counts(rows) is None
    text = render([summarize(meta, rows, cases)], [None], [None], [summarize_cost(meta, rows)])
    quality_header = text.split("\n")[2]
    assert "기록 없음" in text
    assert "비용/100회" not in quality_header and "### 비용, 속도" in text


def test_output_rules_count_only_rows_that_reached_the_check() -> None:
    # #247 CodeRabbit: 응답 전에 실패한 행(키 없음 등)은 G-OUT-1, 2 모두 N/A, 형식 실패는 G-OUT-2에 안 닿음
    def fail_row(*checks: tuple[str, str]) -> dict[str, Any]:
        records = [{"rule_id": r, "stage": "output", "outcome": o, "detail": []} for r, o in checks]
        return {
            "case": "B",
            "candidates": ["G2"],
            "top": ["G2"],
            "ok": False,
            "error": "x",
            "sec": 1.0,
            "guardrails": records,
        }

    before_output = rule_verdicts([fail_row()], CASES)
    assert before_output["G-OUT-1"] == "N/A" and before_output["G-OUT-2"] == "N/A"

    bad_format = rule_verdicts([fail_row(("G-OUT-1", "blocked"))], CASES)
    assert bad_format["G-OUT-1"] == "X" and bad_format["G-OUT-2"] == "N/A"

    outside = rule_verdicts([fail_row(("G-OUT-2", "blocked"))], CASES)
    assert outside["G-OUT-1"] == "O" and outside["G-OUT-2"] == "X"


# #247 민준 리뷰: 선택과 전달 구분, 서버 순위는 후보 집합으로, dry-run은 실측에서 뺌
def blocked(rule_id: str, *detail: str) -> dict[str, Any]:
    return {"rule_id": rule_id, "stage": "output", "outcome": "blocked", "detail": list(detail)}


def test_guardrail_hold_is_selected_but_not_delivered() -> None:
    # A의 유일한 기대 후보 G1을 골랐지만 금지어로 보류 → 선택은 맞혔어도 사용자에게 안 감
    held = {
        **ok_row("A", ["G1"], "G1"),
        "hold_reason": "guardrail_blocked",
        "guardrails": [*OUT_PASS[:2], blocked("G-OUT-3", "G1", "치료")],
    }
    summary = summarize({"model": "test"}, [held], CASES)
    assert summary["선택 적중(전체)"] == "1/1"
    assert summary["추천 전달"] == "0/1" and summary["전달 적중(전체)"] == "0/1"
    verdicts = rule_verdicts([held], CASES)
    assert verdicts["서버 순위"] == "O" and verdicts["G-OUT-3"] == "X"


def test_server_rank_ignores_model_timeout() -> None:
    # 모델이 타임아웃이어도 서버 후보에 정답 최상위가 있었으면 서버 규칙은 O, 출력 규칙은 닿지 않아 N/A
    timeout = {
        "case": "A",
        "candidates": ["G1", "G3"],
        "top": ["G1"],
        "ok": False,
        "error": "TimeoutError",
        "sec": 60.0,
        "guardrails": [],
    }
    verdicts = rule_verdicts([timeout], CASES)
    assert verdicts["서버 순위"] == "O"
    assert (verdicts["G-OUT-1"], verdicts["G-OUT-2"], verdicts["G-OUT-3"]) == ("N/A", "N/A", "N/A")
    missing = {**timeout, "candidates": ["G3"]}
    assert rule_verdicts([missing], CASES)["서버 순위"] == "X"  # 서버가 정답 최상위를 후보에서 뺌


def test_top_is_read_from_dataset_and_mismatch_is_flagged() -> None:
    # jsonl의 top이 평가 세트와 달라도 정답 라벨로 세고, 다른 행 수를 경고로 남김
    wrong_top = {**ok_row("A", ["G1", "G3"], "G1"), "top": ["G3"]}
    summary = summarize({"model": "test"}, [wrong_top], CASES)
    assert summary["선택 적중(전체)"] == "1/1" and summary["_top_mismatch"] == 1
    assert "기대 최상위(top)가 평가 세트와 다른 행 1개" in render([summary])


def test_dry_run_is_not_real_measurement() -> None:
    dry = {
        "case": "A",
        "candidates": ["G1"],
        "top": ["G1"],
        "guardrails": OUT_PASS,
        "hold_reason": None,
        "dry_chosen": "G1",
        "prompt_chars": 100,
    }
    assert rule_verdicts([dry], CASES, {"dry_run": True}) is None
    assert rule_verdicts([dry], CASES) is None  # meta 표시가 없는 옛 파일도 dry_chosen으로 알아봄
    with pytest.raises(SystemExit, match="dry-run"):
        reject_dry_run("x.jsonl", {"dry_run": True}, [dry], allow=False)
    reject_dry_run("x.jsonl", {"dry_run": True}, [dry], allow=True)  # 일부러 볼 때만 허용
    reject_dry_run("x.jsonl", {}, [ok_row("A", ["G1"], "G1")], allow=False)  # 실측은 통과
    text = render([summarize({"model": "test", "dry_run": True}, [dry], CASES)], [None])
    assert "dry-run(모의 선택) 결과가 섞여 있음" in text
