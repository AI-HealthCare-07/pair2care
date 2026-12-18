"""API 응답 시간 점검 (REQ-NFR-016: 전체 API P95 3초 이내).

데모 시드(scripts/seed_demo.py)를 넣은 서버에 실제 HTTP로 요청해서 API마다 P50·P95·최대를 잼.
기본은 화면이 부르는 읽기 API 전부(2·3·4·5·6·7·8·11장 + 로그인). --mine-only면 3~7장(예측·기록·대시보드)만.
출력은 집계 숫자만 (응답 본문·건강정보는 찍지 않음).

실행 (레포 루트, 서버가 떠 있는 상태):
    DEMO_PASSWORD='시드 때 정한 비밀번호' uv run python -m scripts.measure_latency                # 읽기 API 전부 (기본 30번씩)
    DEMO_PASSWORD='시드 때 정한 비밀번호' uv run python -m scripts.measure_latency --mine-only    # 3~7장만
    DEMO_PASSWORD='시드 때 정한 비밀번호' uv run python -m scripts.measure_latency --with-writes  # 3-1·6-1 저장도 (행이 쌓임 → 끝나면 시드 다시)
    DEMO_PASSWORD='시드 때 정한 비밀번호' uv run python -m scripts.measure_latency --concurrency 10  # 동시 요청 부하 테스트

- 주소는 BASE_URL 환경 변수, 없으면 http://localhost (nginx 경유, 실제 화면과 같은 길)
- 첫 요청 1번은 준비 운동으로 빼고 잼 (모델 파일 읽기·연결 만들기)
- 상세 API(3-5·4-3·5-3·8-9 상세)는 넣을 ID를 목록에서 찾고, 못 찾으면(목록이 비었거나 실패) 표에 "대상 없음"으로 남김.
  ID 찾기가 실패해도 측정은 계속하고, 실패한 목록 API는 측정 표에 오류로 나옴
- 11-2 오늘의 한 가지는 저장본이 없으면 404가 정상 응답이라 오류로 세지 않음 (api.md 11-2).
  그 문구가 아닌 404(주소가 없어서 나는 404 등)는 오류로 셈
- 짝꿍(8-2~8-6)·식단(10장)·알림(12장)은 develop에 API가 생기면 여기 추가
- --concurrency N: API마다 N개씩 동시에 보내서 재는 부하 테스트 (기본 1 = 차례로, #250 리뷰 "부하 테스트는 12/30에").
  같은 데모 계정 한 명이 동시에 보내는 방식이라 "N명이 동시에 쓰는 상황"의 근사치. --with-writes와 같이 쓰면 행이 N배로 쌓임
"""

import argparse
import asyncio
import math
import os
import statistics
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Final
from zoneinfo import ZoneInfo

import httpx

from app.services.survey.questions import SURVEY_VERSION
from scripts.seed_demo import DEMO_EMAIL, read_demo_password

P95_LIMIT_MS: Final = 3000
DEFAULT_REPEAT: Final = 30
KST: Final = ZoneInfo("Asia/Seoul")


@dataclass(frozen=True)
class Target:
    name: str  # api.md 번호 + 이름
    method: str
    path: str | None  # None이면 넣을 ID를 못 찾아 "대상 없음"
    body: Callable[[int], dict[str, Any]] | None = None  # 몇 번째 요청인지 받아서 본문 (쓰기 API용)
    ok_not_found_detail: str | None = None  # 이 문구의 404는 정상 응답 (예: 11-2 저장본 없음)


@dataclass(frozen=True)
class DemoIds:
    """상세 API에 넣을 데모 사용자의 행 ID (못 찾으면 None → 그 API는 "대상 없음")."""

    prediction_id: int | None
    checkup_id: int | None
    profile_id: int | None
    challenge_id: int | None


@dataclass(frozen=True)
class Result:
    name: str
    count: int
    p50_ms: float
    p95_ms: float
    max_ms: float
    errors: int
    is_skipped: bool = False  # 넣을 ID를 못 찾아 재지 않음


def detail_path(template: str, row_id: int | None) -> str | None:
    return template.format(row_id) if row_id is not None else None


def percentile(values: list[float], ratio: float) -> float:
    """최근접 순위 백분위 (표본이 30개 안팎이라 보간 없이)."""
    ordered = sorted(values)
    # 올림 (30개면 P95는 29번째). round()는 28.5를 28로 내려서 느린 값 하나를 놓칠 수 있음 (#250 CodeRabbit)
    rank = max(1, math.ceil(round(ratio * len(ordered), 9)))  # 0.95 × 20 같은 부동소수 오차로 한 칸 밀리지 않게
    return ordered[rank - 1]


def summarize(name: str, elapsed_ms: list[float], errors: int) -> Result:
    if not elapsed_ms:
        return Result(name, 0, 0.0, 0.0, 0.0, errors)
    return Result(
        name=name,
        count=len(elapsed_ms),
        p50_ms=statistics.median(elapsed_ms),
        p95_ms=percentile(elapsed_ms, 0.95),
        max_ms=max(elapsed_ms),
        errors=errors,
    )


DAILY_NOT_FOUND_DETAIL: Final = "저장된 오늘의 추천이 없어요."  # app/services/recommendations.py 11-2


def is_error(target: Target, status_code: int, detail: str | None = None) -> bool:
    if status_code == httpx.codes.NOT_FOUND and target.ok_not_found_detail is not None:
        return detail != target.ok_not_found_detail
    return status_code >= httpx.codes.BAD_REQUEST


def detail_of(response: httpx.Response) -> str | None:
    try:
        body = response.json()
    except ValueError:
        return None
    detail = body.get("detail") if isinstance(body, dict) else None  # null·[] 본문도 오류로 셈
    return detail if isinstance(detail, str) else None


def read_targets(today: date, ids: DemoIds) -> list[Target]:
    """3~7장 (예측·기록·대시보드)."""
    monday = today - timedelta(days=today.weekday())
    month_ago = today - timedelta(days=28)
    targets = [
        Target("3-2 최근 설문", "GET", "/api/v1/health-profiles/latest"),
        Target("3-6 설문 문항", "GET", "/api/v1/health-profiles/questions?kind=WEEKLY"),
        Target("4-2 검진 목록", "GET", "/api/v1/checkup-records?limit=20"),
        Target("5-2 최근 예측", "GET", "/api/v1/risk-predictions/latest"),
        Target("5-3 예측 상세", "GET", detail_path("/api/v1/risk-predictions/{}", ids.prediction_id)),
        Target(
            "5-4 습관 시뮬레이션",
            "POST",
            "/api/v1/risk-predictions/simulate",
            body=lambda _: {"changes": {"weight_kg": 76.0, "alcohol_frequency": 2}},
        ),
        Target(
            "6-2 기록 조회(혈압 4주)", "GET", f"/api/v1/health-logs?log_type=BLOOD_PRESSURE&from={month_ago}&to={today}"
        ),
        Target("6-5 주간 기록 조회", "GET", f"/api/v1/health-logs/weekly/{monday}"),
        Target("7-1 관리 지수 추이(12주)", "GET", "/api/v1/dashboard/risk-trend?weeks=12"),
        Target(
            "7-2 항목별 그래프(걸음 일별)",
            "GET",
            f"/api/v1/dashboard/logs?log_type=STEPS&from={month_ago}&to={today}&bucket=day",
        ),
        Target("7-3 요약 카드", "GET", "/api/v1/dashboard/summary"),
    ]
    targets.insert(3, Target("4-3 검진 한 건", "GET", detail_path("/api/v1/checkup-records/{}", ids.checkup_id)))
    targets.insert(2, Target("3-5 설문 한 건", "GET", detail_path("/api/v1/health-profiles/{}", ids.profile_id)))
    targets.insert(1, Target("3-3 설문 이력", "GET", "/api/v1/health-profiles?kind=WEEKLY&limit=20"))
    return targets


def team_read_targets(ids: DemoIds, password: str) -> list[Target]:
    """2·8·11장과 로그인 (화면이 부르는 읽기 API). 로그인은 last_login만 바뀜."""
    targets = [
        Target(
            "2-2 로그인",
            "POST",
            "/api/v1/auth/login",
            body=lambda _: {"email": DEMO_EMAIL, "password": password},
        ),
        Target("2-5 내 정보", "GET", "/api/v1/users/me"),
        Target("2-6 약관 동의 조회", "GET", "/api/v1/users/me/consents"),
        Target("8-1 챌린지 기본 목록", "GET", "/api/v1/challenge-templates"),
        Target("8-9 챌린지 목록", "GET", "/api/v1/challenges?status=ACTIVE"),
        Target(
            "11-2 오늘의 한 가지 조회",
            "GET",
            "/api/v1/recommendations/daily",
            ok_not_found_detail=DAILY_NOT_FOUND_DETAIL,
        ),
        Target("11-8 다음 챌린지 추천", "GET", "/api/v1/recommendations/challenges/next"),
    ]
    targets.insert(5, Target("8-9 챌린지 상세", "GET", detail_path("/api/v1/challenges/{}", ids.challenge_id)))
    return targets


def write_targets() -> list[Target]:
    """저장 API. 3-1은 예측까지 하는 가장 무거운 요청이라 따로 잼."""
    return [
        Target(
            "3-1 재설문 저장(+예측)",
            "POST",
            "/api/v1/health-profiles",
            body=lambda i: {
                "kind": "WEEKLY",
                "survey_version": SURVEY_VERSION,
                "weight_kg": 79.5 - 0.1 * (i % 10),
                "waist_cm": 92.0,
                "alcohol_ever": 2,
                "alcohol_frequency": 2,
                "alcohol_amount": 1,
                "binge_frequency": 1,
                "smoking_lifetime": 2,
                "smoking_current": 3,
                "heated_tobacco": 8,  # 17, 18번은 매주 물음 (12/16)
                "liquid_ecig": 8,
                "is_hypertension_diagnosed": False,
                "is_diabetes_diagnosed": False,
            },
        ),
        Target(
            "6-1 일일 기록 저장(혈압)",
            "POST",
            "/api/v1/health-logs",
            body=lambda i: {"log_type": "BLOOD_PRESSURE", "value": 128 + i % 5, "value2": 82},
        ),
    ]


async def login(client: httpx.AsyncClient, password: str) -> None:
    response = await client.post("/api/v1/auth/login", json={"email": DEMO_EMAIL, "password": password})
    if response.status_code != httpx.codes.OK:
        raise SystemExit(f"데모 사용자 로그인 실패 ({response.status_code}): 시드를 먼저 넣었는지 확인")
    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"


async def first_listed_id(
    client: httpx.AsyncClient, path: str, key: str = "items", method: str | None = None
) -> int | None:
    """목록 API에서 첫 행 ID. 실패·빈 목록·모양이 다르면 None (측정은 계속, 그 목록 API는 표에 오류로 나옴)."""
    try:
        response = await client.get(path)
        rows = response.json().get(key) if response.status_code == httpx.codes.OK else None
    except (httpx.HTTPError, ValueError, AttributeError):
        return None
    if not isinstance(rows, list):
        return None
    ids = [row["id"] for row in rows if isinstance(row, dict) and (method is None or row.get("method") == method)]
    return ids[0] if ids else None


async def find_ids(client: httpx.AsyncClient, *, with_challenge: bool) -> DemoIds:
    """with_challenge=False(--mine-only)면 챌린지 목록은 부르지 않음 (3~7장 측정이 챌린지 API에 안 걸리게).

    챌린지 상세는 상태와 상관없이 내가 초대받았거나 참여 중이면 볼 수 있어서 상태로 거르지 않음.
    """
    return DemoIds(
        prediction_id=await first_listed_id(client, "/api/v1/risk-predictions/latest", "predictions", "MODEL"),
        checkup_id=await first_listed_id(client, "/api/v1/checkup-records?limit=1"),
        profile_id=await first_listed_id(client, "/api/v1/health-profiles?limit=1"),
        challenge_id=await first_listed_id(client, "/api/v1/challenges") if with_challenge else None,
    )


async def timed_request(client: httpx.AsyncClient, target: Target, index: int) -> tuple[float, httpx.Response]:
    """요청 하나를 보내고 걸린 시간(ms)과 응답."""
    body = target.body(index) if target.body else None
    started = time.perf_counter()
    response = await client.request(target.method, target.path or "", json=body)
    return (time.perf_counter() - started) * 1000, response


async def measure(client: httpx.AsyncClient, target: Target, repeat: int, concurrency: int = 1) -> Result:
    """첫 요청 1번은 준비 운동으로 빼고, 나머지 repeat번을 concurrency개씩 동시에 보내서 각각 잼."""
    if target.path is None:
        return Result(target.name, 0, 0.0, 0.0, 0.0, 0, is_skipped=True)
    await timed_request(client, target, 0)  # 준비 운동
    elapsed_ms: list[float] = []
    errors = 0
    for start in range(1, repeat + 1, concurrency):
        batch = range(start, min(start + concurrency, repeat + 1))
        for took, response in await asyncio.gather(*(timed_request(client, target, i) for i in batch)):
            detail = detail_of(response) if response.status_code == httpx.codes.NOT_FOUND else None
            if is_error(target, response.status_code, detail):
                errors += 1
                continue
            elapsed_ms.append(took)
    return summarize(target.name, elapsed_ms, errors)


def report(results: list[Result]) -> str:
    lines = [
        f"| API | 횟수 | P50 (ms) | P95 (ms) | 최대 (ms) | 오류 | {P95_LIMIT_MS // 1000}초 이내 |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in results:
        if r.is_skipped:
            lines.append(f"| {r.name} | 0 | - | - | - | - | 대상 없음 |")
            continue
        verdict = "✅" if r.count and r.p95_ms <= P95_LIMIT_MS and r.errors == 0 else "❌"
        lines.append(
            f"| {r.name} | {r.count} | {r.p50_ms:.0f} | {r.p95_ms:.0f} | {r.max_ms:.0f} | {r.errors} | {verdict} |"
        )
    return "\n".join(lines)


def client_limits(concurrency: int) -> httpx.Limits:
    """동시 요청 수만큼 연결을 열 수 있게 (httpx 기본 100개를 넘기면 나머지가 연결을 기다려서 대기 시간이 섞임, #253 CodeRabbit)."""
    return httpx.Limits(max_connections=max(100, concurrency), max_keepalive_connections=max(20, concurrency))


async def main() -> None:
    parser = argparse.ArgumentParser(description="API 응답 시간 점검 (REQ-NFR-016)")
    parser.add_argument("--repeat", type=int, default=DEFAULT_REPEAT)
    parser.add_argument("--mine-only", action="store_true", help="3~7장(예측·기록·대시보드)만 잼")
    parser.add_argument("--with-writes", action="store_true", help="3-1·6-1 저장도 잼 (데모 사용자에 행이 쌓임)")
    parser.add_argument("--concurrency", type=int, default=1, help="API마다 동시에 보낼 요청 수 (부하 테스트)")
    args = parser.parse_args()
    if args.concurrency < 1:
        raise SystemExit("--concurrency는 1 이상이어야 해요.")

    password = read_demo_password()  # 없으면 요청 보내기 전에 멈춤 (시드와 같은 규칙)
    base_url = os.environ.get("BASE_URL", "http://localhost")
    async with httpx.AsyncClient(base_url=base_url, timeout=30, limits=client_limits(args.concurrency)) as client:
        await login(client, password)
        ids = await find_ids(client, with_challenge=not args.mine_only)
        targets = read_targets(datetime.now(KST).date(), ids)
        if not args.mine_only:
            targets = team_read_targets(ids, password) + targets
        if args.with_writes:
            targets += write_targets()
        results = [await measure(client, target, args.repeat, args.concurrency) for target in targets]

    how = "차례로" if args.concurrency == 1 else f"{args.concurrency}개씩 동시에"
    print(f"\n{base_url} · API마다 {args.repeat}번, {how} (첫 요청 제외)\n")
    print(report(results))


if __name__ == "__main__":
    asyncio.run(main())
