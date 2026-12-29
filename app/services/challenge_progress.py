"""챌린지 주간 체크 수와 목표 달성 수 계산."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Final

# 8-11 checked_days 요일 이름 (date.weekday() 0=월 → MON, 프론트 Weekday 타입과 같음)
WEEKDAY_NAMES: Final = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")


def week_progress(
    checked_dates: Iterable[date],
    week_start: date,
    target: int,
) -> tuple[int, int]:
    """실제 체크 수(checked)와 목표 반영 수(filled)를 반환한다."""
    week_end = week_start + timedelta(days=7)
    checked = sum(week_start <= day < week_end for day in checked_dates)
    filled = min(checked, target)
    return checked, filled


@dataclass(frozen=True)
class MemberWeek:
    """8-11 한 사람 몫 (JOINED 참여자). target은 개인 목표, 없으면 챌린지 목표를 넣어서 넘김."""

    user_id: int
    nickname: str
    target: int
    joined_at: datetime | None
    checked_dates: list[date]


def is_week_start(day: date) -> bool:
    """8-11 week_start는 그 주 월요일이어야 함."""
    return day.weekday() == 0


def team_progress(week_start: date, me_id: int, members: list[MemberWeek]) -> dict[str, Any]:
    """8-11 함께 채운 칸 (api.md 8-11, 11/19 "함께 채운 칸 ÷ 전체 칸").

    사람별 filled = min(그 주 체크 수, 목표) → 목표를 넘긴 체크는 칸에 안 더함 (week_progress 그대로).
    total = 목표의 합. checked_days는 그 주에 실제로 체크한 요일 전부(목표를 넘긴 날도), MON~SUN 순.
    순서는 나 먼저, 그다음 수락(joined_at) 순, 같으면 user_id 순. 짝꿍에게는 닉네임과 요일만 (REQ-PAIR-003, user_id 안 줌)
    """
    week_end = week_start + timedelta(days=7)
    ordered = sorted(
        members,
        key=lambda m: (
            m.user_id != me_id,
            m.joined_at is None,
            m.joined_at.timestamp() if m.joined_at is not None else 0.0,
            m.user_id,
        ),
    )
    items = []
    for m in ordered:
        _, filled = week_progress(m.checked_dates, week_start, m.target)
        weekdays = sorted({day.weekday() for day in m.checked_dates if week_start <= day < week_end})
        items.append(
            {
                "nickname": m.nickname,
                "is_me": m.user_id == me_id,
                "filled": filled,
                "target": m.target,
                "checked_days": [WEEKDAY_NAMES[weekday] for weekday in weekdays],
            }
        )
    return {
        "week_start": week_start.isoformat(),
        "filled": sum(item["filled"] for item in items),
        "total": sum(m.target for m in ordered),
        "members": items,
    }
