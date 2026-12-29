"""8-8 챌린지 종료 판정 (api.md 8-8 end 행, 정할 것 35 "SOLO 먼저"). DB 없는 순수 함수.

거절 순서(구현 제안, PR에 적음) : 호스트 아님 403 → 이미 끝남 409 → 함께하는 사람 있음 409
"""

from datetime import date

import pytest

from app.models.challenges import ChallengeStatus
from app.services.challenge_rules import (
    ALREADY_ENDED_DETAIL,
    HOST_ONLY_END_DETAIL,
    TOGETHER_CANNOT_END_DETAIL,
    end_rejection,
)

TODAY = date(2026, 12, 16)
HOST, OTHER = 3, 7


def rejection(
    *,
    challenge_status: ChallengeStatus = ChallengeStatus.ACTIVE,
    ends_on: date | None = None,
    user_id: int = HOST,
    joined_user_ids: tuple[int, ...] = (HOST,),
) -> tuple[int, str] | None:
    return end_rejection(
        challenge_status=challenge_status,
        ends_on=ends_on,
        created_by_id=HOST,
        user_id=user_id,
        joined_user_ids=list(joined_user_ids),
        today=TODAY,
    )


def test_host_alone_can_end_running_challenge() -> None:
    assert rejection() is None
    assert rejection(ends_on=TODAY) is None  # 종료일 당일은 아직 진행 중 → 끝낼 수 있음
    assert rejection(ends_on=date(2026, 12, 31)) is None


def test_only_host_can_end() -> None:
    assert rejection(user_id=OTHER, joined_user_ids=(OTHER,)) == (403, HOST_ONLY_END_DETAIL)


@pytest.mark.parametrize(
    ("challenge_status", "ends_on"),
    [
        (ChallengeStatus.ENDED, None),  # 이미 8-8 end로 끝냄 (두 번째 요청)
        (ChallengeStatus.ACTIVE, date(2026, 12, 15)),  # 종료일이 지남 (ended_at은 일찍 끝낸 시각만)
    ],
)
def test_already_ended_is_409(challenge_status: ChallengeStatus, ends_on: date | None) -> None:
    assert rejection(challenge_status=challenge_status, ends_on=ends_on) == (409, ALREADY_ENDED_DETAIL)


def test_cannot_end_while_someone_else_has_joined() -> None:
    assert rejection(joined_user_ids=(HOST, OTHER)) == (409, TOGETHER_CANNOT_END_DETAIL)


def test_host_check_comes_before_ended_check() -> None:
    # 호스트가 아니면 끝났는지 알려 주지 않고 403
    assert rejection(user_id=OTHER, challenge_status=ChallengeStatus.ENDED) == (403, HOST_ONLY_END_DETAIL)
