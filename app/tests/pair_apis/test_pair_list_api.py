"""내 짝꿍 목록·보낸 초대 목록 (api.md 8-5)."""

from datetime import datetime, timedelta
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.core import config
from app.main import app
from app.models.pairs import Pair, PairStatus
from app.models.users import User
from app.services.health_log_rules import KST
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data

PAIRS_URL = "/api/v1/pairs"
INVITES_URL = "/api/v1/pairs/invites"
TEST_FRONTEND_BASE_URL = "http://pair2care.test"  # 예약 도메인 (실제 주소·환경변수 안 씀)
INVITE_TTL = timedelta(days=7)
NOW = datetime(2026, 12, 7, 12, 0, tzinfo=KST)


def new_client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def login(client: AsyncClient, email: str, nickname: str) -> User:
    await client.post("/api/v1/auth/signup", json=make_signup_data(email, nickname=nickname))
    login_response = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
    client.headers["Authorization"] = f"Bearer {login_response.json()['access_token']}"
    return await User.get(email=email)


async def make_accepted(requester: User, partner: User, accepted_at: datetime) -> Pair:
    small, large = sorted((requester.id, partner.id))
    return await Pair.create(
        requester=requester,
        partner=partner,
        invite_code=f"accepted-{requester.id}-{partner.id}",
        pair_key=f"{small}:{large}",
        status=PairStatus.ACCEPTED,
        accepted_at=accepted_at,
    )


async def make_invite(requester: User, invite_code: str, pair_status: PairStatus, created_at: datetime) -> Pair:
    pair = await Pair.create(requester=requester, invite_code=invite_code, status=pair_status)
    await Pair.filter(id=pair.id).update(created_at=created_at)
    return pair


class TestPairListAPI(TestCase):
    async def test_accepted_shows_the_other_side(self) -> None:
        """status 생략 → ACCEPTED. 내가 보낸 쪽이든 받은 쪽이든 partner는 상대방, 남의 관계·ENDED는 빠짐.

        최신 수락 먼저, 수락 시각이 같으면 id 큰 것 먼저.
        """
        async with new_client() as me_client, new_client() as minjun_client:
            me = await login(me_client, "pair-list-me@example.com", "지희")
            minjun = await login(minjun_client, "pair-list-minjun@example.com", "민준")
            async with new_client() as other_client:
                hyunyoung = await login(other_client, "pair-list-hyunyoung@example.com", "현영")
                seongeun = await login(other_client, "pair-list-seongeun@example.com", "성은")
                stranger = await login(other_client, "pair-list-stranger@example.com", "남남")

            # 가장 오래된 수락을 마지막에 만듦 → id 순서만으로는 기대 순서가 안 나옴 (수락 시각 정렬도 검증)
            received = await make_accepted(hyunyoung, me, NOW)  # 현영이 보낸 초대를 내가 수락
            same_time = await make_accepted(seongeun, me, NOW)  # 수락 시각 같음 → id 큰 이 행이 먼저
            sent = await make_accepted(me, minjun, NOW - timedelta(days=1))  # 내가 보낸 초대를 민준이 수락 (id 가장 큼)
            await make_accepted(hyunyoung, stranger, NOW)  # 남의 관계
            ended = await make_accepted(me, stranger, NOW)
            await Pair.filter(id=ended.id).update(status=PairStatus.ENDED, pair_key=None)
            await make_invite(me, "my-pending", PairStatus.PENDING, NOW)  # PENDING은 ACCEPTED 목록에 없음

            before = await Pair.all().order_by("id").values()
            my_list = await me_client.get(PAIRS_URL)
            explicit = await me_client.get(PAIRS_URL, params={"status": "ACCEPTED"})
            minjun_list = await minjun_client.get(PAIRS_URL)

        assert my_list.status_code == status.HTTP_200_OK
        assert my_list.json() == {
            "items": [
                {
                    "pair_id": same_time.id,
                    "partner": {"user_id": seongeun.id, "nickname": "성은"},
                    "status": "ACCEPTED",
                    "accepted_at": NOW.isoformat(),
                },
                {
                    "pair_id": received.id,
                    "partner": {"user_id": hyunyoung.id, "nickname": "현영"},
                    "status": "ACCEPTED",
                    "accepted_at": NOW.isoformat(),
                },
                {
                    "pair_id": sent.id,
                    "partner": {"user_id": minjun.id, "nickname": "민준"},
                    "status": "ACCEPTED",
                    "accepted_at": (NOW - timedelta(days=1)).isoformat(),
                },
            ]
        }
        assert explicit.json() == my_list.json()
        assert minjun_list.json() == {
            "items": [
                {
                    "pair_id": sent.id,
                    "partner": {"user_id": me.id, "nickname": "지희"},  # 민준 기준 상대방은 나
                    "status": "ACCEPTED",
                    "accepted_at": (NOW - timedelta(days=1)).isoformat(),
                }
            ]
        }
        assert await Pair.all().order_by("id").values() == before

    async def test_pending_lists_only_my_valid_invites(self) -> None:
        """PENDING → 내가 보낸 만료 전 초대만 (정확히 7일부터 빠짐), invite_url은 8-2 응답과 같은 값.

        최신 먼저, 만든 시각이 같으면 id 큰 것 먼저. 조회만 하고 DB는 그대로.
        """
        expired_at = NOW - INVITE_TTL
        async with new_client() as me_client, new_client() as other_client:
            me = await login(me_client, "pair-pending-me@example.com", "지희")
            other = await login(other_client, "pair-pending-other@example.com", "민준")
            with patch.object(config, "FRONTEND_BASE_URL", TEST_FRONTEND_BASE_URL):
                created = (await me_client.post(INVITES_URL)).json()
            await Pair.filter(id=created["pair_id"]).update(created_at=NOW - timedelta(hours=1))
            older = await make_invite(me, "older", PairStatus.PENDING, NOW - timedelta(days=2))
            same_time = await make_invite(me, "same-time", PairStatus.PENDING, NOW - timedelta(days=2))
            almost = await make_invite(me, "almost", PairStatus.PENDING, expired_at + timedelta(seconds=1))
            await make_invite(me, "exactly-7-days", PairStatus.PENDING, expired_at)
            await make_invite(me, "after-expiry", PairStatus.PENDING, expired_at - timedelta(days=1))
            await make_invite(me, "used", PairStatus.ACCEPTED, NOW)
            await make_invite(me, "ended", PairStatus.ENDED, NOW)
            await make_invite(other, "others", PairStatus.PENDING, NOW)

            before = await Pair.all().order_by("id").values()
            with (
                patch("app.services.pairs.now_kst", return_value=NOW),
                patch.object(config, "FRONTEND_BASE_URL", TEST_FRONTEND_BASE_URL),
            ):
                response = await me_client.get(PAIRS_URL, params={"status": "PENDING"})

        assert response.status_code == status.HTTP_200_OK
        items = response.json()["items"]
        assert [item["pair_id"] for item in items] == [created["pair_id"], same_time.id, older.id, almost.id]
        assert items[0] == {
            "pair_id": created["pair_id"],
            "partner": None,
            "status": "PENDING",
            "invite_url": created["invite_url"],
            "created_at": (NOW - timedelta(hours=1)).isoformat(),
        }
        assert items[1]["invite_url"] == f"{TEST_FRONTEND_BASE_URL}/invite/same-time"
        assert items[3]["created_at"] == (expired_at + timedelta(seconds=1)).isoformat()
        assert await Pair.all().order_by("id").values() == before

    async def test_empty_lists(self) -> None:
        async with new_client() as client:
            await login(client, "pair-empty@example.com", "지희")
            for pair_status in ("ACCEPTED", "PENDING"):
                with self.subTest(pair_status):
                    response = await client.get(PAIRS_URL, params={"status": pair_status})
                    assert response.status_code == status.HTTP_200_OK
                    assert response.json() == {"items": []}

    async def test_unknown_status_is_422(self) -> None:
        async with new_client() as client:
            await login(client, "pair-bad-status@example.com", "지희")
            for pair_status in ("ENDED", "EXPIRED", "abc", "accepted", ""):
                with self.subTest(pair_status):
                    response = await client.get(PAIRS_URL, params={"status": pair_status})
                    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    async def test_list_requires_login(self) -> None:
        async with new_client() as client:
            response = await client.get(PAIRS_URL)
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
