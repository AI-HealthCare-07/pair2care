"""챌린지 날짜·주 계산과 종료 규칙 (api.md 8-9 "진행 중 / 지난 챌린지 나누기" #354, 8-8 end).

DB·I/O·await 없는 순수 계산만 (docs/system-design.md "Put pure logic in a *_rules.py module"). 저장소를 부르지 않음
→ 테스트가 이 모듈만 불러와도 저장소 의존성이 따라오지 않음. 서비스(app/services/challenges.py)가 가져다 씀.
"""

from collections.abc import Sequence
from datetime import date, datetime, timedelta
from typing import Protocol

from app.dtos.challenges import ChallengeView
from app.models.challenge_participants import ParticipantStatus
from app.models.challenges import ChallengeStatus
from app.models.pairs import PairStatus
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
    is_deciding: bool = False,
) -> tuple[int, str] | None:
    """8-8 end를 거절할 이유 (상태 코드, 문구). 끝낼 수 있으면 None.

    순서(구현 제안) : 호스트 아님 403 → 이미 끝남 409(ENDED이거나 종료일 지남) → 나 말고 JOINED 있음 409.
    종료일 당일은 아직 진행 중이라 끝낼 수 있음 (8-9와 같은 경계). 같이 하는 사람은 JOINED만 봄 (명세 "JOINED가 나 혼자일 때만")
    is_deciding : 1:1에서 짝꿍이 빠져 남은 사람이 골라야 하는 상태 → 호스트가 아니어도 종료 허용 (8-8 "남은 사람이 고르기")
    """
    if created_by_id != user_id and not is_deciding:
        return 403, HOST_ONLY_END_DETAIL
    if challenge_status != ChallengeStatus.ACTIVE or (ends_on is not None and ends_on < today):
        return 409, ALREADY_ENDED_DETAIL
    if any(joined_id != user_id for joined_id in joined_user_ids):
        return 409, TOGETHER_CANNOT_END_DETAIL
    return None


# 8-7 PAIR·GROUP 초대 검사. 명세는 인원만 정함 → 문구는 기존 만들기 검사와 같은 말투 (구현 제안).
# 인원·중복·본인은 422(보낸 값 잘못), 짝꿍 아님은 409(저장된 관계와 비교, api.md 1장 "400 대신 422")
NOT_PAIR_DETAIL = "짝꿍으로 맺은 사람만 초대할 수 있어요."
INVITE_SOLO_DETAIL = "혼자 하는 챌린지는 초대할 수 없어요."
INVITE_PAIR_COUNT_DETAIL = "1:1 챌린지는 짝꿍 1명을 초대해 주세요."
INVITE_GROUP_COUNT_DETAIL = "함께하는 챌린지는 짝꿍 1~3명을 초대할 수 있어요."
INVITE_DUPLICATE_DETAIL = "같은 짝꿍을 두 번 초대할 수 없어요."
INVITE_SELF_DETAIL = "나는 초대할 수 없어요."
INVITE_COUNT_RANGE = {"SOLO": (0, 0), "PAIR": (1, 1), "GROUP": (1, 3)}  # GROUP은 나 포함 2~4명 (api.md 8-7)
INVITE_COUNT_DETAIL = {"SOLO": INVITE_SOLO_DETAIL, "PAIR": INVITE_PAIR_COUNT_DETAIL, "GROUP": INVITE_GROUP_COUNT_DETAIL}
# 8-8 join·decline
ALREADY_JOINED_DETAIL = "이미 참여 중인 챌린지예요."
PAIR_ENDED_JOIN_DETAIL = "짝꿍 관계가 끝나서 참여할 수 없어요."  # 12/15 결정 ⑨
# 8-8 남은 사람이 고르기 (체크 문구는 명세, continue-solo 문구는 12/15 결정 ⑤)
DECIDE_FIRST_DETAIL = "계속할지 먼저 골라 주세요."
NOT_DECIDING_DETAIL = "혼자 계속할 수 있는 상태가 아니에요."


def invite_rejection(mode: str, invite_user_ids: list[int], user_id: int) -> str | None:
    """8-7 초대 목록 검사 (짝꿍인지는 DB에서 따로). 문제가 있으면 422 문구, 없으면 None.

    순서 : 인원(보낸 그대로 셈) → 중복 → 본인
    """
    low, high = INVITE_COUNT_RANGE[mode]
    if not low <= len(invite_user_ids) <= high:
        return INVITE_COUNT_DETAIL[mode]
    if len(set(invite_user_ids)) != len(invite_user_ids):
        return INVITE_DUPLICATE_DETAIL
    if user_id in invite_user_ids:
        return INVITE_SELF_DETAIL
    return None


def join_rejection(
    *,
    participant_status: ParticipantStatus,
    challenge_status: ChallengeStatus,
    ends_on: date | None,
    today: date,
    is_pair_ended: bool = False,
) -> tuple[int, str] | None:
    """8-8 join을 거절할 이유. 수락할 수 있으면 None.

    순서 : 이미 JOINED 409 → 끝남(ENDED·종료일 지남, end와 같은 경계) 409 → PAIR의 짝꿍 관계가 끝남 409.
    is_pair_ended : 1:1은 그 챌린지의 짝꿍 관계, 1:N은 현재 호스트와의 짝꿍 관계가 ACCEPTED가 아님 (12/24 팀장 확정)
    """
    if participant_status == ParticipantStatus.JOINED:
        return 409, ALREADY_JOINED_DETAIL
    if challenge_status != ChallengeStatus.ACTIVE or (ends_on is not None and ends_on < today):
        return 409, ALREADY_ENDED_DETAIL
    if is_pair_ended:
        return 409, PAIR_ENDED_JOIN_DETAIL
    return None


def decision_required(
    *,
    pair_id: int | None,
    pair_status: PairStatus | None,
    my_status: ParticipantStatus,
    other_statuses: list[ParticipantStatus],
    challenge_status: ChallengeStatus,
    ends_on: date | None,
    today: date,
) -> bool:
    """1:1에서 남은 사람이 "종료 / 혼자 계속"을 골라야 하는지 (api.md 8-8, 컬럼 없이 pair_id와 상대 상태로 판단).

    pair_id가 있고, 내가 JOINED이고, 진행 중(ACTIVE, 종료일 안 지남)이고, 상대가 LEFT이거나 짝꿍이 ACCEPTED가 아님.
    continue-solo는 pair_id를 비워서, 종료는 ENDED가 돼서 다시 false
    """
    if pair_id is None or my_status != ParticipantStatus.JOINED:
        return False
    if challenge_status != ChallengeStatus.ACTIVE or (ends_on is not None and ends_on < today):
        return False
    return pair_status != PairStatus.ACCEPTED or ParticipantStatus.LEFT in other_statuses


def leaves_on_pair_end(leaver_status: ParticipantStatus, other_statuses: list[ParticipantStatus]) -> bool:
    """8-6 짝꿍 끊기 때 끊은 사람을 진행 중 1:1 챌린지에서 LEFT로 바꾸는지.

    끊은 사람이 INVITED·JOINED이고 상대가 JOINED일 때만 (12/15 결정 ②, INVITED가 끊어도 LEFT).
    상대가 INVITED·LEFT라 남은 JOINED가 0명이 되는 경우는 정책 확인 전이라 바꾸지 않음 (자동 종료도 하지 않음)
    """
    return leaver_status != ParticipantStatus.LEFT and ParticipantStatus.JOINED in other_statuses


def continue_solo_rejection(
    *, challenge_status: ChallengeStatus, ends_on: date | None, today: date, is_deciding: bool
) -> tuple[int, str] | None:
    """8-8 continue-solo를 거절할 이유. 순서 : 끝남 409 → 골라야 하는 상태가 아님 409 (12/15 결정 ⑤)."""
    if challenge_status != ChallengeStatus.ACTIVE or (ends_on is not None and ends_on < today):
        return 409, ALREADY_ENDED_DETAIL
    if not is_deciding:
        return 409, NOT_DECIDING_DETAIL
    return None


class HostCandidate(Protocol):
    """호스트 넘기기에 쓰는 참여 행 칸 (ChallengeParticipant가 그대로 맞음). 읽기만 해서 property로 둠."""

    @property
    def id(self) -> int: ...
    @property
    def user_id(self) -> int: ...
    @property
    def status(self) -> ParticipantStatus: ...
    @property
    def joined_at(self) -> datetime | None: ...


def next_host_candidates[P: HostCandidate](participants: Sequence[P], leaver_id: int) -> list[P]:
    """8-8 1:N 호스트 넘기기 : 넘겨받을 수 있는 사람 = 나가는 사람 말고 남은 JOINED (INVITED·LEFT 제외). 행 순서 그대로."""
    return [p for p in participants if p.user_id != leaver_id and p.status == ParticipantStatus.JOINED]


def default_next_host(candidates: Sequence[HostCandidate]) -> int | None:
    """8-8 `new_owner_user_id`를 안 보냈을 때 : 먼저 들어온 사람(`joined_at`이 가장 빠른 JOINED)의 user_id. 없으면 None.

    같은 시각이면 참여 행 id가 작은 사람, 수락 시각이 빈 옛 행은 맨 뒤 (계정 삭제의 호스트 넘기기와 같은 순서)
    """
    if not candidates:
        return None
    # 시각이 빈 행끼리만 두 번째 값을 비교하므로 그 자리는 아무 시각이나 같으면 됨
    heir = min(candidates, key=lambda p: (p.joined_at is None, p.joined_at or datetime.min, p.id))
    return heir.user_id


def is_next_host_candidate(user_id: int, candidates: Sequence[HostCandidate]) -> bool:
    """고른 사람(`new_owner_user_id`)이 넘겨받을 수 있는 사람인지 (아니면 leave_rejection이 409)."""
    return any(p.user_id == user_id for p in candidates)


# 8-8 leave (12/24 팀장 확정 : 끝남 409, 잘못 고른 새 호스트 409. 나머지 문구는 같은 말투로, 구현 제안)
NOT_YET_JOINED_LEAVE_DETAIL = "아직 수락하지 않은 초대예요. 거절하기를 써 주세요."
ALONE_CANNOT_LEAVE_DETAIL = "함께하는 분이 없어서 나갈 수 없어요. 챌린지 끝내기를 써 주세요."
INVALID_NEW_OWNER_DETAIL = "새 호스트는 함께 참여 중인 분 중에서 골라 주세요."


def leave_rejection(
    *,
    my_status: ParticipantStatus,
    challenge_status: ChallengeStatus,
    ends_on: date | None,
    today: date,
    has_candidates: bool,
    is_new_owner_invalid: bool,
) -> tuple[int, str] | None:
    """8-8 leave를 거절할 이유 (상태 코드, 문구). 나갈 수 있으면 None. 참여자가 아닌 404는 부르는 쪽이 먼저 봄.

    순서 : 수락 전(INVITED) 409 → 끝남(ENDED·종료일 지남, end·join과 같은 경계) 409 → 나 말고 JOINED 없음 409
    → 1:N 호스트가 고른 새 호스트가 후보가 아님 409. has_candidates = 나 말고 남은 JOINED가 있는지
    """
    if my_status != ParticipantStatus.JOINED:
        return 409, NOT_YET_JOINED_LEAVE_DETAIL
    if challenge_status != ChallengeStatus.ACTIVE or (ends_on is not None and ends_on < today):
        return 409, ALREADY_ENDED_DETAIL
    if not has_candidates:
        return 409, ALONE_CANNOT_LEAVE_DETAIL
    if is_new_owner_invalid:
        return 409, INVALID_NEW_OWNER_DETAIL
    return None


def group_leaver_on_pair_end(
    requester_id: int, requester_status: ParticipantStatus, other_id: int, other_status: ParticipantStatus
) -> int | None:
    """8-6 짝꿍 끊기 → 두 사람이 함께 있는 진행 중 1:N 챌린지에서 LEFT가 될 사람 (12/24 팀장 확정). 없으면 None.

    둘 다 JOINED면 끊은 사람, 한쪽만 INVITED면 끊은 사람이 누구든 그 초대(INVITED인 사람).
    둘 다 INVITED이거나 한쪽이 이미 LEFT면 바꾸지 않음 (둘 다 INVITED는 정책 확인 전)
    """
    joined, invited = ParticipantStatus.JOINED, ParticipantStatus.INVITED
    if requester_status == joined and other_status == joined:
        return requester_id
    if requester_status == invited and other_status == joined:
        return requester_id
    if requester_status == joined and other_status == invited:
        return other_id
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
