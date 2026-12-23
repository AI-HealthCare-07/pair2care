"""15-1 헬스 체크 (api.md 15장). DB와 Redis에 붙는지만 봄. 에러 내용은 응답에 넣지 않고 로그에 종류만 남김."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Final, Literal

import asyncmy  # type: ignore[import-untyped]  # asyncmy에 타입 정보가 없음
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff

from app.core import config
from app.core.logger import default_logger as logger

CHECK_TIMEOUT_SECONDS: Final = 2.0  # 하나가 멈춰도 응답이 오래 걸리지 않게 (15-1)
CheckState = Literal["ok", "error"]


async def _ping_db() -> None:
    # 풀 연결을 쓰면 시간 초과로 끊길 때 덜 읽은 답이 남아 다음 요청이 앞 결과를 받음. 그래서 따로 열고 꼭 닫음
    # database는 지정하지 않음 (SELECT 1은 DB가 필요 없고, 테스트 DB 이름과도 상관없게)
    connection = await asyncmy.connect(
        host=config.DB_HOST,
        port=config.DB_PORT,
        user=config.DB_USER,
        password=config.DB_PASSWORD,
        connect_timeout=CHECK_TIMEOUT_SECONDS,
    )
    try:
        async with connection.cursor() as cursor:
            await cursor.execute("SELECT 1")
    finally:
        connection.close()


async def _ping_redis() -> None:
    redis = Redis(
        host=config.REDIS_HOST,
        port=config.REDIS_PORT,
        socket_connect_timeout=CHECK_TIMEOUT_SECONDS,
        socket_timeout=CHECK_TIMEOUT_SECONDS,
        retry=Retry(NoBackoff(), 0),
    )
    async with redis:
        await redis.ping()  # type: ignore[misc]  # redis-py 타입이 동기·비동기를 같이 적어 둠


async def _check(name: str, ping: Callable[[], Awaitable[None]]) -> CheckState:
    try:
        await asyncio.wait_for(ping(), timeout=CHECK_TIMEOUT_SECONDS)
    except Exception as exc:  # noqa: BLE001  어떤 이유든 "안 됨"으로 봄
        logger.warning("헬스 체크 실패 : %s %s", name, type(exc).__name__)
        return "error"
    return "ok"


async def health_status() -> dict[str, CheckState]:
    """DB와 Redis를 함께 확인. 하나라도 안 되면 status가 error."""
    db, redis = await asyncio.gather(_check("db", _ping_db), _check("redis", _ping_redis))
    return {"status": "ok" if db == redis == "ok" else "error", "db": db, "redis": redis}
