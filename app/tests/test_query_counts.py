"""데이터가 쌓여도 조회 API의 SQL 수가 늘지 않는지 (N+1 재발 방지, #235 후속).

데모 시드 사용자로 조회 API마다 SQL 수를 센 뒤, 검진·기록·예측·챌린지 체크를 더 쌓고 다시 셈.
SQL 수 자체는 DB(MySQL·SQLite)마다 다를 수 있어서 "쌓기 전과 같은지"만 봄 (가상 데이터, 테스트 DB).
"""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise import connections
from tortoise.contrib.test import TestCase

from app.main import app
from app.services.health_log_rules import KST
from app.services.survey.questions import SURVEY_VERSION
from scripts.seed_demo import DEMO_EMAIL, seed

PASSWORD = "Demo1234!"

# 화면이 자주 부르는 조회 API. add_more_data가 넣는 데이터가 각 조회 대상에 실제로 들어가야 비교가 의미 있음
READ_PATHS = (
    "/api/v1/health-profiles?limit=20",
    "/api/v1/checkup-records?limit=20",
    "/api/v1/risk-predictions/latest",
    "/api/v1/health-logs?log_type=BLOOD_PRESSURE&from={month_ago}&to={today}",
    "/api/v1/health-logs?log_type=EXERCISE&from={month_ago}&to={today}",  # 칼로리용 체중 조회 (6-0-1)
    "/api/v1/dashboard/risk-trend?weeks=12",
    "/api/v1/dashboard/logs?log_type=BLOOD_PRESSURE&from={month_ago}&to={today}&bucket=day",
    "/api/v1/dashboard/summary",
    "/api/v1/challenges?status=ACTIVE",
)

# 3-1 재설문 (데모 사용자는 술 마심·담배 안 피움, 진단 없음)
WEEKLY_SURVEY = {
    "kind": "WEEKLY",
    "survey_version": SURVEY_VERSION,
    "weight_kg": 78.5,
    "waist_cm": 92.0,
    "alcohol_ever": 2,
    "alcohol_frequency": 2,
    "alcohol_amount": 1,
    "binge_frequency": 1,
    "smoking_lifetime": 2,
    "smoking_current": 3,
    "heated_tobacco": 8,
    "liquid_ecig": 8,
    "is_hypertension_diagnosed": False,
    "is_diabetes_diagnosed": False,
}

QUERY_METHODS = ("execute_query", "execute_query_dict", "execute_insert", "execute_many")


@asynccontextmanager
async def count_queries() -> AsyncIterator[list[int]]:
    """이 안에서 나간 SQL 수를 센다 (테스트 DB 연결 클래스의 실행 함수를 감쌈)."""
    client_class = type(connections.all()[0])
    counter = [0]

    def counting(original: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
        async def wrapped(self: Any, *args: Any, **kwargs: Any) -> Any:
            counter[0] += 1
            return await original(self, *args, **kwargs)

        return wrapped

    patches = [patch.object(client_class, name, counting(getattr(client_class, name))) for name in QUERY_METHODS]
    for item in patches:
        item.start()
    try:
        yield counter
    finally:
        for item in patches:
            item.stop()


async def query_counts(client: AsyncClient, paths: list[str]) -> tuple[dict[str, int], dict[str, int]]:
    """경로마다 (SQL 수, 응답 목록 길이). 목록 길이로 데이터가 실제로 늘었는지 확인함."""
    counts, sizes = {}, {}
    for path in paths:
        async with count_queries() as counter:
            response = await client.get(path)
        assert response.status_code == status.HTTP_200_OK, path
        counts[path] = counter[0]
        body = response.json()
        items = body.get("items", body.get("points")) if isinstance(body, dict) else None
        if isinstance(items, list):
            sizes[path] = len(items)
    return counts, sizes


async def add_more_data(client: AsyncClient, today: Any) -> None:
    """재설문 1건, 검진 2건(예측도 같이 쌓임), 혈압 기록 3건(기록 없던 날), 강도 있는 운동 2건과 체중 1건,
    챌린지 1개와 체크 1건을 더 넣음."""
    response = await client.post("/api/v1/health-profiles", json=WEEKLY_SURVEY)
    assert response.status_code == status.HTTP_201_CREATED
    for days_ago, systolic in ((3, 128), (1, 134)):
        response = await client.post(
            "/api/v1/checkup-records",
            json={
                "checked_on": (today - timedelta(days=days_ago)).isoformat(),
                "systolic_bp": systolic,
                "diastolic_bp": 84,
            },
        )
        assert response.status_code == status.HTTP_201_CREATED
    # 7-2 일별 그래프 점도 늘게, 혈압 기록이 없는 날을 골라 3건 넣음
    logs = await client.get(f"/api/v1/health-logs?log_type=BLOOD_PRESSURE&from={today - timedelta(days=28)}&to={today}")
    logged_days = {item["measured_at"][:10] for item in logs.json()["items"]}
    empty_days = [
        day for day in (today - timedelta(days=n) for n in range(1, 28)) if day.isoformat() not in logged_days
    ]
    for day, systolic in zip(empty_days[:3], (126, 131, 129), strict=True):
        response = await client.post(
            "/api/v1/health-logs",
            json={
                "log_type": "BLOOD_PRESSURE",
                "value": systolic,
                "value2": 82,
                "measured_at": f"{day.isoformat()}T08:00:00+09:00",
            },
        )
        assert response.status_code == status.HTTP_201_CREATED
    # 칼로리를 낼 수 있는 운동 (기록마다 체중을 따로 조회하면 쿼리 수가 늘어남)
    for days_ago, intensity in ((2, "MODERATE"), (1, "VIGOROUS")):
        day = today - timedelta(days=days_ago)
        response = await client.post(
            "/api/v1/health-logs",
            json={"log_type": "EXERCISE", "value": 40, "intensity": intensity, "measured_at": f"{day}T19:00:00+09:00"},
        )
        assert response.status_code == status.HTTP_201_CREATED
    response = await client.post(
        "/api/v1/health-logs",
        json={"log_type": "WEIGHT", "value": 72.5, "measured_at": f"{today - timedelta(days=2)}T07:00:00+09:00"},
    )
    assert response.status_code == status.HTTP_201_CREATED
    response = await client.post("/api/v1/challenges", json={"title": "물 6잔", "times_per_week": 3, "mode": "SOLO"})
    assert response.status_code == status.HTTP_201_CREATED
    response = await client.post(f"/api/v1/challenges/{response.json()['id']}/checks", json={})
    assert response.status_code == status.HTTP_201_CREATED


class TestQueryCounts(TestCase):
    async def test_read_apis_do_not_query_more_as_data_grows(self) -> None:
        now = datetime.now(KST)
        today = now.date()
        await seed(now, PASSWORD)
        paths = [path.format(today=today, month_ago=today - timedelta(days=28)) for path in READ_PATHS]

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            login = await client.post("/api/v1/auth/login", json={"email": DEMO_EMAIL, "password": PASSWORD})
            client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"

            before, sizes_before = await query_counts(client, paths)
            await add_more_data(client, today)
            after, sizes_after = await query_counts(client, paths)

        assert all(count > 0 for count in before.values())  # 세는 장치가 실제로 동작함
        grown = {path for path in sizes_before if sizes_after[path] > sizes_before[path]}
        # 목록을 주는 조회(3-3·4-2·6-2·7-2·8-9)는 데이터가 실제로 늘어난 상태에서 비교함
        assert set(sizes_before) - grown == set(), {
            path: (sizes_before[path], sizes_after[path]) for path in sizes_before
        }
        assert after == before
