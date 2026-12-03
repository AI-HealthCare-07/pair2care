"""오늘의 한 가지 벤치마크: 평가 세트 v2를 운영 generate_recommendation + 실제 AnthropicSelector로 돌림. --dry-run이면 API 안 부름.
사용: python -I bench_daily.py REPO --model claude-haiku-5-5 --repeat 1 [--dry-run] [--out result.jsonl]"""

import argparse
import asyncio
import hashlib
import json
import os
import subprocess
import sys
import time

p = argparse.ArgumentParser()
p.add_argument("repo")
p.add_argument("--model", required=True)
p.add_argument("--repeat", type=int, default=1)
p.add_argument("--dry-run", action="store_true")
p.add_argument("--out")
p.add_argument("--drop-temperature", action="store_true")
a = p.parse_args()
if a.out and os.path.exists(a.out):  # 유료 호출 전에 멈춤 (같은 경로 덮어쓰기 방지)
    sys.exit(f"이미 있는 결과 파일이라 멈춤: {a.out}")
sys.path.insert(0, a.repo)
import ai_worker.tasks.llm_recommendation as L  # noqa: E402, N812 (레포 경로를 넣은 뒤 import)
from ai_worker.evaluation.bench.bench_case import run_case  # noqa: E402
from ai_worker.evaluation.bench.bench_table import (  # noqa: E402
    input_rule_counts,
    load_cases,
    render,
    rule_verdicts,
    summarize,
    summarize_cost,
)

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


def run_meta():
    guide_bytes = open(f"{a.repo}/ai_worker/resources/health_guides.json", "rb").read()
    commit = subprocess.run(["git", "-C", a.repo, "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    return {
        "meta": True,
        "model": a.model,
        "prompt_version": L.PROMPT_VERSION,
        "dataset_version": data["dataset_version"],
        "guide_sha": hashlib.sha256(guide_bytes).hexdigest()[:12],
        "commit": commit.stdout.strip(),
        "repeat": a.repeat,
        "drop_temperature": a.drop_temperature,
        "dry_run": a.dry_run,  # 모의 선택이면 bench_table이 실측 비교에 안 넣음 (#247 민준)
        "at": time.strftime("%Y-%m-%d %H:%M"),
    }


async def main():
    sel = L.AnthropicSelector()
    rows = []
    for _ in range(a.repeat):
        # 운영 generate_recommendation을 그대로 탐 (가드레일 포함). dry-run은 run_case가 첫 후보 selector로 돌림
        rows += await asyncio.gather(*(run_case(c, sel, guides, dry_run=a.dry_run) for c in data["cases"]))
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
    meta = run_meta()
    if called:  # 지표는 bench_table.py와 같은 계산 (지표 v3)
        _, cases = load_cases()
        print(
            render(
                [summarize(meta, rows, cases)],
                [rule_verdicts(rows, cases, meta)],
                [input_rule_counts(rows)],
                [summarize_cost(meta, rows)],
            )
        )
    if a.out:
        with open(a.out, "x", encoding="utf-8") as f:  # "x": 같은 경로가 있으면 덮어쓰지 않고 멈춤
            f.write(json.dumps(meta, ensure_ascii=False) + "\n")
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")


asyncio.run(main())
