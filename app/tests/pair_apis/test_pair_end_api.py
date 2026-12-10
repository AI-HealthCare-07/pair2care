"""초대 취소·짝꿍 끊기, 끊은 뒤 다시 짝꿍 (api.md 8-6)."""

from datetime import datetime, timedelta
from typing import Any
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.pairs import Pair, PairStatus
from app.models.users import User
from app.services.health_log_rules import KST
from app.services.meal_feedback_rules import as_kst
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data

PAIRS_URL = "/api/v1/pairs"
INVITES_URL = "/api/v1/pairs/invites"
INVITE_TTL = timedelta(days=7)
NOW = datetime(2026, 12, 7, 12, 0, tzinfo=KST)
PAIR_NOT_FOUND = "짝꿍을 찾을 수 없어요."  # #283 mock 문구
INVITE_USED = "이미 사용된 초대예요."
# 8-6 내가 본 상태와 잠근 뒤 상태가 다르면 409 (#306)
PAIR_STATUS_CHANGED = {
    "detail": "그사이 짝꿍 상태가 바뀌었어요. 목록을 다시 불러와 주세요.",
    "code": "PAIR_STATUS_CHANGED",
}


def end_body(expected_status: str) -> dict[str, str]:
    return {"expected_status": expected_status}


# 요청 모양: 새 화면(본 상태를 보냄)과 옛 화면 호환(본문 없음·빈 객체 → expected_status 없이 옛 8-6 동작, 12/10 팀장님)
BODY_KINDS = ("본 상태", "본문 없음", "빈 객체")


def body_of(kind: str, pair_status: str) -> dict[str, str] | None:
    if kind == "본 상태":
        return end_body(pair_status)
    return None if kind == "본문 없음" else {}


def new_client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def login(client: AsyncClient, email: str) -> User:
    await client.post("/api/v1/auth/signup", json=make_signup_data(email))
    login_response = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
    client.headers["Authorization"] = f"Bearer {login_response.json()['access_token']}"
    return await User.get(email=email)


async def make_pair(
    requester: User, invite_code: str, pair_status: PairStatus, partner: User | None = None, created_at: datetime = NOW
) -> Pair:
    """PENDING은 partner·pair_key 없음, ACCEPTED·ENDED는 둘 다 있음 (끊긴 관계는 pair_key null)."""
    pair_key = None
    if partner is not None and pair_status == PairStatus.ACCEPTED:
        small, large = sorted((requester.id, partner.id))
        pair_key = f"{small}:{large}"
    pair = await Pair.create(
        requester=requester,
        partner=partner,
        invite_code=invite_code,
        pair_key=pair_key,
        status=pair_status,
        accepted_at=None if partner is None else created_at + timedelta(hours=1),
    )
    await Pair.filter(id=pair.id).update(created_at=created_at, updated_at=created_at)
    return pair


async def row(pair_id: int) -> dict[str, Any]:
    return (await Pair.filter(id=pair_id).values())[0]


class TestPairEndAPI(TestCase):
    async def end_and_check(self, client: AsyncClient, pair: Pair, kind: str) -> None:
        """끊으면 200 {pair_id, status}. 행은 남고 status·pair_key·updated_at만 바뀜 (보낸 사람·받은 사람·코드·시각 이력 유지)."""
        before = await row(pair.id)
        with patch("app.services.pairs.now_kst", return_value=NOW):
            response = await client.post(f"{PAIRS_URL}/{pair.id}/end", json=body_of(kind, before["status"]))

        assert response.status_code == status.HTTP_200_OK
        assert response.json() == {"pair_id": pair.id, "status": "ENDED"}
        after = await row(pair.id)
        assert as_kst(after.pop("updated_at")) == NOW
        before.pop("updated_at")
        assert after == {**before, "status": PairStatus.ENDED, "pair_key": None}

    async def test_requester_cancels_pending_invite(self) -> None:
        """내가 보낸 PENDING 취소. 만료된 초대도 취소 가능 (목록에선 안 보여도 링크는 남아 있음)."""
        async with new_client() as client:
            me = await login(client, "pair-end-pending@example.com")
            cases = [("유효한 초대", NOW - timedelta(days=1)), ("만료된 초대", NOW - INVITE_TTL - timedelta(days=1))]
            for index, (label, created_at) in enumerate(cases):
                for kind in BODY_KINDS:
                    with self.subTest(label, kind=kind):
                        code = f"pending-{index}-{BODY_KINDS.index(kind)}"
                        pair = await make_pair(me, code, PairStatus.PENDING, created_at=created_at)
                        await self.end_and_check(client, pair, kind)

    async def test_either_side_ends_accepted_pair(self) -> None:
        """ACCEPTED는 보낸 사람·받은 사람 누구나 끊기 가능."""
        async with new_client() as requester_client, new_client() as partner_client:
            requester = await login(requester_client, "pair-end-requester@example.com")
            partner = await login(partner_client, "pair-end-partner@example.com")
            for label, client in (("보낸 사람", requester_client), ("받은 사람", partner_client)):
                for kind in BODY_KINDS:
                    with self.subTest(label, kind=kind):
                        code = f"accepted-{label}-{BODY_KINDS.index(kind)}"
                        pair = await make_pair(requester, code, PairStatus.ACCEPTED, partner)
                        await self.end_and_check(client, pair, kind)

    async def test_end_not_found_keeps_db(self) -> None:
        """없는 id·남의 관계·이미 ENDED는 모두 같은 404 (남의 관계가 있는지 알 수 없게). DB 그대로."""
        async with new_client() as me_client, new_client() as other_client:
            me = await login(me_client, "pair-end-me@example.com")
            other = await login(other_client, "pair-end-other@example.com")
            async with new_client() as stranger_client:
                stranger = await login(stranger_client, "pair-end-stranger@example.com")
            others_pending = await make_pair(other, "others-pending", PairStatus.PENDING)
            others_accepted = await make_pair(other, "others-accepted", PairStatus.ACCEPTED, stranger)
            my_ended = await make_pair(me, "my-ended", PairStatus.ENDED, other)
            cases = [
                ("없는 id", 999_999_999),
                ("남이 보낸 PENDING", others_pending.id),
                ("내가 속하지 않은 ACCEPTED", others_accepted.id),
                ("이미 ENDED", my_ended.id),
            ]
            for label, pair_id in cases:
                bodies: list[dict[str, str] | None] = [end_body("PENDING"), end_body("ACCEPTED"), None]
                for body in bodies:  # 404가 상태 비교(409)보다 먼저, 본문 없는 옛 호출도 같은 404
                    with self.subTest(label, body=body):
                        before = await Pair.all().order_by("id").values()
                        response = await me_client.post(f"{PAIRS_URL}/{pair_id}/end", json=body)

                        assert response.status_code == status.HTTP_404_NOT_FOUND
                        assert response.json() == {"detail": PAIR_NOT_FOUND}
                        assert await Pair.all().order_by("id").values() == before

    async def test_pair_again_after_end(self) -> None:
        """API만으로 초대 → 수락 → 끊기 → 새 초대 → 다시 수락. 같은 방향·반대 방향 모두 다시 짝꿍 200.

        옛 관계는 ENDED·pair_key null로 이력이 남고, 새 관계는 다른 pair_id·같은 pair_key("작은 id:큰 id").
        끊긴 옛 초대 코드로는 다시 수락 못 함(409), 8-5 목록엔 새 관계만.
        """
        cases = [("같은 방향", False), ("반대 방향", True)]
        for index, (label, is_reversed) in enumerate(cases):
            with self.subTest(label):
                async with new_client() as first_client, new_client() as second_client:
                    first = await login(first_client, f"pair-again-{index}-a@example.com")
                    second = await login(second_client, f"pair-again-{index}-b@example.com")
                    old_invite = (await first_client.post(INVITES_URL)).json()
                    await second_client.post(f"{INVITES_URL}/{old_invite['invite_code']}/accept")
                    old_before_end = await row(old_invite["pair_id"])
                    ended = await second_client.post(
                        f"{PAIRS_URL}/{old_invite['pair_id']}/end", json=end_body("ACCEPTED")
                    )

                    sender, receiver = (second_client, first_client) if is_reversed else (first_client, second_client)
                    new_invite = (await sender.post(INVITES_URL)).json()
                    accepted = await receiver.post(f"{INVITES_URL}/{new_invite['invite_code']}/accept")

                    before_reuse = await Pair.all().order_by("id").values()
                    reused = await first_client.post(f"{INVITES_URL}/{old_invite['invite_code']}/accept")
                    after_reuse = await Pair.all().order_by("id").values()
                    first_list = (await first_client.get(PAIRS_URL)).json()
                    second_list = (await second_client.get(PAIRS_URL)).json()

                assert ended.status_code == status.HTTP_200_OK
                assert accepted.status_code == status.HTTP_200_OK
                assert new_invite["pair_id"] != old_invite["pair_id"]

                old_row = await row(old_invite["pair_id"])
                assert old_row["status"] == PairStatus.ENDED
                assert old_row["pair_key"] is None
                for field in ("requester_id", "partner_id", "invite_code", "created_at", "accepted_at"):
                    assert old_row[field] == old_before_end[field], field

                small, large = sorted((first.id, second.id))
                new_row = await row(new_invite["pair_id"])
                assert new_row["status"] == PairStatus.ACCEPTED
                assert new_row["pair_key"] == f"{small}:{large}"
                assert {new_row["requester_id"], new_row["partner_id"]} == {first.id, second.id}

                assert reused.status_code == status.HTTP_409_CONFLICT
                assert reused.json() == {"detail": INVITE_USED}
                assert after_reuse == before_reuse

                assert [item["pair_id"] for item in first_list["items"]] == [new_invite["pair_id"]]
                assert [item["pair_id"] for item in second_list["items"]] == [new_invite["pair_id"]]
                assert first_list["items"][0]["partner"]["user_id"] == second.id
                assert second_list["items"][0]["partner"]["user_id"] == first.id

    async def test_end_with_stale_status_is_409_and_keeps_db(self) -> None:
        """#306: 보낸 초대를 "대기 중"으로 보고 취소했는데 그사이 수락됐으면 짝꿍을 끊지 않고 409. 반대 방향도 409.

        행은 그대로 (status·pair_key·partner·accepted_at·updated_at 모두).
        """
        async with new_client() as requester_client, new_client() as partner_client:
            requester = await login(requester_client, "pair-stale-requester@example.com")
            partner = await login(partner_client, "pair-stale-partner@example.com")
            accepted = await make_pair(requester, "stale-accepted", PairStatus.ACCEPTED, partner)
            pending = await make_pair(requester, "stale-pending", PairStatus.PENDING)
            cases = [
                ("수락됐는데 보낸 사람이 대기 중으로 취소", requester_client, accepted.id, "PENDING"),
                ("수락됐는데 받은 사람이 대기 중으로 보냄", partner_client, accepted.id, "PENDING"),
                ("대기 중인데 짝꿍으로 해제", requester_client, pending.id, "ACCEPTED"),
            ]
            for label, client, pair_id, expected_status in cases:
                with self.subTest(label):
                    before = await Pair.all().order_by("id").values()
                    response = await client.post(f"{PAIRS_URL}/{pair_id}/end", json=end_body(expected_status))

                    assert response.status_code == status.HTTP_409_CONFLICT
                    assert response.json() == PAIR_STATUS_CHANGED
                    assert await Pair.all().order_by("id").values() == before

    async def test_end_requires_valid_expected_status(self) -> None:
        """expected_status를 보내면 PENDING·ACCEPTED만, 그 밖의 값과 명시적 null은 422, DB 그대로.

        null은 "안 보냄"(옛 동작)으로 보지 않음: 새 화면이 값을 못 채운 실수를 경합 검사 없이 통과시키지 않게.
        """
        async with new_client() as client:
            me = await login(client, "pair-end-invalid@example.com")
            pair = await make_pair(me, "invalid-body", PairStatus.PENDING)
            cases: list[tuple[str, dict[str, Any] | None]] = [
                ("ENDED", end_body("ENDED")),
                ("EXPIRED", end_body("EXPIRED")),
                ("소문자", end_body("pending")),
                ("빈 값", end_body("")),
                ("null", {"expected_status": None}),
            ]
            for label, body in cases:
                with self.subTest(label):
                    before = await Pair.all().order_by("id").values()
                    response = await client.post(f"{PAIRS_URL}/{pair.id}/end", json=body)

                    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
                    assert await Pair.all().order_by("id").values() == before

    async def test_end_requires_login(self) -> None:
        async with new_client() as client:
            me = await login(client, "pair-end-anon@example.com")
            pair = await make_pair(me, "anon", PairStatus.PENDING)
            del client.headers["Authorization"]
            response = await client.post(f"{PAIRS_URL}/{pair.id}/end")

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert (await row(pair.id))["status"] == PairStatus.PENDING
