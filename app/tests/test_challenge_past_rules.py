"""8-9 진행 중 / 지난 챌린지의 날짜·주 계산 (api.md 8-9 "진행 중 / 지난 챌린지 나누기", #354). DB 없는 순수 함수.

달력 : 2026-11-23, 11-30, 12-07, 12-14가 월요일.
"""

from datetime import UTC, date, datetime

import pytest

from app.models.challenges import ChallengeStatus
from app.services.challenge_rules import (
    active_week_counts,
    actual_end_date,
    challenge_view,
    my_started_on,
    past_week_counts,
)
from app.services.health_log_rules import KST


def days(*values: str) -> list[date]:
    return [date.fromisoformat(value) for value in values]


# ───── 진행 중 / 지난 나누기 : DB status는 그대로, KST 오늘 날짜로 판단 ─────

TODAY = date(2026, 12, 16)


@pytest.mark.parametrize(
    ("status", "ends_on", "expected"),
    [
        (ChallengeStatus.ACTIVE, None, "ACTIVE"),  # 종료일 없음
        (ChallengeStatus.ACTIVE, date(2026, 12, 17), "ACTIVE"),  # 종료일이 내일
        (ChallengeStatus.ACTIVE, TODAY, "ACTIVE"),  # 종료일 당일까지는 진행 중 (오늘 체크 가능)
        (ChallengeStatus.ACTIVE, date(2026, 12, 15), "PAST"),  # 종료일 다음 날부터 지난 챌린지
        (ChallengeStatus.ENDED, date(2026, 12, 31), "PAST"),  # 8-8 end로 끝냄 (종료일 전이어도)
        (ChallengeStatus.ENDED, None, "PAST"),
    ],
)
def test_challenge_view_by_status_and_end_date(status: ChallengeStatus, ends_on: date | None, expected: str) -> None:
    assert challenge_view(status, ends_on, TODAY) == expected


@pytest.mark.parametrize(
    ("ends_on", "expected"),
    [
        (None, None),  # ACTIVE도(status가 ACTIVE 아님) PAST도(ENDED 아님, 종료일 안 지남) 아님
        (date(2026, 12, 20), None),
        (date(2026, 12, 15), "PAST"),  # 종료일이 지나면 PAST
    ],
)
def test_completed_status_follows_spec_literally(ends_on: date | None, expected: str | None) -> None:
    # COMPLETED는 만드는 API가 없지만 enum에 있음. 명세 : ACTIVE = status ACTIVE, PAST = ENDED 또는 ends_on < 오늘
    assert challenge_view(ChallengeStatus.COMPLETED, ends_on, TODAY) == expected


def test_challenge_view_end_date_today_then_tomorrow() -> None:
    # 같은 챌린지가 종료일 당일엔 ACTIVE, 다음 날엔 PAST (두 view가 겹치거나 빠지는 날이 없음)
    ends_on = date(2026, 12, 16)
    assert challenge_view(ChallengeStatus.ACTIVE, ends_on, date(2026, 12, 16)) == "ACTIVE"
    assert challenge_view(ChallengeStatus.ACTIVE, ends_on, date(2026, 12, 17)) == "PAST"


# ───── my_started_on : 시작일과 내 수락일(KST 날짜) 중 늦은 날 ─────


@pytest.mark.parametrize(
    ("starts_on", "joined_at", "expected"),
    [
        (date(2026, 12, 7), datetime(2026, 12, 1, 9, 0, tzinfo=KST), date(2026, 12, 7)),  # 시작 전에 수락
        (date(2026, 12, 7), datetime(2026, 12, 9, 9, 0, tzinfo=KST), date(2026, 12, 9)),  # 시작 뒤에 수락
        # UTC 12/6 16:00 = KST 12/7 01:00 → KST 날짜로 봄
        (date(2026, 12, 1), datetime(2026, 12, 6, 16, 0, tzinfo=UTC), date(2026, 12, 7)),
        # DB에서 읽은 시간대 없는 값은 KST (테스트 DB timezone Asia/Seoul, use_tz False)
        (date(2026, 12, 1), datetime(2026, 12, 6, 23, 30), date(2026, 12, 6)),
    ],
)
def test_my_started_on_is_later_of_start_and_join(starts_on: date, joined_at: datetime, expected: date) -> None:
    assert my_started_on(starts_on, joined_at) == expected


def test_my_started_on_is_none_before_accepting() -> None:
    # 아직 수락 전(INVITED)이면 joined_at이 없어서 참여 기간을 보여 주지 않음
    assert my_started_on(date(2026, 12, 7), None) is None


# ───── 실제로 끝난 날 : ended_at(8-8 end) KST 날짜, 없으면 ends_on ─────


def test_actual_end_date_prefers_ended_at_in_kst() -> None:
    # UTC 12/9 15:30 = KST 12/10 00:30
    assert actual_end_date(date(2026, 12, 20), datetime(2026, 12, 9, 15, 30, tzinfo=UTC)) == date(2026, 12, 10)


def test_actual_end_date_falls_back_to_ends_on() -> None:
    assert actual_end_date(date(2026, 12, 20), None) == date(2026, 12, 20)
    assert actual_end_date(None, None) is None


# ───── ACTIVE : 참여 시작 주 ~ 지난주 (이번 주는 진행 중이라 뺌) ─────


def test_active_counts_weeks_until_last_week_only() -> None:
    # 오늘 12/16(수), 이번 주 = 12/14 주. 목표 2
    checks = days(
        "2026-11-23", "2026-11-25",  # 11/23 주 : 2 → 채움
        "2026-12-01",  # 11/30 주 : 1 → 못 채움
        "2026-12-07", "2026-12-08", "2026-12-13",  # 12/7 주 : 3 → 채움 (일요일 12/13도 그 주)
        "2026-12-14", "2026-12-15",  # 이번 주 : 2 → 채웠지만 빼고 셈
    )  # fmt: skip
    assert active_week_counts(checks, date(2026, 11, 23), date(2026, 12, 16), target=2) == (3, 2)


def test_active_monday_check_belongs_to_this_week() -> None:
    # 월요일 12/14 체크는 지난주(12/7 주)가 아니라 이번 주 → 지난주는 1번뿐이라 못 채움
    checks = days("2026-12-13", "2026-12-14")
    assert active_week_counts(checks, date(2026, 12, 7), date(2026, 12, 14), target=2) == (1, 0)


def test_active_started_this_week_has_no_past_weeks() -> None:
    assert active_week_counts(days("2026-12-15"), date(2026, 12, 15), date(2026, 12, 16), target=1) == (0, 0)


def test_active_started_mid_week_counts_that_whole_week() -> None:
    # 12/9(수)에 시작해도 12/7 주(월~일)는 한 주로 셈
    assert active_week_counts(days("2026-12-10"), date(2026, 12, 9), date(2026, 12, 16), target=1) == (1, 1)


def test_active_not_accepted_yet_has_no_weeks() -> None:
    assert active_week_counts([], None, date(2026, 12, 16), target=1) == (0, 0)


# ───── PAST : 참여 시작 주 ~ 실제로 끝난 날의 주 (끝난 주 포함) ─────


def test_past_counts_weeks_including_the_end_week() -> None:
    # 11/23(월) 시작, 12/9(수)에 끝남 → 11/23, 11/30, 12/7 주 = 3주. 목표 1
    checks = days("2026-11-24", "2026-12-08")  # 11/30 주는 체크 없음
    assert past_week_counts(checks, date(2026, 11, 23), date(2026, 12, 9), target=1) == (3, 2)


@pytest.mark.parametrize(
    ("ended_on", "expected"),
    [
        (date(2026, 12, 6), (2, 2)),  # 일요일에 끝남 → 11/23, 11/30 주
        (date(2026, 12, 7), (3, 2)),  # 월요일에 끝남 → 12/7 주도 한 주 (체크 없어 못 채움)
    ],
)
def test_past_end_week_boundary(ended_on: date, expected: tuple[int, int]) -> None:
    checks = days("2026-11-24", "2026-12-01")
    assert past_week_counts(checks, date(2026, 11, 23), ended_on, target=1) == expected


def test_past_ended_before_starting_has_no_weeks() -> None:
    # 시작하기 전에 끝낸 챌린지 : 기간을 거꾸로 세지 않음
    assert past_week_counts([], date(2026, 12, 9), date(2026, 12, 7), target=1) == (0, 0)


def test_past_without_start_or_end_has_no_weeks() -> None:
    assert past_week_counts([], None, date(2026, 12, 7), target=1) == (0, 0)
    assert past_week_counts([], date(2026, 12, 7), None, target=1) == (0, 0)


def test_checks_outside_participation_are_not_counted() -> None:
    # 참여 기간 밖 날짜(끝난 주 다음 주)의 체크는 세지 않음
    checks = days("2026-11-24", "2026-12-15")
    assert past_week_counts(checks, date(2026, 11, 23), date(2026, 11, 29), target=1) == (1, 1)


def test_same_week_checks_before_my_start_are_not_counted() -> None:
    # 12/9(수) 수락, 같은 주 12/8(화) 체크(수락한 날 어제 체크)는 참여 기간 밖이라 안 셈
    # 프론트 상세 recordWeeks도 참여 기간 안 날짜만 셈 (frontend/src/challenges/record.ts, 명세 "상세와 같은 기준")
    checks = days("2026-12-08", "2026-12-10")
    assert past_week_counts(checks, date(2026, 12, 9), date(2026, 12, 13), target=2) == (1, 0)
    assert active_week_counts(checks, date(2026, 12, 9), date(2026, 12, 16), target=2) == (1, 0)


def test_same_week_checks_after_end_are_not_counted() -> None:
    # 12/9(수)에 끝남, 같은 주 12/10(목) 체크는 끝난 뒤라 안 셈
    checks = days("2026-12-08", "2026-12-10")
    assert past_week_counts(checks, date(2026, 12, 7), date(2026, 12, 9), target=2) == (1, 0)
