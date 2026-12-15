"""챌린지 날짜·주 계산과 종료 규칙 (api.md 8-9 "진행 중 / 지난 챌린지 나누기" #354, 8-8 end).

DB·I/O·await 없는 순수 계산만 (docs/system-design.md "Put pure logic in a *_rules.py module"). 저장소를 부르지 않음
→ 테스트가 이 모듈만 불러와도 저장소 의존성이 따라오지 않음. 서비스(app/services/challenges.py)가 가져다 씀.
"""

from datetime import date, datetime, timedelta

from app.dtos.challenges import ChallengeView
from app.models.challenges import ChallengeStatus
from app.services.dashboard_rules import monday_of
from app.services.meal_feedback_rules import as_kst

# 8-8 end (api.md 8-8 표, 12/10 초안 정할 것 35). 호스트만 문구는 명세에 PATCH용만 있어서 같은 말투로 (구현 제안)
HOST_ONLY_END_DETAIL = "호스트만 끝낼 수 있어요."
ALREADY_ENDED_DETAIL = "이미 끝난 챌린지예요."
TOGETHER_CANNOT_END_DETAIL = "함께하는 분이 있어서 끝낼 수 없어요."


def end_rejection(
    *,
    challenge_status: ChallengeStatus,
    ends_on: date | None,
    created_by_id: int,
    user_id: int,
    joined_user_ids: list[int],
    today: date,
) -> tuple[int, str] | None:
    """8-8 end를 거절할 이유 (상태 코드, 문구). 끝낼 수 있으면 None.

    순서(구현 제안) : 호스트 아님 403 → 이미 끝남 409(ENDED이거나 종료일 지남) → 나 말고 JOINED 있음 409.
    종료일 당일은 아직 진행 중이라 끝낼 수 있음 (8-9와 같은 경계). 같이 하는 사람은 JOINED만 봄 (명세 "JOINED가 나 혼자일 때만")
    """
    if created_by_id != user_id:
        return 403, HOST_ONLY_END_DETAIL
    if challenge_status != ChallengeStatus.ACTIVE or (ends_on is not None and ends_on < today):
        return 409, ALREADY_ENDED_DETAIL
    if any(joined_id != user_id for joined_id in joined_user_ids):
        return 409, TOGETHER_CANNOT_END_DETAIL
    return None


def kst_iso(value: datetime | None) -> str | None:
    """KST ISO 8601 (+09:00). DB에서 읽은 시간대 없는 값은 KST로 봄 (as_kst). 없으면 None."""
    return as_kst(value).isoformat() if value is not None else None


def challenge_view(challenge_status: ChallengeStatus, ends_on: date | None, today: date) -> str | None:
    """8-9 진행 중(ACTIVE) / 지난(PAST) 나누기. DB status는 그대로 두고 KST 오늘 날짜로 판단 (#354).

    PAST = ENDED(8-8 end, 종료일 전이어도) 또는 종료일이 오늘보다 앞. ACTIVE = status ACTIVE이고 종료일이 없거나 오늘 이후
    (종료일 당일까지는 ACTIVE, 오늘 체크 가능). 둘 다 아니면 None (예 : 만드는 API가 없는 COMPLETED이고 종료일 안 지남)
    """
    if challenge_status == ChallengeStatus.ENDED or (ends_on is not None and ends_on < today):
        return ChallengeView.PAST
    if challenge_status == ChallengeStatus.ACTIVE:
        return ChallengeView.ACTIVE
    return None


def my_started_on(starts_on: date, joined_at: datetime | None) -> date | None:
    """내 실제 참여 시작일 = 시작일과 내 수락일(KST) 중 늦은 날. 수락 전(joined_at 없음)이면 None (8-9 #354).

    DB에서 읽은 시간대 없는 값은 KST로 봄 (as_kst). astimezone만 쓰면 서버 시간대(UTC)로 읽혀 9시간 어긋남
    """
    if joined_at is None:
        return None
    return max(starts_on, as_kst(joined_at).date())


def actual_end_date(ends_on: date | None, ended_at: datetime | None) -> date | None:
    """실제로 끝난 날 = 8-8 end로 끝낸 시각(ended_at)의 KST 날짜, 없으면 종료 예정일."""
    return as_kst(ended_at).date() if ended_at is not None else ends_on


def past_end_type(challenge_status: ChallengeStatus) -> str:
    """지난 챌린지가 끝난 방식 (8-9 #354). 8-8 end로 내가 직접 끝낸 ENDED는 EARLY, 기간이 다 된 건 PERIOD_OVER."""
    return "EARLY" if challenge_status == ChallengeStatus.ENDED else "PERIOD_OVER"


def past_sort_key(ends_on: date | None, ended_at: datetime | None) -> tuple[bool, int]:
    """지난 챌린지 정렬 키 : 실제로 끝난 날 늦은 것 먼저, 끝난 날을 모르면 맨 뒤 (8-9 #354)."""
    ended_on = actual_end_date(ends_on, ended_at)
    return (ended_on is None, -ended_on.toordinal() if ended_on is not None else 0)


def week_counts(checked_dates: list[date], first_day: date, last_day: date, target: int) -> tuple[int, int]:
    """first_day가 든 주 ~ last_day가 든 주(월~일, 둘 다 포함)의 주 수와 그중 체크 수가 target 이상인 주 수.

    체크는 참여 기간(first_day ~ last_day) 안의 날짜만 셈. 같은 주라도 시작 전·끝난 뒤 체크는 뺌
    (프론트 상세 recordWeeks와 같은 기준, api.md 8-9 "상세와 같은 기준")
    """
    in_period = [day for day in checked_dates if first_day <= day <= last_day]
    total = achieved = 0
    week = monday_of(first_day)
    while week <= last_day:
        total += 1
        if sum(week <= day < week + timedelta(days=7) for day in in_period) >= target:
            achieved += 1
        week += timedelta(days=7)
    return total, achieved


def active_week_counts(checked_dates: list[date], started_on: date | None, today: date, target: int) -> tuple[int, int]:
    """진행 중 : 참여 시작 주 ~ 지난주 (이번 주는 진행 중이라 뺌, 8-9 #354). 수락 전이거나 이번 주에 시작했으면 0, 0."""
    last_sunday = monday_of(today) - timedelta(days=1)
    if started_on is None or started_on > last_sunday:
        return 0, 0
    return week_counts(checked_dates, started_on, last_sunday, target)


def past_week_counts(
    checked_dates: list[date], started_on: date | None, ended_on: date | None, target: int
) -> tuple[int, int]:
    """지난 챌린지 : 참여 시작 주 ~ 실제로 끝난 날의 주 (끝난 주 포함, 8-9 #354). 시작 전에 끝냈으면 0, 0."""
    if started_on is None or ended_on is None or ended_on < started_on:
        return 0, 0
    return week_counts(checked_dates, started_on, ended_on, target)
