"""13-4 지난 대화 보기, 13-5 전체 지우기."""

from datetime import datetime, timedelta
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from redis.exceptions import ConnectionError as RedisConnectionError
from tortoise.contrib.test import TruncationTestCase

from app.main import app
from app.models.chat_messages import ChatHoldReason, ChatMessage
from app.models.users import User
from app.services.chat import CLEAR_ERROR, KEEP_DAYS
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data
from shared.tasks import KST

MESSAGES = "/api/v1/chat/messages"
EMAIL = "chat-history@example.com"
OTHER_EMAIL = "chat-history-other@example.com"


class TestChatMessages(TruncationTestCase):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.client = await self.enterAsyncContext(
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        )
        self.headers = {"Authorization": await self.login(EMAIL)}
        self.user = await User.get(email=EMAIL)

    async def login(self, email: str) -> str:
        assert (await self.client.post("/api/v1/auth/signup", json=make_signup_data(email))).status_code == 201
        login = await self.client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
        return f"Bearer {login.json()['access_token']}"

    async def save(self, user: User, number: int, age: timedelta = timedelta(0)) -> ChatMessage:
        row = await ChatMessage.create(user=user, task_id=f"{user.id}-{number}", question=f"질문 {number}", answer="답")
        if age:  # created_at은 auto_now_add라 넣은 뒤에 바꿈
            await ChatMessage.filter(id=row.id).update(created_at=datetime.now(KST) - age)
        return row

    async def test_newest_first_with_cursor(self) -> None:
        rows = [await self.save(self.user, number) for number in range(3)]

        first = (await self.client.get(MESSAGES, params={"limit": 2}, headers=self.headers)).json()
        assert [item["id"] for item in first["items"]] == [rows[2].id, rows[1].id]
        assert first["next_cursor"] == rows[1].id

        await ChatMessage.filter(id=rows[1].id).delete()  # 커서 행이 지워져도 이어서 봄
        last = (
            await self.client.get(MESSAGES, params={"limit": 2, "cursor": first["next_cursor"]}, headers=self.headers)
        ).json()
        assert [item["id"] for item in last["items"]] == [rows[0].id]
        assert last["next_cursor"] is None

    async def test_item_fields(self) -> None:
        row = await self.save(self.user, 1)
        await ChatMessage.filter(id=row.id).update(hold_reason=ChatHoldReason.NO_EVIDENCE)

        [item] = (await self.client.get(MESSAGES, headers=self.headers)).json()["items"]
        assert item.pop("created_at").endswith("+09:00")
        assert item == {"id": row.id, "question": "질문 1", "answer": "답", "hold_reason": "no_evidence"}

    async def test_hides_other_users_and_older_than_keep_days(self) -> None:
        await self.login(OTHER_EMAIL)
        await self.save(await User.get(email=OTHER_EMAIL), 1)
        await self.save(self.user, 2, timedelta(days=KEEP_DAYS, minutes=1))
        kept = await self.save(self.user, 3, timedelta(days=KEEP_DAYS, minutes=-1))

        body = (await self.client.get(MESSAGES, headers=self.headers)).json()
        assert [item["id"] for item in body["items"]] == [kept.id]

    async def test_empty_login_and_range(self) -> None:
        assert (await self.client.get(MESSAGES, headers=self.headers)).json() == {"items": [], "next_cursor": None}
        assert (await self.client.get(MESSAGES)).status_code == 401
        for params in ({"limit": 0}, {"limit": 51}, {"cursor": 0}):
            assert (await self.client.get(MESSAGES, params=params, headers=self.headers)).status_code == 422

    async def test_clear_deletes_only_mine(self) -> None:
        await self.login(OTHER_EMAIL)
        others = await self.save(await User.get(email=OTHER_EMAIL), 1)
        await self.save(self.user, 2)

        response = await self.client.delete(MESSAGES, headers=self.headers)
        assert (response.status_code, response.content) == (204, b"")
        assert [row.id for row in await ChatMessage.all()] == [others.id]
        assert (await self.client.delete(MESSAGES, headers=self.headers)).status_code == 204  # 비어 있어도 같음
        assert (await self.client.delete(MESSAGES)).status_code == 401

    async def test_clear_keeps_rows_when_redis_is_down(self) -> None:
        await self.save(self.user, 1)
        with patch("app.services.chat.open_redis", side_effect=RedisConnectionError):
            response = await self.client.delete(MESSAGES, headers=self.headers)
        assert (response.status_code, response.json()["detail"]) == (503, CLEAR_ERROR)
        assert await ChatMessage.filter(user_id=self.user.id).count() == 1
