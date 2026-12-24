"""Redis 추천 작업의 입력 조회, 상태 전환 및 사용량 기록."""

import asyncio
import json
import os
from contextlib import suppress
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from redis.asyncio import Redis
from redis.exceptions import LockNotOwnedError
from tortoise import Tortoise
from tortoise.exceptions import OperationalError
from tortoise.transactions import in_transaction

from ai_worker.core import config, default_logger
from ai_worker.llm_mock import mock_selector, skip_usage_logs
from ai_worker.tasks.daily_action_facts import gather_daily_action_facts
from ai_worker.tasks.guardrails import format_guardrail_log
from ai_worker.tasks.llm_recommendation import MODEL, ClaudeCallError, RecommendationResult, generate_recommendation
from ai_worker.tasks.meal_recommendation_facts import is_broth_model_label, is_non_broth_model_label
from app.core.db.databases import TORTOISE_ORM
from app.models.llm_usage_logs import LlmUsageLog
from app.models.recommendations import GenerationStatus, Recommendation, RecommendationType
from app.repositories.recommendation_repository import RecommendationFeedbackRepository
from app.services.llm_usage import save_usage_log
from app.services.meal_feedback_rules import chosen_food_nutrients
from shared.tasks import KST, TaskMessage


async def _init_db() -> None:
    # Worker의 소비 루프는 작업을 순차적으로 실행한다.
    if Recommendation._meta.default_connection is None:
        await Tortoise.init(config=TORTOISE_ORM)


def _estimated_cost(result: RecommendationResult) -> Decimal | None:
    # 캐시 토큰은 별도 단가가 필요하다.
    if result.cache_creation_tokens or result.cache_read_tokens:
        return None
    try:
        input_rate = Decimal(os.environ["CLAUDE_INPUT_USD_PER_MILLION"])
        output_rate = Decimal(os.environ["CLAUDE_OUTPUT_USD_PER_MILLION"])
        amount = (result.input_tokens * input_rate + result.output_tokens * output_rate) / 1_000_000
        if amount.is_finite() and 0 <= amount < 10_000:
            return amount.quantize(Decimal("0.000001"))
    except (KeyError, ArithmeticError):
        pass
    return None


def _json_value(value: Any) -> Any:
    """raw SQL로 읽은 JSON 칸은 문자열일 수 있음."""
    return json.loads(value) if isinstance(value, str) else value


async def _gather_facts(rec: Recommendation) -> dict[str, Any]:
    if rec.rec_type == RecommendationType.DAILY_ACTION:
        return await gather_daily_action_facts(rec.user_id, rec.target_on)

    db = Recommendation._meta.db
    try:
        rows = await db.execute_query_dict(
            """SELECT f.model_label, m.category, m.portion, m.nutrients, m.extra_foods
               FROM meals m JOIN foods f ON f.id=m.food_id
               WHERE m.id=%s AND m.user_id=%s LIMIT 1""",
            [rec.meal_id, rec.user_id],
        )
    except OperationalError as exc:
        # 식단 테이블이 아직 들어오지 않은 경우에만 근거 부족으로 처리한다.
        if exc.args and getattr(exc.args[0], "args", ())[:1] == (1146,):
            return {}
        raise

    if not rows:
        return {}
    row = rows[0]
    nutrients, extra_foods = _json_value(row["nutrients"]), _json_value(row["extra_foods"])
    facts: dict[str, Any] = {}
    if isinstance(nutrients, dict):
        # nutrients는 밥과 반찬을 더한 값 → 고른 음식 하나의 값만 (밥, 반찬의 나트륨으로 국물 이야기를 하지 않게, 12/24)
        chosen = chosen_food_nutrients(nutrients, extra_foods)
        for key in ("sodium_mg", "sugar_g", "carbs_g"):
            value = chosen.get(key)
            facts[key] = None if value is None else float(value)
    facts["is_drink"] = row["category"] == "DRINK"
    facts["is_broth_dish"] = is_broth_model_label(row["model_label"])
    facts["is_non_broth_dish"] = is_non_broth_model_label(row["model_label"])
    facts["portion"] = row["portion"]
    return facts


async def _disliked_contents(rec: Recommendation) -> list[str]:
    if rec.rec_type != RecommendationType.DAILY_ACTION:  # 식단 추천은 피드백을 안 받음 (11-9)
        return []
    return await RecommendationFeedbackRepository.disliked_contents(rec.user_id, rec.target_on)


async def run_recommendation(task: TaskMessage) -> None:
    await _init_db()
    try:
        task_id = UUID(task.task_id)
    except ValueError:
        return
    async with Redis(
        host=config.REDIS_HOST, port=config.REDIS_PORT, socket_timeout=2, socket_connect_timeout=2
    ) as redis:
        # 호출 제한보다 길고 Stream의 재배달 대기(5분)보다 짧게 둔다.
        lock = redis.lock(f"ai:recommendation:{task.target_id}:{task_id}", timeout=120, blocking=False)
        if not await lock.acquire():
            return
        try:
            async with asyncio.timeout(90):
                await _generate_and_save(task, task_id)
        finally:
            with suppress(LockNotOwnedError):
                await lock.release()


async def _generate_and_save(task: TaskMessage, task_id: UUID) -> None:
    query = Recommendation.filter(id=task.target_id, user_id=task.user_id, task_id=task_id)
    await query.filter(status=GenerationStatus.PENDING).update(
        status=GenerationStatus.PROCESSING, updated_at=datetime.now(KST)
    )
    rec = await query.filter(status=GenerationStatus.PROCESSING).first()
    if rec is None:
        return
    try:
        # 모킹이 꺼져 있으면 selector=None → generate_recommendation이 원래대로 AnthropicSelector를 만듦
        result = await generate_recommendation(
            rec.rec_type.value,
            await _gather_facts(rec),
            selector=mock_selector(),
            disliked=await _disliked_contents(rec),
        )
    except ClaudeCallError as exc:
        # 규칙 ID, 가이드 ID만 남김 (건강 값 없음)
        default_logger.warning("추천 가드레일 rec_id=%s 실패 %s", rec.id, format_guardrail_log(exc.guardrails))
        if not skip_usage_logs():  # 모킹 중엔 비용 집계에 안 섞이게 (llm_mock)
            await save_usage_log(
                rec.user_id,
                recommendation_id=rec.id,
                meal_id=rec.meal_id,
                feature=rec.rec_type.value,
                model=MODEL,
                is_success=False,
            )
        raise
    guardrail_line = format_guardrail_log(result.guardrails)
    if guardrail_line or result.hold_reason:
        default_logger.info("추천 가드레일 rec_id=%s hold=%s %s", rec.id, result.hold_reason, guardrail_line)

    usage: dict[str, Any] = {
        "feature": rec.rec_type.value,
        "model": MODEL,
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
        "cache_creation_tokens": result.cache_creation_tokens,
        "cache_read_tokens": result.cache_read_tokens,
        "estimated_cost_usd": _estimated_cost(result),
        "is_success": True,
    }
    has_usage = result.called_model and not skip_usage_logs()  # 모킹 중엔 안 쌓음 (llm_mock)
    async with in_transaction(Recommendation._meta.default_connection) as conn:
        current = await query.using_db(conn).select_for_update().first()
        if current is not None:
            if current.status != GenerationStatus.PROCESSING:
                return
            current.content = result.content
            current.sources = result.sources
            current.model = result.model
            current.prompt_version = result.prompt_version
            current.status = GenerationStatus.COMPLETED
            await current.save(using_db=conn)
            if has_usage:
                await LlmUsageLog.create(
                    using_db=conn, user_id=rec.user_id, recommendation_id=rec.id, meal_id=rec.meal_id, **usage
                )
            return
    # 모델을 부르는 사이 추천이 지워짐 (계정 삭제 등) : 결과는 버리고 이미 쓴 사용량만 남김
    if has_usage:
        await save_usage_log(rec.user_id, meal_id=rec.meal_id, **usage)


async def recommendation_status(task: TaskMessage, *, mark_failed: bool = False) -> GenerationStatus | None:
    """현재 작업의 결과만 반환한다. 이전 세대 메시지의 알림은 생략한다."""
    await _init_db()
    async with in_transaction(Recommendation._meta.default_connection) as conn:
        rec = (
            await Recommendation.filter(id=task.target_id, user_id=task.user_id)
            .using_db(conn)
            .select_for_update()
            .first()
        )
        if rec is None or str(rec.task_id) != task.task_id:
            return None
        if mark_failed and rec.status in (GenerationStatus.PENDING, GenerationStatus.PROCESSING):
            rec.status = GenerationStatus.FAILED
            rec.retry_count += 1
            await rec.save(using_db=conn, update_fields=["status", "retry_count", "updated_at"])
        return rec.status
