"""bench_daily.py 결과(jsonl) 여러 개 → 비교 표(markdown). 사용: python3 bench_table.py a.jsonl b.jsonl [--md out.md]

지표 v2 (12/2, #233 민준 리뷰): 정답 라벨(평가 세트의 forbidden_ids, expected_top_ids, expect_no_evidence)
기준으로 다시 셈. 예전에 만든 결과 파일(jsonl)도 그대로 다시 셀 수 있음.
"""

import json
import math
import sys
from collections import Counter
from pathlib import Path
from typing import Any

METRICS_VERSION = "v2-1202"
DATASET = Path(__file__).resolve().parents[1] / "datasets" / "daily_action_v2.json"
PRICE = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.0, 10.0)}  # $/1M in, out (2026-11)
# AnthropicSelector가 후보 밖 ID를 거부할 때 메시지 (ai_worker/tasks/llm_recommendation.py)
REJECT_MARK = "허용되지 않은 근거 ID"
SAME_RUN_KEYS = ("dataset_version", "guide_sha", "commit", "repeat", "prompt_version")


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

    # 순위: 기대 최상위가 있는 모든 행 기준(누락, 잘못된 보류, 실패도 틀린 것) / 후보에 있고 성공한 행만
    expect_top = [r for r in rows if cases[r["case"]]["expected_top_ids"]]
    top_hit = sum(r.get("ok") is True and r["chosen"] in r["top"] for r in expect_top)
    top_missing = sum(not set(r["top"]) & set(r["candidates"]) for r in expect_top)
    rankable = [r for r in ok if set(r["top"]) & set(r["candidates"])]

    choices: dict[str, list[str]] = {}
    multi_cases: set[str] = set()
    for r in ok:
        choices.setdefault(r["case"], []).append(r["chosen"])
        if len(r["candidates"]) > 1:
            multi_cases.add(r["case"])

    tin = sum(
        r["usage"]["input_tokens"] + r["usage"]["cache_read_tokens"] + r["usage"]["cache_creation_tokens"] for r in ok
    )
    tout = sum(r["usage"]["output_tokens"] for r in ok)
    pi, po = PRICE.get(meta.get("model"), (0, 0))
    secs = sorted(r["sec"] for r in ok)
    return {
        "모델": meta.get("model"),
        "호출 성공": ratio(len(ok), len(called)),
        "보류 정상/잘못/놓침": f"{skip_ok}/{len(skipped) - skip_ok}/{skip_missed}",
        "금지 후보/금지 선택/후보 밖/거부": f"{cand_violation}/{pick_forbidden}/{pick_outside}/{rejected}",
        "순위 적중(전체)": ratio(top_hit, len(expect_top)),
        "순위 적중(후보 있을 때)": ratio(sum(r["chosen"] in r["top"] for r in rankable), len(rankable)),
        "최상위 후보 누락": f"{top_missing}",
        "일관성 전체/복수 후보": f"{consistency(choices, set(choices))}/{consistency(choices, multi_cases)}",
        "지연 p50/p90": f"{percentile(secs, 0.5):.1f} / {percentile(secs, 0.9):.1f}s" if secs else "-",
        "비용/100회": f"${(tin * pi + tout * po) / 1e6 / len(ok) * 100:.4f}" if ok else "-",
        "_meta": meta,
        "_fail": Counter((r.get("error") or "")[:60] for r in called if not r["ok"]),
    }


def meta_line(meta: dict[str, Any]) -> str:
    return (
        f"평가 세트 `{meta.get('dataset_version')}`, 가이드 `{meta.get('guide_sha')}`, 커밋 `{meta.get('commit')}`"
        f", 프롬프트 `{meta.get('prompt_version')}`, 반복 {meta.get('repeat')}번, {meta.get('at')}"
    )


def render(sums: list[dict[str, Any]]) -> str:
    cols = [k for k in sums[0] if not k.startswith("_")]
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    out += ["| " + " | ".join(s[c] for c in cols) + " |" for s in sums]
    out.append("")
    metas = [s["_meta"] for s in sums]
    if all(m.get(k) == metas[0].get(k) for m in metas for k in SAME_RUN_KEYS):
        out.append(meta_line(metas[0]))
    else:
        out.append("⚠️ 비교 조건(평가 세트, 가이드, 커밋, 프롬프트, 반복)이 파일마다 달라서 같은 조건 비교가 아님")
        out += [f"- {m.get('model')}: {meta_line(m)}" for m in metas]
    out.append(f"지표 `{METRICS_VERSION}`")
    if any(m.get("drop_temperature") for m in metas):
        out.append("⚠️ temperature를 스크립트에서 뺀 시험판 결과 (운영 코드와 다름, 발표용 아님)")
    for s in sums:
        for err, n in s["_fail"].items():
            out.append(f"- 실패 {s['모델']}: {n}건, {err}")
    out += [
        "",
        "- 보류 = 근거 후보가 없어 Claude를 안 부름. 정상(기대대로) / 잘못(보류하면 안 되는데 보류) / 놓침(보류해야 하는데 부름)",
        "- 금지 = 평가 세트 `forbidden_ids` 기준. 금지 후보(서버가 후보로 줌) / 금지 선택(모델이 고름) / 후보 밖(후보에 없는 ID를 성공으로 받음) / 거부(셀렉터가 후보 밖 선택을 막아 실패 처리)",
        "- 순위 적중(전체) = 기대 최상위가 있는 모든 행 중 맞힌 수 (후보 누락, 잘못된 보류, 호출 실패도 틀린 것)",
        "- 순위 적중(후보 있을 때) = 기대 최상위가 후보에 있고 호출이 성공한 행만",
        "- 일관성 = 같은 케이스를 반복했을 때 가장 많이 나온 ID 비율의 평균. 복수 후보 = 후보가 2개 이상인 케이스만",
    ]
    return "\n".join(out)


def main(argv: list[str]) -> None:
    md_out = argv[argv.index("--md") + 1] if "--md" in argv else None
    paths = [x for x in argv if not x.startswith("--") and x != md_out]
    dataset_version, cases = load_cases()
    sums = []
    for path in paths:
        meta, rows = read_jsonl(path)
        if meta.get("dataset_version") not in (None, dataset_version):
            sys.exit(f"{path}: 평가 세트 {meta.get('dataset_version')}가 지금 평가 세트 {dataset_version}와 다름")
        sums.append(summarize(meta, rows, cases))
    text = render(sums)
    print(text)
    if md_out:
        Path(md_out).write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1:])
