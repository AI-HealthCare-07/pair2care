"""Locust 부하 테스트 (4주차 멘토링 10번). 실제 화면을 여는 순서대로 읽기 API만 부름 → 데모 데이터는 안 바뀜.

실행 (의존성은 uvx로 그때만 받음, uv.lock 안 바뀜):
    read -s DEMO_PASSWORD && export DEMO_PASSWORD
    uvx --from locust locust -f scripts/locustfile.py --headless --host http://43.203.79.238 \
        --html /tmp/locust-report.html --csv /tmp/locust
    unset DEMO_PASSWORD

- 로그인은 시작할 때 한 번만 하고 토큰을 모든 가상 사용자가 같이 씀.
  로그인은 nginx에서 IP당 1분 30번(한꺼번에 10번)으로 막혀서, 사용자마다 로그인하면 로그인 제한을 재게 됨 (12/11 연타 테스트로 따로 확인)
- 단계: 5명 → 10명 → 20명, 단계마다 60초 (LOCUST_STEPS="5,10,20", LOCUST_STEP_SECONDS=60로 바꿈)
- 한 컴퓨터(한 IP)에서 보내서 nginx 전체 제한(IP당 초당 50번, 한꺼번에 150번)에 닿으면 429가 나옴.
  429는 서버가 느린 게 아니라 제한이 동작한 것이라 실패 이름을 "429 레이트 리밋"으로 따로 셈
- 비밀번호는 DEMO_PASSWORD 환경 변수로만 받고 어디에도 찍지 않음
- 지금 서버는 HTTP라 로그인 비밀번호와 토큰이 암호화 없이 감. 데모 계정 전용 비밀번호만 쓰고, HTTPS 주소가 생기면 --host를 바꿈
- 준비(로그인, 상세 화면 id 찾기)가 하나라도 실패하면 요청을 보내기 전에 멈춤. 목록이 정상으로 비어 있을 때만 그 상세 요청을 건너뜀
"""

import os
from datetime import date, timedelta
from typing import Any

import requests
from locust import HttpUser, LoadTestShape, between, events, task  # type: ignore[import-not-found]
from locust.exception import StopUser  # type: ignore[import-not-found]

DEMO_EMAIL = os.environ.get("DEMO_EMAIL", "demo@example.com")
STEPS = [int(users) for users in os.environ.get("LOCUST_STEPS", "5,10,20").split(",")]
STEP_SECONDS = int(os.environ.get("LOCUST_STEP_SECONDS", "60"))
if (
    STEP_SECONDS <= 0 or not STEPS or min(STEPS) <= 0
):  # 0이면 tick()에서 0으로 나눔, 음수면 단계가 거꾸로 감 (#415 CodeRabbit)
    raise SystemExit("LOCUST_STEP_SECONDS와 LOCUST_STEPS는 0보다 큰 수여야 해요.")

SHARED: dict[str, Any] = {"token": None, "ids": {}}


def first_id(
    session: requests.Session, base_url: str, path: str, key: str = "items", method: str | None = None
) -> int | None:
    response = session.get(base_url + path, timeout=10)
    if response.status_code != 200:  # 서버 오류를 빈 목록처럼 넘기면 상세 요청을 끝까지 건너뜀 (#415 CodeRabbit)
        raise SystemExit(f"준비 실패: {path} ({response.status_code})")
    rows = response.json().get(key) or []
    ids = [row["id"] for row in rows if isinstance(row, dict) and (method is None or row.get("method") == method)]
    return ids[0] if ids else None


@events.test_start.add_listener
def login_once(environment: Any, **_: Any) -> None:
    password = os.environ.get("DEMO_PASSWORD")
    if not password:
        raise SystemExit(
            "DEMO_PASSWORD 환경 변수가 없어요. read -s DEMO_PASSWORD && export DEMO_PASSWORD 먼저 해 주세요."
        )
    base_url = environment.host
    session = requests.Session()
    # 타임아웃, 연결 오류, 깨진 JSON도 멈춤. 일반 예외는 Locust가 기록만 하고 Bearer None으로 계속 보냄 (#415 CodeRabbit)
    try:
        response = session.post(
            base_url + "/api/v1/auth/login", json={"email": DEMO_EMAIL, "password": password}, timeout=10
        )
        if response.status_code != 200:
            raise SystemExit(f"데모 계정 로그인 실패 ({response.status_code})")
        token = response.json()["access_token"]
        session.headers["Authorization"] = f"Bearer {token}"
        ids = {
            "prediction": first_id(session, base_url, "/api/v1/risk-predictions/latest", "predictions", "MODEL"),
            "checkup": first_id(session, base_url, "/api/v1/checkup-records?limit=1"),
            "challenge": first_id(session, base_url, "/api/v1/challenges"),
        }
    except (requests.RequestException, ValueError, KeyError) as exc:
        raise SystemExit(f"준비 실패: {type(exc).__name__}") from exc
    SHARED["token"], SHARED["ids"] = token, ids


class AppUser(HttpUser):  # type: ignore[misc]
    """화면 하나를 열고 1~3초 보다가 다음 화면으로 (실제 사람처럼)."""

    wait_time = between(1, 3)

    def on_start(self) -> None:
        if not SHARED["token"]:  # 준비가 안 끝났으면 요청하지 않음
            raise StopUser()
        self.client.headers["Authorization"] = f"Bearer {SHARED['token']}"

    def get(self, name: str, path: str) -> None:
        with self.client.get(path, name=name, catch_response=True) as response:
            if response.status_code == 429:
                response.failure("429 레이트 리밋")
            elif response.status_code >= 500:
                response.failure(f"{response.status_code} 서버 오류")
            elif response.status_code >= 400:
                response.failure(f"{response.status_code}")

    @task(4)
    def open_home(self) -> None:
        """홈 : 내 정보, 오늘의 한 가지, 최근 예측, 요약 카드, 챌린지."""
        self.get("2-5 내 정보", "/api/v1/users/me")
        self.get("11-2 오늘의 한 가지", "/api/v1/recommendations/daily")
        self.get("5-2 최근 예측", "/api/v1/risk-predictions/latest")
        self.get("7-3 요약 카드", "/api/v1/dashboard/summary")
        self.get("8-9 챌린지 목록", "/api/v1/challenges?status=ACTIVE")

    @task(3)
    def open_records(self) -> None:
        """기록 탭 : 요약 카드, 걸음 그래프, 혈압 기록, 관리 지수 추이."""
        today = date.today()
        month_ago = today - timedelta(days=28)
        self.get("7-3 요약 카드", "/api/v1/dashboard/summary")
        self.get(
            "7-2 걸음 그래프(4주)",
            f"/api/v1/dashboard/logs?log_type=STEPS&from={month_ago}&to={today}&bucket=day",
        )
        self.get(
            "6-2 혈압 기록(4주)",
            f"/api/v1/health-logs?log_type=BLOOD_PRESSURE&from={month_ago}&to={today}",
        )
        self.get("7-1 관리 지수 추이(12주)", "/api/v1/dashboard/risk-trend?weeks=12")

    @task(2)
    def open_prediction(self) -> None:
        """결과 화면 : 최근 예측, 예측 상세, 검진 목록."""
        self.get("5-2 최근 예측", "/api/v1/risk-predictions/latest")
        if SHARED["ids"].get("prediction"):
            self.get("5-3 예측 상세", f"/api/v1/risk-predictions/{SHARED['ids']['prediction']}")
        self.get("4-2 검진 목록", "/api/v1/checkup-records?limit=20")

    @task(1)
    def open_challenge(self) -> None:
        """챌린지 상세."""
        if SHARED["ids"].get("challenge"):
            self.get("8-9 챌린지 상세", f"/api/v1/challenges/{SHARED['ids']['challenge']}")
        self.get("8-1 챌린지 기본 목록", "/api/v1/challenge-templates")


class StepShape(LoadTestShape):  # type: ignore[misc]
    """5명 → 10명 → 20명처럼 단계별로 늘리고, 단계마다 STEP_SECONDS초 유지."""

    def tick(self) -> tuple[int, float] | None:
        step = int(self.get_run_time() // STEP_SECONDS)
        if step >= len(STEPS):
            return None
        return STEPS[step], 5.0
