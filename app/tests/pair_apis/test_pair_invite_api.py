"""짝꿍 초대 만들기·미리보기·수락 (api.md 8-2~8-4)."""

import re
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase
from tortoise.exceptions import IntegrityError, OperationalError

from app.core import config
from app.main import app
from app.models.pairs import Pair, PairStatus
from app.models.users import User
from app.repositories.pair_repository import PairRepository, is_pair_key_conflict
from app.services.health_log_rules import KST
from app.services.meal_feedback_rules import as_kst
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data

INVITES_URL = "/api/v1/pairs/invites"
TEST_FRONTEND_BASE_URL = "http://pair2care.test"  # 예약 도메인 (실제 주소·환경변수 안 씀)
MAX_VALID_INVITES = 5
INVITE_TTL = timedelta(days=7)
TOO_MANY_INVITES = "보낸 초대가 많아요. 안 쓰는 초대를 먼저 취소해 주세요."
INVITE_NOT_FOUND = "초대를 찾을 수 없어요."  # #283 mock 문구
INVITE_USED = "이미 사용된 초대예요."
INVITE_EXPIRED = "초대 링크가 만료됐어요. 새 링크를 받아 주세요."
OWN_INVITE = "내가 보낸 초대는 수락할 수 없어요."
ALREADY_PAIRED = "이미 짝꿍이에요."


def new_client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


class TestPairInviteAPI(TestCase):
    async def login(self, client: AsyncClient, email: str, nickname: str = "테스터") -> User:
        await client.post("/api/v1/auth/signup", json=make_signup_data(email, nickname=nickname))
        login = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
        client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        return await User.get(email=email)

    async def test_create_invite(self) -> None:
        async with new_client() as client:
            me = await self.login(client, "pair-inviter@example.com")
            with patch.object(config, "FRONTEND_BASE_URL", TEST_FRONTEND_BASE_URL):
                response = await client.post(INVITES_URL)

        assert response.status_code == status.HTTP_201_CREATED
        body = response.json()
        assert set(body) == {"pair_id", "invite_code", "invite_url", "status", "created_at"}
        invite_code = body["invite_code"]
        assert re.fullmatch(r"[A-Za-z0-9_-]{43}", invite_code)  # secrets.token_urlsafe(32)
        assert body["invite_url"] == f"{TEST_FRONTEND_BASE_URL}/invite/{invite_code}"
        assert body["status"] == "PENDING"
        assert body["created_at"].endswith("+09:00")

        saved = await Pair.filter(id=body["pair_id"]).values(
            "requester_id", "partner_id", "status", "invite_code", "pair_key", "accepted_at"
        )
        assert saved == [
            {
                "requester_id": me.id,
                "partner_id": None,
                "status": PairStatus.PENDING,
                "invite_code": invite_code,
                "pair_key": None,
                "accepted_at": None,
            }
        ]

    async def make_invites(self, requester: User, statuses: list[PairStatus]) -> list[Pair]:
        return [
            await Pair.create(requester=requester, invite_code=f"fake-{requester.id}-{index}", status=pair_status)
            for index, pair_status in enumerate(statuses)
        ]

    async def test_sixth_valid_invite_is_409(self) -> None:
        async with new_client() as client:
            me = await self.login(client, "pair-limit@example.com")
            for _ in range(MAX_VALID_INVITES):
                assert (await client.post(INVITES_URL)).status_code == status.HTTP_201_CREATED
            response = await client.post(INVITES_URL)

        assert response.status_code == status.HTTP_409_CONFLICT
        assert response.json() == {"detail": TOO_MANY_INVITES}
        assert await Pair.filter(requester_id=me.id).count() == MAX_VALID_INVITES  # 409면 행이 늘지 않음

    async def test_invites_not_counted_in_limit(self) -> None:
        """만료(정확히 7일 지난 순간부터)·ACCEPTED·ENDED는 5개에서 뺌. 7일이 안 됐으면 셈."""
        now = datetime(2026, 12, 7, 12, 0, tzinfo=KST)
        cases = [
            ("정확히 7일 = 만료", PairStatus.PENDING, now - INVITE_TTL, status.HTTP_201_CREATED),
            (
                "7일 1초 전 = 아직 유효",
                PairStatus.PENDING,
                now - INVITE_TTL + timedelta(seconds=1),
                status.HTTP_409_CONFLICT,
            ),
            ("ACCEPTED", PairStatus.ACCEPTED, now, status.HTTP_201_CREATED),
            ("ENDED", PairStatus.ENDED, now, status.HTTP_201_CREATED),
        ]
        async with new_client() as client:
            for index, (label, last_status, last_created_at, expected) in enumerate(cases):
                with self.subTest(label):
                    me = await self.login(client, f"pair-count-{index}@example.com")
                    invites = await self.make_invites(me, [PairStatus.PENDING] * 4 + [last_status])
                    await Pair.filter(requester_id=me.id).update(created_at=now)
                    await Pair.filter(id=invites[-1].id).update(created_at=last_created_at)
                    with patch("app.services.pairs.now_kst", return_value=now):
                        response = await client.post(INVITES_URL)

                    assert response.status_code == expected
                    expected_count = 6 if expected == status.HTTP_201_CREATED else 5
                    assert await Pair.filter(requester_id=me.id).count() == expected_count

    async def test_preview_invite(self) -> None:
        """8-3 링크를 연 사람에게는 보낸 사람 닉네임·상태·만료 시각만 (이메일·건강정보 없음), 조회해도 DB 그대로."""
        async with new_client() as inviter_client, new_client() as viewer_client:
            await self.login(inviter_client, "pair-preview-from@example.com", nickname="민준")
            created = (await inviter_client.post(INVITES_URL)).json()
            before = await Pair.filter(id=created["pair_id"]).values()
            await self.login(viewer_client, "pair-preview-to@example.com")
            response = await viewer_client.get(f"{INVITES_URL}/{created['invite_code']}")

        assert response.status_code == status.HTTP_200_OK
        expires_at = datetime.fromisoformat(created["created_at"]) + INVITE_TTL
        assert response.json() == {
            "requester_nickname": "민준",
            "status": "PENDING",
            "expires_at": expires_at.isoformat(),
        }
        assert await Pair.filter(id=created["pair_id"]).values() == before

    async def test_preview_status_by_expiry(self) -> None:
        """PENDING은 정확히 7일이 되는 순간부터 EXPIRED(응답에서만, DB는 PENDING 그대로). ACCEPTED·ENDED는 그대로."""
        now = datetime(2026, 12, 7, 12, 0, tzinfo=KST)
        cases = [
            ("7일 1초 전 = 아직 유효", PairStatus.PENDING, now - INVITE_TTL + timedelta(seconds=1), "PENDING"),
            ("정확히 7일 = 만료", PairStatus.PENDING, now - INVITE_TTL, "EXPIRED"),
            ("만료 이후", PairStatus.PENDING, now - INVITE_TTL - timedelta(days=1), "EXPIRED"),
            ("ACCEPTED는 7일 지나도 그대로", PairStatus.ACCEPTED, now - INVITE_TTL - timedelta(days=1), "ACCEPTED"),
            ("ENDED는 7일 지나도 그대로", PairStatus.ENDED, now - INVITE_TTL - timedelta(days=1), "ENDED"),
        ]
        async with new_client() as client:
            requester = await self.login(client, "pair-expiry@example.com")
            for index, (label, pair_status, created_at, expected) in enumerate(cases):
                with self.subTest(label):
                    pair = await Pair.create(requester=requester, invite_code=f"expiry-{index}", status=pair_status)
                    await Pair.filter(id=pair.id).update(created_at=created_at)
                    before = await Pair.filter(id=pair.id).values()
                    with patch("app.services.pairs.now_kst", return_value=now):
                        response = await client.get(f"{INVITES_URL}/{pair.invite_code}")

                    assert response.status_code == status.HTTP_200_OK
                    assert response.json()["status"] == expected
                    assert response.json()["expires_at"] == (created_at + INVITE_TTL).isoformat()
                    assert await Pair.filter(id=pair.id).values() == before  # EXPIRED여도 DB는 PENDING 그대로

    async def test_accept_invite(self) -> None:
        """8-4 수락: 기존 초대 행을 갱신(새 행 없음), partner는 수락한 사람 기준 상대방(초대한 사람) 닉네임·id만."""
        async with new_client() as acceptor_client, new_client() as inviter_client:
            acceptor = await self.login(
                acceptor_client, "pair-accept-to@example.com", nickname="현영"
            )  # 먼저 가입 → 작은 id
            inviter = await self.login(inviter_client, "pair-accept-from@example.com", nickname="민준")
            created = (await inviter_client.post(INVITES_URL)).json()
            response = await acceptor_client.post(f"{INVITES_URL}/{created['invite_code']}/accept")

        assert acceptor.id < inviter.id
        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert set(body) == {"pair_id", "partner", "status", "accepted_at"}
        assert body["pair_id"] == created["pair_id"]
        assert body["partner"] == {"user_id": inviter.id, "nickname": "민준"}
        assert body["status"] == "ACCEPTED"
        assert body["accepted_at"].endswith("+09:00")

        assert await Pair.all().count() == 1
        saved = (await Pair.filter(id=created["pair_id"]).values())[0]
        assert saved["requester_id"] == inviter.id
        assert saved["partner_id"] == acceptor.id
        assert saved["status"] == PairStatus.ACCEPTED
        assert saved["pair_key"] == f"{acceptor.id}:{inviter.id}"  # 초대한 쪽 id가 커도 작은 id 먼저
        assert saved["invite_code"] == created["invite_code"]
        assert as_kst(saved["accepted_at"]).isoformat() == body["accepted_at"]

    async def test_accept_failures_keep_db(self) -> None:
        """8-4 실패 경로 (검사 순서 404 → 409 → 410 → 400). 실패하면 모든 Pair 행 그대로, 새 행 없음."""
        now = datetime(2026, 12, 7, 12, 0, tzinfo=KST)
        expired_at = now - INVITE_TTL
        async with new_client() as client, new_client() as other_client:
            me = await self.login(client, "pair-accept-fail-me@example.com")
            other = await self.login(other_client, "pair-accept-fail-other@example.com", nickname="민준")
            cases = [
                ("없는 코드", None, None, None, status.HTTP_404_NOT_FOUND, INVITE_NOT_FOUND),
                ("ACCEPTED", other, PairStatus.ACCEPTED, now, status.HTTP_409_CONFLICT, INVITE_USED),
                ("ENDED", other, PairStatus.ENDED, now, status.HTTP_409_CONFLICT, INVITE_USED),
                ("정확히 7일", other, PairStatus.PENDING, expired_at, status.HTTP_410_GONE, INVITE_EXPIRED),
                (
                    "만료 이후",
                    other,
                    PairStatus.PENDING,
                    expired_at - timedelta(days=1),
                    status.HTTP_410_GONE,
                    INVITE_EXPIRED,
                ),
                ("내 유효한 초대", me, PairStatus.PENDING, now, status.HTTP_400_BAD_REQUEST, OWN_INVITE),
                ("내 만료된 초대는 410 먼저", me, PairStatus.PENDING, expired_at, status.HTTP_410_GONE, INVITE_EXPIRED),
            ]
            for index, (label, requester, pair_status, created_at, expected_status, expected_detail) in enumerate(
                cases
            ):
                with self.subTest(label):
                    invite_code = f"no-such-{index}"
                    if requester is not None:
                        pair = await Pair.create(requester=requester, invite_code=f"fail-{index}", status=pair_status)
                        await Pair.filter(id=pair.id).update(created_at=created_at)
                        invite_code = pair.invite_code
                    before = await Pair.all().order_by("id").values()
                    with patch("app.services.pairs.now_kst", return_value=now):
                        response = await client.post(f"{INVITES_URL}/{invite_code}/accept")

                    assert response.status_code == expected_status
                    assert response.json() == {"detail": expected_detail}
                    assert await Pair.all().order_by("id").values() == before

    async def test_accept_just_before_expiry_uses_time_after_lock(self) -> None:
        """만료 1초 전 초대는 수락됨. 지금 시각은 행 잠금을 얻은 뒤에 한 번 재고, 만료 판단·accepted_at에 같은 값."""
        now = datetime(2026, 12, 7, 12, 0, tzinfo=KST)
        is_locked = False
        lock_invite = PairRepository.lock_invite

        async def lock_then_mark(repository: PairRepository, invite_code: str, using_db: Any) -> Any:
            nonlocal is_locked
            invite = await lock_invite(repository, invite_code, using_db)
            is_locked = True
            return invite

        def now_after_lock() -> datetime:
            assert is_locked, "지금 시각을 잠금 전에 쟀음"
            return now

        async with new_client() as acceptor_client, new_client() as inviter_client:
            await self.login(acceptor_client, "pair-edge-to@example.com")
            await self.login(inviter_client, "pair-edge-from@example.com")
            created = (await inviter_client.post(INVITES_URL)).json()
            await Pair.filter(id=created["pair_id"]).update(created_at=now - INVITE_TTL + timedelta(seconds=1))
            with (
                patch.object(PairRepository, "lock_invite", lock_then_mark),
                patch("app.services.pairs.now_kst", side_effect=now_after_lock),
            ):
                response = await acceptor_client.post(f"{INVITES_URL}/{created['invite_code']}/accept")

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["accepted_at"] == now.isoformat()
        saved = (await Pair.filter(id=created["pair_id"]).values("status", "accepted_at"))[0]
        assert saved["status"] == PairStatus.ACCEPTED
        assert as_kst(saved["accepted_at"]) == now

    async def test_accept_when_already_paired_is_409(self) -> None:
        """이미 ACCEPTED인 두 사람이 새 초대를 또 수락 → pair_key 유니크 충돌 409. 같은 방향·반대 방향 모두.

        충돌하면 트랜잭션이 롤백돼 기존 ACCEPTED 행·새 PENDING 초대 모두 값 그대로, 새 행 없음.
        """
        async with new_client() as acceptor_client, new_client() as inviter_client:
            await self.login(acceptor_client, "pair-dup-to@example.com")
            await self.login(inviter_client, "pair-dup-from@example.com")
            first = (await inviter_client.post(INVITES_URL)).json()
            await acceptor_client.post(f"{INVITES_URL}/{first['invite_code']}/accept")
            cases = [
                ("같은 방향", inviter_client, acceptor_client),
                ("반대 방향", acceptor_client, inviter_client),
            ]
            for label, sender, receiver in cases:
                with self.subTest(label):
                    invite_code = (await sender.post(INVITES_URL)).json()["invite_code"]
                    before = await Pair.all().order_by("id").values()
                    response = await receiver.post(f"{INVITES_URL}/{invite_code}/accept")

                    assert response.status_code == status.HTTP_409_CONFLICT
                    assert response.json() == {"detail": ALREADY_PAIRED}
                    assert await Pair.all().order_by("id").values() == before
                    assert (await Pair.get(invite_code=invite_code)).status == PairStatus.PENDING

        assert await Pair.filter(status=PairStatus.ACCEPTED).count() == 1

    async def test_accept_other_integrity_error_is_not_already_paired(self) -> None:
        """pair_key 충돌이 아닌 DB 오류(실제 FK 위반)는 409로 바꾸지 않고 그대로 올라감. DB는 롤백돼 그대로."""
        accept_invite = PairRepository.accept_invite

        async def accept_with_unknown_partner(repository: PairRepository, pair_id: int, *args: Any) -> None:
            _, accepted_at, pair_key, using_db = args
            await accept_invite(repository, pair_id, 999_999_999, accepted_at, pair_key, using_db)  # 없는 회원

        async with new_client() as acceptor_client, new_client() as inviter_client:
            await self.login(acceptor_client, "pair-fk-to@example.com")
            await self.login(inviter_client, "pair-fk-from@example.com")
            created = (await inviter_client.post(INVITES_URL)).json()
            before = await Pair.all().order_by("id").values()
            with (
                patch.object(PairRepository, "accept_invite", accept_with_unknown_partner),
                self.assertRaises(IntegrityError) as raised,
            ):
                await acceptor_client.post(f"{INVITES_URL}/{created['invite_code']}/accept")

        assert "foreign key constraint fails" in str(raised.exception)
        assert await Pair.all().order_by("id").values() == before

    async def test_only_pair_key_duplicate_is_pair_conflict(self) -> None:
        """실제 MySQL 예외로 확인: 같은 중복(1062)이어도 invite_code 유니크 충돌은 짝꿍 충돌이 아님."""
        async with new_client() as client:
            me = await self.login(client, "pair-dup-kind@example.com")
        await Pair.create(requester=me, invite_code="dup-code", pair_key="1:2", status=PairStatus.ACCEPTED)
        cases: list[tuple[str, dict[str, Any], bool]] = [
            ("pair_key 중복", {"invite_code": "other-code", "pair_key": "1:2"}, True),
            ("invite_code 중복", {"invite_code": "dup-code"}, False),
        ]
        for label, values, expected in cases:
            with self.subTest(label), self.assertRaises(IntegrityError) as raised:
                await Pair.create(requester=me, status=PairStatus.PENDING, **values)
            assert is_pair_key_conflict(raised.exception) is expected

    async def test_accept_rolls_back_when_nickname_lookup_fails(self) -> None:
        """응답용 닉네임 조회가 실패하면 수락 갱신도 함께 롤백 (api.md 8-4 "실패하면 바뀌는 값 없음").

        오류는 삼키거나 다른 응답으로 바꾸지 않고 그대로 올라감. 롤백됐으니 같은 초대를 다시 수락하면 200.
        """
        async with new_client() as acceptor_client, new_client() as inviter_client:
            await self.login(acceptor_client, "pair-nick-fail-to@example.com")
            inviter = await self.login(inviter_client, "pair-nick-fail-from@example.com", nickname="민준")
            created = (await inviter_client.post(INVITES_URL)).json()
            accept_url = f"{INVITES_URL}/{created['invite_code']}/accept"
            before = (await Pair.filter(id=created["pair_id"]).values())[0]
            with (
                patch.object(PairRepository, "get_nickname", side_effect=OperationalError("닉네임 조회 실패 (테스트)")),
                self.assertRaises(OperationalError) as raised,
            ):
                await acceptor_client.post(accept_url)
            after = (await Pair.filter(id=created["pair_id"]).values())[0]
            retried = await acceptor_client.post(accept_url)

        assert str(raised.exception) == "닉네임 조회 실패 (테스트)"
        assert after == before
        assert after["status"] == PairStatus.PENDING
        assert after["partner_id"] is None
        assert after["pair_key"] is None
        assert after["accepted_at"] is None
        assert after["updated_at"] == before["updated_at"]
        assert retried.status_code == status.HTTP_200_OK
        assert retried.json()["partner"] == {"user_id": inviter.id, "nickname": "민준"}

    async def test_accept_requires_login(self) -> None:
        async with new_client() as client:
            await self.login(client, "pair-accept-anon@example.com")
            created = (await client.post(INVITES_URL)).json()
            del client.headers["Authorization"]
            response = await client.post(f"{INVITES_URL}/{created['invite_code']}/accept")

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert (await Pair.filter(id=created["pair_id"]).values("status", "partner_id"))[0] == {
            "status": PairStatus.PENDING,
            "partner_id": None,
        }

    async def test_preview_unknown_code_is_404(self) -> None:
        async with new_client() as client:
            await self.login(client, "pair-preview-404@example.com")
            response = await client.get(f"{INVITES_URL}/no-such-code")

        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert response.json() == {"detail": INVITE_NOT_FOUND}

    async def test_preview_requires_login(self) -> None:
        async with new_client() as client:
            await self.login(client, "pair-preview-anon@example.com")
            created = (await client.post(INVITES_URL)).json()
            del client.headers["Authorization"]
            response = await client.get(f"{INVITES_URL}/{created['invite_code']}")

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    async def test_create_invite_requires_login(self) -> None:
        async with new_client() as client:
            response = await client.post(INVITES_URL)

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert await Pair.all().count() == 0
