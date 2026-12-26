"""배포(.github/workflows/deploy.yml)가 끝나면 결과를 디스코드로 알림.

서버가 죽어도 알림이 오게 EC2 러너가 아니라 GitHub 컴퓨터에서 실행함. 보내기는 장애 알림(uptime_check)과 같은 웹훅, 같은 함수.
저장소 맨 위에서 `python3 -m scripts.deploy_notify`로 실행함. 못 보내도 배포 결과는 바뀌지 않음(deploy.yml continue-on-error).

환경 변수 (워크플로가 넣음) : BUILD_RESULT, DEPLOY_RESULT, IN_APP_VERSION, IN_AI_VERSION, IN_FRONTEND, DISCORD_ALERT_WEBHOOK, GITHUB_*
"""

import logging
import os
import re
import sys
from datetime import UTC, datetime

from scripts.uptime_check import NETWORK_ERRORS, github_get, post_discord

logger = logging.getLogger("deploy_notify")

VERSION = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+")  # deploy.yml 입력 확인과 같은 모양


def shown_version(value: str) -> str:
    """모양이 틀린 입력은 원문을 안 옮김. 길거나 줄이 바뀌면 알림이 안 가거나 다르게 읽힘 (#675 CodeRabbit)."""
    return value if VERSION.fullmatch(value) and len(value) <= 20 else "(버전 모양이 틀림)"


def deploy_message(
    build: str, deploy: str, *, app: str, ai: str, has_frontend: bool, actor: str, minutes: int | None, url: str
) -> str:
    """build, deploy : GitHub의 job 결과 (success, failure, cancelled, skipped)."""
    warning = None
    if build == deploy == "success":
        title = "✅ 배포 성공"
    elif "failure" not in (build, deploy):
        title = "⚪ 배포 취소"
        warning = None if build != "success" else "서버 상태를 확인해 주세요"  # 서버에 올리는 도중에 멈췄을 수 있음
    elif build == "failure":
        title = "❌ 배포 실패"
        warning = "준비 단계에서 멈춰서 서버는 그대로예요"
    else:
        title = "❌ 배포 실패"
        warning = "서버 상태를 먼저 확인해 주세요"
    targets = [
        f"서버 {shown_version(app)}" if app else "",
        f"AI 워커 {shown_version(ai)}" if ai else "",
        "화면 포함" if has_frontend else "",
    ]
    lines = [
        ", ".join(filter(None, targets)) or "고른 것 없음",
        warning,
        f"실행 {actor}" + (f", 걸린 시간 {minutes}분" if minutes is not None else ""),
        f"[기록](<{url}>)",  # <>로 감싸면 링크 미리보기가 안 붙음
    ]
    return "\n".join([f"**{title}**", *(f"→ {line}" for line in lines if line)])


def read_minutes(run_path: str) -> int | None:
    """이번 실행이 시작된 뒤 지난 분. 못 읽으면 None (알림에서 시간만 빠짐)."""
    try:
        started = datetime.fromisoformat(github_get(run_path)["run_started_at"])
    except (*NETWORK_ERRORS, KeyError, ValueError) as error:
        logger.warning("시작 시각을 읽지 못함 : %s", type(error).__name__)
        return None
    return max(1, round((datetime.now(UTC) - started).total_seconds() / 60))


def main() -> int:
    env = os.environ
    run_path = f"/{env['GITHUB_REPOSITORY']}/actions/runs/{env['GITHUB_RUN_ID']}"
    message = deploy_message(
        env["BUILD_RESULT"],
        env["DEPLOY_RESULT"],
        app=env["IN_APP_VERSION"],
        ai=env["IN_AI_VERSION"],
        has_frontend=env["IN_FRONTEND"] == "true",
        actor=env["GITHUB_TRIGGERING_ACTOR"],  # 다시 돌리면 GITHUB_ACTOR는 처음 누른 사람 그대로임
        minutes=read_minutes(f"/repos{run_path}"),
        url=f"{env['GITHUB_SERVER_URL']}{run_path}",
    )
    return 0 if post_discord(message) else 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sys.exit(main())
