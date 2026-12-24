"""챗봇 질문 받기와 답 조회, 지난 대화 보기와 지우기 (api.md 13-1, 13-2, 13-4, 13-5). 답은 AI 워커가 만들고 chat_messages에 저장함 (13-3).

질문은 Redis `chat:q:{task_id}`, 답은 `chat:a:{task_id}`에 10분만 둠.
큐 메시지에는 질문 글을 넣지 않음 (건강 수치가 들 수 있어서, 11-6과 같은 규칙).
"""

import json
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError

from app.core import config
from app.core.exceptions import AppError, ErrorCode
from app.core.logger import default_logger as logger
from app.dtos.chat import ChatQuestionRequest
from app.repositories.chat_message_repository import ChatMessageRepository
from app.services.crisis_notice import CRISIS_NOTICE, has_crisis_expression
from app.services.emergency_notice import (
    EMERGENCY_NOTICE,
    OVERDOSE_MESSAGE,
    has_emergency_expression,
    has_overdose_expression,
    number_notice,
)
from shared.tasks import KST, STREAM_KEY, TaskMessage, TaskType

CHAT_TTL_SEC = 600  # 질문과 답을 Redis에 두는 시간 (10분)
KEEP_DAYS = 30  # 13-3 [제안] 대화 보관. 워커가 새벽에 지우고, 13-4도 이 날수로 거름
DAILY_LIMIT = 50  # 사용자당 KST 하루 질문 수 [제안]
DAILY_COUNT_TTL_SEC = 2 * 24 * 3600  # 날짜가 키에 있어서 지나면 안 쓰임. 넉넉히 이틀 뒤 지움
QUEUE_ERROR = "작업을 시작하지 못했어요. 잠시 후 다시 시도해 주세요."
DAILY_LIMIT_DETAIL = "오늘 질문할 수 있는 횟수를 다 썼어요. 내일 다시 물어봐 주세요."
CLEAR_ERROR = "대화를 지우지 못했어요. 잠시 후 다시 시도해 주세요."
NOT_FOUND_DETAIL = "답을 찾을 수 없어요. 다시 물어봐 주세요."


def question_key(task_id: str) -> str:
    return f"chat:q:{task_id}"


def answer_key(task_id: str) -> str:
    return f"chat:a:{task_id}"


def cleared_key(user_id: int) -> str:
    """13-5로 지운 시각. 워커가 그 전에 한 질문의 답을 저장하지 않게 봄."""
    return f"chat:cleared:{user_id}"


def daily_count_key(user_id: int, now: datetime) -> str:
    return f"chat:count:{user_id}:{now.astimezone(KST):%Y%m%d}"


def open_redis() -> Redis:
    # 추천(11-5)과 같게: 2초 안에 안 되면 바로 503 (재시도로 요청을 붙잡지 않음)
    return Redis(
        host=config.REDIS_HOST,
        port=config.REDIS_PORT,
        socket_connect_timeout=2,
        socket_timeout=2,
        retry=Retry(NoBackoff(), 0),
        decode_responses=True,
    )


class ChatService:
    def __init__(self) -> None:
        self.message_repo = ChatMessageRepository()

    async def list_messages(self, user_id: int, limit: int, cursor: int | None) -> dict[str, Any]:
        """13-4. 커서는 id 비교라 그 행이 30일이 지나 지워졌어도 이어서 볼 수 있음."""
        since = datetime.now(KST) - timedelta(days=KEEP_DAYS)
        rows = await self.message_repo.list_page(user_id, since, limit + 1, cursor)
        has_next = len(rows) > limit
        rows = rows[:limit]
        return {
            "items": [
                {
                    "id": row.id,
                    "question": row.question,
                    "answer": row.answer,
                    "hold_reason": row.hold_reason,
                    "created_at": row.created_at.astimezone(KST).isoformat(),
                }
                for row in rows
            ],
            "next_cursor": rows[-1].id if has_next else None,
        }

    async def clear_messages(self, user_id: int) -> None:
        """13-5. 지운 시각을 먼저 두고 지움 : 순서가 바뀌면 그 사이에 워커가 저장한 행이 남을 수 있음."""
        try:
            async with open_redis() as redis:
                await redis.set(cleared_key(user_id), datetime.now(KST).isoformat(), ex=CHAT_TTL_SEC)
        except RedisError as exc:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, CLEAR_ERROR) from exc
        await self.message_repo.delete_all(user_id)

    async def ask(self, user_id: int, data: ChatQuestionRequest) -> tuple[int, dict[str, Any]]:
        # 1. 위기 표현은 109, 응급 증상은 119 안내를 큐에 안 넣고 바로 (워커가 멈춰도 나가게, 하루 횟수에도 안 셈)
        notice, hold_reason = None, None
        if has_overdose_expression(data.question):
            # 이미 많이 먹었으면 위기 표현이 같이 있어도 119가 먼저 (문구에 109도 있음)
            notice, hold_reason = {**EMERGENCY_NOTICE, "message": OVERDOSE_MESSAGE}, "emergency"
        elif has_crisis_expression(data.question):
            notice, hold_reason = CRISIS_NOTICE, "crisis"
        elif has_emergency_expression(data.question):
            notice, hold_reason = EMERGENCY_NOTICE, "emergency"
        elif (number_message := number_notice(data.question)) is not None:
            # 숫자로 쓴 혈압, 혈당은 기록 카드와 같은 안내. 화면은 응급 카드로 보여 줌 (12/22 지연)
            notice, hold_reason = {**EMERGENCY_NOTICE, "message": number_message}, "emergency"
        if notice is not None:
            logger.info(
                "%s 안내 1건 (챗봇 질문)", "위기 표현" if hold_reason == "crisis" else "응급 증상"
            )  # 내용은 남기지 않음
            return status.HTTP_200_OK, {
                "task_id": None,
                "status": "COMPLETED",
                "answer": notice["message"],
                "hold_reason": hold_reason,
                "tools": [],
                "log_type": None,
                "history_answer": None,  # 위기, 응급 턴은 history에 안 넣음
            }

        task_id = str(uuid4())
        now = datetime.now(KST)  # 하루 횟수 날짜와 작업 created_at을 같은 시각으로 (자정에 갈리지 않게, #379 성은 리뷰)
        count_key = daily_count_key(user_id, now)
        is_counted = False
        try:
            async with open_redis() as redis:
                # 2. 하루 횟수. 먼저 올리고 넘으면 되돌림 (동시에 와도 51번째부터 막힘)
                count = await redis.incr(count_key)
                is_counted = True
                if count == 1:
                    await redis.expire(count_key, DAILY_COUNT_TTL_SEC)
                if count > DAILY_LIMIT:
                    await redis.decr(count_key)
                    is_counted = False
                    raise AppError(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail=DAILY_LIMIT_DETAIL,
                        code=ErrorCode.CHAT_DAILY_LIMIT,
                    )

                # 3. 질문과 PENDING을 먼저 두고 큐에 등록 (워커가 먼저 집어도 읽을 게 있게)
                question = {"question": data.question, "history": [turn.model_dump() for turn in data.history]}
                # ensure_ascii(기본값)로 둠 : 짝 없는 surrogate("\ud800")도 \u 이스케이프로 저장돼 Redis 인코딩 오류가 안 남 (#379 CodeRabbit)
                await redis.set(question_key(task_id), json.dumps(question), ex=CHAT_TTL_SEC)
                await redis.set(
                    answer_key(task_id), json.dumps({"user_id": user_id, "status": "PENDING"}), ex=CHAT_TTL_SEC
                )
                task = TaskMessage(
                    task_id=task_id, task_type=TaskType.CHATBOT_ANSWER, user_id=user_id, target_id=0, created_at=now
                )
                await redis.xadd(STREAM_KEY, {"payload": task.model_dump_json()})
        except RedisError as exc:
            # 4. 큐 등록 실패: 둔 키를 지우고 횟수도 되돌림. 정리도 실패할 수 있어서 503은 꼭 나가게 (TTL이 안전장치)
            await self._cleanup(task_id, count_key if is_counted else None)
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, QUEUE_ERROR) from exc

        return status.HTTP_202_ACCEPTED, {"task_id": task_id, "status": "PENDING"}

    @staticmethod
    async def _cleanup(task_id: str, count_key: str | None) -> None:
        # 삭제와 횟수 되돌리기를 따로 시도 : 삭제만 실패해도 횟수는 돌려놓음 (키는 TTL 10분이 치움, #379 CodeRabbit)
        try:
            async with open_redis() as redis:
                await redis.delete(question_key(task_id), answer_key(task_id))
        except RedisError:
            logger.warning("챗봇 질문 키 정리 실패 (task_id=%s), TTL 10분 뒤 지워짐", task_id)
        if count_key is None:
            return
        try:
            async with open_redis() as redis:
                await redis.decr(count_key)
        except RedisError:
            logger.warning("챗봇 하루 횟수 되돌리기 실패 (task_id=%s)", task_id)

    async def get_answer(self, user_id: int, task_id: str) -> dict[str, Any]:
        try:
            async with open_redis() as redis:
                raw = await redis.get(answer_key(task_id))
        except RedisError as exc:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, QUEUE_ERROR) from exc
        stored = json.loads(raw) if raw else None
        # 지났거나 남의 것이면 같은 404 (있는지 없는지 안 알려 줌)
        if stored is None or stored.get("user_id") != user_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND_DETAIL)
        return {
            "task_id": task_id,
            "status": stored["status"],
            "answer": stored.get("answer"),
            "hold_reason": stored.get("hold_reason"),
            "tools": stored.get("tools", []),
            "log_type": stored.get("log_type"),  # 배포 전에 저장된 답엔 없음 → null
            # 다음 질문 history(13-1)에 넣을 답 (#498). 서버 글 답은 내용 대신 한 줄. null이면 화면이 history에서 뺌 (배포 전 답 포함)
            "history_answer": stored.get("history_answer"),
        }
