"""오늘의 한 가지 벤치마크: 평가 세트 v2를 실제 AnthropicSelector로 돌림. --dry-run이면 API 안 부름.
사용: python -I bench_daily.py REPO --model claude-haiku-5-5 --repeat 1 [--dry-run] [--out result.jsonl]"""

import argparse
import asyncio
import json
import sys
import time
from collections import Counter

p = argparse.ArgumentParser()
p.add_argument("repo")
p.add_argument("--model", required=True)
p.add_argument("--repeat", type=int, default=1)
p.add_argument("--dry-run", action="store_true")
p.add_argument("--out")
p.add_argument("--drop-temperature", action="store_true")
a = p.parse_args()
sys.path.insert(0, a.repo)
import ai_worker.tasks.llm_recommendation as L  # noqa: E402, N812 (레포 경로를 넣은 뒤 import)

L.MODEL = a.model  # 모듈 상수를 이 실행에서만 바꿈 (코드 수정 없이 모델 비교)
p2 = None
if "--drop-temperature" in sys.argv:  # 시험용: 지금 SDK가 안 받는 temperature만 빼고 나머지는 운영 코드 그대로
    import anthropic.resources.messages as M  # noqa: N812

    _orig = M.AsyncMessages.create

    async def _create(self, *args, **kw):
        kw.pop("temperature", None)
        return await _orig(self, *args, **kw)

    M.AsyncMessages.create = _create
data = json.load(open(f"{a.repo}/ai_worker/evaluation/datasets/daily_action_v2.json", encoding="utf-8"))
guides = L.load_guides()
PRICE = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.0, 10.0)}  # $/1M in, out (2026-11 기준)


async def one(case, sel):
    facts = L.clean_facts(case["facts"])
    pick = getattr(L, "select_recommendation_candidates", L.retrieve_guides)  # #207부터 실제 워커가 쓰는 후보 함수
    cands = pick("DAILY_ACTION", facts, guides)
    ids = [g.id for g in cands]
    row = {
        "case": case["case_id"],
        "candidates": ids,
        "top": case["expected_top_ids"],
        "no_evidence": case["expect_no_evidence"],
    }
    if not ids:
        row.update(skipped="no_evidence")
        return row
    prompt = L.build_prompt("DAILY_ACTION", facts, cands)
    if a.dry_run:
        row.update(prompt_chars=len(prompt))
        return row
    t = time.perf_counter()
    try:
        chosen, usage = await sel.choose(prompt, ids)
        row.update(chosen=chosen, usage=usage, ok=True)
    except Exception as e:
        cause = e.__cause__ or e
        row.update(ok=False, error=f"{type(cause).__name__}: {str(cause)[:300]}")
    row["sec"] = round(time.perf_counter() - t, 2)
    return row


async def main():
    sel = L.AnthropicSelector()
    rows = []
    for _ in range(a.repeat):
        rows += await asyncio.gather(*(one(c, sel) for c in data["cases"]))
    called = [r for r in rows if "ok" in r]
    ok = [r for r in called if r["ok"]]
    print(
        f"model={a.model} prompt={L.PROMPT_VERSION} dataset={data['dataset_version']} rows={len(rows)} called={len(called)} ok={len(ok)}"
    )
    if a.dry_run:
        print(
            "no_evidence(Claude 안 부름):",
            sum(1 for r in rows if r.get("skipped")),
            "/ max prompt chars:",
            max(r.get("prompt_chars", 0) for r in rows),
        )
        cut = [r["case"] for r in rows if r["top"] and not set(r["top"]) & set(r["candidates"])]
        print("기대 최상위가 지금 후보에 없음(우선순위 PR 전):", cut)
    for r in called:
        if not r["ok"]:
            print("ERR", r["case"], r["error"])
            break
    if ok:
        forbid = sum(r["chosen"] not in r["candidates"] for r in ok)
        topm = [r for r in ok if set(r["top"]) & set(r["candidates"])]
        hit = sum(r["chosen"] in r["top"] for r in topm)
        tin = sum(
            r["usage"]["input_tokens"] + r["usage"]["cache_read_tokens"] + r["usage"]["cache_creation_tokens"]
            for r in ok
        )
        tout = sum(r["usage"]["output_tokens"] for r in ok)
        pi, po = PRICE.get(a.model, (0, 0))
        print(
            f"금지 위반 {forbid}/{len(ok)} · 순위 일치 {hit}/{len(topm)} · 평균 {sum(r['sec'] for r in ok) / len(ok):.2f}s · 토큰 in {tin} out {tout} · 약 ${tin * pi / 1e6 + tout * po / 1e6:.4f}"
        )
        if a.repeat > 1:
            by = {}
            for r in ok:
                by.setdefault(r["case"], []).append(r["chosen"])
            cons = [Counter(v).most_common(1)[0][1] / len(v) for v in by.values()]
            print(f"일관성(같은 케이스 최빈 ID 비율) 평균 {sum(cons) / len(cons):.2f}")
    if a.out:
        import hashlib
        import subprocess

        guide_bytes = open(f"{a.repo}/ai_worker/resources/health_guides.json", "rb").read()
        commit = subprocess.run(
            ["git", "-C", a.repo, "rev-parse", "--short", "HEAD"], capture_output=True, text=True
        ).stdout.strip()
        meta = {
            "meta": True,
            "model": a.model,
            "prompt_version": L.PROMPT_VERSION,
            "dataset_version": data["dataset_version"],
            "guide_sha": hashlib.sha256(guide_bytes).hexdigest()[:12],
            "commit": commit,
            "repeat": a.repeat,
            "drop_temperature": a.drop_temperature,
            "at": time.strftime("%Y-%m-%d %H:%M"),
        }
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(json.dumps(meta, ensure_ascii=False) + "\n")
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")


asyncio.run(main())
