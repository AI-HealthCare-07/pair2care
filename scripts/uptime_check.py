"""서버 밖에서 헬스 체크(api.md 15-1)를 불러 보고, 상태가 바뀔 때만 디스코드로 알림.

.github/workflows/uptime.yml이 5분마다 실행함. 서버가 통째로 멈춰도 알림이 오게 서버 밖(GitHub Actions)에서 부름.
- 한 번 실패하면 같은 실행 안에서 1분 뒤 한 번 더 부름 : 예약 실행이 늦거나 빠질 수 있고, 배포 때 잠깐 끊기는 것도 걸러짐
- 둘 다 실패해야 멈춤으로 봄. 멈춘 실행은 종료 코드 1로 끝나서 Actions 기록이 실패(빨강)로 남음
- 앞 상태는 따로 저장하지 않고 바로 앞 실행이 성공이었는지 실패였는지로 봄 (12/23 지연 님)
  앞이 정상이고 지금 멈춤이면 "멈췄어요", 앞이 멈춤이고 지금 정상이면 "돌아왔어요". 그 밖에는 조용히

환경 변수 (워크플로가 넣음) : HEALTH_URL, DISCORD_ALERT_WEBHOOK(저장소 Secrets), GITHUB_TOKEN, GITHUB_REPOSITORY, GITHUB_RUN_ID
표준 라이브러리만 씀 (러너에 패키지를 설치하지 않으려고). 웹훅 주소는 로그에 찍지 않음.
"""

import http.client
import json
import logging
import os
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final, Literal

RETRY_SECONDS: Final = 60
TIMEOUT_SECONDS: Final = 10
WORKFLOW_FILE: Final = "uptime.yml"
USER_AGENT: Final = "pair2care-uptime"  # 디스코드는 기본 Python-urllib 이름을 막기도 해서 이름을 붙임
KST: Final = timedelta(hours=9)
SEND_TRIES: Final = 3  # "멈췄어요"는 다음 실행이 다시 보내 주지 않아서 같은 실행 안에서 몇 번 더 보냄 (12/24 지연 님)
SEND_RETRY_SECONDS: Final = 5
# 연결이 끊기거나(RemoteDisconnected) 응답이 깨지는 것까지. URLError, TimeoutError도 OSError라 함께 걸림 (12/24 지연 님)
NETWORK_ERRORS: Final = (OSError, http.client.HTTPException)

State = Literal["up", "down"]

# 러너에서는 이 파일만 받아 돌려서 app.core.logger를 못 씀 → 표준 logging (AGENTS.md 4: print 대신 logger)
logger = logging.getLogger("uptime_check")


@dataclass(frozen=True)
class CheckResult:
    is_up: bool
    reason: str | None  # 멈췄을 때 마지막 실패 이유 (HTTP 503, 시간 초과 등)


def fetch_health(url: str) -> str | None:
    """성공이면 None, 실패면 이유. 응답 본문은 보지 않음 (200이면 DB, Redis 모두 정상)."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS):  # noqa: S310  주소는 저장소 변수로만 받음
            return None
    except urllib.error.HTTPError as error:
        return f"HTTP {error.code}"
    except TimeoutError:
        return "시간 초과"
    except urllib.error.URLError as error:
        return "시간 초과" if isinstance(error.reason, TimeoutError) else "연결 실패"
    except http.client.RemoteDisconnected:
        return "연결 끊김"
    except NETWORK_ERRORS:
        return "연결 실패"


def check_twice(
    url: str,
    *,
    fetch: Callable[[str], str | None] = fetch_health,
    sleep: Callable[[float], None] = time.sleep,
    retry_seconds: float = RETRY_SECONDS,
) -> CheckResult:
    if fetch(url) is None:
        return CheckResult(is_up=True, reason=None)
    sleep(retry_seconds)
    reason = fetch(url)
    return CheckResult(is_up=reason is None, reason=reason)


def previous_state(runs: list[dict[str, Any]], *, current_run_id: int) -> State | None:
    """최근 실행부터 보고 끝난 실행 하나로 앞 상태를 정함. 취소된 실행(겹침)은 건너뜀. 없으면 None."""
    for run in runs:
        if run["id"] == current_run_id or run["status"] != "completed":
            continue
        if run["conclusion"] == "success":
            return "up"
        if run["conclusion"] == "failure":
            return "down"
    return None


def alert_message(previous: State | None, result: CheckResult, *, now: str) -> str | None:
    """보낼 글. 상태가 그대로면 None. 앞을 모르면 멈춘 경우만 알림 (놓치는 것보다 한 번 더 받는 게 나음)."""
    if not result.is_up and previous != "down":
        return f"🔴 [Pair n Care] 서버가 멈췄어요. 1분 간격으로 2번 불러도 안 됨 ({result.reason}) · {now} KST"
    if result.is_up and previous == "down":
        return f"🟢 [Pair n Care] 서버가 돌아왔어요 · {now} KST"
    return None


def github_get(path: str) -> Any:
    request = urllib.request.Request(
        f"https://api.github.com{path}",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
            "User-Agent": USER_AGENT,
        },
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
        return json.load(response)


def read_previous_state() -> State | None:
    """API를 못 읽으면 None (모름)."""
    repo = os.environ["GITHUB_REPOSITORY"]
    try:
        body = github_get(f"/repos/{repo}/actions/workflows/{WORKFLOW_FILE}/runs?per_page=10")
    except (*NETWORK_ERRORS, KeyError, ValueError) as error:  # ValueError : 깨진 JSON (JSONDecodeError)
        logger.warning("앞 실행을 읽지 못함 : %s", type(error).__name__)
        return None
    return previous_state(body["workflow_runs"], current_run_id=int(os.environ["GITHUB_RUN_ID"]))


def post_discord(message: str, *, sleep: Callable[[float], None] = time.sleep) -> bool:
    """SEND_TRIES번까지 보냄. 끝내 못 보내면 False."""
    request = urllib.request.Request(
        os.environ["DISCORD_ALERT_WEBHOOK"],
        data=json.dumps({"content": message}).encode(),
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
    )
    for attempt in range(1, SEND_TRIES + 1):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS):  # noqa: S310
                return True
        except NETWORK_ERRORS as error:
            logger.warning(
                "디스코드 알림 실패 %d/%d : %s", attempt, SEND_TRIES, type(error).__name__
            )  # 웹훅 주소는 찍지 않음
        if attempt < SEND_TRIES:
            sleep(SEND_RETRY_SECONDS)
    return False


def main() -> int:
    result = check_twice(os.environ["HEALTH_URL"])
    previous = read_previous_state()
    logger.info("앞 상태 : %s · 지금 : %s", previous or "모름", "정상" if result.is_up else f"멈춤 ({result.reason})")
    message = alert_message(previous, result, now=(datetime.now(UTC) + KST).strftime("%m-%d %H:%M"))
    is_sent = post_discord(message) if message else True
    if not result.is_up:
        return 1
    # "돌아왔어요"를 못 보냈으면 이번도 실패로 남겨서 다음 실행이 다시 보내게 함
    return 0 if is_sent else 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sys.exit(main())
