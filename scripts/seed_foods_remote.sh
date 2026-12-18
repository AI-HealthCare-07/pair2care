#!/bin/bash
# 운영 서버(EC2)에 음식 시드(foods, 분류 모델 18종·검색용 음식)를 넣는 맥 쪽 스크립트 (scripts/seed_foods.py, REQ-FOOD-002)
#
# 이 스크립트는 파일을 올리고 서버 스크립트를 부르는 얇은 전달 역할만 함.
# 검증·dry-run·요약·APPLY 승인·저장·정리는 모두 서버 쪽 seed_foods_on_server.sh가 맡음.
#
# 실행 (레포 루트, 맥 터미널에서 직접. PyCharm 실행 창·파이프·stdin 실행은 막힘):
#   ./scripts/seed_foods_remote.sh
#   - 질문: SSH 키 파일명(~/.ssh/ 아래 파일 이름만), EC2 IP(IPv4), CSV 경로(foods_seed_YYYYMMDD.csv 또는 foods_search_YYYYMMDD.csv, 뒤에 _v2 가능)
#   - 비밀번호는 묻지 않음. DB 접속은 서버 컨테이너 설정을 그대로 씀
#
# 준비물:
#   - 리뷰·머지된 커밋을 체크아웃한 상태. 보낼 파일 3개(scripts/__init__.py·seed_foods.py·seed_foods_on_server.sh)가
#     Git 추적 중이고 HEAD와 내용이 같아야 함 (아니면 코드 1). origin/develop 포함 여부는 마지막 fetch 기준으로 표시만 함
#     → "변경 없음"이나 "포함됨"만으로 develop에 머지된 코드라고 단정하지 말고 PR·커밋을 직접 확인
#
# 진행 순서:
#   1) 터미널 확인(아니면 코드 3) → 2) 입력·사전 검사 → 3) Git 상태 확인 → 4) SHA-256·실행 ID
#   5) 원격 실행 폴더 ~/project/seed_foods_run_<ID>를 mkdir(-p 없음)로 새로 만들고 절대 경로를 받음
#   6) 필요한 파일 4개만 scp → 7) ssh -t로 올린 서버 스크립트를 파일 경로로 직접 실행 → 8) 종료 코드 해석
#
# 종료 코드 (서버 코드를 그대로 돌려줌):
#   0 저장 성공·정리 완료 / 1 저장 전 검사·전달 실패(저장 안 함) / 2 dry-run 실패 / 3 승인 안 함·비대화형
#   4 저장 실패 확정 / 5 저장 성공·정리 실패 / 6 저장 결과 불명 / 7 저장 성공·이후 단계 오류
#   255 ssh 연결 실패·끊김 (서버 작업이 진행 중일 수 있음 → status 확인, 바로 다시 실행 금지)
#
# 상태 변수 (정리 판단 근거):
#   IS_REMOTE_DIR_CREATED  1: 원격 실행 폴더 mkdir(-p 없음) ssh가 성공했을 때. 실패·연결 끊김이면 0 (만들었는지 몰라 안 지움)
#   IS_SERVER_CALLED       1: 서버 스크립트를 부르기 직전. 1이면 맥에서 원격 파일을 절대 지우지 않음 (정리는 서버 몫)
#   → 서버를 부르기 전 실패·중단이고 IS_REMOTE_DIR_CREATED=1일 때만 이번 실행 폴더를 원격 삭제 (실패하면 경고 + 수동 명령)
#
# 보호 범위·비밀값:
#   - 서버 스크립트는 `ssh -t`로만 부름(-tt 금지: 터미널이 아닐 때 가짜 터미널을 만들어 승인 확인을 우회할 수 있음).
#     stdin으로 넘기는 실행(bash -s, 파이프)은 서버 스크립트가 main 없이 코드 0으로 끝나 저장 성공으로 오해할 수 있어 쓰지 않음
#   - 입력값은 형식 검증 후에만 쓰고, 원격 명령에는 검증된 값만 작은따옴표로 감싸 넣음. set -x·env 출력 금지, SSH 키 내용은 읽지 않음
#   - EC2 IP는 이 화면에만 표시. PR·노션 등에 옮길 때는 가림
set -eo pipefail

readonly EXIT_PRECHECK_FAILED=1
readonly EXIT_NOT_APPROVED=3
readonly EXIT_CONNECTION_LOST=255

readonly SSH_USER="ubuntu"
# 원격 셸에서 펼쳐지도록 물결표(~)를 그대로 둠 (맥의 $HOME으로 펼치면 안 됨)
# shellcheck disable=SC2088
readonly REMOTE_PROJECT_DIR="~/project"
readonly RUN_DIR_PREFIX="seed_foods_run_"
readonly KEY_NAME_REGEX='^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$'
readonly IPV4_REGEX='^([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})$'
# 서버 스크립트(seed_foods_on_server.sh)의 CSV_NAME_REGEX와 같게 유지 (날짜는 2번째 괄호)
readonly CSV_NAME_REGEX='^foods_(seed|search)_([0-9]{8})(_v[0-9]+)?\.csv$'
readonly CSV_NAME_FORMAT_TEXT="foods_seed_YYYYMMDD.csv 또는 foods_search_YYYYMMDD.csv (뒤에 _v2처럼 버전 가능)"
readonly RUN_ID_REGEX='^[0-9]{8}_[0-9]{6}_[0-9a-f]{6}$'
readonly SHA256_REGEX='^[0-9a-f]{64}$'
readonly COMMIT_REGEX='^[0-9a-f]{40}$'
# 서버 스크립트(seed_foods_on_server.sh)의 BRANCH_REGEX와 같게 유지 (다르면 서버가 코드 1로 거부)
readonly BRANCH_REGEX='^[A-Za-z0-9][A-Za-z0-9._/-]{0,99}$'
readonly DEVELOP_REF="refs/remotes/origin/develop"
# 서버로 보내는 코드 파일 (Git 확인 대상). CSV는 레포 밖 파일이라 해시만 넘김
readonly SENT_CODE_FILES="scripts/__init__.py scripts/seed_foods.py scripts/seed_foods_on_server.sh"

# ---------- 실행 상태 ----------
FINAL_CODE=""
REPO_ROOT=""
SSH_KEY_NAME=""
SSH_KEY_PATH=""
EC2_IP=""
SSH_TARGET=""
CSV_PATH=""
CSV_NAME=""
CSV_SHA256=""
SEED_SCRIPT_SHA256=""
SOURCE_COMMIT=""
SOURCE_BRANCH=""
SOURCE_IN_DEVELOP=""
RUN_ID=""
RUN_NAME=""
REMOTE_RUN_DIR=""
IS_REMOTE_DIR_CREATED=0
IS_SERVER_CALLED=0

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
print_step() { printf '%s\n' "${COLOR_BLUE}$*${COLOR_NC}" 2>/dev/null || true; }
print_info() { printf '%s\n' "$*" 2>/dev/null || true; }
print_ok() { printf '%s\n' "${COLOR_GREEN}$*${COLOR_NC}" 2>/dev/null || true; }
print_warn() { printf '%s\n' "${COLOR_YELLOW}[경고] $*${COLOR_NC}" 2>/dev/null || true; }
print_error() { printf '%s\n' "${COLOR_RED}[오류] $*${COLOR_NC}" 2>/dev/null || true; }

# 화면 표시용: 제어 문자(줄바꿈·ESC 등)를 ?로 바꿈
printable_text() {
  printf '%s' "$1" | LC_ALL=C tr '[:cntrl:]' '?'
}

# 실패 코드를 정하고 끝냄 → EXIT trap(on_exit)이 정리와 결과 출력을 맡음
fail() {
  local code="$1"
  shift
  print_error "$(printable_text "$*")"
  FINAL_CODE="$code"
  exit "$code"
}

# ---------- 공통 도구 ----------
sha256_of_file() {
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 -- "$1" | awk '{print $1}'
  else
    sha256sum -- "$1" | awk '{print $1}'
  fi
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

# 터미널 입력을 넘기지 않는 원격 명령 (폴더 생성·삭제용)
remote_command() {
  ssh -i "$SSH_KEY_PATH" -- "$SSH_TARGET" "$1" </dev/null
}

# ---------- 1) 터미널 확인 (H3) ----------
# stdin이 터미널이고 /dev/tty를 열 수 있어야 함 → `echo APPLY | …`, PyCharm 실행 창, stdin 실행 차단
require_interactive_terminal() {
  if [[ ! -t 0 ]] || ! (exec </dev/tty) 2>/dev/null; then
    fail "$EXIT_NOT_APPROVED" "터미널에서 직접 실행해야 해요 (비대화형 실행은 승인할 수 없어 ssh 없이 끝냄)"
  fi
}

# ---------- 2) 입력·사전 검사 ----------
ask_inputs() {
  local key_name=""
  local ec2_ip=""
  local csv_input=""
  print_info "EC2 ssh 키 파일명을 입력하세요 (~/.ssh/ 아래 파일 이름만, 예: ai_health_key.pem)"
  IFS= read -r -p "SSH 키 파일명: " key_name || key_name=""
  print_info "EC2 IP를 입력하세요"
  IFS= read -r -p "EC2-IP: " ec2_ip || ec2_ip=""
  print_info "넣을 CSV 파일 경로를 입력하세요 (레포 밖 파일, 예: ~/Downloads/foods_seed_20261126.csv)"
  IFS= read -r -p "CSV 경로: " csv_input || csv_input=""
  validate_ssh_key "$key_name"
  validate_ec2_ip "$ec2_ip"
  validate_csv "$csv_input"
}

validate_ssh_key() {
  local key_name="$1"
  if [[ ! "$key_name" =~ $KEY_NAME_REGEX ]]; then
    fail "$EXIT_PRECHECK_FAILED" "SSH 키 파일명이 비었거나 형식이 아니에요 (~/.ssh/ 아래 파일 이름만, 영문·숫자·._- 100자 이하)"
  fi
  SSH_KEY_PATH="$HOME/.ssh/$key_name"
  if [[ ! -f "$SSH_KEY_PATH" || ! -r "$SSH_KEY_PATH" ]]; then
    fail "$EXIT_PRECHECK_FAILED" "SSH 키 파일이 없어요: ~/.ssh/$key_name"
  fi
  SSH_KEY_NAME="$key_name"
}

validate_ec2_ip() {
  local ec2_ip="$1"
  local octet=""
  if [[ ! "$ec2_ip" =~ $IPV4_REGEX ]]; then
    fail "$EXIT_PRECHECK_FAILED" "EC2 IP가 비었거나 IPv4 형식이 아니에요 (예: 192.0.2.10)"
  fi
  for octet in "${BASH_REMATCH[@]:1}"; do
    if [[ "$((10#$octet))" -gt 255 ]]; then
      fail "$EXIT_PRECHECK_FAILED" "EC2 IP의 각 자리는 0~255여야 해요"
    fi
  done
  EC2_IP="$ec2_ip"
  SSH_TARGET="${SSH_USER}@${EC2_IP}"
}

validate_csv() {
  local csv_input="$1"
  local csv_dir=""
  local csv_name=""
  if [[ -z "$csv_input" ]]; then
    fail "$EXIT_PRECHECK_FAILED" "CSV 경로가 비었어요"
  fi
  # 맨 앞 ~/ 만 펼침 (그 밖의 셸 문법은 해석하지 않고 글자 그대로 경로로 씀)
  # shellcheck disable=SC2088 # 입력한 글자 그대로의 "~/"와 비교하는 것 (펼치면 안 됨)
  if [[ "$csv_input" == "~/"* ]]; then
    csv_input="$HOME/${csv_input#"~/"}"
  fi
  if [[ ! -f "$csv_input" || ! -r "$csv_input" ]]; then
    fail "$EXIT_PRECHECK_FAILED" "CSV 파일이 없어요 (또는 읽을 수 없음): $csv_input"
  fi
  csv_name=$(basename -- "$csv_input")
  if [[ ! "$csv_name" =~ $CSV_NAME_REGEX ]]; then
    fail "$EXIT_PRECHECK_FAILED" "CSV 파일명은 $CSV_NAME_FORMAT_TEXT 형식이어야 해요: $csv_name"
  fi
  if ! is_real_yyyymmdd "${BASH_REMATCH[2]}"; then
    fail "$EXIT_PRECHECK_FAILED" "CSV 파일명의 날짜가 달력에 없어요: $csv_name"
  fi
  # scp가 'a:b'를 원격 주소로 읽지 않게 절대 경로로 바꿈
  csv_dir=$(cd -- "$(dirname -- "$csv_input")" 2>/dev/null && pwd -P) \
    || fail "$EXIT_PRECHECK_FAILED" "CSV 폴더를 확인할 수 없어요: $csv_input"
  CSV_PATH="$csv_dir/$csv_name"
  CSV_NAME="$csv_name"
}

# ---------- 3) Git 상태 확인 (M3) ----------
# 보낼 코드 파일이 Git 추적 중이고, 디스크 내용이 HEAD 커밋 내용과 바이트 단위로 같을 때만 진행.
# git diff·status 대신 blob 해시를 직접 비교 (assume-unchanged·skip-worktree로 숨긴 변경도 잡음)
check_git_state() {
  local top_level=""
  local path=""
  local head_blob=""
  local work_blob=""
  local ancestor_status=0
  top_level=$(git -C "$REPO_ROOT" rev-parse --show-toplevel 2>/dev/null) \
    || fail "$EXIT_PRECHECK_FAILED" "Git 저장소가 아니에요 (레포를 clone한 폴더에서 실행하세요)"
  top_level=$(cd -- "$top_level" && pwd -P)
  if [[ "$top_level" != "$REPO_ROOT" ]]; then
    fail "$EXIT_PRECHECK_FAILED" "Git 저장소 최상위 폴더가 레포 루트와 달라요"
  fi
  for path in $SENT_CODE_FILES; do
    if ! git -C "$REPO_ROOT" ls-files --error-unmatch -- "$path" >/dev/null 2>&1; then
      fail "$EXIT_PRECHECK_FAILED" "Git이 추적하지 않는 파일이에요: $path (커밋된 파일만 보냄)"
    fi
    if [[ -L "$REPO_ROOT/$path" || ! -f "$REPO_ROOT/$path" ]]; then
      fail "$EXIT_PRECHECK_FAILED" "보낼 파일이 없거나 링크예요 (Git 상태 확인): $path"
    fi
    head_blob=$(git -C "$REPO_ROOT" rev-parse --verify --quiet "HEAD:$path") \
      || fail "$EXIT_PRECHECK_FAILED" "HEAD 커밋에 없는 파일이에요 (Git 상태 확인): $path"
    work_blob=$(git -C "$REPO_ROOT" hash-object --no-filters -- "$REPO_ROOT/$path") \
      || fail "$EXIT_PRECHECK_FAILED" "파일 해시를 계산할 수 없어요 (Git 상태 확인): $path"
    if [[ "$head_blob" != "$work_blob" ]]; then
      fail "$EXIT_PRECHECK_FAILED" "커밋되지 않은 변경이 있어요 (Git HEAD와 내용이 다름): $path"
    fi
  done

  SOURCE_COMMIT=$(git -C "$REPO_ROOT" rev-parse --verify "HEAD^{commit}" 2>/dev/null) || SOURCE_COMMIT=""
  if [[ ! "$SOURCE_COMMIT" =~ $COMMIT_REGEX ]]; then
    fail "$EXIT_PRECHECK_FAILED" "HEAD 커밋 해시(40자리)를 확인할 수 없어요 (Git 상태 확인)"
  fi
  # 브랜치가 아니면(detached) HEAD로 넘김
  SOURCE_BRANCH=$(git -C "$REPO_ROOT" symbolic-ref --quiet --short HEAD 2>/dev/null) || SOURCE_BRANCH="HEAD"
  if [[ ! "$SOURCE_BRANCH" =~ $BRANCH_REGEX || "$SOURCE_BRANCH" == *..* ]]; then
    fail "$EXIT_PRECHECK_FAILED" "브랜치 이름을 서버가 받을 수 없어요 (영문·숫자·._/- 만, 100자 이하). 영문 이름 브랜치나 커밋을 체크아웃하세요"
  fi
  # origin/develop 포함 여부: 마지막 fetch 기준 참고값 (fetch는 하지 않음). 확인 못 하면 unknown
  SOURCE_IN_DEVELOP="unknown"
  if git -C "$REPO_ROOT" rev-parse --verify --quiet "${DEVELOP_REF}^{commit}" >/dev/null; then
    git -C "$REPO_ROOT" merge-base --is-ancestor HEAD "$DEVELOP_REF" 2>/dev/null || ancestor_status=$?
    if [[ "$ancestor_status" -eq 0 ]]; then
      SOURCE_IN_DEVELOP="yes"
    elif [[ "$ancestor_status" -eq 1 ]]; then
      SOURCE_IN_DEVELOP="no"
    fi
  fi
  print_ok "Git 확인: 보낼 파일 3개가 HEAD 커밋과 같음"
}

# ---------- 4) SHA-256·실행 ID ----------
compute_hashes_and_run_id() {
  local random_part=""
  CSV_SHA256=$(sha256_of_file "$CSV_PATH") || CSV_SHA256=""
  SEED_SCRIPT_SHA256=$(sha256_of_file "$REPO_ROOT/scripts/seed_foods.py") || SEED_SCRIPT_SHA256=""
  if [[ ! "$CSV_SHA256" =~ $SHA256_REGEX || ! "$SEED_SCRIPT_SHA256" =~ $SHA256_REGEX ]]; then
    fail "$EXIT_PRECHECK_FAILED" "SHA-256을 계산할 수 없어요"
  fi
  random_part=$(openssl rand -hex 3 2>/dev/null) || random_part=""
  RUN_ID="$(date +%Y%m%d_%H%M%S)_${random_part}"
  if [[ ! "$RUN_ID" =~ $RUN_ID_REGEX ]]; then
    fail "$EXIT_PRECHECK_FAILED" "실행 ID를 만들 수 없어요 (openssl rand 확인)"
  fi
  RUN_NAME="${RUN_DIR_PREFIX}${RUN_ID}"
}

show_summary() {
  print_info ""
  print_step "========== 보낼 내용 =========="
  print_info "EC2             : $SSH_TARGET (키 ~/.ssh/$SSH_KEY_NAME)"
  print_info "CSV 파일        : $CSV_NAME"
  print_info "CSV SHA-256     : $CSV_SHA256"
  print_info "seed_foods.py   : SHA-256 $SEED_SCRIPT_SHA256"
  print_info "코드 커밋      : $SOURCE_COMMIT (브랜치 $SOURCE_BRANCH)"
  case "$SOURCE_IN_DEVELOP" in
    yes) print_info "develop 포함   : origin/develop에 포함됨 (마지막 fetch 기준)" ;;
    no) print_warn "origin/develop에 포함되지 않은 커밋이에요 (마지막 fetch 기준) → 리뷰·머지된 코드인지 확인하세요" ;;
    *) print_warn "origin/develop 포함 여부를 확인하지 못했어요 → 리뷰·머지된 코드인지 확인하세요" ;;
  esac
  print_info "※ 보낼 파일이 커밋과 같다는 것만 확인해요. 포함됨 표시나 깨끗한 작업 트리만으로 develop에 머지된 코드라고 단정하지 마세요"
  print_info "실행 ID         : $RUN_ID"
  print_step "==============================="
}

# ---------- 5) 원격 실행 폴더 ----------
create_remote_run_dir() {
  local output=""
  local remote_dir="$REMOTE_PROJECT_DIR/$RUN_NAME"
  print_step "5) 원격 실행 폴더 만들기 ($remote_dir)"
  # mkdir(-p 없음): 이미 있으면 실패. 성공했을 때만 이번 실행이 만든 폴더로 표시
  output=$(remote_command "mkdir -- $remote_dir && cd -- $remote_dir && pwd -P") \
    || fail "$EXIT_PRECHECK_FAILED" "원격 실행 폴더를 만들지 못했어요 (ssh 실패·이미 있음). 생겼을 수 있으니 직접 확인하세요: ssh -i ~/.ssh/$SSH_KEY_NAME $SSH_TARGET \"ls -d $remote_dir\""
  IS_REMOTE_DIR_CREATED=1
  output="${output//$'\r'/}"
  output="${output##*$'\n'}"
  if [[ ! "$output" =~ ^/[A-Za-z0-9._/-]+/${RUN_NAME}$ || "$output" == *..* ]]; then
    fail "$EXIT_PRECHECK_FAILED" "원격 실행 폴더의 절대 경로를 확인할 수 없어요"
  fi
  REMOTE_RUN_DIR="$output"
  remote_command "mkdir -- '$REMOTE_RUN_DIR/scripts'" \
    || fail "$EXIT_PRECHECK_FAILED" "원격 scripts 폴더를 만들지 못했어요"
}

# ---------- 6) 필요한 파일만 전송 ----------
upload_files() {
  print_step "6) 파일 전송 (코드 3개 + CSV)"
  scp -i "$SSH_KEY_PATH" -- "$REPO_ROOT/scripts/__init__.py" "$REPO_ROOT/scripts/seed_foods.py" \
    "$SSH_TARGET:$REMOTE_RUN_DIR/scripts/" </dev/null \
    || fail "$EXIT_PRECHECK_FAILED" "scripts 파일 전송 실패"
  scp -i "$SSH_KEY_PATH" -- "$REPO_ROOT/scripts/seed_foods_on_server.sh" "$CSV_PATH" \
    "$SSH_TARGET:$REMOTE_RUN_DIR/" </dev/null \
    || fail "$EXIT_PRECHECK_FAILED" "서버 스크립트·CSV 전송 실패"
}

# ---------- 7) 서버 스크립트 실행 ----------
# 인자 7개 (서버 스크립트 순서): <실행 폴더> <CSV 파일명> <CSV SHA-256> <seed_foods.py SHA-256> <커밋 해시> <브랜치> <develop 포함>
# 모두 형식을 검증한 값(작은따옴표 없음)이라 작은따옴표로 감싸 원격 셸에서 글자 그대로 전달됨
call_server() {
  local server_command=""
  local server_status=0
  server_command="bash '$REMOTE_RUN_DIR/seed_foods_on_server.sh' '$REMOTE_RUN_DIR' '$CSV_NAME' '$CSV_SHA256'"
  server_command+=" '$SEED_SCRIPT_SHA256' '$SOURCE_COMMIT' '$SOURCE_BRANCH' '$SOURCE_IN_DEVELOP'"
  print_step "7) 서버 스크립트 실행 (서버 화면의 요약을 확인하고 APPLY를 직접 입력)"
  IS_SERVER_CALLED=1
  # -t: 서버가 터미널에서 APPLY를 받도록 (-tt는 쓰지 않음). stdin은 이 터미널 그대로
  ssh -i "$SSH_KEY_PATH" -t -- "$SSH_TARGET" "$server_command" || server_status=$?
  FINAL_CODE="$server_status"
}

# ---------- 8) 종료 코드 해석 ----------
# shellcheck disable=SC2329 # trap(EXIT·신호)으로만 불림. main이 항상 exit로 끝나 ShellCheck가 trap 호출을 못 따라감
unknown_result_guide() {
  print_warn "바로 다시 실행하지 마세요. 서버 작업이 아직 진행 중이거나 저장됐을 수 있어요"
  print_info "  * status 파일이 없어도 실행되지 않았다고 판단하지 마세요. 서버가 저장·정리를 마친 뒤 실행 폴더를 지웠을 수 있어요"
  print_info "  1) 서버 status 확인: ssh -i ~/.ssh/$SSH_KEY_NAME $SSH_TARGET \"cat '$REMOTE_RUN_DIR/status'\""
  print_info "  2) 컨테이너 안 시드 프로세스 확인: ssh -i ~/.ssh/$SSH_KEY_NAME $SSH_TARGET \"cd $REMOTE_PROJECT_DIR && docker compose top fastapi\""
  print_info "  3) status에 남은 서버 안내(저장 결과 불명 시 확인 순서)를 따르고, DB는 팀 DB 담당자와 읽기 전용으로 확인"
}

# shellcheck disable=SC2329 # trap(EXIT·신호)으로만 불림. main이 항상 exit로 끝나 ShellCheck가 trap 호출을 못 따라감
explain_result() {
  local code="$1"
  print_info ""
  print_step "========== 맥에서 본 결과 =========="
  case "$code" in
    0) print_ok "코드 0: 저장 성공 (서버 정리까지 완료)" ;;
    1) print_error "코드 1: 저장 전 검사 실패 — 저장하지 않았어요 (위 서버 화면의 [오류] 확인)" ;;
    2) print_error "코드 2: dry-run 실패 — 저장하지 않았어요 (CSV 오류·DB 충돌, 위 로그 확인)" ;;
    3) print_warn "코드 3: 승인하지 않음·비대화형 — 저장하지 않았어요" ;;
    4) print_error "코드 4: 저장 실패 확정 — 쓰기 전 검증·DB 충돌로 중단, 저장하지 않았어요" ;;
    5) print_warn "코드 5: 저장 성공, 서버 임시 파일 정리 실패 — 서버 화면의 수동 정리 명령으로 정리하세요" ;;
    6)
      print_error "코드 6: 저장 결과 불명 — 서버 화면의 안내를 따르세요"
      unknown_result_guide
      ;;
    7) print_warn "코드 7: 저장 성공(커밋 확인), 이후 단계 오류 — 서버 화면·apply.log 확인" ;;
    "$EXIT_CONNECTION_LOST")
      print_error "코드 255: ssh 연결이 끊겼어요 (또는 접속 실패) — 서버 작업이 진행 중일 수 있어요"
      unknown_result_guide
      ;;
    *)
      print_error "알 수 없는 종료 코드 $code — 저장 결과 불명으로 보세요"
      unknown_result_guide
      ;;
  esac
  if [[ "$IS_SERVER_CALLED" -eq 1 ]]; then
    print_info "원격 실행 폴더는 맥에서 지우지 않아요 (정리는 서버 스크립트가 함): $REMOTE_RUN_DIR"
  fi
}

# ---------- 정리·신호 ----------
# 서버를 부르기 전에 끝났고 이번 실행이 원격 폴더를 만들었을 때만 지움
# shellcheck disable=SC2329 # trap(EXIT·신호)으로만 불림. main이 항상 exit로 끝나 ShellCheck가 trap 호출을 못 따라감
cleanup_before_server_call() {
  local target="$REMOTE_PROJECT_DIR/$RUN_NAME"
  if [[ "$IS_SERVER_CALLED" -eq 1 || "$IS_REMOTE_DIR_CREATED" -ne 1 ]]; then
    return 0
  fi
  if [[ -n "$REMOTE_RUN_DIR" ]]; then
    target="'$REMOTE_RUN_DIR'"
  fi
  if remote_command "rm -rf -- $target"; then
    IS_REMOTE_DIR_CREATED=0
    print_info "원격 실행 폴더 정리 완료 (서버 스크립트 실행 전 실패)"
  else
    print_warn "원격 실행 폴더 정리 실패 → 직접 지우세요: ssh -i ~/.ssh/$SSH_KEY_NAME $SSH_TARGET \"rm -rf -- $target\""
  fi
}

# shellcheck disable=SC2329 # trap(EXIT·신호)으로만 불림. main이 항상 exit로 끝나 ShellCheck가 trap 호출을 못 따라감
on_signal() {
  local signal_name="$1"
  if [[ "$IS_SERVER_CALLED" -eq 1 ]]; then
    print_error "서버 실행 중 맥에서 ${signal_name}로 중단됐어요 — 서버 작업이 계속 진행 중일 수 있어요"
    FINAL_CODE="$EXIT_CONNECTION_LOST"
  else
    print_error "서버 스크립트 실행 전에 ${signal_name}로 중단됐어요 — DB에 접근하지 않았어요"
    FINAL_CODE="$EXIT_PRECHECK_FAILED"
  fi
  exit "$FINAL_CODE"
}

# shellcheck disable=SC2329 # trap(EXIT·신호)으로만 불림. main이 항상 exit로 끝나 ShellCheck가 trap 호출을 못 따라감
on_exit() {
  local exit_status=$?
  trap '' HUP INT TERM
  set +e
  if [[ -z "$FINAL_CODE" ]]; then
    print_error "예상 못 한 오류로 멈췄어요 (종료 코드 $exit_status)"
    if [[ "$IS_SERVER_CALLED" -eq 1 ]]; then
      FINAL_CODE="$EXIT_CONNECTION_LOST"
    else
      FINAL_CODE="$EXIT_PRECHECK_FAILED"
    fi
  fi
  cleanup_before_server_call
  if [[ "$IS_SERVER_CALLED" -eq 1 ]]; then
    explain_result "$FINAL_CODE"
  fi
  exit "$FINAL_CODE"
}

main() {
  REPO_ROOT=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
  print_step "1) 터미널 확인"
  require_interactive_terminal
  print_step "2) 입력·사전 검사"
  ask_inputs
  print_step "3) Git 상태 확인"
  check_git_state
  print_step "4) SHA-256·실행 ID"
  compute_hashes_and_run_id
  show_summary
  create_remote_run_dir
  upload_files
  call_server
  exit "$FINAL_CODE"
}

trap 'on_signal HUP' HUP
trap 'on_signal INT' INT
trap 'on_signal TERM' TERM
trap 'on_exit' EXIT
main "$@"
