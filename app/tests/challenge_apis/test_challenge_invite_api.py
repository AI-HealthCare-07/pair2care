"""8-7 PAIR·GROUP 챌린지 만들기 + 8-8 초대 수락(join)·거절(decline)."""

from datetime import date, datetime, timedelta
from typing import Any
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase, TruncationTestCase

from app.main import app
from app.models.challenge_checks import ChallengeCheck
from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.challenges import Challenge, ChallengeStatus
from app.models.pairs import Pair, PairStatus
from app.models.users import Gender, User
from app.repositories.challenge_repository import ChallengeRepository
from app.services.challenge_rules import (
    INVITE_DUPLICATE_DETAIL,
    INVITE_GROUP_COUNT_DETAIL,
    INVITE_PAIR_COUNT_DETAIL,
    INVITE_SELF_DETAIL,
    INVITE_SOLO_DETAIL,
)
from app.services.challenges import KST, ChallengeService
from app.tests.challenge_apis.race_helpers import Gate, race
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data

URL = "/api/v1/challenges"
NOT_PAIR = "짝꿍으로 맺은 사람만 초대할 수 있어요."
ALREADY_ENDED = "이미 끝난 챌린지예요."
ALREADY_JOINED = "이미 참여 중인 챌린지예요."


def new_client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def login(client: AsyncClient, email: str) -> User:
    await client.post("/api/v1/auth/signup", json=make_signup_data(email))
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
    return await User.get(email=email)


async def make_user(email: str) -> User:
    return await User.create(
        email=email, hashed_password="x", nickname="짝꿍", gender=Gender.FEMALE, birthday=date(1990, 1, 1)
    )


async def make_pair(me: User, other: User, pair_status: PairStatus = PairStatus.ACCEPTED) -> Pair:
    """나와 other의 짝꿍 관계 (ACCEPTED만 pair_key 있음, 8-4와 같은 "작은 id:큰 id")."""
    small, large = sorted((me.id, other.id))
    return await Pair.create(
        requester=me,
        partner=other,
        invite_code=f"code-{me.id}-{other.id}-{pair_status}",
        pair_key=f"{small}:{large}" if pair_status == PairStatus.ACCEPTED else None,
        status=pair_status,
        accepted_at=datetime.now(KST),
    )


def body(mode: str, invite_user_ids: list[int], **extra: Any) -> dict[str, Any]:
    return {"title": "점심 먹고 걷기", "times_per_week": 3, "mode": mode, "invite_user_ids": invite_user_ids, **extra}


async def participants_of(challenge_id: int) -> dict[int, ParticipantStatus]:
    rows = await ChallengeParticipant.filter(challenge_id=challenge_id).values_list("user_id", "status")
    return {user_id: participant_status for user_id, participant_status in rows}


class TestCreateSharedChallenge(TestCase):
    """I1 : PAIR·GROUP 만들기 (api.md 8-7 검사·저장)."""

    async def test_pair_links_pair_id_host_joined_partner_invited(self) -> None:
        async with new_client() as client:
            me = await login(client, "pair-create@example.com")
            partner = await make_user("pair-create-partner@example.com")
            pair = await make_pair(partner, me)  # 상대가 초대해서 맺은 짝꿍도 같음
            response = await client.post(URL, json=body("PAIR", [partner.id]))

        assert response.status_code == status.HTTP_201_CREATED
        created = response.json()
        challenge = await Challenge.get(id=created["id"])
        assert challenge.pair_id == pair.id
        assert challenge.created_by_id == me.id
        assert await participants_of(challenge.id) == {
            me.id: ParticipantStatus.JOINED,
            partner.id: ParticipantStatus.INVITED,
        }
        host = await ChallengeParticipant.get(challenge_id=challenge.id, user_id=me.id)
        invited = await ChallengeParticipant.get(challenge_id=challenge.id, user_id=partner.id)
        assert host.joined_at is not None
        assert invited.joined_at is None
        # 응답 = 8-9 상세와 같은 모양 + crisis_notice
        assert created["mode"] == "PAIR"
        assert created["crisis_notice"] is None
        assert {(p["user_id"], p["status"], p["is_me"]) for p in created["participants"]} == {
            (me.id, "JOINED", True),
            (partner.id, "INVITED", False),
        }
        assert created["ended_at"] is None

    async def test_group_invites_up_to_three_without_pair_id(self) -> None:
        async with new_client() as client:
            me = await login(client, "group-create@example.com")
            friends = [await make_user(f"group-friend-{index}@example.com") for index in range(3)]
            for friend in friends:
                await make_pair(me, friend)
            response = await client.post(URL, json=body("GROUP", [friend.id for friend in friends]))

        assert response.status_code == status.HTTP_201_CREATED
        challenge = await Challenge.get(id=response.json()["id"])
        assert challenge.pair_id is None
        assert response.json()["mode"] == "GROUP"
        assert await participants_of(challenge.id) == {
            me.id: ParticipantStatus.JOINED,
            **{friend.id: ParticipantStatus.INVITED for friend in friends},
        }

    async def test_invitee_must_be_my_accepted_pair_else_409_and_nothing_saved(self) -> None:
        async with new_client() as client:
            me = await login(client, "pair-not-accepted@example.com")
            stranger = await make_user("pair-stranger@example.com")
            pending = await make_user("pair-pending@example.com")
            ended = await make_user("pair-ended@example.com")
            friend = await make_user("pair-friend-ok@example.com")
            await make_pair(me, pending, PairStatus.PENDING)
            await make_pair(me, ended, PairStatus.ENDED)
            await make_pair(me, friend)
            responses = [
                await client.post(URL, json=body("PAIR", [stranger.id])),
                await client.post(URL, json=body("PAIR", [pending.id])),
                await client.post(URL, json=body("PAIR", [ended.id])),
                await client.post(URL, json=body("GROUP", [friend.id, stranger.id])),  # 한 명이라도 아니면 안 만듦
                await client.post(URL, json=body("PAIR", [999999])),  # 없는 사용자
            ]

        for response in responses:
            assert response.status_code == status.HTTP_409_CONFLICT
            assert response.json()["detail"] == NOT_PAIR
        assert await Challenge.all().count() == 0
        assert await ChallengeParticipant.all().count() == 0

    async def test_invite_count_duplicates_and_self_are_422(self) -> None:
        """보낸 값만 봐도 틀린 초대라 422 (api.md 1장 "400 대신 422", 12/10). 짝꿍인지는 DB를 봐야 해서 409 그대로."""
        async with new_client() as client:
            me = await login(client, "pair-count@example.com")
            friends = [await make_user(f"pair-count-{index}@example.com") for index in range(4)]
            for friend in friends:
                await make_pair(me, friend)
            ids = [friend.id for friend in friends]
            responses = [
                await client.post(URL, json=body("PAIR", [])),
                await client.post(URL, json=body("PAIR", ids[:2])),
                await client.post(URL, json=body("GROUP", [])),
                await client.post(URL, json=body("GROUP", ids)),  # 나 포함 5명
                await client.post(URL, json=body("SOLO", ids[:1])),
                await client.post(URL, json=body("GROUP", [ids[0], ids[0]])),
                await client.post(URL, json=body("GROUP", [ids[0], me.id])),
            ]

        assert [response.status_code for response in responses] == [status.HTTP_422_UNPROCESSABLE_CONTENT] * 7
        assert [response.json()["detail"] for response in responses] == [
            INVITE_PAIR_COUNT_DETAIL,
            INVITE_PAIR_COUNT_DETAIL,
            INVITE_GROUP_COUNT_DETAIL,
            INVITE_GROUP_COUNT_DETAIL,
            INVITE_SOLO_DETAIL,
            INVITE_DUPLICATE_DETAIL,
            INVITE_SELF_DETAIL,
        ]
        assert await Challenge.all().count() == 0

    async def test_shared_crisis_title_is_still_checked_first(self) -> None:
        """기존 위기 표현 안내 그대로 : 짝꿍 검사보다 먼저 (아무도 짝꿍이 아니어도 CRISIS_TITLE_SHARED)."""
        async with new_client() as client:
            await login(client, "pair-crisis@example.com")
            response = await client.post(URL, json=body("PAIR", [999999], title="자해 안 하기"))

        assert response.json()["code"] == "CRISIS_TITLE_SHARED"
        assert await Challenge.all().count() == 0

    async def test_solo_still_works_without_invites(self) -> None:
        async with new_client() as client:
            me = await login(client, "solo-still@example.com")
            response = await client.post(URL, json=body("SOLO", []))

        assert response.status_code == status.HTTP_201_CREATED
        assert response.json()["mode"] == "SOLO"
        assert await participants_of(response.json()["id"]) == {me.id: ParticipantStatus.JOINED}


async def create_pair_challenge(host: AsyncClient, partner: User, **extra: Any) -> int:
    response = await host.post(URL, json=body("PAIR", [partner.id], **extra))
    assert response.status_code == status.HTTP_201_CREATED
    return int(response.json()["id"])


class TestJoinAndDecline(TestCase):
    """I2·I3·I4 : 초대받은 사람만 수락·거절, 만들기 → 수락 → 체크."""

    async def test_list_shows_partners_except_me_and_those_who_left(self) -> None:
        """목록 partners : 나를 뺀 초대 중, 참여 중인 사람. 거절한 사람은 빠지고 혼자 하는 챌린지는 빈 목록 (12/30)."""
        async with new_client() as host, new_client() as guest:
            me = await login(host, "who-host@example.com")
            partner = await login(guest, "who-guest@example.com")
            # 가입하면 닉네임이 같아서, 내 이름이 나와도 통과하지 않게 다르게 (#694 CodeRabbit, 지희 님)
            me.nickname, partner.nickname = "지우", "민수"
            await me.save(update_fields=["nickname"])
            await partner.save(update_fields=["nickname"])
            await make_pair(me, partner)
            solo = await host.post(URL, json=body("SOLO", []))
            joined_id = await create_pair_challenge(host, partner)
            declined_id = await create_pair_challenge(host, partner)

            async def partners(client: AsyncClient) -> dict[int, list[dict[str, str]]]:
                return {item["id"]: item["partners"] for item in (await client.get(URL)).json()["items"]}

            before = await partners(host)
            await guest.post(f"{URL}/{joined_id}/join", json={})
            await guest.post(f"{URL}/{declined_id}/decline")
            after = await partners(host)
            seen_by_guest = await partners(guest)

        invited = [{"nickname": partner.nickname, "status": "INVITED"}]
        assert before == {solo.json()["id"]: [], joined_id: invited, declined_id: invited}
        assert after == {
            solo.json()["id"]: [],
            joined_id: [{"nickname": partner.nickname, "status": "JOINED"}],
            declined_id: [],
        }
        assert seen_by_guest == {joined_id: [{"nickname": me.nickname, "status": "JOINED"}]}

    async def test_create_join_check_flow_with_personal_target(self) -> None:
        async with new_client() as host, new_client() as guest:
            me = await login(host, "flow-host@example.com")
            partner = await login(guest, "flow-guest@example.com")
            await make_pair(me, partner)
            challenge_id = await create_pair_challenge(host, partner)

            invited_list = await guest.get(URL)
            joined = await guest.post(f"{URL}/{challenge_id}/join", json={"times_per_week": 5})
            checked = await guest.post(f"{URL}/{challenge_id}/checks", json={})

        assert [item["id"] for item in invited_list.json()["items"]] == [challenge_id]  # 수락 전에도 목록에 보임
        assert joined.status_code == status.HTTP_200_OK
        mine = next(p for p in joined.json()["participants"] if p["is_me"])
        assert (mine["status"], mine["times_per_week"]) == ("JOINED", 5)
        assert joined.json()["my_started_on"] is not None
        row = await ChallengeParticipant.get(challenge_id=challenge_id, user_id=partner.id)
        assert row.joined_at is not None
        assert checked.status_code == status.HTTP_201_CREATED
        assert checked.json()["this_week"]["target"] == 5

    async def test_join_without_target_uses_challenge_default(self) -> None:
        async with new_client() as host, new_client() as guest:
            me = await login(host, "join-default-host@example.com")
            partner = await login(guest, "join-default-guest@example.com")
            await make_pair(me, partner)
            challenge_id = await create_pair_challenge(host, partner)
            joined = await guest.post(f"{URL}/{challenge_id}/join")

        assert joined.status_code == status.HTTP_200_OK
        row = await ChallengeParticipant.get(challenge_id=challenge_id, user_id=partner.id)
        assert row.times_per_week is None
        assert next(p for p in joined.json()["participants"] if p["is_me"])["times_per_week"] == 3

    async def test_join_target_out_of_range_is_422(self) -> None:
        async with new_client() as host, new_client() as guest:
            me = await login(host, "join-range-host@example.com")
            partner = await login(guest, "join-range-guest@example.com")
            await make_pair(me, partner)
            challenge_id = await create_pair_challenge(host, partner)
            responses = [
                await guest.post(f"{URL}/{challenge_id}/join", json={"times_per_week": value}) for value in (0, 8)
            ]

        assert [response.status_code for response in responses] == [422, 422]
        row = await ChallengeParticipant.get(challenge_id=challenge_id, user_id=partner.id)
        assert row.status == ParticipantStatus.INVITED

    async def test_join_target_boolean_is_422(self) -> None:
        """JSON true·false를 1·0으로 바꿔 받지 않음 (strict 정수). 정수는 그대로 받음."""
        async with new_client() as host, new_client() as guest:
            me = await login(host, "join-bool-host@example.com")
            partner = await login(guest, "join-bool-guest@example.com")
            await make_pair(me, partner)
            challenge_id = await create_pair_challenge(host, partner)
            booleans = [
                await guest.post(f"{URL}/{challenge_id}/join", json={"times_per_week": value})
                for value in (True, False)
            ]
            still_invited = await participants_of(challenge_id)
            joined = await guest.post(f"{URL}/{challenge_id}/join", json={"times_per_week": 2})

        assert [response.status_code for response in booleans] == [422, 422]
        assert booleans[0].json()["detail"][0]["loc"] == ["body", "times_per_week"]
        assert still_invited[partner.id] == ParticipantStatus.INVITED
        assert joined.status_code == status.HTTP_200_OK
        assert next(p for p in joined.json()["participants"] if p["is_me"])["times_per_week"] == 2

    async def test_only_invited_user_can_join_or_decline(self) -> None:
        async with new_client() as host, new_client() as guest, new_client() as other:
            me = await login(host, "only-invited-host@example.com")
            partner = await login(guest, "only-invited-guest@example.com")
            await login(other, "only-invited-other@example.com")
            await make_pair(me, partner)
            challenge_id = await create_pair_challenge(host, partner)

            stranger_join = await other.post(f"{URL}/{challenge_id}/join")
            stranger_decline = await other.post(f"{URL}/{challenge_id}/decline")
            missing = await guest.post(f"{URL}/999999/join")
            host_join = await host.post(f"{URL}/{challenge_id}/join")  # 호스트는 이미 JOINED
            host_decline = await host.post(f"{URL}/{challenge_id}/decline")

        assert (stranger_join.status_code, stranger_decline.status_code, missing.status_code) == (404, 404, 404)
        assert (host_join.status_code, host_decline.status_code) == (409, 409)
        assert host_join.json()["detail"] == ALREADY_JOINED
        assert await participants_of(challenge_id) == {
            me.id: ParticipantStatus.JOINED,
            partner.id: ParticipantStatus.INVITED,
        }

    async def test_join_twice_is_409(self) -> None:
        async with new_client() as host, new_client() as guest:
            me = await login(host, "join-twice-host@example.com")
            partner = await login(guest, "join-twice-guest@example.com")
            await make_pair(me, partner)
            challenge_id = await create_pair_challenge(host, partner)
            first = await guest.post(f"{URL}/{challenge_id}/join")
            second = await guest.post(f"{URL}/{challenge_id}/join")

        assert (first.status_code, second.status_code) == (200, 409)
        assert second.json()["detail"] == ALREADY_JOINED

    async def test_cannot_join_ended_or_expired_challenge(self) -> None:
        async with new_client() as host, new_client() as guest:
            me = await login(host, "join-ended-host@example.com")
            partner = await login(guest, "join-ended-guest@example.com")
            await make_pair(me, partner)
            ended_id = await create_pair_challenge(host, partner)
            expired_id = await create_pair_challenge(host, partner)
            await Challenge.filter(id=ended_id).update(status=ChallengeStatus.ENDED)
            yesterday = datetime.now(KST).date() - timedelta(days=1)
            await Challenge.filter(id=expired_id).update(starts_on=yesterday - timedelta(days=7), ends_on=yesterday)
            responses = [await guest.post(f"{URL}/{challenge_id}/join") for challenge_id in (ended_id, expired_id)]

        for response in responses:
            assert response.status_code == status.HTTP_409_CONFLICT
            assert response.json()["detail"] == ALREADY_ENDED
        assert await ChallengeParticipant.filter(user_id=partner.id, status=ParticipantStatus.JOINED).count() == 0

    async def test_decline_marks_left_and_hides_challenge(self) -> None:
        async with new_client() as host, new_client() as guest:
            me = await login(host, "decline-host@example.com")
            partner = await login(guest, "decline-guest@example.com")
            await make_pair(me, partner)
            challenge_id = await create_pair_challenge(host, partner)

            declined = await guest.post(f"{URL}/{challenge_id}/decline")
            again = await guest.post(f"{URL}/{challenge_id}/decline")
            join_after = await guest.post(f"{URL}/{challenge_id}/join")
            guest_detail = await guest.get(f"{URL}/{challenge_id}")
            guest_list = await guest.get(URL)
            host_detail = await host.get(f"{URL}/{challenge_id}")

        assert declined.status_code == status.HTTP_204_NO_CONTENT
        assert (again.status_code, join_after.status_code, guest_detail.status_code) == (404, 404, 404)
        assert guest_list.json()["items"] == []
        assert {p["user_id"]: p["status"] for p in host_detail.json()["participants"]}[partner.id] == "LEFT"


class TestJoinEndConcurrency(TruncationTestCase):
    """I4 : join과 end가 같은 챌린지 행 잠금으로 한 줄로 섬 (실제 DB 잠금이라 TruncationTestCase)."""

    async def make_invited_challenge(self, prefix: str) -> tuple[User, User, int]:
        host = await make_user(f"{prefix}-host@example.com")
        guest = await make_user(f"{prefix}-guest@example.com")
        await make_pair(host, guest)  # 1:N 수락은 현재 호스트와 짝꿍이어야 함 (8-8, 12/24 팀장 확정)
        today = datetime.now(KST).date()
        challenge = await Challenge.create(
            created_by=host, title="걷기", times_per_week=2, starts_on=today, status=ChallengeStatus.ACTIVE
        )
        await ChallengeParticipant.create(
            challenge=challenge, user=host, status=ParticipantStatus.JOINED, joined_at=datetime.now(KST)
        )
        await ChallengeParticipant.create(challenge=challenge, user=guest, status=ParticipantStatus.INVITED)
        return host, guest, challenge.id

    async def test_end_first_then_join_is_rejected(self) -> None:
        host, guest, challenge_id = await self.make_invited_challenge("race-end-join")
        service = ChallengeService()
        repo = ChallengeRepository
        gate = Gate()
        with patch.object(repo, "end_challenge", gate.hold(repo.end_challenge)):  # 종료가 챌린지 잠금을 쥔 채 멈춤
            results = await race(
                service.end(host, challenge_id), gate, lambda: service.join(guest, challenge_id, None), "challenges"
            )

        assert results == [200, 409]  # 종료 커밋 뒤 잠금을 얻은 join은 ENDED를 봄
        assert (await ChallengeParticipant.get(challenge_id=challenge_id, user_id=guest.id)).status == (
            ParticipantStatus.INVITED
        )

    async def test_join_first_then_end_is_rejected_as_together(self) -> None:
        host, guest, challenge_id = await self.make_invited_challenge("race-join-end")
        service = ChallengeService()
        repo = ChallengeRepository
        gate = Gate()
        with patch.object(repo, "join_challenge", gate.hold(repo.join_challenge)):  # 수락이 챌린지 잠금을 쥔 채 멈춤
            results = await race(
                service.join(guest, challenge_id, None), gate, lambda: service.end(host, challenge_id), "challenges"
            )

        assert results == [200, 409]  # 수락 커밋 뒤 end는 JOINED 2명을 보고 "함께하는 분이 있어서" 409
        assert (await Challenge.get(id=challenge_id)).status == ChallengeStatus.ACTIVE
        assert await ChallengeCheck.filter(challenge_id=challenge_id).count() == 0
