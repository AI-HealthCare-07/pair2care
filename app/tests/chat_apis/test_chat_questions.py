"""13-1 질문 보내기, 13-2 답 받기 (워커 없이 API만)."""

import json
from datetime import datetime
from unittest.mock import AsyncMock, patch

from httpx import ASGITransport, AsyncClient
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from tortoise.contrib.test import TruncationTestCase

from app.core import config
from app.main import app
from app.models.users import User
from app.services.chat import (
    DAILY_LIMIT,
    DAILY_LIMIT_DETAIL,
    NOT_FOUND_DETAIL,
    answer_key,
    daily_count_key,
    question_key,
)
from app.services.crisis_notice import CRISIS_NOTICE
from app.services.emergency_notice import EMERGENCY_NOTICE, NUMBER_NOTICES, OVERDOSE_MESSAGE
from app.tests.clock_helpers import FakeClock
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data
from shared.tasks import KST, STREAM_KEY, TaskMessage, TaskType

QUESTIONS = "/api/v1/chat/questions"
ANSWERS = "/api/v1/chat/answers"
EMAIL = "chat@example.com"
OTHER_EMAIL = "chat-other@example.com"


class TestChatQuestions(TruncationTestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.client = await self.enterAsyncContext(
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        )
        self.client.headers["Authorization"] = await self.login(EMAIL)
        self.user = await User.get(email=EMAIL)
        self.redis = await self.enterAsyncContext(
            Redis(host=config.REDIS_HOST, port=config.REDIS_PORT, decode_responses=True)
        )
        self.count_key = daily_count_key(self.user.id, datetime.now(KST))
        await self.redis.delete(self.count_key)  # 다시 돌려도 횟수가 이어지지 않게
        self.queued_ids: list[str] = []

    async def asyncTearDown(self) -> None:
        await self.redis.delete(self.count_key)
        # 넣은 챗봇 메시지를 지움. 남기면 뒤에 도는 추천, 식단 테스트가 큐에서 이걸 먼저 읽음
        if self.queued_ids:
            await self.redis.xdel(STREAM_KEY, *self.queued_ids)
        await super().asyncTearDown()

    async def login(self, email: str) -> str:
        assert (await self.client.post("/api/v1/auth/signup", json=make_signup_data(email))).status_code == 201
        login = await self.client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
        return f"Bearer {login.json()['access_token']}"

    async def last_task(self) -> TaskMessage:
        [(message_id, fields)] = await self.redis.xrevrange(STREAM_KEY, count=1)
        self.queued_ids.append(message_id)
        return TaskMessage.model_validate_json(fields["payload"])

    async def test_question_is_queued_without_text_and_answer_is_pending(self) -> None:
        response = await self.client.post(
            QUESTIONS,
            json={
                "question": "  오늘 나트륨 얼마나 먹었어?  ",
                "history": [{"question": "어제 혈압 어땠어?", "answer": "어제 수축기 혈압은 128이었어요."}],
            },
        )
        assert response.status_code == 202
        task_id = response.json()["task_id"]
        assert response.json() == {"task_id": task_id, "status": "PENDING"}

        task = await self.last_task()
        assert (task.task_id, task.task_type, task.user_id, task.target_id) == (
            task_id,
            TaskType.CHATBOT_ANSWER,
            self.user.id,
            0,
        )
        assert "나트륨" not in task.model_dump_json()  # 큐 메시지엔 질문 글을 넣지 않음

        stored = json.loads(await self.redis.get(question_key(task_id)))
        assert stored["question"] == "오늘 나트륨 얼마나 먹었어?"  # 앞뒤 공백 뗌
        assert len(stored["history"]) == 1
        assert 0 < await self.redis.ttl(question_key(task_id)) <= 600
        assert await self.redis.get(self.count_key) == "1"

        answer = await self.client.get(f"{ANSWERS}/{task_id}")
        assert answer.status_code == 200
        assert answer.json() == {
            "task_id": task_id,
            "status": "PENDING",
            "answer": None,
            "hold_reason": None,
            "tools": [],
            "log_type": None,
            "history_answer": None,
        }

    async def test_crisis_and_emergency_answer_now_without_queue_or_count(self) -> None:
        length_before = await self.redis.xlen(STREAM_KEY)
        for question, notice, reason in (
            ("요즘 죽고 싶어", CRISIS_NOTICE, "crisis"),
            ("가슴이 답답하고 숨이 차", EMERGENCY_NOTICE, "emergency"),
            ("타이레놀 한 통 다 먹었어", {"message": OVERDOSE_MESSAGE}, "emergency"),
            ("죽고 싶어서 약을 한 통 먹었어", {"message": OVERDOSE_MESSAGE}, "emergency"),  # 109보다 119가 먼저
            ("혈압이 190/120이야", {"message": NUMBER_NOTICES["blood_pressure"]}, "emergency"),
            ("혈당 45인데 식은땀이 나", {"message": NUMBER_NOTICES["glucose_low"]}, "emergency"),
        ):
            response = await self.client.post(QUESTIONS, json={"question": question})
            assert response.status_code == 200
            assert response.json() == {
                "task_id": None,
                "status": "COMPLETED",
                "answer": notice["message"],
                "hold_reason": reason,
                "tools": [],
                "log_type": None,
                "history_answer": None,
            }
        assert await self.redis.xlen(STREAM_KEY) == length_before
        assert await self.redis.get(self.count_key) is None

    async def test_question_and_history_at_max_length(self) -> None:
        question = "가" * 300
        history = [{"question": question, "answer": "나" * 500}] * 3
        response = await self.client.post(QUESTIONS, json={"question": f" {question} ", "history": history})
        assert response.status_code == 202
        task = await self.last_task()
        try:
            stored = await self.redis.get(question_key(task.task_id))
            assert stored is not None
            assert json.loads(stored) == {"question": question, "history": history}
        finally:
            await self.redis.delete(question_key(task.task_id), answer_key(task.task_id))

    async def test_invalid_question_or_history_is_422(self) -> None:
        turn = {"question": "q", "answer": "a"}
        for body in (
            {"question": "   "},
            {"question": "가" * 301},
            {"question": "괜찮아?", "history": [turn] * 4},
            {"question": "괜찮아?", "history": [{"question": "가" * 301, "answer": "a"}]},
            {"question": "괜찮아?", "history": [{"question": "q", "answer": "가" * 501}]},
        ):
            assert (await self.client.post(QUESTIONS, json=body)).status_code == 422, body

    async def test_fiftieth_question_and_kst_midnight_reset(self) -> None:
        clock = FakeClock(datetime(2026, 12, 18, 23, 59, 59, tzinfo=KST))
        midnight = datetime(2026, 12, 19, tzinfo=KST)
        today = daily_count_key(self.user.id, clock.current)
        tomorrow = daily_count_key(self.user.id, midnight)
        body = {"question": "이번 주 걸음 수는?"}
        try:
            await self.redis.set(today, 49, ex=60)
            await self.redis.delete(tomorrow)
            with patch("app.services.chat.datetime", clock.datetime_class()):
                for key, expected in ((today, "50"), (tomorrow, "1")):
                    response = await self.client.post(QUESTIONS, json=body)
                    assert response.status_code == 202
                    task = await self.last_task()
                    await self.redis.delete(question_key(task.task_id), answer_key(task.task_id))
                    assert await self.redis.get(key) == expected
                    if key == today:
                        limited = await self.client.post(QUESTIONS, json=body)
                        assert limited.status_code == 429
                        assert limited.json()["detail"] == DAILY_LIMIT_DETAIL
                        assert await self.redis.get(today) == "50"
                        clock.current = midnight
        finally:
            await self.redis.delete(today, tomorrow)

    async def test_daily_limit_is_429_and_count_stays(self) -> None:
        await self.redis.set(self.count_key, DAILY_LIMIT)
        response = await self.client.post(QUESTIONS, json={"question": "하나 더 물어볼게"})
        assert response.status_code == 429
        assert response.json()["code"] == "CHAT_DAILY_LIMIT"
        assert await self.redis.get(self.count_key) == str(DAILY_LIMIT)  # 넘은 1번은 되돌림

    async def test_queue_failure_is_503_and_cleans_up(self) -> None:
        task_id = "chat-queue-failure-test"
        with (
            patch("app.services.chat.uuid4", return_value=task_id),
            patch.object(Redis, "xadd", AsyncMock(side_effect=RedisConnectionError("down"))),
        ):
            response = await self.client.post(QUESTIONS, json={"question": "오늘 걸음 수?"})
        assert response.status_code == 503
        assert await self.redis.exists(question_key(task_id), answer_key(task_id)) == 0  # 둔 키 지움
        assert await self.redis.get(self.count_key) == "0"  # 하루 횟수 되돌림

    async def test_other_users_or_unknown_task_is_same_404(self) -> None:
        task_id = (await self.client.post(QUESTIONS, json={"question": "이번 주 챌린지 어때?"})).json()["task_id"]
        assert (await self.last_task()).task_id == task_id
        other = await self.login(OTHER_EMAIL)
        foreign = await self.client.get(f"{ANSWERS}/{task_id}", headers={"Authorization": other})
        unknown = await self.client.get(f"{ANSWERS}/no-such-task")
        assert foreign.status_code == unknown.status_code == 404
        assert foreign.json() == unknown.json()
        assert foreign.json()["detail"] == NOT_FOUND_DETAIL
        await self.redis.delete(question_key(task_id), answer_key(task_id))

    async def test_lone_surrogate_question_is_queued(self) -> None:
        # 브라우저처럼 \ud800 이스케이프로 보냄 (httpx json=은 이 문자를 못 보냄)
        body = json.dumps({"question": "혈압 \ud800"})
        response = await self.client.post(QUESTIONS, content=body, headers={"Content-Type": "application/json"})
        assert response.status_code == 202
        task = await self.last_task()
        assert json.loads(await self.redis.get(question_key(task.task_id)))["question"] == "혈압 \ud800"
        await self.redis.delete(question_key(task.task_id), answer_key(task.task_id))

    async def test_count_returns_even_if_key_delete_fails(self) -> None:
        with (
            patch.object(Redis, "xadd", AsyncMock(side_effect=RedisConnectionError("down"))),
            patch.object(Redis, "delete", AsyncMock(side_effect=RedisConnectionError("down"))),
        ):
            response = await self.client.post(QUESTIONS, json={"question": "오늘 걸음 수?"})
        assert response.status_code == 503
        assert await self.redis.get(self.count_key) == "0"
        for key in await self.redis.keys("chat:[qa]:*"):
            await self.redis.delete(key)
