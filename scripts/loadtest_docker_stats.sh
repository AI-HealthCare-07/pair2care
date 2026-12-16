#!/usr/bin/env bash
# 부하 테스트 동안 컨테이너 메모리와 CPU를 2초마다 CSV로 남김 (12/15 멘토링 : P95만 말고 메모리가 어디까지 버티는지)
# 쓰는 법 : scripts/loadtest_docker_stats.sh > /tmp/docker-stats.csv   (Ctrl+C로 멈춤)
# 열 : 시각, 컨테이너, 메모리 사용/한도, 메모리 %, CPU %
set -euo pipefail

INTERVAL="${STATS_INTERVAL:-2}"
echo "time,container,mem_usage,mem_percent,cpu_percent"
while true; do
  started="$(date +%s)"
  now="$(date +%H:%M:%S)"
  docker stats --no-stream --format '{{.Name}},{{.MemUsage}},{{.MemPerc}},{{.CPUPerc}}' | sed "s|^|${now},|"
  # docker stats 자체가 1~2초 걸려서, 걸린 시간만큼 빼고 기다림 (CodeRabbit). 이미 넘었으면 바로 다음 수집
  left=$(( INTERVAL - ($(date +%s) - started) ))
  if (( left > 0 )); then sleep "$left"; fi
done
