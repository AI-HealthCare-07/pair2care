"""실제 DB 잠금 경합 테스트 도우미 (#434 CodeRabbit : 고정 sleep 대신 이벤트·조건으로 순서를 맞춤).

순서 : 먼저 시작한 작업이 잠금을 쥔 채 Gate에서 멈춤 → 그 뒤에 경쟁 작업 시작 → 경쟁 작업의 `FOR UPDATE`가
DB에서 끝나지 않고 머무는 것을 PROCESSLIST로 확인 → 그때 Gate를 열어 줌.

PROCESSLIST로 아는 것과 모르는 것 :
- 테스트 계정은 PROCESS 권한이 없어서 INNODB_TRX(LOCK WAIT)·data_lock_waits를 못 읽고, 같은 계정 연결만 봄
- PROCESSLIST의 State는 잠금 대기여도 일반 실행과 같은 값이라 State만으로는 못 가름
  (12/16 실제 잠금 대기에서 관찰 : 범위 조회는 "executing", 기본 키 조회는 "statistics")
- 그래서 "먼저 시작한 작업이 잠금을 쥔 채 멈춰 있는 동안, 경쟁 작업의 그 테이블 FOR UPDATE 쿼리가 서버에서
  끝나지 않고 같은 연결에서 두 번 연속 보임"을 잠금 대기로 봄. 잠금이 없으면 이 쿼리는 바로 끝나서 이 조건이 안 됨
  (`select_for_update()`를 빼 보면 경쟁 작업이 기다리지 않아 시간 초과로 실패하는 것을 확인함)
"""

import asyncio
from collections.abc import Awaitable, Callable, Coroutine
from typing import Any, Final

from fastapi import HTTPException
from tortoise import connections

TIMEOUT_SECONDS: Final = 5.0  # 각 기다림의 상한 (넘으면 실패, 남은 작업은 정리)
POLL_SECONDS: Final = 0.01  # 조건을 다시 볼 간격 (고정 대기가 아니라 조건이 될 때까지 확인)


async def outcome(coroutine: Awaitable[Any]) -> int:
    """서비스 호출 결과를 상태 코드로 (성공 200, HTTPException은 그 코드)."""
    try:
        await coroutine
    except HTTPException as error:
        return error.status_code
    return 200


class Gate:
    """패치한 저장소 함수의 첫 호출을 원래 함수를 부르기 전에 멈춰 둠 (그 시점엔 앞에서 잡은 잠금을 쥐고 있음)."""

    def __init__(self) -> None:
        self.entered = asyncio.Event()
        self.release = asyncio.Event()

    def hold(self, original: Callable[..., Awaitable[Any]]) -> Callable[..., Coroutine[Any, Any, Any]]:
        async def wrapped(*args: Any, **kwargs: Any) -> Any:
            if not self.entered.is_set():  # 첫 호출만 멈춤
                self.entered.set()
                await self.release.wait()
            return await original(*args, **kwargs)

        return wrapped


async def wait_event(event: asyncio.Event, task: asyncio.Task[int], what: str) -> None:
    """event가 켜질 때까지 (task가 먼저 끝나거나 시간이 넘으면 실패)."""
    waiter = asyncio.create_task(event.wait())
    try:
        await asyncio.wait({waiter, task}, timeout=TIMEOUT_SECONDS, return_when=asyncio.FIRST_COMPLETED)
    finally:
        waiter.cancel()
    if not event.is_set():
        raise AssertionError(f"{what} : 시간 안에 오지 않음 (작업 끝남 여부 {task.done()})")


async def running_locking_query(table: str, clause: str = "FOR UPDATE") -> dict[str, Any] | None:
    """같은 계정 연결 중 `table`을 clause(FOR UPDATE / FOR SHARE)로 읽는 쿼리가 서버에서 진행 중이면 그 행."""
    rows = await connections.get("models").execute_query_dict("SHOW FULL PROCESSLIST")
    for row in rows:
        info = row.get("Info") or ""
        if row.get("Command") == "Query" and clause in info and f"`{table}`" in info:
            return row
    return None


async def wait_lock_wait(table: str, task: asyncio.Task[int], clause: str = "FOR UPDATE") -> None:
    """task의 `table` 잠금 읽기가 끝나지 않고 머무는 것을 확인 (같은 연결에서 두 번 연속 보이고 task는 안 끝남)."""
    deadline = asyncio.get_running_loop().time() + TIMEOUT_SECONDS
    previous_id = None
    while asyncio.get_running_loop().time() < deadline:
        row = await running_locking_query(table, clause)
        if row is not None and row["Id"] == previous_id and not task.done():
            return
        previous_id = row["Id"] if row is not None else None
        if task.done():
            break
        await asyncio.sleep(POLL_SECONDS)
    raise AssertionError(f"`{table}` 잠금 대기를 확인하지 못함 (경쟁 작업 끝남 여부 {task.done()})")


async def race(
    holder: Coroutine[Any, Any, Any],
    gate: Gate,
    competitor: Callable[[], Coroutine[Any, Any, Any]],
    table: str,
    clause: str = "FOR UPDATE",
) -> list[int]:
    """holder가 잠금을 쥔 채 gate에서 멈춤 → competitor 시작 → competitor가 `table` 잠금을 기다리는 것 확인 → gate 열기.

    결과는 [holder, competitor] 상태 코드. 실패하거나 시간이 넘어도 gate를 열고 남은 작업을 취소해 정리함
    """
    first = asyncio.create_task(outcome(holder))
    second: asyncio.Task[int] | None = None
    try:
        await wait_event(gate.entered, first, "먼저 시작한 작업의 잠금")
        second = asyncio.create_task(outcome(competitor()))
        await wait_lock_wait(table, second, clause)
        gate.release.set()
        results = await asyncio.wait_for(asyncio.gather(first, second), timeout=TIMEOUT_SECONDS)
        return list(results)
    finally:
        gate.release.set()
        tasks = [task for task in (first, second) if task is not None]
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
