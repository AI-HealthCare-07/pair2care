"""8-6 짝꿍 끊기 ↔ 1:1 챌린지 연동, 8-8 남은 사람이 고르기 (decision_required·continue-solo·end).

정책 확인 전이라 이 파일이 "바꾸지 않음"으로 고정하는 것 : 1:1 호스트가 끊었는데 상대가 아직 INVITED(남은 JOINED 0명),
GROUP 챌린지, 이미 끝난 챌린지.
"""

from datetime import datetime, time, timedelta
from unittest.mock import patch

from httpx import AsyncClient
from starlette import status
from tortoise.contrib.test import TestCase, TruncationTestCase

from app.models.challenge_checks import ChallengeCheck
from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.challenges import Challenge, ChallengeStatus
from app.models.pairs import Pair, PairStatus
from app.models.users import User
from app.repositories.challenge_repository import ChallengeRepository
from app.services.challenges import KST, ChallengeService
from app.services.pairs import PairService
from app.tests.challenge_apis.race_helpers import Gate, race
from app.tests.challenge_apis.test_challenge_invite_api import (
    URL,
    body,
    create_pair_challenge,
    login,
    make_pair,
    make_user,
    new_client,
    participants_of,
)

DECIDE_FIRST = "계속할지 먼저 골라 주세요."
NOT_DECIDING = "혼자 계속할 수 있는 상태가 아니에요."
PAIR_ENDED_JOIN = "짝꿍 관계가 끝나서 참여할 수 없어요."
ALREADY_ENDED = "이미 끝난 챌린지예요."


async def end_pair(client: AsyncClient, pair: Pair) -> None:
    response = await client.post(f"/api/v1/pairs/{pair.id}/end", json={"expected_status": "ACCEPTED"})
    assert response.status_code == status.HTTP_200_OK


async def joined_pair_challenge(host: AsyncClient, guest: AsyncClient, me: User, partner: User) -> tuple[Pair, int]:
    """둘 다 JOINED인 진행 중 1:1 챌린지 + 둘 다 오늘 체크 1개씩."""
    pair = await make_pair(me, partner)
    challenge_id = await create_pair_challenge(host, partner)
    assert (await guest.post(f"{URL}/{challenge_id}/join")).status_code == status.HTTP_200_OK
    for client in (host, guest):
        assert (await client.post(f"{URL}/{challenge_id}/checks", json={})).status_code == status.HTTP_201_CREATED
    return pair, challenge_id


def decision_of(response_json: dict) -> bool:
    return bool(response_json["decision_required"])


class TestDetailIsOwner(TestCase):
    """8-9 상세 is_owner : 목록과 같은 값 (챌린지를 만든 사람만 true)."""

    async def test_only_creator_is_owner_before_and_after_join(self) -> None:
        async with new_client() as host, new_client() as guest:
            me = await login(host, "owner-host@example.com")
            partner = await login(guest, "owner-guest@example.com")
            await make_pair(me, partner)
            created = await host.post(URL, json=body("PAIR", [partner.id]))
            detail_url = f"{URL}/{created.json()['id']}"

            invited = await guest.get(detail_url)
            joined = await guest.post(f"{detail_url}/join")
            guest_detail = await guest.get(detail_url)
            host_detail = await host.get(detail_url)
            guest_item = (await guest.get(URL)).json()["items"][0]
            host_item = (await host.get(URL)).json()["items"][0]

        assert created.json()["is_owner"] is True  # 만들기(PAIR), 수락 응답도 상세와 같은 본문
        assert joined.json()["is_owner"] is False
        assert invited.json()["is_owner"] is False  # 수락 전
        assert guest_detail.json()["is_owner"] is guest_item["is_owner"] is False
        assert host_detail.json()["is_owner"] is host_item["is_owner"] is True


class TestPairEndLeavesOneToOneChallenge(TestCase):
    """D4·D5·D8 : 끊은 사람 LEFT, 남은 사람 decision_required, 고르기 전 새 체크만 막음, 기록 보존."""

    async def test_partner_ends_pair_then_host_must_decide(self) -> None:
        async with new_client() as host, new_client() as guest:
            me = await login(host, "pe-host@example.com")
            partner = await login(guest, "pe-guest@example.com")
            pair, challenge_id = await joined_pair_challenge(host, guest, me, partner)
            before = await host.get(f"{URL}/{challenge_id}")

            await end_pair(guest, pair)

            detail = await host.get(f"{URL}/{challenge_id}")
            listed = await host.get(URL)
            guest_detail = await guest.get(f"{URL}/{challenge_id}")
            today = datetime.now(KST).date().isoformat()
            new_check = await host.post(f"{URL}/{challenge_id}/checks", json={"checked_on": today})
            uncheck = await host.delete(f"{URL}/{challenge_id}/checks/{today}")

        assert decision_of(before.json()) is False
        assert await participants_of(challenge_id) == {
            me.id: ParticipantStatus.JOINED,
            partner.id: ParticipantStatus.LEFT,
        }
        assert decision_of(detail.json()) is True
        assert decision_of(listed.json()["items"][0]) is True
        assert guest_detail.status_code == status.HTTP_404_NOT_FOUND  # 나간 사람에겐 안 보임 (기존 규칙)
        assert (await Challenge.get(id=challenge_id)).pair_id == pair.id  # 고르기 전까지 pair_id 그대로
        # 이미 한 체크도 새 체크로 봄 → 409, 취소는 허용 (12/15 결정 ⑥)
        assert new_check.status_code == status.HTTP_409_CONFLICT
        assert new_check.json()["detail"] == DECIDE_FIRST
        assert uncheck.status_code == status.HTTP_204_NO_CONTENT
        # 나간 사람의 체크 기록은 지우지 않음
        assert await ChallengeCheck.filter(challenge_id=challenge_id, user_id=partner.id).count() == 1

    async def test_host_ends_pair_then_remaining_non_host_can_end(self) -> None:
        async with new_client() as host, new_client() as guest:
            me = await login(host, "pe-host-ends@example.com")
            partner = await login(guest, "pe-host-ends-guest@example.com")
            pair, challenge_id = await joined_pair_challenge(host, guest, me, partner)

            await end_pair(host, pair)
            deciding = await guest.get(f"{URL}/{challenge_id}")
            ended = await guest.post(f"{URL}/{challenge_id}/end")

        # is_owner가 false여도 고르는 중이면 끝낼 수 있음 (화면은 decision_required도 같이 봐야 함)
        assert (deciding.json()["is_owner"], decision_of(deciding.json())) == (False, True)
        assert ended.status_code == status.HTTP_200_OK  # 호스트가 아니어도 종료 선택 가능 (명세 8-8)
        assert ended.json()["status"] == "ENDED"
        assert ended.json()["is_owner"] is False
        assert decision_of(ended.json()) is False
        assert await participants_of(challenge_id) == {
            me.id: ParticipantStatus.LEFT,
            partner.id: ParticipantStatus.JOINED,
        }
        assert await ChallengeCheck.filter(challenge_id=challenge_id).count() == 2

    async def test_non_host_still_cannot_end_running_pair_challenge(self) -> None:
        async with new_client() as host, new_client() as guest:
            me = await login(host, "pe-403-host@example.com")
            partner = await login(guest, "pe-403-guest@example.com")
            _, challenge_id = await joined_pair_challenge(host, guest, me, partner)
            response = await guest.post(f"{URL}/{challenge_id}/end")

        assert response.status_code == status.HTTP_403_FORBIDDEN

    async def test_invited_partner_ending_pair_leaves_and_host_decides(self) -> None:
        """12/15 결정 ② : 수락 전(INVITED)인 사람이 끊으면 LEFT, 호스트에게 decision_required."""
        async with new_client() as host, new_client() as guest:
            me = await login(host, "pe-invited@example.com")
            partner = await login(guest, "pe-invited-guest@example.com")
            pair = await make_pair(me, partner)
            challenge_id = await create_pair_challenge(host, partner)

            await end_pair(guest, pair)
            detail = await host.get(f"{URL}/{challenge_id}")

        assert await participants_of(challenge_id) == {
            me.id: ParticipantStatus.JOINED,
            partner.id: ParticipantStatus.LEFT,
        }
        assert decision_of(detail.json()) is True

    async def test_decline_also_makes_host_decide(self) -> None:
        """상대가 LEFT면 decision (명세 "상대가 LEFT이거나") → 초대를 거절해도 같음."""
        async with new_client() as host, new_client() as guest:
            me = await login(host, "pe-decline@example.com")
            partner = await login(guest, "pe-decline-guest@example.com")
            await make_pair(me, partner)
            challenge_id = await create_pair_challenge(host, partner)
            waiting = await host.get(f"{URL}/{challenge_id}")
            await guest.post(f"{URL}/{challenge_id}/decline")
            detail = await host.get(f"{URL}/{challenge_id}")

        assert decision_of(waiting.json()) is False  # 수락을 기다리는 동안은 아님
        assert decision_of(detail.json()) is True

    async def test_host_ending_pair_while_partner_invited_is_left_unchanged(self) -> None:
        """보류 ③ : 남은 JOINED가 0명이 되는 경우는 정책 확인 전이라 참여 행을 바꾸지 않음.
        다만 끊긴 짝꿍의 초대는 수락할 수 없고(⑨), 거절은 됨."""
        async with new_client() as host, new_client() as guest:
            me = await login(host, "pe-hold@example.com")
            partner = await login(guest, "pe-hold-guest@example.com")
            pair = await make_pair(me, partner)
            challenge_id = await create_pair_challenge(host, partner)

            await end_pair(host, pair)
            join = await guest.post(f"{URL}/{challenge_id}/join")
            participants_after_join = await participants_of(challenge_id)
            decline = await guest.post(f"{URL}/{challenge_id}/decline")

        assert participants_after_join == {me.id: ParticipantStatus.JOINED, partner.id: ParticipantStatus.INVITED}
        assert join.status_code == status.HTTP_409_CONFLICT
        assert join.json()["detail"] == PAIR_ENDED_JOIN
        assert decline.status_code == status.HTTP_204_NO_CONTENT
        assert (await Challenge.get(id=challenge_id)).status == ChallengeStatus.ACTIVE  # 자동 종료 안 함

    async def test_pair_end_rechecks_date_after_challenge_lock(self) -> None:
        """자정 경계 : 끊기가 시각을 읽은 뒤 챌린지 잠금을 기다리는 동안 자정을 넘으면, 잠금 뒤 KST 날짜로 다시 봄.

        끊기가 읽은 시각을 '어제 23:59:59'로 두고 챌린지 종료일을 어제로 → 잠금을 얻은 지금(오늘)은 이미 끝난 챌린지라
        참여 상태·체크를 바꾸지 않음 (짝꿍 관계는 끊김)."""
        async with new_client() as host, new_client() as guest:
            me = await login(host, "pe-midnight@example.com")
            partner = await login(guest, "pe-midnight-guest@example.com")
            pair, challenge_id = await joined_pair_challenge(host, guest, me, partner)
            today = datetime.now(KST).date()
            yesterday = today - timedelta(days=1)
            await Challenge.filter(id=challenge_id).update(starts_on=yesterday - timedelta(days=7), ends_on=yesterday)
            before_midnight = datetime.combine(yesterday, time(23, 59, 59), tzinfo=KST)
            with patch("app.services.pairs.now_kst", return_value=before_midnight):
                await end_pair(guest, pair)

        assert (await Pair.get(id=pair.id)).status == PairStatus.ENDED
        assert await participants_of(challenge_id) == {
            me.id: ParticipantStatus.JOINED,
            partner.id: ParticipantStatus.JOINED,
        }
        assert await ChallengeCheck.filter(challenge_id=challenge_id).count() == 2

    async def test_finished_and_group_challenges_are_untouched(self) -> None:
        """① 진행 중인 1:1만. 종료일 지난 1:1, ENDED 1:1, GROUP(정책 확인 전)은 그대로."""
        async with new_client() as host, new_client() as guest:
            me = await login(host, "pe-untouched@example.com")
            partner = await login(guest, "pe-untouched-guest@example.com")
            pair = await make_pair(me, partner)
            expired_id = await create_pair_challenge(host, partner)
            ended_id = await create_pair_challenge(host, partner)
            group = await host.post(URL, json=body("GROUP", [partner.id]))
            group_id = group.json()["id"]
            for challenge_id in (expired_id, ended_id, group_id):
                await guest.post(f"{URL}/{challenge_id}/join")
            yesterday = datetime.now(KST).date() - timedelta(days=1)
            await Challenge.filter(id=expired_id).update(starts_on=yesterday - timedelta(days=7), ends_on=yesterday)
            await Challenge.filter(id=ended_id).update(status=ChallengeStatus.ENDED)

            await end_pair(guest, pair)

        for challenge_id in (expired_id, ended_id, group_id):
            assert await participants_of(challenge_id) == {
                me.id: ParticipantStatus.JOINED,
                partner.id: ParticipantStatus.JOINED,
            }


class TestContinueSolo(TestCase):
    """D6 : continue-solo (12/15 결정 ④·⑤)."""

    async def test_non_host_continues_solo_and_becomes_host(self) -> None:
        async with new_client() as host, new_client() as guest:
            me = await login(host, "cs-host@example.com")
            partner = await login(guest, "cs-guest@example.com")
            pair, challenge_id = await joined_pair_challenge(host, guest, me, partner)
            await end_pair(host, pair)

            continued = await guest.post(f"{URL}/{challenge_id}/continue-solo")
            again = await guest.post(f"{URL}/{challenge_id}/continue-solo")
            listed = await guest.get(URL)
            today = datetime.now(KST).date().isoformat()
            await guest.delete(f"{URL}/{challenge_id}/checks/{today}")
            check = await guest.post(f"{URL}/{challenge_id}/checks", json={"checked_on": today})
            ended = await guest.post(f"{URL}/{challenge_id}/end")  # 이제 호스트라 혼자 끝낼 수 있음

        assert continued.status_code == status.HTTP_200_OK
        assert continued.json()["mode"] == "SOLO"
        assert decision_of(continued.json()) is False
        challenge = await Challenge.get(id=challenge_id)
        assert challenge.pair_id is None
        assert challenge.created_by_id == partner.id
        assert listed.json()["items"][0]["is_owner"] is True
        assert continued.json()["is_owner"] is True  # 응답부터 바뀐 호스트 기준
        assert again.status_code == status.HTTP_409_CONFLICT
        assert again.json()["detail"] == NOT_DECIDING
        assert check.status_code == status.HTTP_201_CREATED
        assert ended.status_code == status.HTTP_200_OK
        # 나간 사람의 참여 행·체크는 그대로
        assert await ChallengeCheck.filter(challenge_id=challenge_id, user_id=me.id).count() == 1
        assert (await ChallengeParticipant.get(challenge_id=challenge_id, user_id=me.id)).status == (
            ParticipantStatus.LEFT
        )

    async def test_host_continues_solo_keeps_owner(self) -> None:
        async with new_client() as host, new_client() as guest:
            me = await login(host, "cs-keep@example.com")
            partner = await login(guest, "cs-keep-guest@example.com")
            pair, challenge_id = await joined_pair_challenge(host, guest, me, partner)
            await end_pair(guest, pair)
            continued = await host.post(f"{URL}/{challenge_id}/continue-solo")

        assert continued.status_code == status.HTTP_200_OK
        challenge = await Challenge.get(id=challenge_id)
        assert (challenge.pair_id, challenge.created_by_id) == (None, me.id)

    async def test_continue_solo_closes_remaining_invite(self) -> None:
        """호스트가 끊었을 때 상대가 아직 INVITED면 참여 행은 그대로(보류 ③)인데, 호스트가 혼자 계속을 고르면
        pair_id가 비어 짝꿍 검사 없이 뒤늦게 수락할 수 있었음 → 같은 트랜잭션에서 남은 INVITED를 LEFT로.
        응답은 SOLO, 그 초대로는 참여 못 함(404), 참여 행·체크는 지우지 않음."""
        async with new_client() as host, new_client() as guest:
            me = await login(host, "cs-invited@example.com")
            partner = await login(guest, "cs-invited-guest@example.com")
            pair = await make_pair(me, partner)
            challenge_id = await create_pair_challenge(host, partner)
            assert (await host.post(f"{URL}/{challenge_id}/checks", json={})).status_code == status.HTTP_201_CREATED
            await end_pair(host, pair)

            continued = await host.post(f"{URL}/{challenge_id}/continue-solo")
            late_join = await guest.post(f"{URL}/{challenge_id}/join")
            detail = await host.get(f"{URL}/{challenge_id}")

        assert continued.status_code == status.HTTP_200_OK
        assert continued.json()["mode"] == "SOLO"
        assert detail.json()["mode"] == "SOLO"
        assert late_join.status_code == status.HTTP_404_NOT_FOUND
        assert await participants_of(challenge_id) == {
            me.id: ParticipantStatus.JOINED,
            partner.id: ParticipantStatus.LEFT,
        }
        assert await ChallengeCheck.filter(challenge_id=challenge_id, user_id=me.id).count() == 1

    async def test_continue_solo_errors(self) -> None:
        async with new_client() as host, new_client() as guest, new_client() as other:
            me = await login(host, "cs-err@example.com")
            partner = await login(guest, "cs-err-guest@example.com")
            await login(other, "cs-err-other@example.com")
            pair, challenge_id = await joined_pair_challenge(host, guest, me, partner)

            intact = await host.post(f"{URL}/{challenge_id}/continue-solo")
            stranger = await other.post(f"{URL}/{challenge_id}/continue-solo")
            missing = await host.post(f"{URL}/999999/continue-solo")
            await end_pair(guest, pair)
            await host.post(f"{URL}/{challenge_id}/end")
            after_end = await host.post(f"{URL}/{challenge_id}/continue-solo")

        assert (intact.status_code, intact.json()["detail"]) == (409, NOT_DECIDING)
        assert (stranger.status_code, missing.status_code) == (404, 404)
        assert (after_end.status_code, after_end.json()["detail"]) == (409, ALREADY_ENDED)


class TestPairEndConcurrency(TruncationTestCase):
    """D9 : 실제 잠금. 잠금 순서 pairs → challenges → 참여 행 (끊기), challenges → 참여 행 (join·체크).

    교착이 생기면 MySQL이 한쪽을 1213으로 실패시켜 결과 코드가 기대와 달라짐 → 두 순서를 모두 돌려 확인
    """

    async def make_challenge(self, prefix: str, guest_status: ParticipantStatus) -> tuple[User, User, Pair, int]:
        host = await make_user(f"{prefix}-host@example.com")
        guest = await make_user(f"{prefix}-guest@example.com")
        pair = await make_pair(host, guest)
        now = datetime.now(KST)
        challenge = await Challenge.create(
            created_by=host,
            pair=pair,
            title="걷기",
            times_per_week=2,
            starts_on=now.date(),
            status=ChallengeStatus.ACTIVE,
        )
        await ChallengeParticipant.create(
            challenge=challenge, user=host, status=ParticipantStatus.JOINED, joined_at=now
        )
        await ChallengeParticipant.create(
            challenge=challenge,
            user=guest,
            status=guest_status,
            joined_at=now if guest_status == ParticipantStatus.JOINED else None,
        )
        return host, guest, pair, challenge.id

    async def test_join_holding_lock_then_pair_end_sees_joined(self) -> None:
        """join이 챌린지 잠금을 먼저 쥠 → 끊기는 짝꿍 행을 ENDED로 바꾼 뒤 챌린지 잠금을 기다림 → join 커밋 뒤
        끊기가 최신 참여 행(JOINED)을 보고 끊은 호스트를 LEFT로. 남은 손님은 골라야 함."""
        host, guest, pair, challenge_id = await self.make_challenge("race-join-pe", ParticipantStatus.INVITED)
        repo = ChallengeRepository
        gate = Gate()
        with patch.object(repo, "join_challenge", gate.hold(repo.join_challenge)):
            results = await race(
                ChallengeService().join(guest, challenge_id, None),
                gate,
                lambda: PairService().end_pair(host, pair.id, "ACCEPTED"),
                "challenges",
            )

        assert results == [200, 200]
        assert await participants_of(challenge_id) == {
            host.id: ParticipantStatus.LEFT,
            guest.id: ParticipantStatus.JOINED,
        }
        assert (await Pair.get(id=pair.id)).status == PairStatus.ENDED
        detail = await ChallengeService().get_detail(guest, challenge_id)
        assert detail["decision_required"] is True

    async def test_pair_end_holding_challenge_lock_then_join_is_rejected(self) -> None:
        """끊기가 챌린지 잠금까지 쥔 채 머묾 → join은 끊기 커밋 뒤 ENDED 짝꿍을 보고 409 (보류 ③이라 참여 행은 그대로)."""
        host, guest, pair, challenge_id = await self.make_challenge("race-pe-join", ParticipantStatus.INVITED)
        repo = ChallengeRepository
        gate = Gate()
        with patch.object(repo, "lock_participants", gate.hold(repo.lock_participants)):
            results = await race(
                PairService().end_pair(host, pair.id, "ACCEPTED"),
                gate,
                lambda: ChallengeService().join(guest, challenge_id, None),
                "challenges",
            )

        assert results == [200, 409]
        assert await participants_of(challenge_id) == {
            host.id: ParticipantStatus.JOINED,
            guest.id: ParticipantStatus.INVITED,
        }

    async def test_pair_end_first_then_check_is_blocked(self) -> None:
        host, guest, pair, challenge_id = await self.make_challenge("race-pe-check", ParticipantStatus.JOINED)
        repo = ChallengeRepository
        gate = Gate()
        with patch.object(repo, "mark_left", gate.hold(repo.mark_left)):
            results = await race(
                PairService().end_pair(guest, pair.id, "ACCEPTED"),
                gate,
                lambda: ChallengeService().check(host, challenge_id),
                "challenges",
            )

        assert results == [200, 409]  # 끊기 커밋 뒤 잠금을 얻은 체크는 골라야 하는 상태를 봄
        assert await ChallengeCheck.filter(challenge_id=challenge_id).count() == 0

    async def test_check_first_is_kept_then_pair_end(self) -> None:
        host, guest, pair, challenge_id = await self.make_challenge("race-check-pe", ParticipantStatus.JOINED)
        repo = ChallengeRepository
        gate = Gate()
        with patch.object(repo, "get_or_create_check", gate.hold(repo.get_or_create_check)):
            results = await race(
                ChallengeService().check(host, challenge_id),
                gate,
                lambda: PairService().end_pair(guest, pair.id, "ACCEPTED"),
                "challenges",
            )

        assert results == [200, 200]
        assert await ChallengeCheck.filter(challenge_id=challenge_id, user_id=host.id).count() == 1
        assert await participants_of(challenge_id) == {
            host.id: ParticipantStatus.JOINED,
            guest.id: ParticipantStatus.LEFT,
        }
