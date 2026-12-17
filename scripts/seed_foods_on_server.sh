#!/bin/bash
# 운영 서버(EC2)에서 음식 시드(foods, 분류 모델 18종·검색용 음식)를 넣는 서버 쪽 스크립트 (scripts/seed_foods.py, REQ-FOOD-002)
#
# 보통은 맥에서 seed_foods_remote.sh가 실행 폴더를 올린 뒤 `ssh -t`로 이 파일을 부름.
# EC2에서 직접 실행해도 아래 검증·승인 절차를 똑같이 거침 (건너뛰는 옵션 없음).
#
# 실행:
#   bash <실행 폴더>/seed_foods_on_server.sh <실행 폴더> <CSV 파일명> <기대 SHA-256> \
#     <seed_foods.py 기대 SHA-256> <커밋 해시> <브랜치> <develop 포함 여부>
#   - 실행 폴더: <PROJECT_DIR>/seed_foods_run_YYYYMMDD_HHMMSS_<영문소문자·숫자 6자>
#     안에 scripts/__init__.py, scripts/seed_foods.py, <CSV 파일명>이 있어야 함
#   - CSV 파일명: foods_seed_YYYYMMDD.csv 또는 foods_search_YYYYMMDD.csv, 뒤에 _v2 같은 버전 가능 (파일명 날짜 = 파일 버전. 실제 데이터 기준일은 CSV 안 data_date)
#   - 기대 SHA-256: 맥에서 계산한 CSV 해시 (64자리 소문자 16진수)
#   - seed_foods.py 기대 SHA-256: 맥에서 계산한 보낸 seed_foods.py 해시. EC2 사본과 다르면 코드 1 (docker 호출 전)
#   - 커밋 해시(40자리)·브랜치·develop 포함 여부(yes|no|unknown, 맥의 마지막 fetch 기준): 요약에 표시만 함.
#     "포함됨"이나 작업 트리가 깨끗하다는 사실만으로 develop에 머지된 코드라고 보지 않음 (머지 여부는 사람이 PR로 확인)
#   - PROJECT_DIR: 기본 ~/project. 로컬 리허설에서만 SEED_PROJECT_DIR로 바꿈
#     (docker-compose.yml이 다른 곳에 있으면 COMPOSE_FILE도 지정. 리허설은 ENV=local 테스트 DB에서만)
#   - SEED_PROJECT_DIR·COMPOSE_FILE·COMPOSE_PROJECT_NAME·DOCKER_HOST·DOCKER_CONTEXT가 설정돼 있으면 요약에 [경고]로 값을 보여 줌
#     (막지는 않음. URL 사용자 정보는 가리고, 그 밖의 환경변수는 출력하지 않음)
#
# 진행 순서:
#   1) 실행 폴더 검증(새 폴더인지 포함) → 2) 잠금 → 새 폴더 재확인·.claimed로 소유 확정 → 나머지 인자 검증
#   3) 터미널 확인(비대화형이면 중단) → 4) EC2 사본 해시 비교(CSV·seed_foods.py, 맥 기대값과)
#   5) fastapi 컨테이너 확인(/app/scripts가 있으면 중단, 컨테이너 ID·시작 시각 기록)
#   6) 컨테이너 /tmp/seed_foods_run_<ID>를 mkdir(-p 없음)로 새로 만든 뒤 복사 → 7) 컨테이너 사본 해시 비교
#   8) dry-run(dry_run.log) → 9) 요약(대상 DB·파일 버전·data_date·해시·커밋) → 10) 입력 버퍼 비운 뒤 APPLY 직접 입력
#   11) 같은 컨테이너(ID·시작 시각)·같은 파일인지 재확인 → 12) 실제 저장(apply.log) → 13) 표지로 결과 판정 → 정리
#
# 종료 코드:
#   0 저장 성공·정리 완료 / 1 저장 전 검사 실패(저장 안 함) / 2 dry-run 실패(저장 안 함)
#   3 승인 안 함·비대화형(저장 안 함) / 4 저장 실패 확정(쓰기 전 중단, 저장 안 함)
#   5 저장 성공·정리 실패 / 6 저장 결과 불명 / 7 저장 성공·이후 단계 오류
#
# 보호 범위:
#   - 승인 우회 방지(dry-run 강제, 터미널 필수, APPLY, 해시 검증)는 이 스크립트와 seed_foods_remote.sh 경로에만 적용됨.
#     서버 셸 권한자가 `python -m scripts.seed_foods --allow-prod`를 직접 실행하는 경로는 막지 않음
#   - 잠금(.seed_foods.lock)은 음식 시드끼리만 막음. 데모 시드(seed_demo_*)와 겹치지 않게 실행 전에 팀과 일정 조율
#
# 상태 변수 (정리 cleanup이 "이번 실행이 만든 것"과 "지워도 되는 때"를 판단하는 근거. 모두 0으로 시작):
#   IS_LOCK_OWNED            1: 잠금 폴더 mkdir 성공 + owner 기록 뒤
#                            0으로: 정리에서 내 잠금(owner의 run_id 일치)을 지웠을 때
#                            정리: 1이고 owner가 이번 run_id일 때만 잠금 삭제. 0이거나 남의 owner면 건드리지 않음
#   IS_RUN_DIR_OWNED         1: 잠금 뒤 새 폴더 재확인 + .claimed 원자 생성 성공 (되돌리지 않음)
#                            정리: 1일 때만 status 기록·실행 폴더 삭제. 0이면 (보존 폴더·남의 폴더일 수 있어) 건드리지 않음
#   IS_CONTAINER_DIR_CREATED 1: 컨테이너 mkdir(-p 없음) 성공. 이미 있음·Docker 오류로 실패하면 0 그대로
#                            0으로: 정리에서 컨테이너 폴더를 지웠을 때
#                            정리: 1이고 경로가 /tmp/seed_foods_run_<이번 ID> 형식일 때만 삭제. 0이면 그 폴더는 절대 지우지 않음
#   IS_PYTHON_RUNNING        1: docker compose exec로 seed_foods 실행 직전 ("컨테이너 안 Python이 아직 돌 수 있음")
#                            0으로: 종료 근거가 있을 때만 = tee 성공 + 로그에 종료 코드와 맞는 Python 마지막 표지가 정확히 한 종류·한 줄
#                                   (종료 0 + 성공 줄 1·중단 표지 0 / 종료 1~127 + 중단 표지 1·성공 줄 0).
#                                   종료 코드만으로는 Docker CLI·통신 오류와 구분할 수 없어 0으로 보지 않음
#                            정리: 1이면 정리 전체 보류 (컨테이너 폴더·실행 폴더·잠금 모두 유지) + 화면·status에 수동 정리 안내
#   IS_TERMINAL_LOST         1: HUP 신호(ssh 연결 끊김) (되돌리지 않음)
#                            정리: 1이면 실행 폴더(status·로그) 보존. Python 종료가 확인되면 컨테이너 폴더·잠금은 정리
#   IS_RUN_DIR_KEPT          1: 결과 6(불명)·7(저장 후 오류), APPLYING·JUDGING 중 신호 (되돌리지 않음)
#                            정리: 1이면 실행 폴더를 조사용으로 보존. Python 종료가 확인되면 컨테이너 폴더·잠금은 정리
#   ※ DB 결과(FINAL_CODE·DB_RESULT_TEXT)와 정리 결과(CLEANUP_RESULT_TEXT)는 따로 판단. 정리 실패는 코드 0만 5로 바꿈
#
# 비밀값: 비밀번호를 입력받거나 출력하지 않음. set -x·env 출력 금지. 대상 DB 표시는 seed_foods.py의 비밀번호 없는 줄만 씀
set -eo pipefail

# ---------- 상수 ----------
readonly EXIT_OK=0
readonly EXIT_PRECHECK_FAILED=1
readonly EXIT_DRY_RUN_FAILED=2
readonly EXIT_NOT_APPROVED=3
readonly EXIT_SAVE_FAILED=4
readonly EXIT_CLEANUP_FAILED=5
readonly EXIT_SAVE_UNKNOWN=6
readonly EXIT_SAVED_FOLLOWUP_ERROR=7

readonly SERVICE_NAME="fastapi"
readonly RUN_DIR_PREFIX="seed_foods_run_"
readonly RUN_ID_REGEX='^[0-9]{8}_[0-9]{6}_[a-z0-9]{6}$'
# 분류 모델 18종(foods_seed)·검색용 음식(foods_search). 날짜는 2번째 괄호, 뒤에 _v2 같은 버전 가능. seed_foods_remote.sh와 같게 유지
readonly CSV_NAME_REGEX='^foods_(seed|search)_([0-9]{8})(_v[0-9]+)?\.csv$'
readonly CSV_NAME_FORMAT_TEXT="foods_seed_YYYYMMDD.csv 또는 foods_search_YYYYMMDD.csv (뒤에 _v2처럼 버전 가능)"
readonly SHA256_REGEX='^[0-9a-f]{64}$'
readonly COMMIT_REGEX='^[0-9a-f]{40}$'
# 브랜치: 영문·숫자로 시작, 영문·숫자·._/- 만, 100자 이하 (공백·따옴표·$·`·;·제어 문자 불가, '..'은 따로 거부)
readonly BRANCH_REGEX='^[A-Za-z0-9][A-Za-z0-9._/-]{0,99}$'
readonly IN_DEVELOP_REGEX='^(yes|no|unknown)$'
readonly ARG_COUNT=7
readonly ARG_USAGE_TEXT="인자 7개가 필요해요: <실행 폴더> <CSV 파일명> <CSV SHA-256> <seed_foods.py SHA-256> <커밋 해시> <브랜치> <develop 포함 여부(yes|no|unknown)>"
readonly CONTAINER_RUN_DIR_REGEX='^/tmp/seed_foods_run_[0-9]{8}_[0-9]{6}_[a-z0-9]{6}$'
readonly APPROVAL_WORD="APPLY"
readonly LOCK_NAME=".seed_foods.lock"
readonly LOCK_OWNER_FILE="owner"
# 실행 폴더 소유 표시. 잠금을 얻은 실행만 noclobber(이미 있으면 실패)로 만듦
readonly RUN_DIR_CLAIM_NAME=".claimed"

# seed_foods.py 로그 형식 "[시각] [레벨] [ai_worker] 문구"와 상수(TRANSACTION_COMMITTED_LOG·SEED_ABORTED_LOG·
# DATA_DATE_LOG_PREFIX·DATA_DATE_MIXED_WARNING_PREFIX)에 맞춤. 바꾸면 seed_foods.py도 같이 고침
readonly COMMITTED_MARKER_REGEX='^\[[^]]+\] \[INFO\] \[ai_worker\] foods 트랜잭션 커밋 완료$'
readonly ABORTED_MARKER_REGEX='^\[[^]]+\] \[ERROR\] \[ai_worker\] foods 시드 중단 \(저장 안 함\):$'
readonly TARGET_DB_LINE_REGEX='^\[[^]]+\] \[INFO\] \[ai_worker\] 대상 ENV='
readonly DATA_DATE_LINE_REGEX='^\[[^]]+\] \[INFO\] \[ai_worker\] 데이터 기준일\(data_date\): '
readonly DATA_DATE_MIXED_LINE_REGEX='^\[[^]]+\] \[WARNING\] \[ai_worker\] data_date가 행마다 다름: '
readonly DRY_RUN_OK_LINE_REGEX='^\[[^]]+\] \[INFO\] \[ai_worker\] --dry-run: DB 충돌 없음, 저장하지 않음$'

# ---------- 실행 상태 (정리·결과 판정에 씀) ----------
STAGE="START"
FINAL_CODE=""
DB_RESULT_TEXT=""
RUN_ID=""
RUN_DIR=""
PROJECT_DIR_REAL=""
LOCK_DIR=""
CONTAINER_RUN_DIR=""
CSV_NAME=""
EXPECTED_CSV_SHA256=""
EXPECTED_SEED_SCRIPT_SHA256=""
HOST_SEED_SCRIPT_SHA256=""
# 맥이 넘긴 코드 정보 (형식 검증 후 요약 표시용. 셸 명령으로 쓰지 않음)
SOURCE_COMMIT=""
SOURCE_BRANCH=""
SOURCE_IN_DEVELOP=""
HOST_INIT_SHA256=""
CONTAINER_ID=""
CONTAINER_STARTED_AT=""
# 상태 변수 6개의 의미·설정 시점·정리 조건은 상단 주석 "상태 변수" 참고
IS_LOCK_OWNED=0
# 실행 폴더는 경로 검증 + 새 폴더 확인 + 잠금 획득 + .claimed 생성까지 성공한 뒤에만 "이번 실행 것"으로 보고 기록·삭제함
# (같은 실행 폴더로 두 번 부르면 두 번째는 잠금이나 새 폴더 확인에서 멈추고 첫 실행의 폴더·로그를 건드리지 않음)
IS_RUN_DIR_OWNED=0
IS_CONTAINER_DIR_CREATED=0
IS_PYTHON_RUNNING=0
IS_TERMINAL_LOST=0
IS_RUN_DIR_KEPT=0
CLEANUP_RESULT_TEXT=""
# 입력 버퍼를 비우는 동안 바꾼 터미널 설정 (비어 있지 않으면 on_exit에서도 되돌림)
TTY_SAVED_STATE=""
DISCARDED_INPUT_BYTES=0

# ---------- 출력 ----------
if [[ -t 1 ]] && command -v tput >/dev/null 2>&1 && tput setaf 1 >/dev/null 2>&1; then
  COLOR_GREEN=$(tput setaf 2)
  COLOR_BLUE=$(tput setaf 4)
  COLOR_RED=$(tput setaf 1)
  COLOR_YELLOW=$(tput setaf 3)
  COLOR_NC=$(tput sgr0)
else
  COLOR_GREEN=""
  COLOR_BLUE=""
  COLOR_RED=""
  COLOR_YELLOW=""
  COLOR_NC=""
fi

# 연결이 끊긴 뒤에는 화면 출력이 실패할 수 있어 출력 실패로 멈추지 않게 함
print_step() { printf '%s\n' "${COLOR_BLUE}$*${COLOR_NC}" 2>/dev/null || true; }
print_info() { printf '%s\n' "$*" 2>/dev/null || true; }
print_ok() { printf '%s\n' "${COLOR_GREEN}$*${COLOR_NC}" 2>/dev/null || true; }
print_warn() { printf '%s\n' "${COLOR_YELLOW}[경고] $*${COLOR_NC}" 2>/dev/null || true; }
print_error() { printf '%s\n' "${COLOR_RED}[오류] $*${COLOR_NC}" 2>/dev/null || true; }

# 실패 코드를 정하고 끝냄 → EXIT trap(on_exit)이 정리와 결과 출력을 맡음
# 화면 표시용: 제어 문자(줄바꿈·ESC 등)를 ?로 바꿈 → 인자에 섞인 문자로 결과 줄을 꾸미거나 터미널을 조작하지 못하게 함
printable_text() {
  printf '%s' "$1" | LC_ALL=C tr '[:cntrl:]' '?'
}

fail() {
  local code="$1"
  shift
  print_error "$(printable_text "$*")"
  FINAL_CODE="$code"
  exit "$code"
}

# 실행 폴더의 status 파일에 단계 기록 (연결이 끊긴 뒤 다시 접속해 확인용). 기록 실패는 경고만
write_status() {
  local state="$1"
  STAGE="$state"
  if [[ "$IS_RUN_DIR_OWNED" -eq 1 && -d "$RUN_DIR" ]]; then
    printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$state" >>"$RUN_DIR/status" 2>/dev/null \
      || print_warn "상태 파일 기록 실패: $RUN_DIR/status"
  fi
}

append_status_note() {
  if [[ "$IS_RUN_DIR_OWNED" -eq 1 && -d "$RUN_DIR" ]]; then
    printf '%s\n' "$*" >>"$RUN_DIR/status" 2>/dev/null || true
  fi
}

# ---------- 공통 도구 ----------
# 컨테이너 명령. stdin을 /dev/null로 막아 터미널 입력(APPLY 등)을 가로채지 않게 함
container_exec() {
  docker compose exec -T "$SERVICE_NAME" "$@" </dev/null
}

sha256_of_host_file() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum -- "$1" | awk '{print $1}'
  else
    shasum -a 256 -- "$1" | awk '{print $1}'
  fi
}

sha256_of_container_file() {
  container_exec sha256sum -- "$1" | awk '{print $1}'
}

# YYYYMMDD가 달력에 있는 날짜인지 (20260230처럼 자동 보정되는 값은 되돌려 비교해 거부)
is_real_yyyymmdd() {
  local value="$1"
  local converted=""
  if date --version >/dev/null 2>&1; then
    converted=$(date -d "${value:0:4}-${value:4:2}-${value:6:2}" +%Y%m%d 2>/dev/null) || return 1
  else
    converted=$(date -j -f %Y%m%d "$value" +%Y%m%d 2>/dev/null) || return 1
  fi
  [[ "$converted" == "$value" ]]
}

# 줄 전체 정규식 일치 개수. 파일을 못 읽으면 실패(반환 2)
count_matching_lines() {
  local regex="$1"
  local file="$2"
  local count=""
  local grep_status=0
  count=$(LC_ALL=C grep -cE -- "$regex" "$file") || grep_status=$?
  if [[ "$grep_status" -gt 1 ]] || [[ ! "$count" =~ ^[0-9]+$ ]]; then
    return 2
  fi
  printf '%s\n' "$count"
}

# 마지막으로 일치한 줄에서 "[시각] [레벨] [로거] " 앞부분을 뗀 본문
last_matching_message() {
  local regex="$1"
  local file="$2"
  LC_ALL=C grep -E -- "$regex" "$file" | tail -n 1 | sed -E 's/^\[[^]]+\] \[[A-Z]+\] \[[^]]+\] //'
}

is_container_path_absent() {
  local path="$1"
  local answer=""
  # shellcheck disable=SC2016 # $1은 컨테이너 안 sh가 받는 인자라 여기서 펼치면 안 됨 (경로를 명령 문자열에 넣지 않으려고 인자로 넘김)
  answer=$(container_exec sh -c 'if [ -e "$1" ] || [ -L "$1" ]; then echo PRESENT; else echo ABSENT; fi' sh "$path") || return 2
  [[ "$answer" == "ABSENT" ]] && return 0
  [[ "$answer" == "PRESENT" ]] && return 1
  return 2
}

# 출력을 먼저 다 받은 뒤 처리 (파이프 중간에서 끊으면 pipefail로 오판할 수 있어 head·grep -q 파이프 안 씀)
current_container_id() {
  local container_ids=""
  container_ids=$(docker compose ps -q "$SERVICE_NAME" 2>/dev/null) || return 1
  printf '%s\n' "${container_ids%%$'\n'*}"
}

# 컨테이너 시작 시각 (같은 ID로 재시작돼도 바뀜). ISO 형식 첫 줄만 받고, 아니면 실패
container_started_at() {
  local started_at=""
  started_at=$(docker inspect -f '{{.State.StartedAt}}' "$1" 2>/dev/null) || return 1
  started_at="${started_at%%$'\n'*}"
  [[ "$started_at" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2} ]] || return 1
  printf '%s\n' "$started_at"
}

is_service_running() {
  local running_services=""
  running_services=$(docker compose ps --status running --services 2>/dev/null) || return 1
  grep -qx -- "$SERVICE_NAME" <<<"$running_services"
}

# ---------- 1) 인자·실행 폴더 검증 ----------
# 인자 개수·빈 값 확인 (잠금 전, 아무것도 만들거나 지우지 않음). 맥 스크립트와 인자 순서가 어긋나면 여기서 멈춤
require_all_args() {
  local arg=""
  if [[ "$#" -ne "$ARG_COUNT" ]]; then
    fail "$EXIT_PRECHECK_FAILED" "$ARG_USAGE_TEXT"
  fi
  for arg in "$@"; do
    if [[ -z "$arg" ]]; then
      fail "$EXIT_PRECHECK_FAILED" "$ARG_USAGE_TEXT"
    fi
  done
}

# 실행 폴더 경로만 검증 (이 단계에서 실패하면 아무것도 지우지 않음)
validate_run_dir() {
  local run_dir_arg="$1"
  local csv_name="$2"
  local expected_sha256="$3"
  local project_dir="${SEED_PROJECT_DIR:-$HOME/project}"
  local run_dir_parent=""
  local run_dir_name=""

  if [[ -z "$run_dir_arg" || -z "$csv_name" || -z "$expected_sha256" ]]; then
    fail "$EXIT_PRECHECK_FAILED" "$ARG_USAGE_TEXT"
  fi

  PROJECT_DIR_REAL=$(cd "$project_dir" 2>/dev/null && pwd -P) \
    || fail "$EXIT_PRECHECK_FAILED" "프로젝트 폴더가 없어요: $project_dir"

  # 실행 폴더: 프로젝트 폴더 바로 아래, 이름 형식 일치, 심볼릭 링크 아님, 내 소유
  run_dir_name=$(basename -- "$run_dir_arg")
  run_dir_parent=$(cd "$(dirname -- "$run_dir_arg")" 2>/dev/null && pwd -P) \
    || fail "$EXIT_PRECHECK_FAILED" "실행 폴더 경로를 확인할 수 없어요: $run_dir_arg"
  if [[ "$run_dir_parent" != "$PROJECT_DIR_REAL" ]]; then
    fail "$EXIT_PRECHECK_FAILED" "실행 폴더는 $PROJECT_DIR_REAL 바로 아래여야 해요: $run_dir_arg"
  fi
  if [[ "$run_dir_name" != "$RUN_DIR_PREFIX"* ]]; then
    fail "$EXIT_PRECHECK_FAILED" "실행 폴더 이름 형식이 아니에요: $run_dir_name"
  fi
  RUN_ID="${run_dir_name#"$RUN_DIR_PREFIX"}"
  if [[ ! "$RUN_ID" =~ $RUN_ID_REGEX ]]; then
    fail "$EXIT_PRECHECK_FAILED" "실행 ID 형식이 아니에요 (YYYYMMDD_HHMMSS_영문소문자·숫자6): $RUN_ID"
  fi
  RUN_DIR="$PROJECT_DIR_REAL/$run_dir_name"
  if [[ -L "$RUN_DIR" || ! -d "$RUN_DIR" || ! -O "$RUN_DIR" ]]; then
    fail "$EXIT_PRECHECK_FAILED" "실행 폴더가 없거나 링크이거나 내 소유가 아니에요: $RUN_DIR"
  fi
  LOCK_DIR="$PROJECT_DIR_REAL/$LOCK_NAME"
  CONTAINER_RUN_DIR="/tmp/${RUN_DIR_PREFIX}${RUN_ID}"
  require_fresh_run_dir "잠금 전 확인"
}

# 이전 실행 흔적(status·로그·소유 표시)이 있으면 그 이름을 출력. 없으면 실패(반환 1) = 새 폴더
find_run_dir_trace() {
  local trace_name=""
  for trace_name in status dry_run.log apply.log "$RUN_DIR_CLAIM_NAME"; do
    if [[ -e "$RUN_DIR/$trace_name" || -L "$RUN_DIR/$trace_name" ]]; then
      printf '%s\n' "$trace_name"
      return 0
    fi
  done
  return 1
}

# 보존된 폴더(이전 실행의 조사용 로그)를 다시 쓰면 실패 정리 때 그 로그가 지워질 수 있어 새 폴더만 받음.
# 이 실패는 실행 폴더를 이번 실행 것으로 확정하기 전이라 폴더를 지우지 않음
require_fresh_run_dir() {
  local check_point="$1"
  local trace_name=""
  if trace_name=$(find_run_dir_trace); then
    print_info "이 폴더는 지우지 않아요 (진행 중인 다른 실행의 폴더일 수도 있음). 진행 중인 실행이 없고(status·docker compose top $SERVICE_NAME) 조사가 끝났을 때만 직접 지우고, 맥에서 seed_foods_remote.sh로 새로 실행하세요 (새 실행 폴더가 만들어짐)"
    fail "$EXIT_PRECHECK_FAILED" "보존된 실행 폴더는 다시 쓰지 않아요 ($check_point, 이전 실행 흔적 $trace_name 있음): $RUN_DIR"
  fi
}

# 잠금을 얻은 뒤 나머지 인자·파일 검증 (실패하면 이번 실행 폴더는 정리됨)
validate_inputs() {
  local csv_name="$1"
  local expected_sha256="$2"
  local file_path=""

  # CSV 파일명: 형식 + 실제 날짜 (파일 버전)
  if [[ ! "$csv_name" =~ $CSV_NAME_REGEX ]]; then
    fail "$EXIT_PRECHECK_FAILED" "CSV 파일명은 $CSV_NAME_FORMAT_TEXT 형식이어야 해요: $csv_name"
  fi
  if ! is_real_yyyymmdd "${BASH_REMATCH[2]}"; then
    fail "$EXIT_PRECHECK_FAILED" "CSV 파일명의 날짜가 달력에 없어요: $csv_name"
  fi
  CSV_NAME="$csv_name"

  if [[ ! "$expected_sha256" =~ $SHA256_REGEX ]]; then
    fail "$EXIT_PRECHECK_FAILED" "기대 SHA-256은 64자리 소문자 16진수여야 해요"
  fi

  # 실행 폴더 안 필수 파일: 일반 파일, 링크 아님
  for file_path in "$RUN_DIR/scripts/__init__.py" "$RUN_DIR/scripts/seed_foods.py" "$RUN_DIR/$CSV_NAME"; do
    if [[ -L "$file_path" || ! -f "$file_path" ]]; then
      fail "$EXIT_PRECHECK_FAILED" "실행 폴더에 필요한 파일이 없거나 링크예요: $file_path"
    fi
  done
  for file_path in "$RUN_DIR/dry_run.log" "$RUN_DIR/apply.log"; do
    if [[ -e "$file_path" || -L "$file_path" ]]; then
      fail "$EXIT_PRECHECK_FAILED" "이번 실행 로그 파일이 이미 있어요 (다른 실행과 섞임 방지): $file_path"
    fi
  done
}

# 맥이 넘긴 코드 정보 형식 검증 (잠금 후, 실패하면 이번 실행 폴더는 정리됨).
# 받은 값은 [[ =~ ]] 비교와 printf '%s' 표시에만 쓰고, 잘못된 값은 화면에 그대로 내보내지 않음
validate_code_info() {
  local expected_seed_sha256="$1"
  local commit="$2"
  local branch="$3"
  local in_develop="$4"
  if [[ ! "$expected_seed_sha256" =~ $SHA256_REGEX ]]; then
    fail "$EXIT_PRECHECK_FAILED" "seed_foods.py 기대 SHA-256은 64자리 소문자 16진수여야 해요"
  fi
  if [[ ! "$commit" =~ $COMMIT_REGEX ]]; then
    fail "$EXIT_PRECHECK_FAILED" "커밋 해시는 40자리 소문자 16진수여야 해요 (git rev-parse HEAD 전체 값)"
  fi
  if [[ ! "$branch" =~ $BRANCH_REGEX || "$branch" == *..* ]]; then
    fail "$EXIT_PRECHECK_FAILED" "브랜치 이름 형식이 아니에요 (영문·숫자로 시작, 영문·숫자·._/- 만, 100자 이하)"
  fi
  if [[ ! "$in_develop" =~ $IN_DEVELOP_REGEX ]]; then
    fail "$EXIT_PRECHECK_FAILED" "develop 포함 여부는 yes·no·unknown 중 하나여야 해요"
  fi
  EXPECTED_SEED_SCRIPT_SHA256="$expected_seed_sha256"
  SOURCE_COMMIT="$commit"
  SOURCE_BRANCH="$branch"
  SOURCE_IN_DEVELOP="$in_develop"
}

# ---------- 2) 터미널 확인 ----------
# stdin이 터미널이고 /dev/tty를 열 수 있어야 함 → `echo APPLY | bash ...` 같은 자동 승인 차단
require_interactive_terminal() {
  if [[ ! -t 0 ]] || ! (exec </dev/tty) 2>/dev/null; then
    fail "$EXIT_NOT_APPROVED" "터미널에서 직접 실행해야 해요 (비대화형 실행은 승인할 수 없어 저장하지 않음). 맥에서는 ssh -t로 부르세요"
  fi
}

# ---------- 3) 잠금 ----------
acquire_lock() {
  if ! mkdir "$LOCK_DIR" 2>/dev/null; then
    print_error "다른 음식 시드 실행이 잠금을 갖고 있어요: $LOCK_DIR"
    if [[ -f "$LOCK_DIR/$LOCK_OWNER_FILE" ]]; then
      print_info "--- 잠금 정보 ---"
      cat -- "$LOCK_DIR/$LOCK_OWNER_FILE" 2>/dev/null || true
    else
      # 이전 실행이 정리 중 owner만 지우고 잠금 폴더 삭제에 실패했거나, 다른 실행이 잠금을 막 만드는 중일 수 있음
      print_info "잠금 폴더에 owner 파일이 없어요 (이전 실행이 정리 중 owner만 지우고 멈췄거나, 다른 실행이 잠금을 막 만드는 중일 수 있음)"
      print_info "잠시 뒤 다시 확인하고, 진행 중인 실행이 없을 때만(status 파일·docker compose top ${SERVICE_NAME}에 scripts.seed_foods 없음) 빈 폴더를 지우세요: rmdir -- \"$LOCK_DIR\""
    fi
    print_info "진행 중인 실행이 없다고 확인되면(status 파일·docker compose top $SERVICE_NAME) 직접 지우세요: rm -rf -- \"$LOCK_DIR\""
    print_info "이번 실행 폴더는 진행 중인 다른 실행 것일 수 있어 지우지 않아요. 내 실행 폴더가 맞으면 직접 지우세요: rm -rf -- \"$RUN_DIR\""
    fail "$EXIT_PRECHECK_FAILED" "잠금 때문에 중단 (잠금·실행 폴더는 지우지 않음)"
  fi
  IS_LOCK_OWNED=1
  {
    printf 'run_id=%s\n' "$RUN_ID"
    printf 'pid=%s\n' "$$"
    printf 'host=%s\n' "$(hostname)"
    printf 'started=%s\n' "$(date '+%Y-%m-%d %H:%M:%S')"
    printf 'run_dir=%s\n' "$RUN_DIR"
  } >"$LOCK_DIR/$LOCK_OWNER_FILE" || fail "$EXIT_PRECHECK_FAILED" "잠금 정보 기록 실패: $LOCK_DIR"
  claim_run_dir
}

# 잠금 전 확인과 잠금 사이에 다른 실행이 폴더를 썼을 수 있어 다시 확인한 뒤 .claimed로 소유 확정.
# 확정 실패면 IS_RUN_DIR_OWNED가 0이라 정리 때 실행 폴더는 건드리지 않고 내 잠금만 풂
claim_run_dir() {
  require_fresh_run_dir "잠금 후 재확인"
  if ! create_run_dir_claim; then
    fail "$EXIT_PRECHECK_FAILED" "보존된 실행 폴더는 다시 쓰지 않아요 (잠금 후 재확인, 다른 실행이 먼저 $RUN_DIR_CLAIM_NAME 생성): $RUN_DIR"
  fi
  IS_RUN_DIR_OWNED=1
}

# noclobber(set -C): 파일이 이미 있으면 만들지 않고 실패 → 한 실행만 소유 표시를 만들 수 있음
create_run_dir_claim() {
  (
    set -C
    printf 'run_id=%s\npid=%s\nclaimed=%s\n' "$RUN_ID" "$$" "$(date '+%Y-%m-%d %H:%M:%S')" >"$RUN_DIR/$RUN_DIR_CLAIM_NAME"
  ) 2>/dev/null
}

is_lock_mine() {
  [[ "$IS_LOCK_OWNED" -eq 1 ]] && [[ -f "$LOCK_DIR/$LOCK_OWNER_FILE" ]] \
    && grep -qx "run_id=$RUN_ID" "$LOCK_DIR/$LOCK_OWNER_FILE" 2>/dev/null
}

# ---------- 4) EC2 사본 해시 ----------
verify_host_csv_hash() {
  local expected_sha256="$1"
  local actual_sha256=""
  actual_sha256=$(sha256_of_host_file "$RUN_DIR/$CSV_NAME") \
    || fail "$EXIT_PRECHECK_FAILED" "EC2 사본 해시 계산 실패"
  if [[ "$actual_sha256" != "$expected_sha256" ]]; then
    fail "$EXIT_PRECHECK_FAILED" "EC2 사본 SHA-256이 맥과 달라요 (기대 $expected_sha256, 실제 $actual_sha256)"
  fi
  print_ok "EC2 사본 SHA-256 일치"
}

# EC2 사본 seed_foods.py가 맥에서 보낸 파일과 같은지 (docker를 부르기 전에 비교). __init__.py는 컨테이너 사본 비교용 해시만 계산
verify_host_code_files() {
  HOST_SEED_SCRIPT_SHA256=$(sha256_of_host_file "$RUN_DIR/scripts/seed_foods.py") \
    || fail "$EXIT_PRECHECK_FAILED" "seed_foods.py 해시 계산 실패"
  if [[ "$HOST_SEED_SCRIPT_SHA256" != "$EXPECTED_SEED_SCRIPT_SHA256" ]]; then
    fail "$EXIT_PRECHECK_FAILED" "EC2 사본 seed_foods.py SHA-256이 맥과 달라요 (기대 $EXPECTED_SEED_SCRIPT_SHA256, 실제 $HOST_SEED_SCRIPT_SHA256) → 저장하지 않음"
  fi
  print_ok "EC2 seed_foods.py SHA-256 일치 (맥과 같음)"
  HOST_INIT_SHA256=$(sha256_of_host_file "$RUN_DIR/scripts/__init__.py") \
    || fail "$EXIT_PRECHECK_FAILED" "__init__.py 해시 계산 실패"
}

# ---------- 5) 컨테이너 확인 ----------
check_container() {
  local absent_status=0
  if ! is_service_running; then
    fail "$EXIT_PRECHECK_FAILED" "$SERVICE_NAME 컨테이너가 실행 중이 아니에요 (${PROJECT_DIR_REAL}에서 docker compose ps 확인)"
  fi
  CONTAINER_ID=$(current_container_id) || CONTAINER_ID=""
  if [[ -z "$CONTAINER_ID" ]]; then
    fail "$EXIT_PRECHECK_FAILED" "$SERVICE_NAME 컨테이너 ID를 확인할 수 없어요"
  fi
  CONTAINER_STARTED_AT=$(container_started_at "$CONTAINER_ID") \
    || fail "$EXIT_PRECHECK_FAILED" "$SERVICE_NAME 컨테이너 시작 시각을 확인할 수 없어요"
  # /app/scripts가 있으면 python -m scripts.seed_foods가 그쪽을 먼저 잡음 + 다른 시드 진행 중일 수 있음 → 중단, 지우지 않음
  is_container_path_absent "/app/scripts" || absent_status=$?
  if [[ "$absent_status" -eq 1 ]]; then
    fail "$EXIT_PRECHECK_FAILED" "컨테이너에 /app/scripts가 있어요 (다른 시드 진행 중이거나 남은 파일). 담당자 확인 전에는 지우지 않아요"
  elif [[ "$absent_status" -ne 0 ]]; then
    fail "$EXIT_PRECHECK_FAILED" "컨테이너의 /app/scripts 여부를 확인할 수 없어요"
  fi
  # 이번 실행 폴더(/tmp/seed_foods_run_<ID>)는 미리 확인하지 않고 copy_into_container의 mkdir(-p 없음) 결과로만 판단
}

# ---------- 6~7) 컨테이너에 복사·해시 비교 ----------
copy_into_container() {
  # mkdir(-p 없음)은 이미 있으면 실패 → 성공했을 때만 이번 실행이 만든 폴더로 표시(정리 대상).
  # 실패(이미 있음·Docker 오류로 생성 여부 불명)면 표시하지 않아 그 폴더는 절대 지우지 않음
  container_exec mkdir -- "$CONTAINER_RUN_DIR" \
    || fail "$EXIT_PRECHECK_FAILED" "컨테이너 실행 폴더 생성 실패 (이미 있거나 Docker 오류, 이 폴더는 지우지 않음): $CONTAINER_RUN_DIR"
  IS_CONTAINER_DIR_CREATED=1
  container_exec mkdir -- "$CONTAINER_RUN_DIR/scripts" || fail "$EXIT_PRECHECK_FAILED" "컨테이너 scripts 폴더 생성 실패"
  docker compose cp "$RUN_DIR/scripts/__init__.py" "$SERVICE_NAME:$CONTAINER_RUN_DIR/scripts/__init__.py" \
    || fail "$EXIT_PRECHECK_FAILED" "컨테이너로 __init__.py 복사 실패"
  docker compose cp "$RUN_DIR/scripts/seed_foods.py" "$SERVICE_NAME:$CONTAINER_RUN_DIR/scripts/seed_foods.py" \
    || fail "$EXIT_PRECHECK_FAILED" "컨테이너로 seed_foods.py 복사 실패"
  docker compose cp "$RUN_DIR/$CSV_NAME" "$SERVICE_NAME:$CONTAINER_RUN_DIR/$CSV_NAME" \
    || fail "$EXIT_PRECHECK_FAILED" "컨테이너로 CSV 복사 실패"
}

# 컨테이너 사본 3개(CSV·seed_foods.py·__init__.py)가 기대값과 같은지. 다르면 즉시 중단
verify_container_files() {
  local label="$1"
  local actual=""
  actual=$(sha256_of_container_file "$CONTAINER_RUN_DIR/$CSV_NAME") || fail "$EXIT_PRECHECK_FAILED" "$label: 컨테이너 CSV 해시 계산 실패"
  [[ "$actual" == "$EXPECTED_CSV_SHA256" ]] \
    || fail "$EXIT_PRECHECK_FAILED" "$label: 컨테이너 CSV SHA-256이 달라요 (기대 $EXPECTED_CSV_SHA256, 실제 $actual)"
  actual=$(sha256_of_container_file "$CONTAINER_RUN_DIR/scripts/seed_foods.py") || fail "$EXIT_PRECHECK_FAILED" "$label: 컨테이너 seed_foods.py 해시 계산 실패"
  [[ "$actual" == "$HOST_SEED_SCRIPT_SHA256" ]] \
    || fail "$EXIT_PRECHECK_FAILED" "$label: 컨테이너 seed_foods.py가 EC2 사본과 달라요"
  actual=$(sha256_of_container_file "$CONTAINER_RUN_DIR/scripts/__init__.py") || fail "$EXIT_PRECHECK_FAILED" "$label: 컨테이너 __init__.py 해시 계산 실패"
  [[ "$actual" == "$HOST_INIT_SHA256" ]] \
    || fail "$EXIT_PRECHECK_FAILED" "$label: 컨테이너 __init__.py가 EC2 사본과 달라요"
  print_ok "$label: 컨테이너 사본 SHA-256 일치 (CSV·seed_foods.py·__init__.py)"
}

# ---------- 시드 실행 (dry-run·실제 저장 공통) ----------
# 출력(stdout+stderr)을 화면과 로그 파일에 함께 남기고, Python 종료 코드와 로그 기록(tee) 결과를 따로 받음
PYTHON_STATUS=""
TEE_STATUS=""
# 컨테이너 안 Python이 스스로 끝났다는 근거: 온전한 로그에 종료 코드와 맞는 Python 마지막 표지가 정확히 한 종류·한 줄.
# docker compose exec는 Docker CLI·통신 오류도 1·125·126·127 같은 128 미만 코드로 돌려줘 종료 코드만으로는 구분할 수 없음
#   - 종료 0 + 성공 줄(dry-run: 통과 줄, 저장: 커밋 표지) 1줄 + 중단 표지 0줄
#   - 종료 1~127 + 중단 표지 1줄 + 성공 줄 0줄 (seed_foods.py가 CSV 오류·DB 충돌을 기록한 뒤 SystemExit(1))
# 그 밖(tee 실패·로그를 못 읽음·표지 없음·중복·상충·128 이상)은 근거 없음 → 정리 보류
# (DB 저장 결과 판정은 judge_apply_result가 따로 함. 여기서는 프로세스 종료 여부만 봄)
has_python_exit_evidence() {
  local log_file="$1"
  local python_status="$2"
  local tee_status="$3"
  local success_regex="$4"
  local success_count=""
  local aborted_count=""
  if [[ "$tee_status" != "0" ]]; then
    return 1
  fi
  if [[ ! "$python_status" =~ ^[0-9]+$ || "$python_status" -ge 128 ]]; then
    return 1
  fi
  success_count=$(count_matching_lines "$success_regex" "$log_file") || return 1
  aborted_count=$(count_matching_lines "$ABORTED_MARKER_REGEX" "$log_file") || return 1
  if [[ "$python_status" -eq 0 ]]; then
    [[ "$success_count" == "1" && "$aborted_count" == "0" ]]
  else
    [[ "$success_count" == "0" && "$aborted_count" == "1" ]]
  fi
}

run_seed_logged() {
  local log_file="$1"
  shift
  local success_regex="$COMMITTED_MARKER_REGEX"
  if [[ " $* " == *" --dry-run "* ]]; then
    success_regex="$DRY_RUN_OK_LINE_REGEX"
  fi
  local pipe_statuses=()
  PYTHON_STATUS=""
  TEE_STATUS=""
  set +e
  IS_PYTHON_RUNNING=1
  docker compose exec -T -e "PYTHONPATH=$CONTAINER_RUN_DIR" "$SERVICE_NAME" \
    uv run --no-sync python -m scripts.seed_foods "$CONTAINER_RUN_DIR/$CSV_NAME" --allow-prod "$@" </dev/null 2>&1 \
    | tee -- "$log_file"
  pipe_statuses=("${PIPESTATUS[@]}")
  set -e
  PYTHON_STATUS="${pipe_statuses[0]}"
  TEE_STATUS="${pipe_statuses[1]}"
  # 이 스크립트가 받은 신호로 끊겼으면 trap이 먼저 실행돼 여기 오지 않음.
  # 종료 근거가 있을 때만 컨테이너 안 Python이 끝났다고 봄. 없으면 계속 돌 수 있어 1로 둠 → 정리 보류(파일·잠금 보존)
  if has_python_exit_evidence "$log_file" "$PYTHON_STATUS" "$TEE_STATUS" "$success_regex"; then
    IS_PYTHON_RUNNING=0
  else
    print_warn "컨테이너 안 Python이 끝났다는 근거(온전한 로그에 종료 코드 ${PYTHON_STATUS:-없음}와 맞는 마지막 표지 한 줄)가 없어 종료를 확인할 수 없어요"
  fi
}

# ---------- 8) dry-run ----------
DRY_RUN_TARGET_DB=""
DRY_RUN_DATA_DATE=""
DRY_RUN_DATA_DATE_MIXED=""
run_dry_run() {
  local dry_run_log="$RUN_DIR/dry_run.log"
  local ok_count=""
  write_status "DRY_RUN"
  print_step "8) dry-run (CSV 검증·DB 충돌 확인, 저장하지 않음)"
  run_seed_logged "$dry_run_log" --dry-run
  if [[ "$PYTHON_STATUS" != "0" ]]; then
    DB_RESULT_TEXT="저장 안 함 (dry-run 실패: CSV 오류 또는 DB 충돌, 위 로그 확인)"
    fail "$EXIT_DRY_RUN_FAILED" "dry-run 실패 (Python 종료 코드 $PYTHON_STATUS) → APPLY 단계로 가지 않음"
  fi
  if [[ "$TEE_STATUS" != "0" ]] || [[ ! -s "$dry_run_log" ]]; then
    fail "$EXIT_DRY_RUN_FAILED" "dry-run 로그 기록 실패 (tee 종료 코드 $TEE_STATUS) → 요약을 믿을 수 없어 중단"
  fi
  if [[ "$IS_PYTHON_RUNNING" -eq 1 ]]; then
    fail "$EXIT_DRY_RUN_FAILED" "dry-run 로그의 표지가 중복·상충해 결과를 믿을 수 없어요 → 중단"
  fi
  ok_count=$(count_matching_lines "$DRY_RUN_OK_LINE_REGEX" "$dry_run_log") || ok_count=""
  if [[ "$ok_count" != "1" ]]; then
    fail "$EXIT_DRY_RUN_FAILED" "dry-run 통과 문구를 확인할 수 없어요 → 중단"
  fi
  DRY_RUN_TARGET_DB=$(last_matching_message "$TARGET_DB_LINE_REGEX" "$dry_run_log") || DRY_RUN_TARGET_DB=""
  DRY_RUN_DATA_DATE=$(last_matching_message "$DATA_DATE_LINE_REGEX" "$dry_run_log") || DRY_RUN_DATA_DATE=""
  DRY_RUN_DATA_DATE_MIXED=$(last_matching_message "$DATA_DATE_MIXED_LINE_REGEX" "$dry_run_log") || DRY_RUN_DATA_DATE_MIXED=""
  if [[ -z "$DRY_RUN_TARGET_DB" || -z "$DRY_RUN_DATA_DATE" ]]; then
    fail "$EXIT_DRY_RUN_FAILED" "dry-run 로그에서 대상 DB나 data_date 줄을 찾지 못했어요 → 중단"
  fi
}

# ---------- 9~10) 요약·승인 ----------
# 실행 대상(프로젝트 폴더·compose 설정·Docker 데몬)을 바꿀 수 있는 환경변수. 설정돼 있으면 요약에 경고만 하고 막지는 않음.
# 이 이름들만 보고 그 밖의 환경변수는 출력하지 않음 (env·printenv로 전체를 찍지 않음)
readonly OVERRIDE_ENV_NAMES="SEED_PROJECT_DIR COMPOSE_FILE COMPOSE_PROJECT_NAME DOCKER_HOST DOCKER_CONTEXT"

# 화면 표시용 값: 제어 문자(줄바꿈·ESC 등)는 ?로 바꾸고, URL 사용자 정보(사용자:비밀번호@)는 ***@로 가림.
# 비밀번호에 /·@가 섞여도 남지 않게 마지막 @까지 가림 (scheme 없는 사용자:비밀번호@호스트도 가림)
mask_env_value() {
  printable_text "$1" \
    | LC_ALL=C sed -E -e 's#([A-Za-z][A-Za-z0-9+.-]*://)[^[:space:]]*@#\1***@#g' -e 's#^[^/[:space:]]*@#***@#'
}

print_env_override_warnings() {
  local name=""
  local value=""
  for name in $OVERRIDE_ENV_NAMES; do
    if [[ -n "${!name+set}" ]]; then
      value=$(mask_env_value "${!name}")
      print_warn "환경변수 ${name}=${value:-(빈 값)} 가 설정돼 있어요 → 프로젝트 폴더·compose·Docker 연결 대상이 바뀔 수 있어요. 위 대상이 맞는지 확인하세요"
    fi
  done
}

# 맥이 넘긴 코드 정보 표시. develop 포함 여부는 맥의 마지막 fetch 기준 참고값이라 표시만 하고 막지 않음
print_code_info() {
  print_info "코드 커밋      : $SOURCE_COMMIT (브랜치 $SOURCE_BRANCH)"
  print_info "seed_foods.py   : SHA-256 $EXPECTED_SEED_SCRIPT_SHA256 (맥·EC2 일치)"
  case "$SOURCE_IN_DEVELOP" in
    yes) print_info "develop 포함   : origin/develop에 포함됨 (맥의 마지막 fetch 기준)" ;;
    no) print_warn "origin/develop에 포함되지 않은 커밋이에요 (맥의 마지막 fetch 기준) → 리뷰·머지된 코드인지 확인하세요" ;;
    *) print_warn "origin/develop 포함 여부를 확인하지 못했어요 → 리뷰·머지된 코드인지 확인하세요" ;;
  esac
  print_info "※ 커밋·해시는 표시만 해요. 포함됨 표시나 깨끗한 작업 트리만으로 develop에 머지된 코드라고 단정하지 마세요 (PR·커밋을 직접 확인)"
}

show_summary() {
  local file_date=""
  local file_version=""
  if [[ "$CSV_NAME" =~ $CSV_NAME_REGEX ]]; then
    file_date="${BASH_REMATCH[2]}"
    file_version="${file_date:0:4}-${file_date:4:2}-${file_date:6:2}"
  fi
  print_info ""
  print_step "========== 저장 전 확인 =========="
  print_info "EC2 호스트      : $(hostname)"
  print_info "프로젝트 폴더   : $PROJECT_DIR_REAL"
  print_info "컨테이너        : $SERVICE_NAME (${CONTAINER_ID:0:12})"
  print_info "대상 DB         : $DRY_RUN_TARGET_DB"
  print_info "CSV 파일        : $CSV_NAME"
  print_info "파일 버전(파일명): $file_version"
  print_info "실제 기준일     : $DRY_RUN_DATA_DATE"
  print_info "CSV SHA-256     : $EXPECTED_CSV_SHA256"
  print_code_info
  print_env_override_warnings
  if [[ -n "$DRY_RUN_DATA_DATE_MIXED" ]]; then
    print_warn "$DRY_RUN_DATA_DATE_MIXED"
    print_warn "행마다 data_date가 달라요. 의도한 CSV인지 확인한 뒤에만 APPLY를 입력하세요"
  fi
  print_info "※ 파일 버전과 실제 기준일은 다를 수 있어요 (실제 기준일은 CSV 안 data_date)"
  print_step "=================================="
}

restore_tty_state() {
  if [[ -n "$TTY_SAVED_STATE" ]]; then
    stty "$TTY_SAVED_STATE" </dev/tty 2>/dev/null || return 1
    TTY_SAVED_STATE=""
  fi
}

# 질문 전에 터미널에 쌓인 입력(dry-run 중 미리 친 APPLY⏎, 줄바꿈 없는 APP 등)을 읽어 버림.
# 잠깐 비정규 모드(min 0 time 0: 기다리지 않고 있는 만큼만 읽음)로 바꿨다가 원래 설정으로 되돌림. bash 3.2에서도 동작
discard_pending_tty_input() {
  local saved_state=""
  local chunk_bytes=""
  local round=0
  DISCARDED_INPUT_BYTES=0
  saved_state=$(stty -g </dev/tty 2>/dev/null) || return 1
  [[ -n "$saved_state" ]] || return 1
  TTY_SAVED_STATE="$saved_state"
  if ! stty -icanon min 0 time 0 </dev/tty 2>/dev/null; then
    restore_tty_state
    return 1
  fi
  while true; do
    chunk_bytes=$(dd bs=4096 count=1 </dev/tty 2>/dev/null | wc -c) || chunk_bytes=""
    chunk_bytes="${chunk_bytes//[[:space:]]/}"
    # 읽기 실패이거나 끝없이 들어오면(400KB 넘게) 비웠다고 볼 수 없음
    if [[ ! "$chunk_bytes" =~ ^[0-9]+$ || "$round" -ge 100 ]]; then
      restore_tty_state
      return 1
    fi
    [[ "$chunk_bytes" -gt 0 ]] || break
    DISCARDED_INPUT_BYTES=$((DISCARDED_INPUT_BYTES + chunk_bytes))
    round=$((round + 1))
  done
  restore_tty_state
}

ask_approval() {
  local answer=""
  write_status "AWAITING_APPLY"
  # M1: 질문을 보여 준 뒤 직접 친 입력만 승인으로 받음
  discard_pending_tty_input \
    || fail "$EXIT_NOT_APPROVED" "터미널 입력 버퍼를 비울 수 없어 저장하지 않음 (미리 친 입력이 승인으로 쓰일 수 있음)"
  if [[ "$DISCARDED_INPUT_BYTES" -gt 0 ]]; then
    print_warn "질문 전에 입력된 내용은 승인으로 쓰지 않고 버렸어요. 아래 질문을 본 뒤 다시 입력하세요"
  fi
  printf '%s' "대상 DB·기준일·해시가 맞으면 ${APPROVAL_WORD}를 입력하세요 (다른 입력은 저장하지 않고 종료): " 2>/dev/null >/dev/tty \
    || fail "$EXIT_NOT_APPROVED" "터미널에 질문을 표시할 수 없어 저장하지 않음"
  if ! IFS= read -r answer </dev/tty; then
    answer=""
  fi
  if [[ "$answer" != "$APPROVAL_WORD" ]]; then
    DB_RESULT_TEXT="저장 안 함 (승인하지 않음)"
    fail "$EXIT_NOT_APPROVED" "${APPROVAL_WORD}가 아니라서 저장하지 않고 끝냄"
  fi
}

# ---------- 11) 저장 직전 재확인 ----------
recheck_before_apply() {
  local absent_status=0
  write_status "APPLY_RECHECK"
  print_step "11) 저장 직전 재확인 (같은 컨테이너·같은 파일)"
  local current_id=""
  local current_started_at=""
  current_id=$(current_container_id) || current_id=""
  if [[ -n "$current_id" ]]; then
    current_started_at=$(container_started_at "$current_id") || current_started_at=""
  fi
  # ID가 같아도 시작 시각이 다르면 재시작된 것 (컨테이너 /tmp의 사본·상태를 믿을 수 없음)
  if [[ -z "$current_id" || "$current_id" != "$CONTAINER_ID" \
    || -z "$current_started_at" || "$current_started_at" != "$CONTAINER_STARTED_AT" ]]; then
    fail "$EXIT_PRECHECK_FAILED" "dry-run 뒤 $SERVICE_NAME 컨테이너가 바뀌었거나 확인할 수 없어요 (재시작·재생성·재배포) → 저장하지 않음"
  fi
  is_container_path_absent "/app/scripts" || absent_status=$?
  if [[ "$absent_status" -ne 0 ]]; then
    fail "$EXIT_PRECHECK_FAILED" "dry-run 뒤 컨테이너에 /app/scripts가 생겼거나 확인할 수 없어요 → 저장하지 않음"
  fi
  verify_container_files "저장 직전"
}

# ---------- 12~13) 실제 저장·결과 판정 ----------
judge_apply_result() {
  local apply_log="$1"
  local committed_count=""
  local aborted_count=""
  local apply_target_db=""
  local is_log_reliable=1

  if [[ "$TEE_STATUS" != "0" || ! -f "$apply_log" || ! -r "$apply_log" || ! -s "$apply_log" ]]; then
    is_log_reliable=0
  fi
  if [[ "$is_log_reliable" -eq 1 ]]; then
    committed_count=$(count_matching_lines "$COMMITTED_MARKER_REGEX" "$apply_log") || is_log_reliable=0
    aborted_count=$(count_matching_lines "$ABORTED_MARKER_REGEX" "$apply_log") || is_log_reliable=0
    apply_target_db=$(last_matching_message "$TARGET_DB_LINE_REGEX" "$apply_log") || apply_target_db=""
  fi
  # 저장한 대상이 dry-run에서 확인한 대상과 같아야 함 (다르거나 없으면 믿을 수 없음)
  if [[ "$is_log_reliable" -eq 1 && "$apply_target_db" != "$DRY_RUN_TARGET_DB" ]]; then
    is_log_reliable=0
  fi

  print_info ""
  print_step "판정 근거: Python 종료 코드=${PYTHON_STATUS:-없음}, 로그 기록(tee)=${TEE_STATUS:-없음}, 커밋 표지=${committed_count:-?}줄, 중단 표지=${aborted_count:-?}줄"
  print_info "실제 저장 로그: $apply_log"

  if [[ "$is_log_reliable" -ne 1 ]]; then
    DB_RESULT_TEXT="저장 결과 불명 (apply.log를 믿을 수 없음: 기록 실패·빈 파일·대상 DB 불일치)"
    FINAL_CODE="$EXIT_SAVE_UNKNOWN"
  elif [[ "$committed_count" == "1" && "$aborted_count" == "0" && "$PYTHON_STATUS" == "0" ]]; then
    DB_RESULT_TEXT="저장 성공 (트랜잭션 커밋 확인)"
    FINAL_CODE="$EXIT_OK"
  elif [[ "$committed_count" == "1" && "$aborted_count" == "0" ]]; then
    DB_RESULT_TEXT="저장 성공 (커밋 확인) — 이후 단계(추가 조회·연결 종료)에서 오류, 위 로그 확인"
    FINAL_CODE="$EXIT_SAVED_FOLLOWUP_ERROR"
  elif [[ "$committed_count" == "0" && "$aborted_count" == "1" && "$PYTHON_STATUS" != "0" ]]; then
    DB_RESULT_TEXT="저장 실패 확정 — 쓰기 전 검증·DB 충돌로 중단 (DB에 쓰지 않음)"
    FINAL_CODE="$EXIT_SAVE_FAILED"
  else
    # 표지 누락·중복·모순(둘 다 있음, 중단 표지+종료 코드 0, 표지 없음 등) → 한쪽을 고르지 않음
    DB_RESULT_TEXT="저장 결과 불명 (표지 누락·중복·모순)"
    FINAL_CODE="$EXIT_SAVE_UNKNOWN"
  fi
}

run_apply() {
  local apply_log="$RUN_DIR/apply.log"
  write_status "APPLYING"
  print_step "12) 실제 저장 (seed_foods.py가 CSV 검증·DB 충돌 확인을 트랜잭션 안에서 다시 함)"
  run_seed_logged "$apply_log"
  write_status "JUDGING"
  judge_apply_result "$apply_log"
  # 결과 불명·후속 오류는 조사용으로 실행 폴더(로그·status) 보존
  if [[ "$FINAL_CODE" == "$EXIT_SAVE_UNKNOWN" || "$FINAL_CODE" == "$EXIT_SAVED_FOLLOWUP_ERROR" ]]; then
    IS_RUN_DIR_KEPT=1
  fi
}

# ---------- 정리 ----------
# bash 3.2(macOS 리허설)는 $( ) 안 heredoc을 잘못 해석하므로 heredoc은 별도 함수로 출력
manual_cleanup_guide_text() {
  cat <<EOF
--- 수동 정리 방법 (진행 중인 작업이 없을 때만) ---
cd "$PROJECT_DIR_REAL"
docker compose top $SERVICE_NAME          # scripts.seed_foods 프로세스가 없는지 먼저 확인
docker compose exec -T $SERVICE_NAME rm -rf -- "$CONTAINER_RUN_DIR"
rm -rf -- "$RUN_DIR"
cat "$LOCK_DIR/$LOCK_OWNER_FILE"          # run_id=$RUN_ID 인지 확인한 뒤
rm -rf -- "$LOCK_DIR"
EOF
}

print_manual_cleanup_guide() {
  local guide=""
  guide=$(manual_cleanup_guide_text)
  print_info "$guide"
  append_status_note "$guide"
}

cleanup() {
  local has_failure=0
  local is_lock_released=0
  # 컨테이너 안 Python이 아직 돌 수 있으면(연결 끊김·중단) 아무것도 지우지 않고 잠금도 유지
  if [[ "$IS_PYTHON_RUNNING" -eq 1 ]]; then
    CLEANUP_RESULT_TEXT="보류 (컨테이너 작업이 아직 진행 중일 수 있어 파일·잠금을 지우지 않음)"
    print_warn "컨테이너 안 Python 종료를 확인하지 못해 정리를 보류해요. 상태 파일: $RUN_DIR/status"
    print_manual_cleanup_guide
    return 0
  fi

  if [[ "$IS_CONTAINER_DIR_CREATED" -eq 1 ]]; then
    if [[ "$CONTAINER_RUN_DIR" =~ $CONTAINER_RUN_DIR_REGEX ]] && container_exec rm -rf -- "$CONTAINER_RUN_DIR"; then
      IS_CONTAINER_DIR_CREATED=0
    else
      has_failure=1
      print_warn "정리 실패: 컨테이너 $CONTAINER_RUN_DIR → 직접 지우세요: docker compose exec -T $SERVICE_NAME rm -rf -- \"$CONTAINER_RUN_DIR\""
    fi
  fi

  if [[ "$IS_RUN_DIR_OWNED" -eq 1 ]]; then
    if [[ "$IS_TERMINAL_LOST" -eq 1 || "$IS_RUN_DIR_KEPT" -eq 1 ]]; then
      print_warn "실행 폴더를 조사용으로 남겨요 (status·dry_run.log·apply.log): $RUN_DIR → 확인 후 직접 지우세요: rm -rf -- \"$RUN_DIR\""
    elif ! rm -rf -- "$RUN_DIR"; then
      has_failure=1
      print_warn "정리 실패: 실행 폴더 $RUN_DIR → 직접 지우세요: rm -rf -- \"$RUN_DIR\""
    fi
  fi

  if [[ "$IS_LOCK_OWNED" -eq 1 ]]; then
    if is_lock_mine && rm -f -- "$LOCK_DIR/$LOCK_OWNER_FILE" && rmdir -- "$LOCK_DIR"; then
      IS_LOCK_OWNED=0
      is_lock_released=1
    else
      has_failure=1
      if [[ -d "$LOCK_DIR" && ! -e "$LOCK_DIR/$LOCK_OWNER_FILE" ]]; then
        # owner는 이번 실행이 지웠고 잠금 폴더 삭제(rmdir)만 실패 → run_id로 확인할 owner 파일이 없어요
        print_warn "정리 실패: 잠금 $LOCK_DIR — owner 파일이 없어요 (이번 실행 run_id=${RUN_ID}가 owner를 지운 뒤 폴더 삭제만 실패). docker compose top ${SERVICE_NAME}에 scripts.seed_foods가 없는지 먼저 확인한 뒤 빈 폴더를 지우세요: rmdir -- \"$LOCK_DIR\""
      else
        print_warn "정리 실패: 잠금 $LOCK_DIR (내 잠금이 아니거나 삭제 실패) → run_id=$RUN_ID 인지 확인 후 직접 지우세요: rm -rf -- \"$LOCK_DIR\""
      fi
    fi
  fi

  if [[ "$has_failure" -eq 1 ]]; then
    CLEANUP_RESULT_TEXT="일부 실패 (위 [경고]의 수동 명령으로 정리)"
  elif [[ "$IS_RUN_DIR_OWNED" -ne 1 && "$is_lock_released" -eq 1 ]]; then
    CLEANUP_RESULT_TEXT="내 잠금만 해제, 실행 폴더는 건드리지 않음 (이번 실행 것으로 확정되지 않음)"
  elif [[ "$IS_RUN_DIR_OWNED" -ne 1 ]]; then
    CLEANUP_RESULT_TEXT="지운 것 없음 (잠금을 얻기 전에 멈춰 이번 실행 것으로 확정된 파일이 없음)"
  elif [[ "$IS_TERMINAL_LOST" -eq 1 || "$IS_RUN_DIR_KEPT" -eq 1 ]]; then
    CLEANUP_RESULT_TEXT="컨테이너 폴더·잠금 정리 완료, 실행 폴더는 조사용으로 보존"
  else
    CLEANUP_RESULT_TEXT="완료 (이번 실행의 컨테이너 폴더·실행 폴더·잠금 삭제)"
  fi
  return "$has_failure"
}

unknown_result_guide_text() {
  cat <<EOF
--- 저장 결과 불명: 바로 다시 실행하지 마세요 ---
저장됐는지, 안 됐는지, 아직 진행 중인지 모르는 상태예요. 아래 1)~3)을 모두 확인한 뒤에 다시 실행할지 정하세요.
1) 이번 실행 기록 확인 (조사용으로 남겨 둠): $RUN_DIR/status, $RUN_DIR/apply.log
   - apply.log에 "foods 트랜잭션 커밋 완료" 줄이 있으면 저장됐을 가능성이 높아요 (확정은 3)에서)
2) 컨테이너 안 시드 프로세스가 끝났는지 확인: cd "$PROJECT_DIR_REAL" && docker compose top $SERVICE_NAME
   - scripts.seed_foods 프로세스가 남아 있으면 끝날 때까지 기다리고, 그동안 잠금·폴더를 지우지 마세요
3) 실제 DB 저장 결과 확인: 팀 DB 담당자와 foods 테이블을 읽기 전용으로 조회해 CSV의 음식(mfds_code)·영양성분 값과 비교
* dry-run은 CSV 검증과 DB 충돌 확인만 해요. dry-run이 통과해도 이전 실행이 저장됐는지는 알 수 없어요 (저장 여부 판단에 쓰지 마세요).
4) 1)~3)을 확인해 저장되지 않은 것으로 판단될 때만, 팀과 일정을 맞춰 맥에서 seed_foods_remote.sh로 새로 실행 (새 실행 폴더가 만들어짐)
   - 보존된 이 폴더로 서버 스크립트를 다시 부르지 마세요 (새 폴더가 아니면 시작하지 않음)
   - mfds_code 기준 등록·갱신이라 다시 실행해도 중복 행은 생기지 않아요
EOF
}

print_unknown_result_guide() {
  local guide=""
  guide=$(unknown_result_guide_text)
  print_info "$guide"
  append_status_note "$guide"
}

# ---------- 신호·종료 ----------
on_signal() {
  local signal_name="$1"
  local interrupted_stage="$STAGE"
  if [[ "$signal_name" == "HUP" ]]; then
    IS_TERMINAL_LOST=1
  fi
  write_status "INTERRUPTED_DURING_${interrupted_stage}_BY_${signal_name}"
  # 실제 저장 단계(APPLYING·JUDGING): Python 실행 여부·중단 직전 판정과 상관없이 저장 결과 불명, 실행 폴더 보존.
  # (Python 시작 직전·끝난 직후·판정 도중 어디서 끊겼는지 구분할 수 없고, 저장됐을 수 있음)
  # 잠금·컨테이너 폴더는 cleanup이 IS_PYTHON_RUNNING으로 판단 (Python 종료를 확인 못 했으면 보류)
  if [[ "$interrupted_stage" == "APPLYING" || "$interrupted_stage" == "JUDGING" ]]; then
    if [[ -n "$FINAL_CODE" ]]; then
      DB_RESULT_TEXT="저장 결과 불명 (${interrupted_stage} 단계에서 ${signal_name}로 중단, 중단 직전 판정: ${DB_RESULT_TEXT} — 확정하지 않음)"
    else
      DB_RESULT_TEXT="저장 결과 불명 (${interrupted_stage} 단계에서 ${signal_name}로 중단, 저장됐을 수 있음)"
    fi
    FINAL_CODE="$EXIT_SAVE_UNKNOWN"
    IS_RUN_DIR_KEPT=1
  elif [[ "$IS_PYTHON_RUNNING" -eq 1 ]]; then
    if [[ "$interrupted_stage" == "DRY_RUN" ]]; then
      DB_RESULT_TEXT="저장 안 함 (dry-run 중 중단, dry-run은 DB에 쓰지 않음)"
      FINAL_CODE="$EXIT_DRY_RUN_FAILED"
    else
      DB_RESULT_TEXT="저장 결과 불명 (실제 저장 중 중단, 컨테이너 작업이 계속 진행 중일 수 있음)"
      FINAL_CODE="$EXIT_SAVE_UNKNOWN"
    fi
  elif [[ -z "$FINAL_CODE" ]]; then
    case "$interrupted_stage" in
      AWAITING_APPLY)
        DB_RESULT_TEXT="저장 안 함 (승인 전 중단)"
        FINAL_CODE="$EXIT_NOT_APPROVED"
        ;;
      *)
        DB_RESULT_TEXT="저장 안 함 (DB에 쓰기 전 중단)"
        FINAL_CODE="$EXIT_PRECHECK_FAILED"
        ;;
    esac
  fi
  exit "$FINAL_CODE"
}

on_exit() {
  local exit_status=$?
  local final_code=""
  trap '' HUP INT TERM
  set +e
  restore_tty_state

  # fail()·판정·신호 처리 없이 끝남 = 예상 못 한 명령 실패 → 단계로 판단
  if [[ -z "$FINAL_CODE" ]]; then
    case "$STAGE" in
      APPLYING | JUDGING)
        DB_RESULT_TEXT="저장 결과 불명 (실제 저장 단계에서 예상 못 한 오류)"
        FINAL_CODE="$EXIT_SAVE_UNKNOWN"
        IS_RUN_DIR_KEPT=1
        ;;
      DRY_RUN)
        FINAL_CODE="$EXIT_DRY_RUN_FAILED"
        ;;
      *)
        FINAL_CODE="$EXIT_PRECHECK_FAILED"
        ;;
    esac
    print_error "예상 못 한 오류로 멈췄어요 (단계 $STAGE, 종료 코드 $exit_status)"
  fi
  if [[ -z "$DB_RESULT_TEXT" ]]; then
    case "$FINAL_CODE" in
      "$EXIT_DRY_RUN_FAILED") DB_RESULT_TEXT="저장 안 함 (dry-run 단계에서 멈춤)" ;;
      "$EXIT_NOT_APPROVED") DB_RESULT_TEXT="저장 안 함 (승인 없음)" ;;
      "$EXIT_SAVE_UNKNOWN") DB_RESULT_TEXT="저장 결과 불명" ;;
      *) DB_RESULT_TEXT="저장 안 함 (DB에 쓰기 전 멈춤)" ;;
    esac
  fi

  if [[ "$FINAL_CODE" == "$EXIT_SAVE_UNKNOWN" ]]; then
    IS_RUN_DIR_KEPT=1
  fi

  # 실행 폴더를 지우기 전에 결과를 status에 남김 (보존되는 경우 다시 접속해 확인용)
  write_status "FINISHED:${FINAL_CODE}"
  append_status_note "DB 결과: $DB_RESULT_TEXT"

  final_code="$FINAL_CODE"
  if ! cleanup && [[ "$final_code" == "$EXIT_OK" ]]; then
    final_code="$EXIT_CLEANUP_FAILED"
  fi
  append_status_note "정리 결과: $CLEANUP_RESULT_TEXT (최종 종료 코드 $final_code)"

  print_info ""
  print_step "========== 결과 =========="
  print_info "DB 결과   : $DB_RESULT_TEXT"
  print_info "정리 결과 : ${CLEANUP_RESULT_TEXT:-지운 것 없음 (실행 폴더 검증 전에 멈춤)}"
  print_info "종료 코드 : $final_code"
  if [[ "$final_code" == "$EXIT_SAVE_UNKNOWN" ]]; then
    print_unknown_result_guide
  fi
  exit "$final_code"
}

# ---------- 본 흐름 ----------
main() {
  local run_dir_arg="${1:-}"
  local csv_name="${2:-}"
  EXPECTED_CSV_SHA256="${3:-}"

  print_step "1) 실행 폴더 확인"
  require_all_args "$@"
  validate_run_dir "$run_dir_arg" "$csv_name" "$EXPECTED_CSV_SHA256"

  print_step "2) 잠금 ($LOCK_DIR)"
  acquire_lock
  write_status "PRECHECK"
  validate_inputs "$csv_name" "$EXPECTED_CSV_SHA256"
  validate_code_info "$4" "$5" "$6" "$7"

  print_step "3) 터미널 확인"
  require_interactive_terminal

  # 이후 docker compose는 프로젝트 폴더 기준 (서버 .env·compose 설정을 그대로 씀)
  cd "$PROJECT_DIR_REAL"

  print_step "4) EC2 사본 SHA-256 비교 (CSV·seed_foods.py)"
  verify_host_csv_hash "$EXPECTED_CSV_SHA256"
  verify_host_code_files

  print_step "5) $SERVICE_NAME 컨테이너 확인"
  check_container

  print_step "6~7) 컨테이너 $CONTAINER_RUN_DIR 에 복사·SHA-256 비교"
  copy_into_container
  verify_container_files "복사 직후"

  run_dry_run
  show_summary
  ask_approval
  recheck_before_apply
  run_apply
  exit "$FINAL_CODE"
}

# 직접 실행할 때만 trap을 걸고 main을 부름. 테스트(app/tests/test_seed_foods_shell.py)가 source로 함수만 불러 쓸 때는
# 아무것도 실행하지 않음 (bash 3.2에서도 BASH_SOURCE[0]은 이 파일, $0은 실행한 스크립트)
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  trap 'on_signal HUP' HUP
  trap 'on_signal INT' INT
  trap 'on_signal TERM' TERM
  trap 'on_exit' EXIT
  main "$@"
fi
