#!/bin/bash
# EC2 안에서 도는 배포 본문. 두 곳이 같이 씀 (한 곳만 고치면 됨)
#   - 맥 수동 배포 : deployment.sh가 ssh로 이 파일을 보내 실행 (bash -s < scripts/remote_deploy.sh)
#   - CD : EC2에 설치한 GitHub Actions 러너가 실행 (.github/workflows/deploy.yml)
# 받는 값(환경 변수) : DOCKER_USERNAME, DOCKER_PAT, DEPLOY_SERVICES("fastapi ai-worker" 중 고른 것, 비면 nginx만 다시 만듦)

# .env에서 값 하나 읽기 (source 하지 않음: 비밀 값에 특수문자가 있어도 안전하게)
# 앱이 쓰는 python-dotenv와 같게 : 따옴표로 감싸면 따옴표 안만, 아니면 " #" 뒤 주석을 떼고 앞뒤 공백 뗌 (#327 현지, CodeRabbit)
env_value() {
  local raw
  # 키와 = 주변 공백도 허용 (KEY = value), = 뒤 공백은 떼고 나서 따옴표를 봄 (#327 CodeRabbit)
  raw=$(grep -E "^[[:space:]]*$1[[:space:]]*=" .env | tail -1 | cut -d= -f2- | sed -E 's/^[[:space:]]+//')
  if [[ "$raw" =~ ^\"([^\"]*)\" ]] || [[ "$raw" =~ ^\'([^\']*)\' ]]; then
    printf '%s' "${BASH_REMATCH[1]}"
    return
  fi
  raw=$(printf '%s' "$raw" | sed -E 's/[[:space:]]+#.*$//; s/^[[:space:]]+//; s/[[:space:]]+$//')
  printf '%s' "$raw"
}

# 띄우기 전에 서버 시작 검사(app/core/config.py check_meal_storage)와 같은 규칙으로 먼저 봄
# → 값이 비어 fastapi가 재시작만 반복하는 상태로 바꿔치기되는 걸 막음 (#326)
check_env() {
  local storage missing=()
  storage=$(env_value MEAL_STORAGE)
  storage=${storage:-local}
  if [[ "$(env_value ENV)" != "local" && "$storage" != "r2" ]]; then
    echo "❌ .env : 운영은 MEAL_STORAGE=r2여야 해요"; return 1
  fi
  if [[ "$storage" == "r2" ]]; then
    for key in R2_ENDPOINT R2_ACCESS_KEY_ID R2_SECRET_ACCESS_KEY R2_BUCKET; do
      [[ -n "$(env_value "$key" | tr -d '[:space:]')" ]] || missing+=("$key")
    done
  fi
  if (( ${#missing[@]} )); then
    echo "❌ .env : 비어 있는 값 ${missing[*]} (값은 출력 안 함)"; return 1
  fi
  if [[ "$storage" == "r2" ]] && ! is_r2_endpoint "$(env_value R2_ENDPOINT)"; then
    echo "❌ .env : R2_ENDPOINT는 소문자 https://호스트[:포트][/] 모양이어야 해요 (값은 출력 안 함)"; return 1
  fi
}

# app/core/config.py is_r2_endpoint(#330)와 같은 모양만 통과: 소문자 https://, 호스트[:포트], 끝 / 까지만
# shortcut: 숫자, 괄호 호스트(999.1.1.1, 1.2.3, 123, [abcd])는 모양만 보고 통과시킴 (앱 시작 검사가 잡음), R2 주소를 IP로 쓰게 되면 python ipaddress로 바꿈
is_r2_endpoint() {
  local label='[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?'
  local re="^https://(\\[[0-9A-Fa-f:.]+\\]|${label}(\\.${label})*\\.?)(:([0-9]{1,5}))?/?$"
  [[ "$1" =~ $re ]] || return 1
  local port=${BASH_REMATCH[6]}
  [[ -z "$port" ]] || (( 10#$port >= 1 && 10#$port <= 65535 ))
}

# CD는 서버 파일을 바꾸기 전에 이것만 먼저 돌림 (deploy.yml "서버 .env 먼저 검사")
if [[ "$1" == "--check" ]]; then
  cd ~/project && check_env && echo "✅ .env 검사 통과"
  exit $?
fi

# 본문을 함수로 감쌈: bash가 } 까지 먼저 다 읽고 실행해서, stdin을 읽는 명령이 생겨도 뒤 줄을 뺏기지 않음 (#190 현지 리뷰, </dev/null과 이중 안전장치)
main() {
  set -e
  trap 'echo "❌ EC2 단계 실패 (줄 $LINENO): $BASH_COMMAND"' ERR
  cd ~/project
  check_env

  echo "Docker login"
  docker login -u "$DOCKER_USERNAME" -p "$DOCKER_PAT"

  if [[ -z "$(docker compose ps -q)" ]]; then
    # 첫 배포(떠 있는 컨테이너 없음): mysql·redis까지 전부 띄움
    echo "First deploy: starting all services"
    docker compose up -d --pull always
  elif [[ -n "$DEPLOY_SERVICES" ]]; then
    echo "Deploying services: $DEPLOY_SERVICES"
    if [[ " $DEPLOY_SERVICES " == *" fastapi "* ]]; then
      # 새 이미지로 마이그레이션을 먼저 돌리고 컨테이너를 바꿈: 새 코드가 먼저 뜨면 새 컬럼이 생기기 전 몇 초 동안 500이 남 (#408 CodeRabbit)
      # shortcut: 컬럼 추가처럼 옛 코드가 계속 돌 수 있는 마이그레이션만 안전함, 컬럼 삭제나 이름 바꾸기가 생기면 두 번에 나눠 배포
      docker compose pull fastapi
      echo "aerich upgrade (새 이미지, 컨테이너 바꾸기 전)"
      docker compose run --rm --no-deps -T fastapi uv run --no-sync aerich upgrade </dev/null
    fi
    docker compose up -d --pull always --no-deps $DEPLOY_SERVICES
  fi

  # 새 nginx 설정·프론트 마운트를 반영하려고 nginx 컨테이너를 항상 다시 만듦 (몇 초 끊김)
  # (fastapi IP가 바뀌어도 nginx resolver가 요청마다 다시 찾아서 502는 안 남, #196)
  docker compose up -d --no-deps --force-recreate nginx

  # 첫 배포는 mysql이 이제 막 떠서 여기서 반영. 위에서 이미 했으면 아무것도 안 해서 매번 돌려도 안전함
  echo "aerich upgrade"
  # </dev/null 필수: exec -T는 stdin을 읽는데 이 스크립트 자체가 stdin(heredoc)이라, 없으면 뒤 줄을 다 먹고 조용히 exit 0으로 끝남
  # (11/30 v1.3.0에서 확인: 이 뒤 image prune이 한 번도 안 돌았음, #182의 nginx 줄도 같은 이유로 안 돌았던 것)
  docker compose exec -T fastapi uv run --no-sync aerich upgrade </dev/null

  # 안 쓰는 옛 버전 이미지까지 지움 → 롤백할 땐 Docker Hub에서 그 버전 태그를 다시 받음 (APP_VERSION·AI_WORKER_VERSION을 옛 값으로 두고 up -d)
  docker image prune -af
}
main
