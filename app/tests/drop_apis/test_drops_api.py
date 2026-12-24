"""8-16 물방울 잔액과 이력 `GET /api/v1/drops` (api.md 8-16, REQ-CHAL-005). 모든 데이터는 가상 값.

잔액 = 본인 원장 amount 전체 합 (가입·챌린지 보상 + 쓰기 음수). 이력은 최근 것부터, 본인 것만.
"""

from datetime import date, datetime, timedelta
from typing import Any

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.challenge_checks import RewardMode
from app.models.challenges import Challenge
from app.models.drop_transactions import DropSource, DropTransaction
from app.models.users import User
from app.services.health_log_rules import KST
from app.tests.factories import make_signup_data

URL = "/api/v1/drops"
BASE = datetime(2026, 12, 23, 0, 10, tzinfo=KST)


async def signup(client: AsyncClient, email: str) -> tuple[dict[str, str], User]:
    response = await client.post("/api/v1/auth/signup", json=make_signup_data(email))
    return {"Authorization": f"Bearer {response.json()['access_token']}"}, await User.get(email=email)


async def add_row(user: User, key: str, amount: int, source: DropSource, at: datetime, **extra: Any) -> None:
    row = await DropTransaction.create(user=user, source=source, amount=amount, idempotency_key=key, **extra)
    await DropTransaction.filter(id=row.id).update(created_at=at)  # 정렬 확인용으로 시각을 정함


class TestDropsAPI(TestCase):
    async def test_requires_login(self) -> None:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get(URL)
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    async def test_new_user_sees_signup_bonus(self) -> None:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers, _ = await signup(client, "drops-new@example.com")
            response = await client.get(URL, headers=headers)

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert body["balance"] == 10
        assert len(body["history"]) == 1
        item = body["history"][0]
        assert {k: v for k, v in item.items() if k != "created_at"} == {
            "source": "SIGNUP",
            "amount": 10,
            "reward_date": None,
            "challenge_id": None,
            "challenge_title": None,
            "reward_mode": None,
        }
        assert item["created_at"].endswith("+09:00")

    async def test_balance_includes_spending_and_history_is_newest_first(self) -> None:
        """받은 것 + 쓴 것(음수) 합이 잔액. 0개 정산 행도 보이고, created_at 늦은 순(같으면 id 역순)."""
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers, user = await signup(client, "drops-mix@example.com")
            await DropTransaction.filter(user_id=user.id).update(created_at=BASE - timedelta(days=3))
            challenge = await Challenge.create(
                created_by=user, title="가짜 물 마시기", times_per_week=3, starts_on=date(2026, 12, 1)
            )
            challenge_extra = {
                "challenge": challenge,
                "reward_date": date(2026, 12, 21),
                "reward_mode": RewardMode.PAIR,
            }
            await add_row(user, "challenge:a", 2, DropSource.CHALLENGE, BASE, **challenge_extra)
            await add_row(
                user,
                "challenge:b",
                0,
                DropSource.CHALLENGE,
                BASE,
                **challenge_extra | {"reward_date": date(2026, 12, 20)},
            )
            await add_row(user, "garden:fake-1", -3, DropSource.GARDEN, BASE + timedelta(hours=1))
            await add_row(user, "game:fake-1", -1, DropSource.GAME, BASE + timedelta(hours=2))

            response = await client.get(URL, headers=headers)

        body = response.json()
        assert body["balance"] == 10 + 2 + 0 - 3 - 1
        assert [(h["source"], h["amount"]) for h in body["history"]] == [
            ("GAME", -1),
            ("GARDEN", -3),
            ("CHALLENGE", 0),  # 같은 시각이면 나중에 넣은 행(id 큰 것)이 먼저
            ("CHALLENGE", 2),
            ("SIGNUP", 10),
        ]
        challenge_item = body["history"][3]
        assert challenge_item["challenge_id"] == challenge.id
        assert challenge_item["challenge_title"] == "가짜 물 마시기"
        assert challenge_item["reward_mode"] == "PAIR"
        assert challenge_item["reward_date"] == "2026-12-21"
        assert body["history"][1]["challenge_title"] is None

    async def test_only_my_rows(self) -> None:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers, _ = await signup(client, "drops-me@example.com")
            _, other = await signup(client, "drops-other@example.com")
            await add_row(other, "game:other-1", -5, DropSource.GAME, BASE)

            body = (await client.get(URL, headers=headers)).json()

        assert body["balance"] == 10
        assert [h["source"] for h in body["history"]] == ["SIGNUP"]

    async def test_deleted_challenge_row_has_null_challenge_fields(self) -> None:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers, user = await signup(client, "drops-deleted@example.com")
            await DropTransaction.filter(user_id=user.id).update(created_at=BASE - timedelta(days=3))
            challenge = await Challenge.create(
                created_by=user, title="가짜 절주", times_per_week=3, starts_on=date(2026, 12, 1)
            )
            await add_row(
                user,
                "challenge:x",
                1,
                DropSource.CHALLENGE,
                BASE + timedelta(days=1),
                challenge=challenge,
                reward_date=date(2026, 12, 21),
                reward_mode=RewardMode.SOLO,
            )
            await challenge.delete()

            body = (await client.get(URL, headers=headers)).json()

        item = body["history"][0]
        assert (item["source"], item["amount"], item["challenge_id"], item["challenge_title"]) == (
            "CHALLENGE",
            1,
            None,
            None,
        )
        assert item["reward_date"] == "2026-12-21"
        assert body["balance"] == 11

    async def test_limit_cuts_history_but_not_balance(self) -> None:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers, user = await signup(client, "drops-limit@example.com")
            for i in range(3):
                await add_row(user, f"game:limit-{i}", -1, DropSource.GAME, BASE + timedelta(minutes=i))

            body = (await client.get(URL, params={"limit": 2}, headers=headers)).json()
            default_body = (await client.get(URL, headers=headers)).json()

        assert body["balance"] == 7
        assert len(body["history"]) == 2
        assert len(default_body["history"]) == 4  # 기본 30

    async def test_limit_out_of_range_is_422(self) -> None:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers, _ = await signup(client, "drops-422@example.com")
            for bad in ("0", "101", "abc"):
                response = await client.get(URL, params={"limit": bad}, headers=headers)
                assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT, bad
            assert (await client.get(URL, params={"limit": 100}, headers=headers)).status_code == 200
