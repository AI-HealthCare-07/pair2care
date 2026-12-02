#!/bin/bash
# 오늘의 한 가지 모델 비교: Haiku·Sonnet × 반복 N번 → 표. 사용: bash run_bench.sh [반복=10]
# 키는 envs/.local.env에서 읽고 출력하지 않음. 대략 비용: 23케이스 × N × (Haiku ≈ $0.00006 + Sonnet ≈ $0.004)
set -e
S="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$S/../../.." && pwd)"; R="$S/results"; mkdir -p "$R"; N=${1:-10}; TS=$(date +%m%d_%H%M)
cd "$REPO"
export ANTHROPIC_API_KEY="$(awk -F= '/^ANTHROPIC_API_KEY=/{print substr($0,19)}' envs/.local.env)"
for M in claude-haiku-5-5 claude-sonnet-5-5; do
  uv run --frozen --group ai python -I "$S/bench_daily.py" "$REPO" --model "$M" --repeat "$N" --out "$R/bench_${M}_${TS}.jsonl" | head -3
done
unset ANTHROPIC_API_KEY
python3 "$S/bench_table.py" "$R/bench_claude-haiku-5-5_${TS}.jsonl" "$R/bench_claude-sonnet-5-5_${TS}.jsonl" --md "$R/bench_table_${TS}.md"
