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
from scripts.seed_demo import DEMO_EMAIL, seed

PASSWORD = "Demo1234!"

# 화면이 자주 부르는 조회 API (8-9 목록은 #237 머지 뒤 추가)
READ_PATHS = (
    "/api/v1/health-profiles?limit=20",
    "/api/v1/checkup-records?limit=20",
    "/api/v1/risk-predictions/latest",
    "/api/v1/health-logs?log_type=BLOOD_PRESSURE&from={month_ago}&to={today}",
    "/api/v1/dashboard/risk-trend?weeks=12",
    "/api/v1/dashboard/logs?log_type=STEPS&from={month_ago}&to={today}&bucket=day",
    "/api/v1/dashboard/summary",
)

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


async def query_counts(client: AsyncClient, paths: list[str]) -> dict[str, int]:
    counts = {}
    for path in paths:
        async with count_queries() as counter:
            response = await client.get(path)
        assert response.status_code == status.HTTP_200_OK, path
        counts[path] = counter[0]
    return counts


async def add_more_data(client: AsyncClient, today: Any) -> None:
    """검진 2건(예측도 같이 쌓임), 혈압 기록 3건, 챌린지 1개와 체크 1건을 더 넣음."""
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
    for systolic in (126, 131, 129):
        response = await client.post(
            "/api/v1/health-logs", json={"log_type": "BLOOD_PRESSURE", "value": systolic, "value2": 82}
        )
        assert response.status_code in (status.HTTP_200_OK, status.HTTP_201_CREATED)
    response = await client.post("/api/v1/challenges", json={"title": "물 6잔", "times_per_week": 3, "mode": "SOLO"})
    assert response.status_code == status.HTTP_201_CREATED
    challenges = (await client.get("/api/v1/challenges?status=ACTIVE")).json()["items"]
    unchecked = [item["id"] for item in challenges if not item["checked_today"]]
    if unchecked:
        await client.post(f"/api/v1/challenges/{unchecked[0]}/checks", json={})


class TestQueryCounts(TestCase):
    async def test_read_apis_do_not_query_more_as_data_grows(self) -> None:
        now = datetime.now(KST)
        today = now.date()
        await seed(now, PASSWORD)
        paths = [path.format(today=today, month_ago=today - timedelta(days=28)) for path in READ_PATHS]

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            login = await client.post("/api/v1/auth/login", json={"email": DEMO_EMAIL, "password": PASSWORD})
            client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"

            before = await query_counts(client, paths)
            await add_more_data(client, today)
            after = await query_counts(client, paths)

        assert all(count > 0 for count in before.values())  # 세는 장치가 실제로 동작함
        assert after == before
