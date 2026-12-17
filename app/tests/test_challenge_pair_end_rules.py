"""1:1 짝꿍이 끊기거나 빠졌을 때 남은 사람의 선택 (api.md 8-8 "남은 사람이 고르기", 8-6 연동). DB 없는 순수 함수."""

from datetime import date

import pytest

from app.models.challenge_participants import ParticipantStatus
from app.models.challenges import ChallengeStatus
from app.models.pairs import PairStatus
from app.services.challenge_rules import (
    ALREADY_ENDED_DETAIL,
    ALREADY_JOINED_DETAIL,
    HOST_ONLY_END_DETAIL,
    NOT_DECIDING_DETAIL,
    PAIR_ENDED_JOIN_DETAIL,
    continue_solo_rejection,
    decision_required,
    end_rejection,
    join_rejection,
    leaves_on_pair_end,
)

TODAY = date(2026, 12, 16)
HOST, OTHER = 3, 7
JOINED, INVITED, LEFT = ParticipantStatus.JOINED, ParticipantStatus.INVITED, ParticipantStatus.LEFT


def deciding(
    *,
    pair_id: int | None = 12,
    pair_status: PairStatus | None = PairStatus.ACCEPTED,
    my_status: ParticipantStatus = JOINED,
    other_statuses: tuple[ParticipantStatus, ...] = (LEFT,),
    challenge_status: ChallengeStatus = ChallengeStatus.ACTIVE,
    ends_on: date | None = None,
) -> bool:
    return decision_required(
        pair_id=pair_id,
        pair_status=pair_status,
        my_status=my_status,
        other_statuses=list(other_statuses),
        challenge_status=challenge_status,
        ends_on=ends_on,
        today=TODAY,
    )


def test_partner_left_or_pair_ended_needs_decision() -> None:
    assert deciding(other_statuses=(LEFT,)) is True  # 상대가 나감·거절
    assert deciding(other_statuses=(JOINED,), pair_status=PairStatus.ENDED) is True  # 짝꿍이 끊김
    assert deciding(other_statuses=(INVITED,), pair_status=PairStatus.ENDED) is True
    assert deciding(ends_on=TODAY) is True  # 종료일 당일은 아직 진행 중


def test_no_decision_while_pair_is_intact() -> None:
    assert deciding(other_statuses=(JOINED,)) is False
    assert deciding(other_statuses=(INVITED,)) is False  # 아직 수락 전 초대는 그대로 기다림


@pytest.mark.parametrize(
    "kwargs",
    [
        {"pair_id": None},  # SOLO·GROUP, continue-solo 뒤 (pair_id를 비움)
        {"my_status": INVITED},  # 고르는 건 참여 중인 사람만
        {"my_status": LEFT},
        {"challenge_status": ChallengeStatus.ENDED},  # 이미 끝냄 (종료를 고른 뒤 포함)
        {"ends_on": date(2026, 12, 15)},  # 종료일이 지남 (명세 ① 진행 중인 챌린지만)
    ],
)
def test_no_decision_outside_running_pair_challenge(kwargs: dict) -> None:
    assert deciding(**kwargs) is False


@pytest.mark.parametrize(
    ("leaver", "others", "expected"),
    [
        (JOINED, (JOINED,), True),  # 둘 다 참여 중 → 끊은 사람 LEFT
        (INVITED, (JOINED,), True),  # 수락 전에 끊음 → LEFT (12/15 결정 ②)
        (JOINED, (INVITED,), False),  # 남은 JOINED가 0명 → 정책 확인 전이라 그대로
        (JOINED, (LEFT,), False),
        (LEFT, (JOINED,), False),  # 이미 빠짐
    ],
)
def test_who_leaves_on_pair_end(
    leaver: ParticipantStatus, others: tuple[ParticipantStatus, ...], expected: bool
) -> None:
    assert leaves_on_pair_end(leaver, list(others)) is expected


def end(*, user_id: int, is_deciding: bool) -> tuple[int, str] | None:
    return end_rejection(
        challenge_status=ChallengeStatus.ACTIVE,
        ends_on=None,
        created_by_id=HOST,
        user_id=user_id,
        joined_user_ids=[user_id],
        today=TODAY,
        is_deciding=is_deciding,
    )


def test_remaining_non_host_can_end_only_when_deciding() -> None:
    assert end(user_id=OTHER, is_deciding=True) is None  # 명세 "남은 사람이 호스트가 아니어도 허용"
    assert end(user_id=OTHER, is_deciding=False) == (403, HOST_ONLY_END_DETAIL)
    assert end(user_id=HOST, is_deciding=True) is None


def continue_solo(
    *, challenge_status: ChallengeStatus = ChallengeStatus.ACTIVE, ends_on: date | None = None, is_deciding: bool
) -> tuple[int, str] | None:
    return continue_solo_rejection(
        challenge_status=challenge_status, ends_on=ends_on, today=TODAY, is_deciding=is_deciding
    )


def test_continue_solo_only_when_deciding_and_running() -> None:
    assert continue_solo(is_deciding=True) is None
    assert continue_solo(is_deciding=False) == (409, NOT_DECIDING_DETAIL)
    # 끝났는지를 먼저 (끝난 챌린지는 decision이 늘 false라 "골라야 하는 상태가 아님"보다 정확한 문구)
    assert continue_solo(challenge_status=ChallengeStatus.ENDED, is_deciding=False) == (409, ALREADY_ENDED_DETAIL)
    assert continue_solo(ends_on=date(2026, 12, 15), is_deciding=False) == (409, ALREADY_ENDED_DETAIL)


def join(*, participant_status: ParticipantStatus = INVITED, is_pair_ended: bool) -> tuple[int, str] | None:
    return join_rejection(
        participant_status=participant_status,
        challenge_status=ChallengeStatus.ACTIVE,
        ends_on=None,
        today=TODAY,
        is_pair_ended=is_pair_ended,
    )


def test_cannot_join_after_pair_ended() -> None:
    assert join(is_pair_ended=True) == (409, PAIR_ENDED_JOIN_DETAIL)
    assert join(is_pair_ended=False) is None
    assert join(participant_status=JOINED, is_pair_ended=True) == (409, ALREADY_JOINED_DETAIL)  # 순서 그대로
