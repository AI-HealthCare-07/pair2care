"""결과지 인식 작업 (api.md 4-6-3). 사진 읽기 → 파이프라인 → ocr:a에 결과 → 사진 지움 → 사용량 기록.

결과 발행(ai:results)과 ACK는 main.finish_message가 ocr_status로 상태를 읽어 함.
로그에는 읽은 칸 수, 확인 필요 칸 이름, 단계별 ms만 (글자, 수치 없음).
"""

import json
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from tortoise import Tortoise

from ai_worker.core import config, default_logger
from ai_worker.llm_mock import mock_extractor, skip_usage_logs
from ai_worker.ocr.clova import ClovaReader, OcrReader
from ai_worker.ocr.llm_extract import MODEL, AnthropicExtractor, Extractor
from ai_worker.ocr.pipeline import OcrResult, read_checkup
from app.core.db.databases import TORTOISE_ORM
from app.models.llm_usage_logs import LlmFeature, LlmUsageLog
from app.services.checkup_ocr import OCR_TTL_SEC, daily_count_key, image_key, password_key, result_key
from app.services.llm_usage import save_usage_log
from shared.tasks import KST, TaskMessage


def _redis(can_retry: bool = True) -> Redis:
    options: dict[str, Any] = {} if can_retry else {"retry": Retry(NoBackoff(), 0)}
    return Redis(host=config.REDIS_HOST, port=config.REDIS_PORT, socket_timeout=5, socket_connect_timeout=2, **options)


def _json_value(value: Any) -> Any:
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


async def run_checkup_ocr(
    task: TaskMessage, reader: OcrReader | None = None, extractor: Extractor | None = None
) -> None:
    async with _redis() as redis:
        image = await redis.get(image_key(task.task_id))
        password = await redis.get(password_key(task.task_id))
        raw = await redis.get(result_key(task.task_id))
        if raw is None or json.loads(raw).get("status") != "PENDING":
            await redis.delete(image_key(task.task_id), password_key(task.task_id))  # 결과만 쓰고 멈췄으면 여기서 지움
            return  # 이미 끝남 (결과를 쓰고 ACK 전에 멈춰 다시 온 메시지 등). 끝난 결과는 건드리지 않음 (#382 CodeRabbit)
        if image is None:
            # 10분 지남 : 결과를 지워 4-6-2는 404, 발행은 FAILED. 결과 키를 지운 쪽만 횟수를 되돌림 (재배달로 두 번 안 뺌)
            if await redis.delete(result_key(task.task_id)):
                await redis.decr(daily_count_key(task.user_id, task.created_at))
            return
    result = await read_checkup(
        image,
        datetime.now(KST).date(),
        reader or ClovaReader(),
        extractor or mock_extractor() or AnthropicExtractor(),
        password.decode() if password else None,
    )
    default_logger.info(
        "결과지 인식 task_id=%s found=%s needs_check=%s llm_ok=%s llm_error=%s reason=%s ms=%s",
        task.task_id,
        result.found_count,
        ",".join(result.needs_check),
        result.is_llm_ok,
        result.llm_error,
        result.reason,
        result.timings_ms,
    )
    await _save_usage(task, result)
    body = {
        "user_id": task.user_id,
        "status": "COMPLETED",
        "values": {name: _json_value(value) for name, value in result.values.items()},
        "needs_check": result.needs_check,
        "found_count": result.found_count,
        "reason": result.reason,
    }
    # 열지도 못한 PDF는 하루 횟수에서 빼 줌 (4-6-3 2번)
    is_unopened = result.reason in ("PDF_LOCKED", "PDF_WRONG_PASSWORD")
    # 한 번에 실행 : 결과만 쓰고 멈추면 다시 온 메시지는 끝난 작업으로 봐서 횟수를 못 되돌림 (#669 CodeRabbit)
    # 횟수를 되돌릴 땐 redis 자동 재시도를 끔 : 응답만 잃으면 두 번 되돌림. 실패는 run_with_retry가 다시 처리함
    async with _redis(can_retry=not is_unopened) as redis, redis.pipeline(transaction=True) as pipe:
        pipe.set(result_key(task.task_id), json.dumps(body), ex=OCR_TTL_SEC, xx=True)
        # 결과를 쓰면 바로 지움 (재시도 때 다시 읽어야 해서 읽은 직후엔 안 지움)
        pipe.delete(image_key(task.task_id), password_key(task.task_id))
        if is_unopened:
            pipe.decr(daily_count_key(task.user_id, task.created_at))
        await pipe.execute()


async def _save_usage(task: TaskMessage, result: OcrResult) -> None:
    if not result.usages or skip_usage_logs():  # 모킹 중엔 비용 집계에 안 섞이게 (llm_mock)
        return
    if LlmUsageLog._meta.default_connection is None:
        await Tortoise.init(config=TORTOISE_ORM)
    for usage in result.usages:
        await save_usage_log(
            task.user_id,
            feature=LlmFeature.CHECKUP_OCR,
            model=MODEL,
            input_tokens=usage.get("input_tokens", 0),
            output_tokens=usage.get("output_tokens", 0),
            cache_creation_tokens=usage.get("cache_creation_tokens", 0),
            cache_read_tokens=usage.get("cache_read_tokens", 0),
            is_success=result.is_llm_ok,
        )


async def ocr_status(task: TaskMessage, *, mark_failed: bool = False) -> str:
    """발행할 상태. 결과가 없으면(10분 지남) FAILED. 3번 다 실패면 FAILED로 쓰고 하루 횟수를 1 되돌리고 사진을 지움."""
    async with _redis() as redis:
        raw = await redis.get(result_key(task.task_id))
        if raw is None:
            return "FAILED"
        stored = json.loads(raw)
        if mark_failed and stored.get("status") == "PENDING":
            stored["status"] = "FAILED"
            await redis.set(result_key(task.task_id), json.dumps(stored), xx=True, keepttl=True)
            await redis.decr(daily_count_key(task.user_id, task.created_at))
            await redis.delete(image_key(task.task_id), password_key(task.task_id))
        return str(stored.get("status"))
