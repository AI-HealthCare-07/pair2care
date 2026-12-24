"""8-10 체크할 때 물방울 보상 유형 기록 (api.md 8-10·8-15, erd.md "물방울 원장 결정").

체크를 새로 만들 때만 그때의 유형을 남김 : 나 말고 JOINED가 있으면 PAIR(pair_id 있음)·GROUP, 없으면 SOLO.
이미 있는 체크를 다시 눌러도 바뀌지 않음. 응답 모양과 상태 코드는 그대로.
"""

from datetime import datetime

from tortoise.contrib.test import TestCase

from app.models.challenge_checks import ChallengeCheck, RewardMode
from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.challenges import Challenge, ChallengeStatus
from app.models.pairs import Pair
from app.models.users import User
from app.services.challenges import KST, ChallengeService
from app.tests.challenge_apis.test_challenge_invite_api import make_pair, make_user


async def make_challenge(host: User, others: list[tuple[User, ParticipantStatus]], pair: Pair | None = None) -> int:
    """호스트는 JOINED, others는 준 상태 그대로인 진행 중 챌린지."""
    now = datetime.now(KST)
    challenge = await Challenge.create(
        created_by=host, pair=pair, title="걷기", times_per_week=3, starts_on=now.date(), status=ChallengeStatus.ACTIVE
    )
    await ChallengeParticipant.create(challenge=challenge, user=host, status=ParticipantStatus.JOINED, joined_at=now)
    for user, participant_status in others:
        await ChallengeParticipant.create(
            challenge=challenge,
            user=user,
            status=participant_status,
            joined_at=now if participant_status != ParticipantStatus.INVITED else None,
        )
    return challenge.id


async def mode_of(user: User, challenge_id: int) -> RewardMode | None:
    check = await ChallengeCheck.get(user=user, challenge_id=challenge_id, checked_on=datetime.now(KST).date())
    return check.reward_mode


class TestCheckRecordsRewardMode(TestCase):
    async def test_solo(self) -> None:
        me = await make_user("mode-solo@example.com")
        challenge_id = await make_challenge(me, [])

        data, created = await ChallengeService().check(me, challenge_id)

        assert created
        assert set(data) == {"checked_on", "this_week"}  # 응답 모양 그대로
        assert await mode_of(me, challenge_id) == RewardMode.SOLO

    async def test_pair_with_joined_partner(self) -> None:
        me = await make_user("mode-pair@example.com")
        partner = await make_user("mode-pair-partner@example.com")
        pair = await make_pair(me, partner)
        challenge_id = await make_challenge(me, [(partner, ParticipantStatus.JOINED)], pair=pair)

        await ChallengeService().check(me, challenge_id)

        assert await mode_of(me, challenge_id) == RewardMode.PAIR

    async def test_pair_with_invited_partner_is_solo(self) -> None:
        """수락 전 초대만 걸어 둔 1:1은 혼자로 봄 (정할 것 38번 ②, 잠정)."""
        me = await make_user("mode-pair-invited@example.com")
        partner = await make_user("mode-pair-invited-partner@example.com")
        pair = await make_pair(me, partner)
        challenge_id = await make_challenge(me, [(partner, ParticipantStatus.INVITED)], pair=pair)

        await ChallengeService().check(me, challenge_id)

        assert await mode_of(me, challenge_id) == RewardMode.SOLO

    async def test_group_with_joined_members(self) -> None:
        me = await make_user("mode-group@example.com")
        first = await make_user("mode-group-1@example.com")
        second = await make_user("mode-group-2@example.com")
        challenge_id = await make_challenge(
            me, [(first, ParticipantStatus.JOINED), (second, ParticipantStatus.INVITED)]
        )

        await ChallengeService().check(me, challenge_id)

        assert await mode_of(me, challenge_id) == RewardMode.GROUP

    async def test_group_without_other_joined_is_solo(self) -> None:
        """1:N에서 나머지가 초대만 받았거나 나갔으면 혼자로 봄."""
        me = await make_user("mode-group-alone@example.com")
        invited = await make_user("mode-group-alone-1@example.com")
        left = await make_user("mode-group-alone-2@example.com")
        challenge_id = await make_challenge(me, [(invited, ParticipantStatus.INVITED), (left, ParticipantStatus.LEFT)])

        await ChallengeService().check(me, challenge_id)

        assert await mode_of(me, challenge_id) == RewardMode.SOLO

    async def test_recheck_keeps_first_mode(self) -> None:
        """이미 있는 체크를 다시 눌러도(200) 처음 기록한 유형 그대로."""
        me = await make_user("mode-recheck@example.com")
        partner = await make_user("mode-recheck-partner@example.com")
        pair = await make_pair(me, partner)
        challenge_id = await make_challenge(me, [(partner, ParticipantStatus.INVITED)], pair=pair)
        await ChallengeService().check(me, challenge_id)
        await ChallengeParticipant.filter(challenge_id=challenge_id, user=partner).update(
            status=ParticipantStatus.JOINED, joined_at=datetime.now(KST)
        )

        _, created = await ChallengeService().check(me, challenge_id)

        assert not created
        assert await mode_of(me, challenge_id) == RewardMode.SOLO

    async def test_uncheck_then_check_records_new_mode(self) -> None:
        """취소하면 행이 지워지고, 다시 체크하면 그 시점 유형으로 새로 기록."""
        me = await make_user("mode-again@example.com")
        partner = await make_user("mode-again-partner@example.com")
        pair = await make_pair(me, partner)
        challenge_id = await make_challenge(me, [(partner, ParticipantStatus.INVITED)], pair=pair)
        service = ChallengeService()
        await service.check(me, challenge_id)
        await ChallengeParticipant.filter(challenge_id=challenge_id, user=partner).update(
            status=ParticipantStatus.JOINED, joined_at=datetime.now(KST)
        )

        await service.uncheck(me, challenge_id, datetime.now(KST).date())
        _, created = await service.check(me, challenge_id)

        assert created
        assert await mode_of(me, challenge_id) == RewardMode.PAIR
