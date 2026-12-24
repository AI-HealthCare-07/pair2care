"""8-8 leave·호스트 넘기기, 8-6 짝꿍 끊기 ↔ 1:N 연동, 1:N 초대 수락 검사 (12/24 팀장 확정).

물방울(8-16)은 정산 규칙을 바꾸지 않고, 나가기 전후 체크가 지금 규칙대로 정산되는지만 확인.
"""

from datetime import date, datetime, time, timedelta
from unittest.mock import patch

from starlette import status
from tortoise.contrib.test import TestCase, TruncationTestCase

from app.models.challenge_checks import ChallengeCheck, RewardMode
from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.challenges import Challenge, ChallengeStatus
from app.models.drop_transactions import DropSource, DropTransaction
from app.models.pairs import Pair
from app.models.users import User
from app.repositories.challenge_repository import ChallengeRepository
from app.services.challenges import KST, ChallengeService
from app.services.drop_settlement import settle_challenge_rewards
from app.services.pairs import PairService
from app.tests.challenge_apis.race_helpers import Gate, outcome, race
from app.tests.challenge_apis.test_challenge_invite_api import (
    URL,
    body,
    login,
    make_pair,
    make_user,
    new_client,
    participants_of,
)

JOINED, INVITED, LEFT = ParticipantStatus.JOINED, ParticipantStatus.INVITED, ParticipantStatus.LEFT
NOT_FOUND = "챌린지를 찾을 수 없어요."
ALREADY_ENDED = "이미 끝난 챌린지예요."
NOT_YET_JOINED = "아직 수락하지 않은 초대예요. 거절하기를 써 주세요."
ALONE = "함께하는 분이 없어서 나갈 수 없어요. 챌린지 끝내기를 써 주세요."
INVALID_OWNER = "새 호스트는 함께 참여 중인 분 중에서 골라 주세요."
PAIR_ENDED_JOIN = "짝꿍 관계가 끝나서 참여할 수 없어요."


async def users(prefix: str, count: int) -> list[User]:
    return [await make_user(f"{prefix}-{index}@example.com") for index in range(count)]


async def group_challenge(
    host: User,
    members: list[tuple[User, ParticipantStatus]],
    *,
    pair: Pair | None = None,
    ends_on: date | None = None,
    challenge_status: ChallengeStatus = ChallengeStatus.ACTIVE,
) -> Challenge:
    """호스트 JOINED + members (JOINED는 적은 순서대로 1분씩 늦게 들어옴). pair를 주면 1:1."""
    base = datetime.now(KST) - timedelta(hours=1)
    challenge = await Challenge.create(
        created_by=host,
        pair=pair,
        title="같이 걷기",
        times_per_week=3,
        starts_on=base.date() - timedelta(days=7),
        ends_on=ends_on,
        status=challenge_status,
    )
    await ChallengeParticipant.create(challenge=challenge, user=host, status=JOINED, joined_at=base)
    for minutes, (member, member_status) in enumerate(members, start=1):
        joined_at = base + timedelta(minutes=minutes) if member_status == JOINED else None
        await ChallengeParticipant.create(challenge=challenge, user=member, status=member_status, joined_at=joined_at)
    return challenge


async def owner_of(challenge: Challenge) -> int:
    return (await Challenge.get(id=challenge.id)).created_by_id


async def leave(user: User, challenge: Challenge, new_owner: int | None = None) -> int:
    return await outcome(ChallengeService().leave(user, challenge.id, new_owner))


async def leave_detail(user: User, challenge: Challenge, new_owner: int | None = None) -> str:
    try:
        await ChallengeService().leave(user, challenge.id, new_owner)
    except Exception as error:  # HTTPException
        return str(getattr(error, "detail", error))
    return "ok"


async def end_pair(user: User, pair: Pair) -> int:
    return await outcome(PairService().end_pair(user, pair.id, "ACCEPTED"))


class TestLeaveApi(TestCase):
    """HTTP 경로 : 204, 본문 생략, 422, 나간 뒤 목록·상세."""

    async def test_member_leaves_with_204_and_others_see_left(self) -> None:
        async with new_client() as host_client, new_client() as member_client, new_client() as third_client:
            host = await login(host_client, "leave-api-host@example.com")
            member = await login(member_client, "leave-api-member@example.com")
            third = await login(third_client, "leave-api-third@example.com")
            for other in (member, third):
                await make_pair(host, other)
            created = await host_client.post(URL, json=body("GROUP", [member.id, third.id]))
            challenge_id = created.json()["id"]
            for client in (member_client, third_client):
                assert (await client.post(f"{URL}/{challenge_id}/join")).status_code == status.HTTP_200_OK
            assert (await member_client.post(f"{URL}/{challenge_id}/checks", json={})).status_code == 201

            response = await member_client.post(f"{URL}/{challenge_id}/leave")
            again = await member_client.post(f"{URL}/{challenge_id}/leave", json={})
            mine = await member_client.get(f"{URL}/{challenge_id}")
            my_list = await member_client.get(URL)
            host_detail = await host_client.get(f"{URL}/{challenge_id}")

        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert response.content == b""
        assert again.status_code == status.HTTP_404_NOT_FOUND  # 두 번째는 이미 나감
        assert again.json()["detail"] == NOT_FOUND
        assert mine.status_code == status.HTTP_404_NOT_FOUND
        assert all(item["id"] != challenge_id for item in my_list.json()["items"])
        statuses = {p["user_id"]: p["status"] for p in host_detail.json()["participants"]}
        assert statuses == {host.id: "JOINED", member.id: "LEFT", third.id: "JOINED"}
        assert host_detail.json()["mode"] == "GROUP" and host_detail.json()["is_owner"] is True
        # 체크 기록은 남음
        assert await ChallengeCheck.filter(challenge_id=challenge_id, user_id=member.id).count() == 1

    async def test_non_integer_new_owner_is_422(self) -> None:
        async with new_client() as client:
            await login(client, "leave-api-422@example.com")
            for value in (True, "7", 1.5):
                response = await client.post(f"{URL}/1/leave", json={"new_owner_user_id": value})
                assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    async def test_unknown_challenge_is_404(self) -> None:
        async with new_client() as client:
            await login(client, "leave-api-404@example.com")
            response = await client.post(f"{URL}/999999/leave")
        assert response.status_code == status.HTTP_404_NOT_FOUND


class TestGroupLeave(TestCase):
    async def test_member_leaves_host_and_others_continue(self) -> None:
        host, member, third = await users("gl-member", 3)
        challenge = await group_challenge(host, [(member, JOINED), (third, JOINED)])

        assert await leave(member, challenge) == 200

        assert await participants_of(challenge.id) == {host.id: JOINED, member.id: LEFT, third.id: JOINED}
        assert await owner_of(challenge) == host.id

    async def test_host_hands_over_to_chosen_member(self) -> None:
        host, first, second = await users("gl-chosen", 3)
        challenge = await group_challenge(host, [(first, JOINED), (second, JOINED)])

        assert await leave(host, challenge, new_owner=second.id) == 200

        assert await owner_of(challenge) == second.id
        assert await participants_of(challenge.id) == {host.id: LEFT, first.id: JOINED, second.id: JOINED}

    async def test_host_without_choice_hands_over_to_earliest_joined(self) -> None:
        host, early, late, invited = await users("gl-default", 4)
        challenge = await group_challenge(host, [(early, JOINED), (late, JOINED), (invited, INVITED)])
        # 행 순서와 상관없이 joined_at이 빠른 사람
        await ChallengeParticipant.filter(challenge_id=challenge.id, user_id=early.id).update(
            joined_at=datetime.now(KST) - timedelta(minutes=5)
        )
        await ChallengeParticipant.filter(challenge_id=challenge.id, user_id=late.id).update(
            joined_at=datetime.now(KST) - timedelta(minutes=50)
        )

        assert await leave(host, challenge) == 200

        assert await owner_of(challenge) == late.id
        assert (await participants_of(challenge.id))[invited.id] == INVITED  # 초대는 그대로

    async def test_invalid_new_owner_is_409_and_nothing_changes(self) -> None:
        host, member, invited, gone, stranger = await users("gl-invalid", 5)
        challenge = await group_challenge(host, [(member, JOINED), (invited, INVITED), (gone, LEFT)])
        before = await participants_of(challenge.id)

        for candidate in (host.id, invited.id, gone.id, stranger.id, 0):
            assert await leave_detail(host, challenge, new_owner=candidate) == INVALID_OWNER
            assert await leave(host, challenge, new_owner=candidate) == 409

        assert await participants_of(challenge.id) == before
        assert await owner_of(challenge) == host.id

    async def test_non_host_new_owner_is_ignored(self) -> None:
        """호스트가 아닌 사람이 보낸 new_owner_user_id는 무시 (넘길 권한 없음). 잘못된 값이어도 나가기는 됨."""
        host, member, third = await users("gl-nonhost-owner", 3)
        challenge = await group_challenge(host, [(member, JOINED), (third, JOINED)])

        assert await leave(member, challenge, new_owner=999999) == 200

        assert await owner_of(challenge) == host.id
        assert (await participants_of(challenge.id))[member.id] == LEFT

    async def test_last_joined_must_end_instead(self) -> None:
        host, invited, gone = await users("gl-last", 3)
        challenge = await group_challenge(host, [(invited, INVITED), (gone, LEFT)])
        solo_host = (await users("gl-last-solo", 1))[0]
        solo = await group_challenge(solo_host, [])

        assert await leave_detail(host, challenge) == ALONE
        assert await leave_detail(solo_host, solo) == ALONE
        assert (await participants_of(challenge.id))[host.id] == JOINED
        assert await participants_of(solo.id) == {solo_host.id: JOINED}

    async def test_invited_is_told_to_decline(self) -> None:
        host, invited = await users("gl-invited", 2)
        challenge = await group_challenge(host, [(invited, INVITED)])

        assert await leave_detail(invited, challenge) == NOT_YET_JOINED
        assert (await participants_of(challenge.id))[invited.id] == INVITED

    async def test_finished_challenge_is_409(self) -> None:
        host, member = await users("gl-finished", 2)
        ended = await group_challenge(host, [(member, JOINED)], challenge_status=ChallengeStatus.ENDED)
        yesterday = datetime.now(KST).date() - timedelta(days=1)
        expired = await group_challenge(host, [(member, JOINED)], ends_on=yesterday)

        for challenge in (ended, expired):
            assert await leave_detail(member, challenge) == ALREADY_ENDED
            assert await leave(host, challenge) == 409
            assert await participants_of(challenge.id) == {host.id: JOINED, member.id: JOINED}

    async def test_end_date_today_can_still_leave(self) -> None:
        host, member = await users("gl-today", 2)
        challenge = await group_challenge(host, [(member, JOINED)], ends_on=datetime.now(KST).date())

        assert await leave(member, challenge) == 200

    async def test_duplicate_leave_is_404(self) -> None:
        host, member, third = await users("gl-dup", 3)
        challenge = await group_challenge(host, [(member, JOINED), (third, JOINED)])

        assert await leave(member, challenge) == 200
        assert await leave_detail(member, challenge) == NOT_FOUND


class TestOneToOneLeave(TestCase):
    async def test_leave_makes_partner_decide_then_continue_solo(self) -> None:
        async with new_client() as host_client, new_client() as guest_client:
            host = await login(host_client, "l11-host@example.com")
            guest = await login(guest_client, "l11-guest@example.com")
            await make_pair(host, guest)
            created = await host_client.post(URL, json=body("PAIR", [guest.id]))
            challenge_id = created.json()["id"]
            await guest_client.post(f"{URL}/{challenge_id}/join")

            # 1:1은 new_owner_user_id를 보내도 무시
            left = await host_client.post(f"{URL}/{challenge_id}/leave", json={"new_owner_user_id": guest.id})
            deciding = await guest_client.get(f"{URL}/{challenge_id}")
            check = await guest_client.post(f"{URL}/{challenge_id}/checks", json={})
            solo = await guest_client.post(f"{URL}/{challenge_id}/continue-solo")

        assert left.status_code == status.HTTP_204_NO_CONTENT
        assert deciding.json()["decision_required"] is True
        assert check.status_code == status.HTTP_409_CONFLICT  # 고르기 전 새 체크 막음 (기존 규칙)
        assert solo.status_code == status.HTTP_200_OK
        assert solo.json()["mode"] == "SOLO" and solo.json()["is_owner"] is True
        assert await participants_of(challenge_id) == {host.id: LEFT, guest.id: JOINED}

    async def test_host_leave_while_partner_invited_must_end(self) -> None:
        host, guest = await users("l11-invited", 2)
        pair = await make_pair(host, guest)
        challenge = await group_challenge(host, [(guest, INVITED)], pair=pair)

        assert await leave_detail(host, challenge) == ALONE
        assert await participants_of(challenge.id) == {host.id: JOINED, guest.id: INVITED}

    async def test_partner_leave_keeps_owner(self) -> None:
        host, guest = await users("l11-owner", 2)
        pair = await make_pair(host, guest)
        challenge = await group_challenge(host, [(guest, JOINED)], pair=pair)

        assert await leave(host, challenge) == 200

        assert await owner_of(challenge) == host.id  # 1:1은 넘기지 않음, 남은 사람이 continue-solo로 가져감
        assert (await Challenge.get(id=challenge.id)).pair_id == pair.id


class TestPairEndGroup(TestCase):
    """8-6 짝꿍 끊기 ↔ 1:N (12/24 팀장 확정)."""

    async def test_both_joined_requester_member_leaves(self) -> None:
        host, member, third = await users("peg-member", 3)
        pair = await make_pair(host, member)
        await make_pair(host, third)
        challenge = await group_challenge(host, [(member, JOINED), (third, JOINED)])

        assert await end_pair(member, pair) == 200

        assert await participants_of(challenge.id) == {host.id: JOINED, member.id: LEFT, third.id: JOINED}
        assert await owner_of(challenge) == host.id

    async def test_both_joined_requester_host_leaves_and_hands_over_to_earliest(self) -> None:
        host, member, early = await users("peg-host", 3)
        pair = await make_pair(host, member)
        await make_pair(host, early)
        challenge = await group_challenge(host, [(early, JOINED), (member, JOINED)])

        assert await end_pair(host, pair) == 200

        assert await participants_of(challenge.id) == {host.id: LEFT, member.id: JOINED, early.id: JOINED}
        assert await owner_of(challenge) == early.id  # 끊긴 상대가 아니라 먼저 들어온 사람

    async def test_host_ending_pair_with_invited_keeps_host_and_closes_invite(self) -> None:
        host, invited, member = await users("peg-invited", 3)
        pair = await make_pair(host, invited)
        await make_pair(host, member)
        challenge = await group_challenge(host, [(member, JOINED), (invited, INVITED)])

        assert await end_pair(host, pair) == 200

        assert await participants_of(challenge.id) == {host.id: JOINED, member.id: JOINED, invited.id: LEFT}
        assert await owner_of(challenge) == host.id

    async def test_host_alone_with_invited_keeps_host(self) -> None:
        """나 말고 JOINED가 없어도 호스트는 그대로, 초대만 닫힘."""
        host, invited = await users("peg-invited-alone", 2)
        pair = await make_pair(host, invited)
        challenge = await group_challenge(host, [(invited, INVITED)])

        assert await end_pair(host, pair) == 200

        assert await participants_of(challenge.id) == {host.id: JOINED, invited.id: LEFT}
        assert (await Challenge.get(id=challenge.id)).status == ChallengeStatus.ACTIVE

    async def test_invitee_ending_pair_before_accepting_closes_own_invite(self) -> None:
        host, invited, member = await users("peg-invitee", 3)
        pair = await make_pair(host, invited)
        await make_pair(host, member)
        challenge = await group_challenge(host, [(member, JOINED), (invited, INVITED)])

        assert await end_pair(invited, pair) == 200

        assert await participants_of(challenge.id) == {host.id: JOINED, member.id: JOINED, invited.id: LEFT}

    async def test_non_host_members_pair_end_requester_leaves(self) -> None:
        host, member, third = await users("peg-nonhost", 3)
        await make_pair(host, member)
        await make_pair(host, third)
        members_pair = await make_pair(member, third)
        challenge = await group_challenge(host, [(member, JOINED), (third, JOINED)])

        assert await end_pair(third, members_pair) == 200

        assert await participants_of(challenge.id) == {host.id: JOINED, member.id: JOINED, third.id: LEFT}
        assert await owner_of(challenge) == host.id

    async def test_both_invited_is_unchanged(self) -> None:
        """둘 다 수락 전 : 정책 확인 전이라 바꾸지 않음 (api.md 8-6)."""
        host, first, second = await users("peg-both-invited", 3)
        members_pair = await make_pair(first, second)
        challenge = await group_challenge(host, [(first, INVITED), (second, INVITED)])

        assert await end_pair(first, members_pair) == 200

        assert await participants_of(challenge.id) == {host.id: JOINED, first.id: INVITED, second.id: INVITED}

    async def test_finished_groups_and_unrelated_groups_are_untouched(self) -> None:
        host, member, other = await users("peg-untouched", 3)
        pair = await make_pair(host, member)
        yesterday = datetime.now(KST).date() - timedelta(days=1)
        expired = await group_challenge(host, [(member, JOINED)], ends_on=yesterday)
        ended = await group_challenge(host, [(member, JOINED)], challenge_status=ChallengeStatus.ENDED)
        without_member = await group_challenge(host, [(other, JOINED)])

        assert await end_pair(member, pair) == 200

        for challenge in (expired, ended):
            assert await participants_of(challenge.id) == {host.id: JOINED, member.id: JOINED}
        assert await participants_of(without_member.id) == {host.id: JOINED, other.id: JOINED}

    async def test_one_to_one_behavior_is_kept(self) -> None:
        """같은 두 사람의 1:1은 기존대로 끊은 사람 LEFT, 1:N은 새 규칙. 둘이 따로 처리됨."""
        host, member, third = await users("peg-both-kinds", 3)
        pair = await make_pair(host, member)
        await make_pair(host, third)
        one_to_one = await group_challenge(host, [(member, JOINED)], pair=pair)
        group = await group_challenge(host, [(member, JOINED), (third, JOINED)])

        assert await end_pair(host, pair) == 200

        assert await participants_of(one_to_one.id) == {host.id: LEFT, member.id: JOINED}
        assert await owner_of(one_to_one) == host.id
        assert await participants_of(group.id) == {host.id: LEFT, member.id: JOINED, third.id: JOINED}
        assert await owner_of(group) == member.id  # member가 third보다 먼저 들어옴


class TestGroupJoinCheck(TestCase):
    """1:N 수락 : 현재 호스트와의 짝꿍 관계 (12/24 팀장 확정)."""

    async def join(self, user: User, challenge: Challenge) -> int:
        return await outcome(ChallengeService().join(user, challenge.id, None))

    async def decline(self, user: User, challenge: Challenge) -> int:
        return await outcome(ChallengeService().decline(user, challenge.id))

    async def test_paired_with_host_can_join(self) -> None:
        host, invited = await users("gj-ok", 2)
        await make_pair(host, invited)
        challenge = await group_challenge(host, [(invited, INVITED)])

        assert await self.join(invited, challenge) == 200

    async def test_pair_with_host_ended_is_409_but_decline_works(self) -> None:
        """끊기 연동 밖에서 관계가 끝난 초대 (예 : 연동 전 데이터). 수락 409, INVITED 그대로, 거절은 됨."""
        host, invited = await users("gj-ended", 2)
        pair = await make_pair(host, invited)
        challenge = await group_challenge(host, [(invited, INVITED)])
        await Pair.filter(id=pair.id).update(status="ENDED", pair_key=None)

        assert await self.join(invited, challenge) == 409
        assert (await participants_of(challenge.id))[invited.id] == INVITED
        assert await self.decline(invited, challenge) == 200
        assert (await participants_of(challenge.id))[invited.id] == LEFT

    async def test_after_handover_paired_with_new_host_can_join(self) -> None:
        host, new_host, invited = await users("gj-new-ok", 3)
        await make_pair(host, new_host)
        await make_pair(new_host, invited)  # 처음 초대한 사람(host)과는 짝꿍이 아님
        challenge = await group_challenge(host, [(new_host, JOINED), (invited, INVITED)])
        assert await leave(host, challenge) == 200

        assert await self.join(invited, challenge) == 200

    async def test_after_handover_not_paired_with_new_host_is_409(self) -> None:
        host, new_host, invited = await users("gj-new-no", 3)
        await make_pair(host, new_host)
        await make_pair(host, invited)  # 처음 초대한 사람과만 짝꿍
        challenge = await group_challenge(host, [(new_host, JOINED), (invited, INVITED)])
        assert await leave(host, challenge) == 200

        try:
            await ChallengeService().join(invited, challenge.id, None)
        except Exception as error:
            assert getattr(error, "status_code", None) == 409
            assert getattr(error, "detail", None) == PAIR_ENDED_JOIN
        else:
            raise AssertionError("수락되면 안 됨")
        assert (await participants_of(challenge.id))[invited.id] == INVITED
        assert await self.decline(invited, challenge) == 200

    async def test_left_invite_cannot_join_or_decline(self) -> None:
        host, invited = await users("gj-left", 2)
        await make_pair(host, invited)
        challenge = await group_challenge(host, [(invited, LEFT)])

        assert await self.join(invited, challenge) == 404
        assert await self.decline(invited, challenge) == 404


class TestLeaveAndDrops(TestCase):
    """물방울 정산 규칙은 그대로 : 나가기 전 체크는 체크할 때 유형대로, 혼자 남은 사람의 새 체크는 SOLO, 하루 5개."""

    async def test_checks_before_leaving_are_settled_and_remaining_becomes_solo(self) -> None:
        host, member = await users("ld-solo", 2)
        challenge = await group_challenge(host, [(member, JOINED)])
        service = ChallengeService()
        today = datetime.now(KST).date()
        yesterday = today - timedelta(days=1)
        await service.check(member, challenge.id, yesterday)
        await service.check(host, challenge.id, yesterday)

        assert await leave(member, challenge) == 200
        await service.check(host, challenge.id, today)  # 혼자 남은 뒤 새 체크

        modes = dict(await ChallengeCheck.filter(challenge_id=challenge.id).values_list("checked_on", "reward_mode"))
        host_modes = dict(
            await ChallengeCheck.filter(challenge_id=challenge.id, user_id=host.id).values_list(
                "checked_on", "reward_mode"
            )
        )
        assert modes[yesterday] == RewardMode.GROUP
        assert host_modes == {yesterday: RewardMode.GROUP, today: RewardMode.SOLO}

        settle_at = datetime.combine(today + timedelta(days=2), time(0, 10), tzinfo=KST)
        await settle_challenge_rewards(settle_at)
        rows = await DropTransaction.filter(source=DropSource.CHALLENGE, challenge_id=challenge.id).values_list(
            "user_id", "reward_date", "amount"
        )
        assert sorted(rows) == sorted(
            [(member.id, yesterday, 2), (host.id, yesterday, 2), (host.id, today, 1)]
        )  # 나간 사람의 체크도 정산됨

    async def test_daily_cap_still_applies_after_leaving(self) -> None:
        user, *hosts = await users("ld-cap", 4)
        yesterday = datetime.now(KST).date() - timedelta(days=1)
        challenges = [await group_challenge(host, [(user, JOINED)]) for host in hosts]
        for challenge in challenges:
            await ChallengeService().check(user, challenge.id, yesterday)
        assert await leave(user, challenges[0]) == 200

        settle_at = datetime.combine(yesterday + timedelta(days=2), time(0, 10), tzinfo=KST)
        await settle_challenge_rewards(settle_at)
        rows = await DropTransaction.filter(user_id=user.id, source=DropSource.CHALLENGE).values_list("amount")
        amounts = sorted(int(amount) for (amount,) in rows)
        assert amounts == [1, 2, 2] and sum(amounts) == 5


class TestLeaveConcurrency(TruncationTestCase):
    """실제 MySQL 잠금 경합 : 먼저 잠근 쪽을 Gate로 멈추고, 경쟁 쪽이 챌린지 행 잠금을 기다리는 것을 확인한 뒤 놓아 줌."""

    async def test_host_hands_over_then_chosen_member_leaves(self) -> None:
        host, chosen, third = await users("lc-handover", 3)
        challenge = await group_challenge(host, [(chosen, JOINED), (third, JOINED)])
        repo = ChallengeRepository
        gate = Gate()
        with patch.object(repo, "transfer_owner", gate.hold(repo.transfer_owner)):
            results = await race(
                ChallengeService().leave(host, challenge.id, chosen.id),
                gate,
                lambda: ChallengeService().leave(chosen, challenge.id, None),
                "challenges",
            )

        assert results == [200, 200]  # 넘겨받은 뒤 나가면서 남은 사람에게 다시 넘김
        assert await participants_of(challenge.id) == {host.id: LEFT, chosen.id: LEFT, third.id: JOINED}
        assert await owner_of(challenge) == third.id

    async def test_chosen_member_leaves_first_then_handover_is_409(self) -> None:
        host, chosen, third = await users("lc-chosen-first", 3)
        challenge = await group_challenge(host, [(chosen, JOINED), (third, JOINED)])
        repo = ChallengeRepository
        gate = Gate()
        with patch.object(repo, "mark_left", gate.hold(repo.mark_left)):
            results = await race(
                ChallengeService().leave(chosen, challenge.id, None),
                gate,
                lambda: ChallengeService().leave(host, challenge.id, chosen.id),
                "challenges",
            )

        assert results == [200, 409]  # 잠금 뒤 다시 읽어 이미 나간 사람은 후보가 아님
        assert await participants_of(challenge.id) == {host.id: JOINED, chosen.id: LEFT, third.id: JOINED}
        assert await owner_of(challenge) == host.id

    async def test_leave_first_then_own_check_is_404(self) -> None:
        host, member = await users("lc-check", 2)
        challenge = await group_challenge(host, [(member, JOINED)])
        repo = ChallengeRepository
        gate = Gate()
        with patch.object(repo, "mark_left", gate.hold(repo.mark_left)):
            results = await race(
                ChallengeService().leave(member, challenge.id, None),
                gate,
                lambda: ChallengeService().check(member, challenge.id),
                "challenges",
            )

        assert results == [200, 404]
        assert await ChallengeCheck.filter(challenge_id=challenge.id).count() == 0

    async def test_check_first_is_kept_then_leave(self) -> None:
        host, member = await users("lc-check-first", 2)
        challenge = await group_challenge(host, [(member, JOINED)])
        repo = ChallengeRepository
        gate = Gate()
        with patch.object(repo, "get_or_create_check", gate.hold(repo.get_or_create_check)):
            results = await race(
                ChallengeService().check(member, challenge.id),
                gate,
                lambda: ChallengeService().leave(member, challenge.id, None),
                "challenges",
            )

        assert results == [200, 200]
        assert await ChallengeCheck.filter(challenge_id=challenge.id, user_id=member.id).count() == 1
        assert (await participants_of(challenge.id))[member.id] == LEFT

    async def test_join_first_then_pair_end_sees_both_joined(self) -> None:
        """join이 챌린지 잠금을 쥠 → 끊기는 짝꿍 행을 ENDED로 바꾼 뒤 챌린지 잠금을 기다림 → join 커밋 뒤
        끊기가 참여 행을 다시 읽어 둘 다 JOINED 규칙(끊은 호스트 LEFT, 넘기기)으로 처리."""
        host, invited, member = await users("lc-join-pe", 3)
        pair = await make_pair(host, invited)
        await make_pair(host, member)
        challenge = await group_challenge(host, [(member, JOINED), (invited, INVITED)])
        repo = ChallengeRepository
        gate = Gate()
        with patch.object(repo, "join_challenge", gate.hold(repo.join_challenge)):
            results = await race(
                ChallengeService().join(invited, challenge.id, None),
                gate,
                lambda: PairService().end_pair(host, pair.id, "ACCEPTED"),
                "challenges",
            )

        assert results == [200, 200]
        assert await participants_of(challenge.id) == {host.id: LEFT, member.id: JOINED, invited.id: JOINED}
        assert await owner_of(challenge) == member.id  # member가 먼저 들어옴

    async def test_pair_end_first_then_join_is_404(self) -> None:
        """끊기가 챌린지 잠금을 쥔 채 초대를 닫음 → join은 잠금을 기다린 뒤 닫힌 초대를 보고 404."""
        host, invited, member = await users("lc-pe-join", 3)
        pair = await make_pair(host, invited)
        await make_pair(host, member)
        challenge = await group_challenge(host, [(member, JOINED), (invited, INVITED)])
        repo = ChallengeRepository
        gate = Gate()
        with patch.object(repo, "lock_participants", gate.hold(repo.lock_participants)):
            results = await race(
                PairService().end_pair(host, pair.id, "ACCEPTED"),
                gate,
                lambda: ChallengeService().join(invited, challenge.id, None),
                "challenges",
            )

        assert results == [200, 404]
        assert await participants_of(challenge.id) == {host.id: JOINED, member.id: JOINED, invited.id: LEFT}

    async def test_leave_first_then_pair_end_sees_left(self) -> None:
        """같은 1:N에서 나가기가 먼저 커밋 → 끊기는 참여 행을 다시 읽어 이미 LEFT라 바꾸지 않음."""
        host, member, third = await users("lc-leave-pe", 3)
        pair = await make_pair(host, member)
        await make_pair(host, third)
        challenge = await group_challenge(host, [(member, JOINED), (third, JOINED)])
        repo = ChallengeRepository
        gate = Gate()
        with patch.object(repo, "mark_left", gate.hold(repo.mark_left)):
            results = await race(
                ChallengeService().leave(member, challenge.id, None),
                gate,
                lambda: PairService().end_pair(host, pair.id, "ACCEPTED"),
                "challenges",
            )

        assert results == [200, 200]
        assert await participants_of(challenge.id) == {host.id: JOINED, member.id: LEFT, third.id: JOINED}
        assert await owner_of(challenge) == host.id
