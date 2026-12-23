"""Locust 쓰기·AI 부하 테스트 (로컬 전용, 12/15 멘토링 : 쓰기와 AI 경로까지, 레이트 리밋 끈 것/켠 것, 처리량과 메모리 한계).

읽기 전용 scripts/locustfile.py와 따로 둠. 이 파일은 계정을 만들고 기록을 저장해서 **로컬 주소에서만** 돌아감 (운영 주소면 시작 전에 멈춤).

준비 (로컬)
    envs/.local.env에 LLM_MOCK_DELAY_MS=400 → docker compose up -d (ai-worker 포함, #450 LLM 모킹)
    다른 터미널에서 메모리 기록 : scripts/loadtest_docker_stats.sh > /tmp/docker-stats.csv

실행 (의존성은 uvx로 그때만 받음, uv.lock 안 바뀜)
    # 레이트 리밋 켠 것 (nginx 거침)
    uvx --from locust locust -f scripts/locustfile_write.py --headless --host http://localhost \
        --html /tmp/locust-write-on.html --csv /tmp/locust-write-on
    # 레이트 리밋 끈 것 (FastAPI로 바로)
    uvx --from locust locust -f scripts/locustfile_write.py --headless --host http://localhost:8000 \
        --html /tmp/locust-write-off.html --csv /tmp/locust-write-off

- 시작할 때 테스트 계정 LOCUST_ACCOUNTS개(기본 20)를 가입시킴 : loadtest-<실행 id>-<번호>@example.com, 비밀번호는 실행마다
  새로 만들고 어디에도 찍지 않음. 가입 응답이 토큰을 줘서 로그인 제한(IP당 1분 30번)을 안 거침
- 챗봇 하루 50번 제한이 사용자당이라 계정을 나눠 씀 (가상 사용자 i는 계정 i % LOCUST_ACCOUNTS)
- 챗봇은 질문(13-1) → 답(13-2)을 0.5초마다 확인해서 "13 챗봇 왕복"으로 따로 셈 (워커 처리 시간까지)
- 식단(10-1)은 사진 올리기 → 실제 분류 모델(DINOv3) 추론 → 10-4에서 COMPLETED/FAILED까지를 "10 식단 왕복"으로 셈
  (12/16 멘토링 정리 7번 : 식단 분류는 실제로). 로컬은 MEAL_STORAGE=local이라 R2를 안 거침.
  사진은 LOCUST_MEAL_IMAGE=<음식 사진 경로>로 줌 (사전 점검 : 224px 이상, 흐리거나 어둡지 않게, 얼굴 없이). 없으면 식단 작업만 건너뜀
- 결과지 인식(4-6)은 CLOVA OCR(외부 API)도 불러서 이번엔 뺌 (LLM 모킹은 LLM만 대신함)
- 단계 : 5명 → 10명 → 20명, 단계마다 60초 (LOCUST_STEPS, LOCUST_STEP_SECONDS)
- 작업마다 태그 : write(6-1 저장), read(7-3, 6-2 화면), chat(13 챗봇 왕복), meal(10 식단 왕복)
  API 한계만 볼 때 (워커 줄 빼고, 모킹·워커 없이) : LOCUST_STEPS=50,100,200 ... --exclude-tags chat meal
  (12/17 : 20명에서 워커 줄이 이미 끝없이 길어져서, 사람을 더 늘리면 챗봇·식단은 시간 초과만 쌓임)
"""

import itertools
import os
import secrets
import time
from datetime import datetime, timedelta
from typing import Any, Final
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import requests
from locust import HttpUser, LoadTestShape, between, events, tag, task  # type: ignore[import-not-found]
from locust.exception import StopUser  # type: ignore[import-not-found]

LOCAL_HOSTS: Final = {"localhost", "127.0.0.1", "host.docker.internal"}
KST: Final = ZoneInfo("Asia/Seoul")  # 서버가 조회 날짜를 KST로 봄 (app/services/health_logs.py)
ACCOUNTS = int(os.environ.get("LOCUST_ACCOUNTS", "20"))
STEPS = [int(users) for users in os.environ.get("LOCUST_STEPS", "5,10,20").split(",")]
STEP_SECONDS = int(os.environ.get("LOCUST_STEP_SECONDS", "60"))
if STEP_SECONDS <= 0 or not STEPS or min(STEPS) <= 0 or ACCOUNTS <= 0:
    raise SystemExit("LOCUST_STEP_SECONDS, LOCUST_STEPS, LOCUST_ACCOUNTS는 0보다 큰 수여야 해요.")

TERMS_VERSION: Final = "v1.2"  # app/core/config.py TERMS_VERSION과 같아야 함 (다르면 가입 409)
CHAT_QUESTIONS: Final = ("이번 주 혈압 어땠어?", "지난주 걸음 수 어땠어?", "이번 주에 기록 안 한 날 있어?")
# 실제 화면은 SSE 신호를 기다리고 3초마다 다시 봄. 여기선 왕복 시간을 0.5초 단위로 재려고 더 자주 봄
# → 13-2 요청이 실제보다 약 6배 많음 (읽기 부하를 넉넉히 잡는 쪽, docs/load-test.md)
CHAT_POLL_SECONDS: Final = 0.5
CHAT_TIMEOUT_SECONDS: Final = 30.0
MEAL_POLL_SECONDS: Final = 1.0
MEAL_TIMEOUT_SECONDS: Final = 60.0  # 첫 식단 작업은 모델 로드(몇 초)까지 들어감
REQUEST_TIMEOUT_SECONDS: Final = 10.0  # 요청 하나가 응답 없이 멈춰도 가상 사용자가 갇히지 않게
MEAL_IMAGE_PATH = os.environ.get("LOCUST_MEAL_IMAGE", "")

SHARED: dict[str, Any] = {"tokens": [], "meal_image": None}
NEXT_USER = itertools.count()


def is_local(host: str) -> bool:
    """로컬 주소만. 역슬래시나 user@가 섞이면 요청 라이브러리가 다른 호스트로 볼 수 있어서 막음 (CodeRabbit)."""
    if "\\" in host or "@" in host:
        return False
    return (urlparse(host).hostname or "") in LOCAL_HOSTS


def test_password() -> str:
    # 2-1 규칙 : 8자 이상, 영문·숫자·특수문자 각 1개 이상
    return f"Lt{secrets.token_hex(8)}9!"


def signup_body(email: str, password: str) -> dict[str, Any]:
    return {
        "email": email,
        "password": password,
        "nickname": "부하테스트",
        "gender": "MALE",
        "birthday": "1980-01-01",
        "consents": [
            {"agreement": kind, "version": TERMS_VERSION, "is_agreed": True}
            for kind in ("TERMS", "PRIVACY", "SENSITIVE_HEALTH")
        ],
    }


@events.test_start.add_listener
def create_accounts(environment: Any, **_: Any) -> None:
    if not is_local(environment.host or ""):
        raise SystemExit(
            "쓰기 부하 테스트는 로컬 주소(localhost)에서만 돌려요. 운영은 scripts/locustfile.py(읽기 전용)를 써 주세요."
        )
    run_id = secrets.token_hex(3)
    tokens = []
    try:
        for number in range(ACCOUNTS):
            email = f"loadtest-{run_id}-{number}@example.com"
            response = requests.post(
                environment.host + "/api/v1/auth/signup", json=signup_body(email, test_password()), timeout=10
            )
            if response.status_code != 201:
                raise SystemExit(f"테스트 계정 가입 실패 ({response.status_code})")
            tokens.append(response.json()["access_token"])
    except (requests.RequestException, ValueError, KeyError) as exc:
        raise SystemExit(f"준비 실패: {type(exc).__name__}") from exc
    SHARED["tokens"] = tokens
    if MEAL_IMAGE_PATH:
        try:
            with open(MEAL_IMAGE_PATH, "rb") as image:
                SHARED["meal_image"] = (os.path.basename(MEAL_IMAGE_PATH), image.read())
        except OSError as exc:
            raise SystemExit(f"LOCUST_MEAL_IMAGE를 읽지 못했어요 ({type(exc).__name__})") from exc


class AppUser(HttpUser):  # type: ignore[misc]
    """기록하고, 챗봇에 묻고, 화면을 여는 사용자."""

    wait_time = between(1, 3)

    def on_start(self) -> None:
        if not SHARED["tokens"]:
            raise StopUser()
        token = SHARED["tokens"][next(NEXT_USER) % len(SHARED["tokens"])]
        self.client.headers["Authorization"] = f"Bearer {token}"

    def round_trip(self, name: str, started: float, started_wall: float, status: str) -> None:
        """올리기부터 결과까지 걸린 시간을 따로 셈 (워커 대기와 처리 포함). 시도마다 정확히 한 번 부름.

        started_at은 시작한 벽시계 시각 (끝난 시각이면 시간 순 그래프가 밀림, 지연 리뷰)
        """
        events.request.fire(
            request_type="ROUND",
            name=name,
            response_time=(time.perf_counter() - started) * 1000,
            response_length=0,
            exception=None if status == "COMPLETED" else RuntimeError(f"상태 {status}"),
            context={},
            started_at=started_wall,
        )

    def check(self, response: Any, ok: tuple[int, ...]) -> None:
        if response.status_code == 429:
            response.failure("429 레이트 리밋")
        elif response.status_code >= 500:
            response.failure(f"{response.status_code} 서버 오류")
        elif response.status_code not in ok:
            response.failure(f"{response.status_code}")

    @task(3)
    @tag("write")
    def save_blood_pressure(self) -> None:
        """6-1 기록 저장 (쓰기). 값은 정상 범위 안에서."""
        body = {
            "log_type": "BLOOD_PRESSURE",
            "value": 118 + secrets.randbelow(20),
            "value2": 76 + secrets.randbelow(10),
        }
        with self.client.post(
            "/api/v1/health-logs", json=body, name="6-1 혈압 저장", catch_response=True, timeout=REQUEST_TIMEOUT_SECONDS
        ) as response:
            self.check(response, (200, 201))

    @task(3)
    @tag("read")
    def open_records(self) -> None:
        """방금 쓴 기록을 읽는 화면 (7-3 요약, 6-2 혈압 2주)."""
        today = datetime.now(KST).date()
        with self.client.get(
            "/api/v1/dashboard/summary", name="7-3 요약 카드", catch_response=True, timeout=REQUEST_TIMEOUT_SECONDS
        ) as response:
            self.check(response, (200,))
        path = f"/api/v1/health-logs?log_type=BLOOD_PRESSURE&from={today - timedelta(days=13)}&to={today}"
        with self.client.get(
            path, name="6-2 혈압 기록(2주)", catch_response=True, timeout=REQUEST_TIMEOUT_SECONDS
        ) as response:
            self.check(response, (200,))

    @task(2)
    @tag("chat")
    def ask_chatbot(self) -> None:
        """13-1 질문 → 13-2 답이 COMPLETED/FAILED가 될 때까지 확인. 왕복 시간을 따로 셈."""
        started, started_wall = time.perf_counter(), time.time()
        self.round_trip("13 챗봇 왕복(질문~답)", started, started_wall, self.chat_status(started))

    def chat_status(self, started: float) -> str:
        """질문부터 답까지 돌고 마지막 상태를 돌려줌. 요청이 실패하면 "HTTP <코드>"로 왕복 실패에 셈 (CodeRabbit)."""
        body = {"question": secrets.choice(CHAT_QUESTIONS), "history": []}
        with self.client.post(
            "/api/v1/chat/questions", json=body, name="13-1 질문", catch_response=True, timeout=REQUEST_TIMEOUT_SECONDS
        ) as response:
            self.check(response, (200, 202))
            if response.status_code != 202:
                return f"HTTP {response.status_code}"
            task_id = response.json()["task_id"]
        status = "PENDING"
        while status == "PENDING" and time.perf_counter() - started < CHAT_TIMEOUT_SECONDS:
            time.sleep(CHAT_POLL_SECONDS)
            with self.client.get(
                f"/api/v1/chat/answers/{task_id}",
                name="13-2 답 확인",
                catch_response=True,
                timeout=REQUEST_TIMEOUT_SECONDS,
            ) as response:
                self.check(response, (200,))
                if response.status_code != 200:
                    return f"HTTP {response.status_code}"
                status = response.json()["status"]
        return status if status != "PENDING" else "시간 초과"

    @task(1)
    @tag("meal")
    def upload_meal(self) -> None:
        """10-1 사진 올리기 → 워커가 실제 모델로 분류 → 10-4가 COMPLETED/FAILED가 될 때까지 확인."""
        if SHARED["meal_image"] is None:
            return
        started, started_wall = time.perf_counter(), time.time()
        self.round_trip("10 식단 왕복(사진~분류)", started, started_wall, self.meal_status(started))

    def meal_status(self, started: float) -> str:
        """사진 올리기부터 분류 끝까지 돌고 마지막 상태를 돌려줌. 요청 실패도 왕복 실패로 셈."""
        name, image = SHARED["meal_image"]
        files = {"image": (name, image, "image/jpeg")}
        with self.client.post(
            "/api/v1/meals", files=files, name="10-1 식단 사진", catch_response=True, timeout=REQUEST_TIMEOUT_SECONDS
        ) as response:
            self.check(response, (202,))
            if response.status_code != 202:
                return f"HTTP {response.status_code}"
            meal_id = response.json()["meal_id"]
        status = "PENDING"
        while status in ("PENDING", "PROCESSING") and time.perf_counter() - started < MEAL_TIMEOUT_SECONDS:
            time.sleep(MEAL_POLL_SECONDS)
            with self.client.get(
                f"/api/v1/meals/{meal_id}", name="10-4 식단 확인", catch_response=True, timeout=REQUEST_TIMEOUT_SECONDS
            ) as response:
                self.check(response, (200,))
                if response.status_code != 200:
                    return f"HTTP {response.status_code}"
                status = response.json()["status"]
        return status if status not in ("PENDING", "PROCESSING") else "시간 초과"


class StepShape(LoadTestShape):  # type: ignore[misc]
    """5명 → 10명 → 20명처럼 단계별로 늘리고, 단계마다 STEP_SECONDS초 유지."""

    def tick(self) -> tuple[int, float] | None:
        step = int(self.get_run_time() // STEP_SECONDS)
        if step >= len(STEPS):
            return None
        return STEPS[step], 5.0
