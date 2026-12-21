"""이메일 짝꿍 초대 동시 요청 (api.md 8-2 하루 상한, 8-4b). 요청마다 다른 연결이어야 잠금이 걸려서 TruncationTestCase."""

import asyncio
from datetime import datetime
from unittest.mock import AsyncMock, patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise import BaseDBAsyncClient
from tortoise.contrib.test import TruncationTestCase

from app.core import config
from app.main import app
from app.models.pairs import Pair, PairStatus
from app.models.users import User
from app.repositories.pair_repository import PairRepository
from app.services.pairs import EMAIL_INVITE_DAILY_LIMIT
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data

INVITES_URL = "/api/v1/pairs/invites"
ACCEPT_URL = f"{INVITES_URL}/accept"
TEST_FRONTEND_BASE_URL = "http://pair2care.test"
OVERLAP_WAIT_SECONDS = 0.5  # 다른 요청이 같은 지점에 오기를 기다리는 최대 시간


def new_client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


class TestPairEmailInviteConcurrency(TruncationTestCase):
    async def login(self, client: AsyncClient, email: str) -> User:
        await client.post("/api/v1/auth/signup", json=make_signup_data(email))
        login = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
        client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        return await User.get(email=email)

    async def test_concurrent_email_invites_keep_daily_limit(self) -> None:
        """오늘 9번 보낸 뒤 동시에 2번 → 201 하나·429 하나, 오늘 이메일 초대 정확히 10번.

        세기 직후 서로를 기다리게 해서, 잠금이 없거나 잠금 전에 읽어 스냅샷이 고정되면 둘 다 9로 세고 11번이 됨.
        """
        counts: list[int] = []
        both_counted = asyncio.Event()
        count_since = PairRepository.count_email_invites_since

        async def count_then_wait(
            repository: PairRepository, requester_id: int, created_from: datetime, using_db: BaseDBAsyncClient
        ) -> int:
            sent = await count_since(repository, requester_id, created_from, using_db)
            counts.append(sent)
            if len(counts) == 2:
                both_counted.set()
            try:
                await asyncio.wait_for(both_counted.wait(), OVERLAP_WAIT_SECONDS)
            except TimeoutError:
                pass
            return sent

        async with new_client() as client:
            me = await self.login(client, "race-mail@example.com")
            for index in range(EMAIL_INVITE_DAILY_LIMIT - 1):  # 취소된 초대(ENDED)라 5개 상한엔 안 걸림
                await Pair.create(
                    requester=me, invite_code=f"email/r{index}", is_email_invite=True, status=PairStatus.ENDED
                )
            payload = {"email": "nobody@example.com"}
            with (
                patch.object(PairRepository, "count_email_invites_since", count_then_wait),
                patch.object(config, "FRONTEND_BASE_URL", TEST_FRONTEND_BASE_URL),
                patch("app.services.pairs.send_mail", AsyncMock()),
            ):
                responses = await asyncio.gather(
                    client.post(INVITES_URL, json=payload), client.post(INVITES_URL, json=payload)
                )

        assert sorted(response.status_code for response in responses) == [
            status.HTTP_201_CREATED,
            status.HTTP_429_TOO_MANY_REQUESTS,
        ]
        assert sorted(counts) == [EMAIL_INVITE_DAILY_LIMIT - 1, EMAIL_INVITE_DAILY_LIMIT]
        assert await Pair.filter(requester_id=me.id, is_email_invite=True).count() == EMAIL_INVITE_DAILY_LIMIT

    async def test_mutual_email_invites_do_not_deadlock(self) -> None:
        """가입 회원 A·B가 동시에 서로를 이메일 초대 → 둘 다 201, 초대 2행, 메일 2통 (교착으로 한쪽이 실패하지 않음).

        잠금 직후(5개 세기) 서로를 기다리게 함. 각자 자기 행만 잠그면 둘 다 여기까지 와서 상대 행 FK 검사에서 교착이 남.
        id 순서로 둘 다 잠그면 늦은 쪽은 첫 잠금에서 기다리므로 여기서 만나지 못하고 기다림 시간만 지나 차례로 끝남.
        """
        arrived: list[int] = []
        both_locked = asyncio.Event()
        count_valid = PairRepository.count_valid_invites

        async def count_then_wait(
            repository: PairRepository, requester_id: int, created_after: datetime, using_db: BaseDBAsyncClient
        ) -> int:
            valid = await count_valid(repository, requester_id, created_after, using_db)
            arrived.append(requester_id)
            if len(arrived) == 2:
                both_locked.set()
            try:
                await asyncio.wait_for(both_locked.wait(), OVERLAP_WAIT_SECONDS)
            except TimeoutError:
                pass
            return valid

        mail = AsyncMock()
        async with new_client() as client_a, new_client() as client_b:
            user_a = await self.login(client_a, "mutual-a@example.com")
            user_b = await self.login(client_b, "mutual-b@example.com")
            with (
                patch.object(PairRepository, "count_valid_invites", count_then_wait),
                patch.object(config, "FRONTEND_BASE_URL", TEST_FRONTEND_BASE_URL),
                patch("app.services.pairs.send_mail", mail),
            ):
                responses = await asyncio.gather(
                    client_a.post(INVITES_URL, json={"email": "mutual-b@example.com"}),
                    client_b.post(INVITES_URL, json={"email": "mutual-a@example.com"}),
                    return_exceptions=True,
                )

        assert [getattr(response, "status_code", response) for response in responses] == [
            status.HTTP_201_CREATED,
            status.HTTP_201_CREATED,
        ]
        rows = await Pair.filter(is_email_invite=True).order_by("id").values("requester_id", "invitee_user_id")
        assert sorted((row["requester_id"], row["invitee_user_id"]) for row in rows) == sorted(
            [(user_a.id, user_b.id), (user_b.id, user_a.id)]
        )
        assert sorted(call.kwargs["to"] for call in mail.await_args_list) == [
            "mutual-a@example.com",
            "mutual-b@example.com",
        ]

    async def test_concurrent_accepts_of_email_invite(self) -> None:
        """대상 본인이 같은 이메일 초대를 동시에 두 번 수락 → 200 하나·409 하나, 1행 ACCEPTED."""
        async with new_client() as inviter, new_client() as invitee:
            await self.login(inviter, "race-from@example.com")
            target = await self.login(invitee, "race-to@example.com")
            with (
                patch.object(config, "FRONTEND_BASE_URL", TEST_FRONTEND_BASE_URL),
                patch("app.services.pairs.send_mail", AsyncMock()) as mail,
            ):
                created = (await inviter.post(INVITES_URL, json={"email": "race-to@example.com"})).json()
            assert mail.await_args is not None
            token = mail.await_args.kwargs["body"].split("#t=", 1)[1].split()[0]
            responses = await asyncio.gather(
                invitee.post(ACCEPT_URL, json={"token": token}), invitee.post(ACCEPT_URL, json={"token": token})
            )

        assert sorted(response.status_code for response in responses) == [status.HTTP_200_OK, status.HTTP_409_CONFLICT]
        row = await Pair.get(id=created["pair_id"])
        assert row.status == PairStatus.ACCEPTED and row.partner_id == target.id  # type: ignore[attr-defined]
