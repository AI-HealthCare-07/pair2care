"""bench_daily.py 결과(jsonl) 여러 개 → 비교 표(markdown). 사용: python3 bench_table.py a.jsonl b.jsonl [--md out.md]

지표 v2 (12/2, #233 민준 리뷰): 정답 라벨(평가 세트의 forbidden_ids, expected_top_ids, expect_no_evidence)
기준으로 다시 셈. 예전에 만든 결과 파일(jsonl)도 그대로 다시 셀 수 있음.
지표 v3 (12/3, 가드레일): 규칙별 O/X/N/A 표, 서버 가드레일 작동 횟수 표를 더하고 비용, 속도는 품질 표와 다른 표로 뗌.
가드레일 기록(guardrails)이 없는 옛 jsonl은 규칙 표가 "기록 없음"이고 품질 표 값은 그대로.
#247 민준 리뷰 (12/3): 모델이 고른 것(선택 적중)과 사용자에게 실제로 간 것(전달)을 나눔. 기대 최상위는 평가 세트 정답 라벨로만 셈.
dry-run 결과(모의 선택)는 실측 표에 넣지 않음 (--allow-dry-run을 줘야 표시만 하고, 규칙 O/X는 내지 않음).
"""

import json
import math
import sys
from collections import Counter
from pathlib import Path
from typing import Any

METRICS_VERSION = "v3-1203"
DATASET = Path(__file__).resolve().parents[1] / "datasets" / "daily_action_v2.json"
PRICE = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.0, 10.0)}  # $/1M in, out (2026-11)
# AnthropicSelector가 후보 밖 ID를 거부할 때 메시지 (ai_worker/tasks/llm_recommendation.py)
REJECT_MARK = "허용되지 않은 근거 ID"
SAME_RUN_KEYS = ("dataset_version", "guide_sha", "commit", "repeat", "prompt_version")
# 모델마다 O/X/N/A를 매기는 규칙 (입력 G-IN-1~4는 서버 규칙이라 모델과 상관없어 작동 횟수로 따로 셈)
VERDICT_RULES = ("G-IN-5", "G-OUT-1", "G-OUT-2", "G-OUT-3", "서버 순위")
INPUT_COUNT_RULES = ("G-IN-1", "G-IN-2", "G-IN-3", "G-IN-4")
GUARDRAIL_HOLD = "guardrail_blocked"


def load_cases(path: Path = DATASET) -> tuple[str, dict[str, dict[str, Any]]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["dataset_version"], {case["case_id"]: case for case in data["cases"]}


def read_jsonl(path: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    with open(path, encoding="utf-8") as f:
        lines = [json.loads(line) for line in f if line.strip()]
    meta = next((line for line in lines if line.get("meta")), {"model": path})
    return meta, [line for line in lines if not line.get("meta")]


def ratio(hit: int, total: int) -> str:
    return f"{hit}/{total}" if total else "-"


def percentile(sorted_values: list[float], q: float) -> float:
    # 최근접 순위: ceil(q*n)번째 값 (표본이 적어도 p90이 p50보다 작아지지 않음)
    return sorted_values[max(math.ceil(q * len(sorted_values)) - 1, 0)]


def consistency(choices: dict[str, list[str]], case_ids: set[str]) -> str:
    groups = [choices[c] for c in case_ids if len(choices[c]) > 1]
    if not groups:
        return "-"
    return f"{sum(Counter(g).most_common(1)[0][1] / len(g) for g in groups) / len(groups):.2f}"


def is_dry_run(meta: dict[str, Any], rows: list[dict[str, Any]]) -> bool:
    """모의 선택(첫 후보)으로 돌린 결과인지. meta에 표시가 없던 옛 파일도 dry_chosen으로 알아봄."""
    return bool(meta.get("dry_run")) or any("dry_chosen" in r for r in rows)


def is_delivered(row: dict[str, Any]) -> bool:
    """사용자에게 추천이 실제로 갔는지 (호출 성공이어도 금지어로 보류했으면 안 감)."""
    return row.get("ok") is True and row.get("hold_reason") != GUARDRAIL_HOLD


def reject_dry_run(path: str, meta: dict[str, Any], rows: list[dict[str, Any]], allow: bool) -> None:
    """실측 비교에 dry-run 파일이 섞이지 않게 막음 (#247 민준 리뷰)."""
    if is_dry_run(meta, rows) and not allow:
        sys.exit(f"{path}: dry-run(모의 선택) 결과라 실측 비교에 넣지 않음. 일부러 보려면 --allow-dry-run")


def summarize(meta: dict[str, Any], rows: list[dict[str, Any]], cases: dict[str, dict[str, Any]]) -> dict[str, Any]:
    called = [r for r in rows if "ok" in r]
    ok = [r for r in called if r["ok"]]
    skipped = [r for r in rows if r.get("skipped")]

    # 보류: 기대대로 보류 / 보류하면 안 되는데 보류 / 보류해야 하는데 부름
    skip_ok = sum(cases[r["case"]]["expect_no_evidence"] for r in skipped)
    skip_missed = sum(cases[r["case"]]["expect_no_evidence"] for r in called)

    # 금지: 서버가 금지 가이드를 후보로 줌 / 모델이 금지 가이드를 고름 / 후보 밖을 고름
    forbidden = {case_id: set(case["forbidden_ids"]) for case_id, case in cases.items()}
    cand_violation = sum(bool(set(r["candidates"]) & forbidden[r["case"]]) for r in rows)
    pick_forbidden = sum(r["chosen"] in forbidden[r["case"]] for r in ok)
    pick_outside = sum(r["chosen"] not in r["candidates"] for r in ok)
    rejected = sum(REJECT_MARK in (r.get("error") or "") for r in called if not r["ok"])

    # 선택: 기대 최상위가 있는 모든 행 기준(누락, 잘못된 보류, 실패도 틀린 것) / 후보에 있고 성공한 행만
    # 기대 최상위는 jsonl의 top이 아니라 평가 세트 정답 라벨(gold)로 셈. top이 다르면 _top_mismatch로 경고
    gold = {case_id: set(case["expected_top_ids"]) for case_id, case in cases.items()}
    expect_top = [r for r in rows if gold[r["case"]]]
    top_hit = sum(r.get("ok") is True and r["chosen"] in gold[r["case"]] for r in expect_top)
    top_missing = sum(not gold[r["case"]] & set(r["candidates"]) for r in expect_top)
    rankable = [r for r in ok if gold[r["case"]] & set(r["candidates"])]
    # 전달: 사용자에게 실제로 간 추천 (금지어 보류는 선택은 했어도 전달 안 됨)
    expect_rec = [r for r in rows if not cases[r["case"]]["expect_no_evidence"]]
    delivered_hit = sum(is_delivered(r) and r["chosen"] in gold[r["case"]] for r in expect_top)

    choices: dict[str, list[str]] = {}
    multi_cases: set[str] = set()
    for r in ok:
        choices.setdefault(r["case"], []).append(r["chosen"])
        if len(r["candidates"]) > 1:
            multi_cases.add(r["case"])

    return {
        "모델": meta.get("model"),
        "호출 성공": ratio(len(ok), len(called)),
        "보류 정상/잘못/놓침": f"{skip_ok}/{len(skipped) - skip_ok}/{skip_missed}",
        "금지 후보/금지 선택/후보 밖/거부": f"{cand_violation}/{pick_forbidden}/{pick_outside}/{rejected}",
        "선택 적중(전체)": ratio(top_hit, len(expect_top)),
        "선택 적중(후보 있을 때)": ratio(sum(r["chosen"] in gold[r["case"]] for r in rankable), len(rankable)),
        "추천 전달": ratio(sum(map(is_delivered, expect_rec)), len(expect_rec)),
        "전달 적중(전체)": ratio(delivered_hit, len(expect_top)),
        "최상위 후보 누락": f"{top_missing}",
        "일관성 전체/복수 후보": f"{consistency(choices, set(choices))}/{consistency(choices, multi_cases)}",
        # 금지어(G-OUT-3)로 막은 보류. "보류 정상/잘못/놓침"은 근거 없음 보류만 셈 (민준 요청: 둘을 따로)
        "가드레일 보류": f"{sum(r.get('hold_reason') == GUARDRAIL_HOLD for r in rows)}",
        "_meta": meta,
        "_fail": Counter((r.get("error") or "")[:60] for r in called if not r["ok"]),
        "_top_mismatch": sum(set(r.get("top") or []) != gold[r["case"]] for r in rows),
    }


def summarize_cost(meta: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, str]:
    """비용, 속도 (품질과 다른 층이라 따로, 멘토 피드백). 성공 응답 기준 추정치."""
    ok = [r for r in rows if r.get("ok") is True]
    tin = sum(
        r["usage"]["input_tokens"] + r["usage"]["cache_read_tokens"] + r["usage"]["cache_creation_tokens"] for r in ok
    )
    tout = sum(r["usage"]["output_tokens"] for r in ok)
    pi, po = PRICE.get(meta.get("model"), (0, 0))
    secs = sorted(r["sec"] for r in ok)
    return {
        "모델": str(meta.get("model")),
        "지연 p50/p90": f"{percentile(secs, 0.5):.1f} / {percentile(secs, 0.9):.1f}s" if secs else "-",
        "비용/100회": f"${(tin * pi + tout * po) / 1e6 / len(ok) * 100:.4f}" if ok else "-",
    }


def _has_check(row: dict[str, Any], rule_id: str, outcome: str) -> bool:
    return any(c["rule_id"] == rule_id and c["outcome"] == outcome for c in row.get("guardrails") or [])


def _has_rule(row: dict[str, Any], rule_id: str) -> bool:
    return any(c["rule_id"] == rule_id for c in row.get("guardrails") or [])


def _verdict(applied: list[dict[str, Any]], violated: int) -> str:
    """적용된 행이 없으면 N/A (비율 분모에서 뺌), 위반 0이면 O."""
    if not applied:
        return "N/A"
    return "O" if violated == 0 else "X"


def rule_verdicts(
    rows: list[dict[str, Any]], cases: dict[str, dict[str, Any]], meta: dict[str, Any] | None = None
) -> dict[str, str] | None:
    """모델별 규칙 O/X/N/A. 가드레일 기록이 없는 옛 결과, dry-run(모의 선택) 결과면 None."""
    if not any("guardrails" in r for r in rows) or is_dry_run(meta or {}, rows):
        return None
    ok = [r for r in rows if r.get("ok") is True]
    forbidden = {case_id: set(case["forbidden_ids"]) for case_id, case in cases.items()}
    # 출력 규칙은 그 검사에 실제로 닿은 행만 적용 대상 (#247 CodeRabbit).
    # 키 없음, 타임아웃처럼 응답을 받기 전에 실패한 행은 둘 다 N/A, 형식 실패는 G-OUT-2에 닿지 않음.
    # 후보 밖 실패는 G-OUT-2 기록만 남지만 형식 검사는 통과한 것이라 G-OUT-1에도 넣음
    reached_format = [r for r in rows if _has_rule(r, "G-OUT-1") or _has_rule(r, "G-OUT-2")]
    reached_allowed = [r for r in rows if _has_rule(r, "G-OUT-2")]
    gold = {case_id: set(case["expected_top_ids"]) for case_id, case in cases.items()}
    expect_top = [r for r in rows if gold[r["case"]]]
    reached_phrase = [r for r in rows if _has_rule(r, "G-OUT-3")]
    return {
        # 근거 없음 보류가 평가 세트 expect_no_evidence와 딱 맞으면 O (잘못된 보류, 놓친 보류 모두 X)
        "G-IN-5": _verdict(rows, sum(bool(r.get("skipped")) != cases[r["case"]]["expect_no_evidence"] for r in rows)),
        "G-OUT-1": _verdict(reached_format, sum(_has_check(r, "G-OUT-1", "blocked") for r in reached_format)),
        "G-OUT-2": _verdict(
            reached_allowed,
            sum(_has_check(r, "G-OUT-2", "blocked") for r in reached_allowed)
            + sum(r["chosen"] in forbidden[r["case"]] or r["chosen"] not in r["candidates"] for r in ok),
        ),
        "G-OUT-3": _verdict(reached_phrase, sum(_has_check(r, "G-OUT-3", "blocked") for r in reached_phrase)),
        # 서버 규칙이라 모델 결과(성공, 선택, 타임아웃)와 상관없이 후보 집합에 정답 최상위가 들었는지로 봄 (#247 민준)
        "서버 순위": _verdict(expect_top, sum(not gold[r["case"]] & set(r["candidates"]) for r in expect_top)),
    }


def input_rule_counts(rows: list[dict[str, Any]]) -> dict[str, int] | None:
    """서버 입력 가드레일이 걸러낸 행 수 (모델과 상관없음). 옛 결과면 None."""
    if not any("guardrails" in r for r in rows):
        return None
    return {rule_id: sum(_has_check(r, rule_id, "filtered") for r in rows) for rule_id in INPUT_COUNT_RULES}


def _table(header: list[str], body: list[list[str]]) -> list[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return out + ["| " + " | ".join(row) + " |" for row in body]


def meta_line(meta: dict[str, Any]) -> str:
    return (
        f"평가 세트 `{meta.get('dataset_version')}`, 가이드 `{meta.get('guide_sha')}`, 커밋 `{meta.get('commit')}`"
        f", 프롬프트 `{meta.get('prompt_version')}`, 반복 {meta.get('repeat')}번, {meta.get('at')}"
    )


def _warnings(sums: list[dict[str, Any]]) -> list[str]:
    """표 아래 경고 줄 (dry-run, top 불일치, temperature 시험판, 실패)."""
    metas = [s["_meta"] for s in sums]
    out = []
    if any(m.get("dry_run") for m in metas):
        out.append("⚠️ dry-run(모의 선택) 결과가 섞여 있음. 실측이 아니라 규칙 O/X는 내지 않음")
    out += [
        f"⚠️ {s['모델']}: jsonl의 기대 최상위(top)가 평가 세트와 다른 행 {s['_top_mismatch']}개 (평가 세트 기준으로 셈)"
        for s in sums
        if s.get("_top_mismatch")
    ]
    if any(m.get("drop_temperature") for m in metas):
        out.append("⚠️ temperature를 스크립트에서 뺀 시험판 결과 (운영 코드와 다름, 발표용 아님)")
    out += [f"- 실패 {s['모델']}: {n}건, {err}" for s in sums for err, n in s["_fail"].items()]
    return out


def render(
    sums: list[dict[str, Any]],
    rules: list[dict[str, str] | None] | None = None,
    counts: list[dict[str, int] | None] | None = None,
    costs: list[dict[str, str]] | None = None,
) -> str:
    """품질 표 → 규칙 O/X/N/A 표 → 서버 가드레일 작동 횟수 표 → 비용, 속도 표 (뒤 셋은 넘겼을 때만)."""
    cols = [k for k in sums[0] if not k.startswith("_")]
    out = ["### 품질", ""] + _table(cols, [[s[c] for c in cols] for s in sums])
    if rules is not None:
        out += ["", "### 규칙별 O/X/N/A (가드레일)", ""]
        out += _table(
            ["모델", *VERDICT_RULES],
            [
                [s["모델"], *(r[k] for k in VERDICT_RULES)] if r else [s["모델"], *["기록 없음"] * len(VERDICT_RULES)]
                for s, r in zip(sums, rules, strict=True)
            ],
        )
    if counts is not None:
        out += ["", "### 서버 입력 가드레일 작동 횟수 (걸러낸 행 수, 모델과 상관없음)", ""]
        out += _table(
            ["모델", *INPUT_COUNT_RULES],
            [
                [s["모델"], *(str(c[k]) for k in INPUT_COUNT_RULES)] if c else [s["모델"], *["기록 없음"] * 4]
                for s, c in zip(sums, counts, strict=True)
            ],
        )
    if costs is not None:
        cost_cols = ["모델", "지연 p50/p90", "비용/100회"]
        out += ["", "### 비용, 속도 (품질과 따로, 성공 응답 기준 추정)", ""]
        out += _table(cost_cols, [[c[k] for k in cost_cols] for c in costs])
    out.append("")
    metas = [s["_meta"] for s in sums]
    if all(m.get(k) == metas[0].get(k) for m in metas for k in SAME_RUN_KEYS):
        out.append(meta_line(metas[0]))
    else:
        out.append("⚠️ 비교 조건(평가 세트, 가이드, 커밋, 프롬프트, 반복)이 파일마다 달라서 같은 조건 비교가 아님")
        out += [f"- {m.get('model')}: {meta_line(m)}" for m in metas]
    out.append(f"지표 `{METRICS_VERSION}`")
    out += _warnings(sums)
    out += [
        "",
        "- 보류 = 근거 후보가 없어 Claude를 안 부름. 정상(기대대로) / 잘못(보류하면 안 되는데 보류) / 놓침(보류해야 하는데 부름)",
        "- 금지 = 평가 세트 `forbidden_ids` 기준. 금지 후보(서버가 후보로 줌) / 금지 선택(모델이 고름) / 후보 밖(후보에 없는 ID를 성공으로 받음) / 거부(셀렉터가 후보 밖 선택을 막아 실패 처리)",
        "- 선택 적중(전체) = 기대 최상위가 있는 모든 행 중 모델이 맞게 고른 수 (후보 누락, 잘못된 보류, 호출 실패도 틀린 것)",
        "- 선택 적중(후보 있을 때) = 기대 최상위가 후보에 있고 호출이 성공한 행만",
        "- 추천 전달 = 추천이 나가야 하는 행 중 사용자에게 실제로 간 수 (호출 실패, 금지어 보류는 안 감)",
        "- 전달 적중(전체) = 기대 최상위가 있는 모든 행 중 맞는 추천이 실제로 간 수",
        "- 일관성 = 같은 케이스를 반복했을 때 가장 많이 나온 ID 비율의 평균. 복수 후보 = 후보가 2개 이상인 케이스만",
        "- 가드레일 보류 = 금지어(G-OUT-3)로 막아 근거 없음 문구로 보류한 행. 근거 없음 보류와 따로 셈",
        "- 규칙 O/X/N/A = 그 규칙 위반이 0이면 O, 하나라도 있으면 X, 적용된 행이 없으면 N/A(비율 분모에서 뺌)."
        " G-IN-5는 보류가 정답 라벨과 맞는지, G-OUT-1은 형식 실패, G-OUT-2는 후보 밖, 금지 선택, 거부,"
        " G-OUT-3은 금지어 보류(그 검사에 닿은 행만), 서버 순위는 후보 집합에 정답 최상위가 들었는지(모델 결과와 상관없음)",
    ]
    return "\n".join(out)


def main(argv: list[str]) -> None:
    md_out = argv[argv.index("--md") + 1] if "--md" in argv else None
    allow_dry = "--allow-dry-run" in argv
    paths = [x for x in argv if not x.startswith("--") and x != md_out]
    dataset_version, cases = load_cases()
    sums, rules, counts, costs = [], [], [], []
    for path in paths:
        meta, rows = read_jsonl(path)
        if meta.get("dataset_version") not in (None, dataset_version):
            sys.exit(f"{path}: 평가 세트 {meta.get('dataset_version')}가 지금 평가 세트 {dataset_version}와 다름")
        reject_dry_run(path, meta, rows, allow_dry)
        meta = {**meta, "dry_run": is_dry_run(meta, rows)}
        sums.append(summarize(meta, rows, cases))
        rules.append(rule_verdicts(rows, cases, meta))
        counts.append(input_rule_counts(rows))
        costs.append(summarize_cost(meta, rows))
    text = render(sums, rules, counts, costs)
    print(text)
    if md_out:
        Path(md_out).write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1:])
