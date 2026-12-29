"""8-11 함께 채운 칸 계산 (api.md 8-11). DB 없는 순수 함수."""

from datetime import date, datetime

import pytest

from app.services.challenge_progress import MemberWeek, is_week_start, team_progress
from app.services.health_log_rules import KST

MONDAY = date(2026, 11, 23)


def member(user_id: int, nickname: str, target: int, days: list[int], joined_hour: int | None = 9) -> MemberWeek:
    """11/23(월) 주의 체크. days는 11월 날짜. joined_hour는 수락 시각(11/20 몇 시), None이면 시각 없음."""
    return MemberWeek(
        user_id=user_id,
        nickname=nickname,
        target=target,
        joined_at=None if joined_hour is None else datetime(2026, 11, 20, joined_hour, tzinfo=KST),
        checked_dates=[date(2026, 11, day) for day in days],
    )


def test_filled_is_capped_by_target_and_total_is_sum_of_targets() -> None:
    result = team_progress(
        MONDAY,
        me_id=3,
        members=[
            member(3, "민수", 3, [23, 25, 27, 28]),  # 4번 체크, 목표 3 → 칸은 3
            member(7, "현영", 2, [24]),
        ],
    )

    assert result == {
        "week_start": "2026-11-23",
        "filled": 4,
        "total": 5,
        "members": [
            {"nickname": "민수", "is_me": True, "filled": 3, "target": 3, "checked_days": ["MON", "WED", "FRI", "SAT"]},
            {"nickname": "현영", "is_me": False, "filled": 1, "target": 2, "checked_days": ["TUE"]},
        ],
    }


def test_only_this_weeks_checks_in_weekday_order() -> None:
    """다른 주 체크는 빼고, 요일은 MON~SUN 순 (목표를 넘긴 체크의 요일도 넣음)."""
    result = team_progress(MONDAY, me_id=3, members=[member(3, "민수", 1, [29, 22, 30, 24, 23])])

    me = result["members"][0]
    assert me["checked_days"] == ["MON", "TUE", "SUN"]  # 11/22(지난주 일), 11/30(다음 주 월)은 빠짐
    assert (me["filled"], result["filled"], result["total"]) == (1, 1, 1)


def test_me_first_then_accepted_order() -> None:
    result = team_progress(
        MONDAY,
        me_id=5,
        members=[
            member(9, "늦게", 2, [], joined_hour=18),
            member(7, "일찍", 2, [], joined_hour=8),
            member(5, "나", 2, [], joined_hour=12),
            member(6, "같은시각", 2, [], joined_hour=8),  # 수락 시각이 같으면 user_id 순
        ],
    )

    assert [m["nickname"] for m in result["members"]] == ["나", "같은시각", "일찍", "늦게"]


def test_solo_has_same_shape_with_one_member() -> None:
    result = team_progress(MONDAY, me_id=3, members=[member(3, "민수", 3, [])])

    assert result == {
        "week_start": "2026-11-23",
        "filled": 0,
        "total": 3,
        "members": [{"nickname": "민수", "is_me": True, "filled": 0, "target": 3, "checked_days": []}],
    }


@pytest.mark.parametrize(("day", "expected"), [(date(2026, 11, 23), True), (date(2026, 11, 24), False)])
def test_week_start_must_be_monday(day: date, expected: bool) -> None:
    assert is_week_start(day) is expected
