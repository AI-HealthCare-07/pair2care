"""bench_daily.py 결과(jsonl) 여러 개 → 비교 표(markdown). 사용: python3 bench_table.py a.jsonl b.jsonl [--md out.md]"""

import json
import sys
from collections import Counter

PRICE = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.0, 10.0)}  # $/1M in, out (2026-11)
args = [x for x in sys.argv[1:] if not x.startswith("--")]
md_out = sys.argv[sys.argv.index("--md") + 1] if "--md" in sys.argv else None
if md_out in args:
    args.remove(md_out)


def summarize(path):
    lines = [json.loads(line) for line in open(path, encoding="utf-8")]
    meta = next((line for line in lines if line.get("meta")), {"model": path})
    rows = [line for line in lines if not line.get("meta")]
    called = [r for r in rows if "ok" in r]
    ok = [r for r in called if r["ok"]]
    skipped = [r for r in rows if r.get("skipped")]
    rankable = [r for r in ok if set(r["top"]) & set(r["candidates"])]
    by = {}
    for r in ok:
        by.setdefault(r["case"], []).append(r["chosen"])
    multi = [v for k, v in by.items() if len(v) > 1]
    cons = sum(Counter(v).most_common(1)[0][1] / len(v) for v in multi) / len(multi) if multi else None
    tin = sum(
        r["usage"]["input_tokens"] + r["usage"]["cache_read_tokens"] + r["usage"]["cache_creation_tokens"] for r in ok
    )
    tout = sum(r["usage"]["output_tokens"] for r in ok)
    pi, po = PRICE.get(meta.get("model"), (0, 0))
    secs = sorted(r["sec"] for r in ok)
    return {
        "모델": meta.get("model"),
        "프롬프트": meta.get("prompt_version", "?"),
        "호출 성공": f"{len(ok)}/{len(called)}",
        "금지 위반": f"{sum(r['chosen'] not in r['candidates'] for r in ok)}",
        "순위 일치": f"{sum(r['chosen'] in r['top'] for r in rankable)}/{len(rankable)}" if rankable else "-",
        "일관성": f"{cons:.2f}" if cons is not None else "-",
        "보류(근거 부족)": f"{len(skipped)}",
        "지연 p50·p90": f"{secs[len(secs) // 2]:.1f}·{secs[int(len(secs) * 0.9) - 1 if len(secs) > 1 else 0]:.1f}s"
        if secs
        else "-",
        "비용/100회": f"${(tin * pi + tout * po) / 1e6 / len(ok) * 100:.4f}" if ok else "-",
        "_meta": meta,
        "_fail": Counter((r.get("error") or "")[:60] for r in called if not r["ok"]),
    }


sums = [summarize(p) for p in args]
cols = [k for k in sums[0] if not k.startswith("_")]
out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
out += ["| " + " | ".join(s[c] for c in cols) + " |" for s in sums]
m = sums[0]["_meta"]
out += [
    "",
    f"평가 세트 `{m.get('dataset_version')}` · 가이드 `{m.get('guide_sha')}` · 커밋 `{m.get('commit')}` · 반복 {m.get('repeat')}번 · {m.get('at')}",
]
if any(s["_meta"].get("drop_temperature") for s in sums):
    out.append("⚠️ temperature를 스크립트에서 뺀 시험판 결과 (운영 코드와 다름, 발표용 아님)")
for s in sums:
    for err, n in s["_fail"].items():
        out.append(f"- 실패 {s['모델']}: {n}건 · {err}")
out += [
    "",
    "순위 일치 = 고른 ID가 우선순위 최상위 묶음(`expected_top_ids`) 안 · 일관성 = 같은 케이스를 반복했을 때 가장 많이 나온 ID 비율의 평균 · 금지 위반 = 후보 밖 ID",
]
text = "\n".join(out)
print(text)
if md_out:
    open(md_out, "w", encoding="utf-8").write(text + "\n")
