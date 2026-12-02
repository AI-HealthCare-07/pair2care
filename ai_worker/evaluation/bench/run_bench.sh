#!/bin/bash
# 오늘의 한 가지 모델 비교: Haiku·Sonnet × 반복 N번 → 표. 사용: bash run_bench.sh [반복=10]
# 키는 envs/.local.env에서 읽고 출력하지 않음. 대략 비용: 23케이스 × N × (Haiku ≈ $0.00006 + Sonnet ≈ $0.004)
set -euo pipefail  # 파이썬이 실패하면 바로 멈춤 (예전 결과 파일로 표를 만들지 않게)
S="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$S/../../.." && pwd)"; R="$S/results"; mkdir -p "$R"; N=${1:-10}; TS=$(date +%m%d_%H%M%S)
cd "$REPO"
for M in claude-haiku-5-5 claude-sonnet-5-5; do  # 같은 이름 결과가 있으면 돈 쓰기 전에 멈춤
  [ ! -e "$R/bench_${M}_${TS}.jsonl" ] || { echo "이미 있는 결과: $R/bench_${M}_${TS}.jsonl" >&2; exit 1; }
done
export ANTHROPIC_API_KEY="$(awk -F= '/^ANTHROPIC_API_KEY=/{print substr($0,19)}' envs/.local.env)"
for M in claude-haiku-5-5 claude-sonnet-5-5; do
  uv run --frozen --group ai python -I "$S/bench_daily.py" "$REPO" --model "$M" --repeat "$N" --out "$R/bench_${M}_${TS}.jsonl"
done
unset ANTHROPIC_API_KEY
uv run --frozen python -I "$S/bench_table.py" "$R/bench_claude-haiku-5-5_${TS}.jsonl" "$R/bench_claude-sonnet-5-5_${TS}.jsonl" --md "$R/bench_table_${TS}.md"
