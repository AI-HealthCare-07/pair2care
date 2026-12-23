"""챗봇 답 작업 (api.md 13-3). 질문 읽기 → 공통 틀 → chat:a에 답 쓰기 → 사용량 기록.

대화는 chat_messages에 1턴 1행 저장 (13-3 3번, 12/16 결정, 위기 표현과 공격 문장 턴은 빼고). 로그에는 규칙 ID, 개수, 걸린 시간만 (질문, 답, 건강 값, user_id 없음).
결과 발행(ai:results)과 ACK는 main.finish_message가 chatbot_status로 상태를 읽어 함.
"""

import json
from datetime import date, datetime, timedelta

from redis.asyncio import Redis
from tortoise import Tortoise
from tortoise.transactions import in_transaction

from ai_worker.chatbot.llm import MODEL, AnthropicChat, ChatLLM, Usage
from ai_worker.chatbot.pipeline import ChatAnswer, answer_question, usages_of
from ai_worker.chatbot.tool_base import ToolContext
from ai_worker.core import config, default_logger
from ai_worker.llm_mock import mock_chat, skip_usage_logs
from ai_worker.tasks.guardrails import format_guardrail_log
from app.core.db.databases import TORTOISE_ORM
from app.models.chat_messages import ChatMessage
from app.models.llm_usage_logs import LlmFeature, LlmUsageLog
from app.services.active_user import is_active_locked
from app.services.chat import CHAT_TTL_SEC, KEEP_DAYS, answer_key, cleared_key, daily_count_key, question_key
from app.services.llm_usage import save_usage_log
from shared.tasks import KST, TaskMessage


def _redis() -> Redis:
    return Redis(
        host=config.REDIS_HOST,
        port=config.REDIS_PORT,
        socket_timeout=2,
        socket_connect_timeout=2,
        decode_responses=True,
    )


async def _init_db() -> None:
    if LlmUsageLog._meta.default_connection is None:
        await Tortoise.init(config=TORTOISE_ORM)


async def run_chatbot(task: TaskMessage, llm: ChatLLM | None = None) -> None:
    async with _redis() as redis:
        raw_question = await redis.get(question_key(task.task_id))
        raw_answer = await redis.get(answer_key(task.task_id))
        if raw_answer is None or json.loads(raw_answer).get("status") != "PENDING":
            return  # 이미 끝남 (답을 쓰고 ACK 전에 멈춰 다시 온 메시지, XAUTOCLAIM). 끝난 답은 건드리지 않음 (#380 CodeRabbit)
        if raw_question is None:
            # 10분이 지남 : 답은 안 쓰고 지워서 13-2는 404, 발행은 FAILED (chatbot_status가 없음을 FAILED로 봄)
            # FAILED는 하루 횟수에서 빠짐 (13-1 2번). 답 키를 지운 쪽만 되돌림 (재배달로 두 번 빼지 않게)
            if await redis.delete(answer_key(task.task_id)):
                await redis.decr(daily_count_key(task.user_id, task.created_at))
            return
        # 질문은 지우지 않음 : 재시도나 다른 워커가 다시 읽어야 함 (지희 리뷰). 끝나면 지움
        stored = json.loads(raw_question)

    await _init_db()
    now = datetime.now(KST)
    ctx = ToolContext(user_id=task.user_id, today=now.date(), now=now)
    try:
        result = await answer_question(
            ctx, stored["question"], stored.get("history", []), llm or mock_chat() or AnthropicChat()
        )
    except Exception as exc:
        await _save_usage(task, usages_of(exc), is_success=False)  # 재시도 전에 앞서 쓴 사용량도 남김 (#380 CodeRabbit)
        raise
    _log(task, result)
    await _save_usage(task, result.usages, is_success=result.hold_reason != "llm_error")
    await _save_message(task, stored["question"], result)

    async with _redis() as redis:
        # 답을 만드는 동안 대화를 전체 지웠으면(13-5) 이 턴도 지움. 저장한 뒤에 봐야 지우기와 겹쳐도 행이 안 남음
        cleared_at = await redis.get(cleared_key(task.user_id))
        if cleared_at and task.created_at <= datetime.fromisoformat(cleared_at):
            await ChatMessage.filter(task_id=task.task_id).delete()
        body = {
            "user_id": task.user_id,
            "status": "COMPLETED",
            "answer": result.answer,
            "hold_reason": result.hold_reason,
            "tools": result.tools,
            "log_type": result.log_type,
            "history_answer": result.history_answer,  # 화면이 다음 질문 history에 넣을 답 (#498)
        }
        # 답이 이미 지워졌으면(10분 지남) 새로 만들지 않음 → 13-2 404, 발행 FAILED
        await redis.set(answer_key(task.task_id), json.dumps(body, ensure_ascii=False), ex=CHAT_TTL_SEC, xx=True)
        await redis.delete(question_key(task.task_id))  # 못 지워도 TTL 10분이 안전장치


# DB에 안 남기는 턴 (api.md 13-3 3번) : 질문 자체가 민감정보(위기 표현, 응급 증상), 보관할 이유가 없는 공격 문장,
# 답을 못 만든 턴(llm_error, #444 현지 리뷰)
NOT_SAVED_HOLDS = frozenset({"crisis", "emergency", "prompt_attack", "llm_error"})

# 13-3 [제안] 30일 보관 : 워커가 KST 하루 1번, 새벽 4시 넘어서 지움 (#447 현영 리뷰). KEEP_DAYS는 13-4 조회와 같은 값
PURGE_HOUR = 4


def purge_due(now: datetime, last_purged_on: date | None) -> bool:
    """오늘 아직 안 지웠고 새벽 4시가 지났으면 True. 워커를 4시 뒤에 켜도 그날 한 번 지움."""
    return now.hour >= PURGE_HOUR and last_purged_on != now.date()


async def purge_old_messages(now: datetime) -> int:
    """created_at이 30일보다 오래된 행을 지우고 지운 수를 돌려줌."""
    await _init_db()
    return await ChatMessage.filter(created_at__lt=now - timedelta(days=KEEP_DAYS)).delete()


async def _save_message(task: TaskMessage, question: str, result: ChatAnswer) -> None:
    """chat:a를 쓰기 전에 저장 : 실패하면 재시도가 다시 처리함. 같은 task_id면 한 행.

    다시 처리할 때 답이 달라질 수 있어서 새 답으로 덮어씀 → DB와 13-2가 같은 답 (CodeRabbit #447).
    이번에 저장 안 하는 턴이면 앞 시도에서 남긴 행을 지움.
    """
    if result.hold_reason in NOT_SAVED_HOLDS:
        await ChatMessage.filter(task_id=task.task_id).delete()
        return
    async with in_transaction(ChatMessage._meta.default_connection) as conn:
        if not await is_active_locked(task.user_id, conn):
            return  # 답을 만드는 사이 계정이 지워짐 (api.md 14-6)
        await ChatMessage.update_or_create(
            using_db=conn,
            task_id=task.task_id,
            defaults={
                "user_id": task.user_id,
                # 짝 없는 서로게이트(\ud800)는 DB 드라이버가 인코딩 못 해 저장에서 터짐 → ?로 바꿔 저장 (CodeRabbit #447)
                "question": question.encode("utf-8", "replace").decode("utf-8"),
                "answer": result.answer.encode("utf-8", "replace").decode("utf-8"),
                "hold_reason": result.hold_reason,
            },
        )


def _log(task: TaskMessage, result: ChatAnswer) -> None:
    default_logger.info(
        "챗봇 가드레일 task_id=%s hold=%s tools=%s %s ms=%s",
        task.task_id,
        result.hold_reason,
        ",".join(result.tools),
        format_guardrail_log(tuple(result.guardrails)),
        result.timings_ms,
    )


async def _save_usage(task: TaskMessage, usages: list[Usage], *, is_success: bool) -> None:
    if skip_usage_logs():  # 모킹 중엔 비용 집계에 안 섞이게 (llm_mock)
        return
    for usage in usages:
        await save_usage_log(
            task.user_id,
            feature=LlmFeature.CHATBOT_ANSWER,
            model=MODEL,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_creation_tokens=usage.cache_creation_tokens,
            cache_read_tokens=usage.cache_read_tokens,
            is_success=is_success,
        )


async def chatbot_status(task: TaskMessage, *, mark_failed: bool = False) -> str:
    """발행할 상태. 답이 없으면(10분 지남) FAILED. 3번 다 실패면 FAILED로 쓰고 하루 횟수를 1 되돌림 (13-1 2번)."""
    async with _redis() as redis:
        raw = await redis.get(answer_key(task.task_id))
        if raw is None:
            return "FAILED"
        stored = json.loads(raw)
        if mark_failed and stored.get("status") == "PENDING":
            stored |= {"status": "FAILED", "answer": None, "hold_reason": None, "tools": [], "log_type": None}
            await redis.set(answer_key(task.task_id), json.dumps(stored), xx=True, keepttl=True)
            await redis.decr(daily_count_key(task.user_id, task.created_at))
            await redis.delete(question_key(task.task_id))
            # 앞 시도에서 저장만 되고 chat:a 쓰기에서 실패한 행이 남지 않게 (FAILED 턴은 저장 안 함, CodeRabbit #447)
            await _init_db()
            await ChatMessage.filter(task_id=task.task_id).delete()
        return str(stored.get("status"))
