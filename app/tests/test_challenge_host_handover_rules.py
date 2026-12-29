"""1:N 호스트 넘기기, leave 거절 이유, 짝꿍 끊기 때 1:N에서 빠질 사람 (api.md 8-6, 8-8, 12/24 팀장 확정). DB 없는 순수 함수.

넘겨받을 수 있는 사람은 나가는 사람 말고 남은 JOINED, 안 고르면 먼저 들어온 사람(`joined_at`이 가장 빠른 JOINED).
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

import pytest

from app.models.challenge_participants import ParticipantStatus
from app.models.challenges import ChallengeStatus
from app.services.challenge_rules import (
    ALONE_CANNOT_LEAVE_DETAIL,
    ALREADY_ENDED_DETAIL,
    INVALID_NEW_OWNER_DETAIL,
    NOT_YET_JOINED_LEAVE_DETAIL,
    default_next_host,
    group_leaver_on_pair_end,
    is_next_host_candidate,
    leave_rejection,
    next_host_candidates,
)
from app.services.health_log_rules import KST

JOINED, INVITED, LEFT = ParticipantStatus.JOINED, ParticipantStatus.INVITED, ParticipantStatus.LEFT
HOST = 3
BASE = datetime(2026, 12, 20, 9, 0, tzinfo=KST)


@dataclass
class Member:
    """참여 행에서 쓰는 칸만 (ChallengeParticipant와 같은 이름)."""

    id: int
    user_id: int
    status: ParticipantStatus
    joined_at: datetime | None


def at(minutes: int) -> datetime:
    return BASE + timedelta(minutes=minutes)


class TestNextHostCandidates:
    def test_only_remaining_joined_members_except_the_leaver(self) -> None:
        members = [
            Member(1, HOST, JOINED, at(0)),
            Member(2, 7, JOINED, at(10)),
            Member(3, 8, INVITED, None),
            Member(4, 9, LEFT, at(5)),
        ]
        assert [m.user_id for m in next_host_candidates(members, HOST)] == [7]

    def test_no_candidates_when_only_the_leaver_is_joined(self) -> None:
        """남은 JOINED가 없음 → 빈 목록 (명세 : 나가기 대신 end로 안내, 응답은 부르는 쪽이 정함)."""
        members = [Member(1, HOST, JOINED, at(0)), Member(2, 7, INVITED, None)]
        assert next_host_candidates(members, HOST) == []


class TestDefaultNextHost:
    def test_earliest_joined_at_wins_regardless_of_row_order(self) -> None:
        members = [Member(5, 9, JOINED, at(30)), Member(2, 7, JOINED, at(20)), Member(4, 8, JOINED, at(10))]
        assert default_next_host(members) == 8

    def test_same_joined_at_falls_back_to_earlier_participant_row(self) -> None:
        """같은 시각이면 참여 행 id가 작은 사람 (계정 삭제의 호스트 넘기기와 같은 순서)."""
        members = [Member(6, 9, JOINED, at(10)), Member(4, 8, JOINED, at(10))]
        assert default_next_host(members) == 8

    def test_missing_joined_at_goes_last(self) -> None:
        """JOINED인데 수락 시각이 비어 있는 옛 행은 시각이 있는 사람 뒤 (계정 삭제와 같은 순서)."""
        members = [Member(2, 7, JOINED, None), Member(9, 8, JOINED, at(50))]
        assert default_next_host(members) == 8

    def test_all_missing_joined_at_falls_back_to_participant_row(self) -> None:
        members = [Member(7, 9, JOINED, None), Member(3, 8, JOINED, None)]
        assert default_next_host(members) == 8

    def test_no_candidates_returns_none(self) -> None:
        assert default_next_host([]) is None


class TestIsNextHostCandidate:
    def test_remaining_joined_member_is_candidate(self) -> None:
        candidates = [Member(2, 7, JOINED, at(10)), Member(3, 8, JOINED, at(20))]
        assert is_next_host_candidate(8, candidates)

    def test_others_are_not_candidates(self) -> None:
        """나 자신, INVITED, LEFT, 참여자가 아닌 사람은 후보 목록에 없음 (응답은 정책 확인 전)."""
        members = [
            Member(1, HOST, JOINED, at(0)),
            Member(2, 7, JOINED, at(10)),
            Member(3, 8, INVITED, None),
            Member(4, 9, LEFT, at(5)),
        ]
        candidates = next_host_candidates(members, HOST)
        for user_id in (HOST, 8, 9, 999):
            assert not is_next_host_candidate(user_id, candidates)


TODAY = date(2026, 12, 24)


def rejection(**overrides: object) -> tuple[int, str] | None:
    values: dict = {
        "my_status": JOINED,
        "challenge_status": ChallengeStatus.ACTIVE,
        "ends_on": None,
        "today": TODAY,
        "has_candidates": True,
        "is_new_owner_invalid": False,
    }
    values.update(overrides)
    return leave_rejection(**values)


class TestLeaveRejection:
    def test_joined_member_with_others_can_leave(self) -> None:
        assert rejection() is None

    def test_end_date_today_is_still_running(self) -> None:
        assert rejection(ends_on=TODAY) is None

    def test_invited_is_told_to_decline(self) -> None:
        assert rejection(my_status=INVITED) == (409, NOT_YET_JOINED_LEAVE_DETAIL)

    @pytest.mark.parametrize(
        ("challenge_status", "ends_on"),
        [(ChallengeStatus.ENDED, None), (ChallengeStatus.ACTIVE, TODAY - timedelta(days=1))],
    )
    def test_finished_challenge_is_409(self, challenge_status: ChallengeStatus, ends_on: date | None) -> None:
        assert rejection(challenge_status=challenge_status, ends_on=ends_on) == (409, ALREADY_ENDED_DETAIL)

    def test_last_joined_is_told_to_end(self) -> None:
        assert rejection(has_candidates=False) == (409, ALONE_CANNOT_LEAVE_DETAIL)

    def test_invalid_new_owner_is_409(self) -> None:
        assert rejection(is_new_owner_invalid=True) == (409, INVALID_NEW_OWNER_DETAIL)

    def test_order_invited_then_ended_then_alone_then_owner(self) -> None:
        everything = {
            "challenge_status": ChallengeStatus.ENDED,
            "has_candidates": False,
            "is_new_owner_invalid": True,
        }
        assert rejection(my_status=INVITED, **everything) == (409, NOT_YET_JOINED_LEAVE_DETAIL)
        assert rejection(**everything) == (409, ALREADY_ENDED_DETAIL)
        assert rejection(has_candidates=False, is_new_owner_invalid=True) == (409, ALONE_CANNOT_LEAVE_DETAIL)


class TestGroupLeaverOnPairEnd:
    REQUESTER, OTHER = 3, 7

    @pytest.mark.parametrize(
        ("requester_status", "other_status", "expected"),
        [
            (JOINED, JOINED, REQUESTER),  # 둘 다 참여 중 → 끊은 사람만
            (JOINED, INVITED, OTHER),  # 수락 전인 상대와 끊음 → 그 초대만, 끊은 사람은 남음
            (INVITED, JOINED, REQUESTER),  # 초대받은 사람이 수락 전에 끊음 → 그 사람의 초대
            (INVITED, INVITED, None),  # 정책 확인 전 → 바꾸지 않음
            (LEFT, JOINED, None),
            (JOINED, LEFT, None),
        ],
    )
    def test_who_leaves(
        self, requester_status: ParticipantStatus, other_status: ParticipantStatus, expected: int | None
    ) -> None:
        assert group_leaver_on_pair_end(self.REQUESTER, requester_status, self.OTHER, other_status) == expected
