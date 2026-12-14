"""챌린지 서비스 (docs/api.md 8-7)."""

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status

from app.core import default_logger as logger
from app.core.exceptions import AppError, ErrorCode
from app.dtos.challenges import ChallengeCreateRequest, ChallengeView
from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.challenges import Challenge, ChallengeStatus
from app.models.users import User
from app.repositories.challenge_repository import ChallengeRepository
from app.repositories.challenge_template_repository import ChallengeTemplateRepository
from app.services.challenge_progress import week_progress
from app.services.crisis_notice import crisis_notice_for
from app.services.dashboard_rules import monday_of
from app.services.meal_feedback_rules import as_kst

KST = ZoneInfo("Asia/Seoul")
# 함께하는 챌린지 제목은 짝꿍에게 보여서 위기 표현이면 만들지 않음 (REQ-NFR-015, 12/4 지연 결정: 거절처럼 안 들리게)
CRISIS_TITLE_SHARED_DETAIL = (
    "함께하는 챌린지 이름은 짝꿍에게 보여서 이 표현은 쓸 수 없어요. 혼자 하기로 만들거나 이름을 바꿔 주세요."
)


def challenge_mode(challenge: Challenge, participants: list[ChallengeParticipant]) -> str:
    """짝꿍 챌린지면 PAIR, 초대·참여 중인 사람이 둘 이상이면 GROUP, 아니면 SOLO (8-9 목록·상세 같은 규칙)."""
    active_count = sum(p.status in (ParticipantStatus.INVITED, ParticipantStatus.JOINED) for p in participants)
    return "PAIR" if challenge.pair_id is not None else "GROUP" if active_count > 1 else "SOLO"


def times_per_week_of(participant: ChallengeParticipant, challenge: Challenge) -> int:
    """참여자별 주간 목표. 따로 정하지 않았으면 챌린지 목표."""
    return participant.times_per_week if participant.times_per_week is not None else challenge.times_per_week


def streak_weeks(checked_dates: list[date], starts_on: date, week_start: date, target: int) -> int:
    """목표를 채운 주가 지난주부터 거슬러 몇 주 연속인지 (이번 주는 진행 중이라 뺌, 8-9 11/19 확정)."""
    streak = 0
    previous_week = week_start - timedelta(days=7)
    first_week = starts_on - timedelta(days=starts_on.weekday())
    while previous_week >= first_week:
        count = sum(previous_week <= day < previous_week + timedelta(days=7) for day in checked_dates)
        if count < target:
            break
        streak += 1
        previous_week -= timedelta(days=7)
    return streak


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


class ChallengeService:
    async def create(self, user: User, data: ChallengeCreateRequest) -> dict:
        """8-7. SOLO 챌린지 생성."""

        # REQ-NFR-015: 직접 쓴 제목에 위기 표현이 있으면 109 안내. 함께하는 챌린지는 짝꿍에게 보여서 만들지 않음
        # (템플릿 제목은 우리가 쓴 글이라 검사하지 않음). SOLO 제한보다 먼저 봐서 PAIR·GROUP에도 안내가 나가게
        crisis_notice = crisis_notice_for(data.title)
        if crisis_notice is not None:
            logger.info("위기 표현 안내 1건 (챌린지 제목)")  # 내용은 남기지 않음
            if data.mode != "SOLO":
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=CRISIS_TITLE_SHARED_DETAIL,
                    code=ErrorCode.CRISIS_TITLE_SHARED,
                    extra={"crisis_notice": crisis_notice},
                )

        # 1차 PR에서는 SOLO만 지원
        if data.mode != "SOLO" or data.invite_user_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="현재는 혼자 하는 챌린지만 만들 수 있어요.",
            )

        now = datetime.now(KST)
        starts_on = data.starts_on or now.date()

        if starts_on < now.date():
            raise HTTPException(
                status_code=400,
                detail="시작 날짜는 오늘 이후로 선택해 주세요.",
            )

        if data.ends_on is not None and data.ends_on < starts_on:
            raise HTTPException(
                status_code=400,
                detail="종료 날짜는 시작 날짜보다 빠를 수 없어요.",
            )

        # 기본 챌린지 템플릿 확인
        template = None
        if data.challenge_template_id is not None:
            template = await ChallengeTemplateRepository().get_by_id(data.challenge_template_id)
            if template is None:
                raise HTTPException(
                    status_code=404,
                    detail="챌린지 템플릿을 찾을 수 없어요.",
                )

        title = data.title.strip() if data.title is not None else (template.title if template else None)

        if not title:
            raise HTTPException(
                status_code=400,
                detail="챌린지 제목을 입력해 주세요.",
            )

        # 챌린지와 참여자를 Repository에서 함께 생성
        challenge = await ChallengeRepository().create_solo(
            user_id=user.id,
            template_id=template.id if template else None,
            title=title,
            times_per_week=data.times_per_week,
            starts_on=starts_on,
            ends_on=data.ends_on,
            joined_at=now,
        )

        return {
            "id": challenge.id,
            "title": challenge.title,
            "mode": "SOLO",
            "times_per_week": challenge.times_per_week,
            "starts_on": challenge.starts_on,
            "ends_on": challenge.ends_on,
            "status": "ACTIVE",
            "participants": [
                {
                    "user_id": user.id,
                    "nickname": user.nickname,
                    "status": "JOINED",
                    "times_per_week": data.times_per_week,
                    "is_me": True,
                }
            ],
            "my_checks": [],
            "crisis_notice": crisis_notice,
        }

    async def get_detail(self, user: User, challenge_id: int) -> dict:
        """8-9. 챌린지 상세 조회."""

        result = await ChallengeRepository().get_for_user(challenge_id, user.id)

        if result is None:
            raise HTTPException(
                status_code=404,
                detail="챌린지를 찾을 수 없어요.",
            )

        challenge, membership = result
        repo = ChallengeRepository()

        participants = await repo.get_participants(challenge_id)
        checks = await repo.get_my_checks(challenge_id, user.id)

        mode = challenge_mode(challenge, participants)
        # 8-9 #354 : 목록과 같은 계산 (이미 읽은 내 참여 행의 joined_at, 수락 전이면 None)
        started_on = my_started_on(challenge.starts_on, membership.joined_at)

        return {
            "id": challenge.id,
            "title": challenge.title,
            # 끝난 챌린지 "다시 도전하기"가 같은 습관으로 만들기 화면을 열 때 씀 (#354 명세, 12/11)
            "challenge_template_id": challenge.challenge_template_id,
            "mode": mode,
            "times_per_week": challenge.times_per_week,
            "starts_on": challenge.starts_on.isoformat(),
            "ends_on": (challenge.ends_on.isoformat() if challenge.ends_on else None),
            "status": str(challenge.status),
            "participants": [
                {
                    "user_id": p.user_id,
                    "nickname": p.user.nickname,
                    "status": str(p.status),
                    "times_per_week": times_per_week_of(p, challenge),
                    "is_me": p.user_id == user.id,
                }
                for p in participants
            ],
            "my_checks": [check.checked_on.isoformat() for check in checks],
            "my_started_on": started_on.isoformat() if started_on else None,
            "ended_at": None,  # 8-8 end로 일찍 끝낸 시각만 → 8-8에서 저장하기 전까지 늘 null
        }

    async def list_challenges(
        self,
        user: User,
        challenge_status: ChallengeStatus | None = None,
        view: ChallengeView = ChallengeView.ACTIVE,
    ) -> dict:
        """8-9. 내가 참여하거나 초대받은 챌린지 목록. view로 진행 중 / 지난 챌린지를 나눔 (#354).

        status 쿼리는 지금처럼 그대로 걸고 view도 함께 검. 날짜 판단은 challenge_view 하나로 (DB status는 그대로)
        """

        repo = ChallengeRepository()
        today = datetime.now(KST).date()
        challenges = [
            challenge
            for challenge in await repo.list_for_user(user.id, challenge_status.value if challenge_status else None)
            if challenge_view(challenge.status, challenge.ends_on, today) == view
        ]
        if view == ChallengeView.PAST:
            # 실제로 끝난 날 늦은 순. 끝난 날을 모르면(ends_on 없는 ENDED, ended_at은 8-8 뒤) 맨 뒤.
            # 정렬은 안정 정렬이라 같은 날은 기존 순서(최근 만든 순) 그대로
            challenges.sort(key=lambda challenge: past_sort_key(challenge.ends_on, None))

        # 참여자·내 체크를 챌린지 묶음으로 한 번씩만 조회 (챌린지 수와 상관없이 쿼리 수 고정, #235)
        challenge_ids = [challenge.id for challenge in challenges]
        participants_by_challenge = await repo.list_participants_by_challenge(challenge_ids)
        checked_days_by_challenge = await repo.list_my_checked_days(challenge_ids, user.id)

        week_start = today - timedelta(days=today.weekday())
        items = []

        for challenge in challenges:
            participants = participants_by_challenge[challenge.id]
            me = next(p for p in participants if p.user_id == user.id)
            if view == ChallengeView.PAST and me.status != ParticipantStatus.JOINED:
                continue  # 지난 챌린지는 끝까지 함께한 것만 (수락 안 한 INVITED 빼기, LEFT는 저장소에서 이미 빠짐, #354)
            target = times_per_week_of(me, challenge)

            checked_dates = checked_days_by_challenge[challenge.id]

            this_week_checked, _ = week_progress(
                checked_dates=checked_dates,
                week_start=week_start,
                target=target,
            )
            started_on = my_started_on(challenge.starts_on, me.joined_at)
            if view == ChallengeView.PAST:
                # ended_at은 8-8 end 뒤에 생김 → 지금은 ends_on으로 끝난 날을 봄 (plan "8-8에 의존하는 것")
                total_weeks, achieved_weeks = past_week_counts(
                    checked_dates, started_on, actual_end_date(challenge.ends_on, None), target
                )
            else:
                total_weeks, achieved_weeks = active_week_counts(checked_dates, started_on, today, target)

            item: dict[str, Any] = {
                "id": challenge.id,
                "title": challenge.title,
                # 어느 기본 습관(8-1)으로 만들었는지. S-13이 진행 중인 습관을 "해 볼 수 있는 챌린지"에서 뺄 때 씀 (12/4)
                "challenge_template_id": challenge.challenge_template_id,
                "mode": challenge_mode(challenge, participants),
                "status": str(challenge.status),
                "my_status": str(me.status),
                "my_times_per_week": target,
                "this_week": {
                    "checked": this_week_checked,
                    "target": target,
                },
                "total_checked": len(checked_dates),
                "streak_weeks": streak_weeks(checked_dates, challenge.starts_on, week_start, target),
                "checked_today": today in checked_dates,
                "is_owner": challenge.created_by_id == user.id,
                "decision_required": False,
                # 8-9 #354 두 view 공통 : 기간과 달성 주가 같은 기준이 되게 화면은 my_started_on부터 보여 줌
                "starts_on": challenge.starts_on.isoformat(),
                "ends_on": challenge.ends_on.isoformat() if challenge.ends_on else None,
                "my_started_on": started_on.isoformat() if started_on else None,
                "total_weeks": total_weeks,
                "achieved_weeks": achieved_weeks,
            }
            if view == ChallengeView.PAST:
                # 지난 챌린지엔 이번 주가 없음. total_checked, streak_weeks는 그대로 (#354)
                item |= {
                    "ended_at": None,  # 8-8 end에서 ended_at을 저장한 뒤부터 채움 (지금은 늘 null)
                    "end_type": past_end_type(challenge.status),
                    "this_week": None,
                    "checked_today": False,
                }
            items.append(item)

        return {"items": items}

    async def check(
        self,
        user: User,
        challenge_id: int,
        checked_on: date | None = None,
    ) -> tuple[dict, bool]:
        """8-10. 완료 체크. 응답 데이터와 신규 생성 여부 반환."""

        today = datetime.now(KST).date()
        target_day = checked_on if checked_on is not None else today

        if target_day not in (today, today - timedelta(days=1)):
            raise HTTPException(
                status_code=400,
                detail="오늘 또는 어제 날짜만 체크할 수 있어요.",
            )

        result = await ChallengeRepository().get_for_user(challenge_id, user.id)

        if result is None:
            raise HTTPException(
                status_code=404,
                detail="챌린지를 찾을 수 없어요.",
            )

        challenge, membership = result

        if membership.status != ParticipantStatus.JOINED:
            raise HTTPException(
                status_code=400,
                detail="참여 중인 챌린지만 체크할 수 있어요.",
            )

        if challenge.status != ChallengeStatus.ACTIVE:
            raise HTTPException(
                status_code=400,
                detail="진행 중인 챌린지만 체크할 수 있어요.",
            )

        if target_day < challenge.starts_on or (challenge.ends_on is not None and target_day > challenge.ends_on):
            raise HTTPException(
                status_code=400,
                detail="챌린지 진행 기간이 아니에요.",
            )

        record, created = await ChallengeRepository().get_or_create_check(
            challenge_id=challenge_id,
            user_id=user.id,
            checked_on=target_day,
        )

        week_start = target_day - timedelta(days=target_day.weekday())
        count = await ChallengeRepository().count_checks_for_week(
            challenge_id=challenge_id,
            user_id=user.id,
            week_start=week_start,
        )

        return {
            "checked_on": record.checked_on.isoformat(),
            "this_week": {
                "checked": count,
                "target": (
                    membership.times_per_week if membership.times_per_week is not None else challenge.times_per_week
                ),
            },
        }, created

    async def uncheck(
        self,
        user: User,
        challenge_id: int,
        checked_on: date,
    ) -> None:
        """8-10. 오늘 또는 어제의 완료 체크 취소."""

        today = datetime.now(KST).date()

        if checked_on not in (today, today - timedelta(days=1)):
            raise HTTPException(
                status_code=400,
                detail="오늘 또는 어제 날짜만 취소할 수 있어요.",
            )

        result = await ChallengeRepository().get_for_user(challenge_id, user.id)

        if result is None:
            raise HTTPException(
                status_code=404,
                detail="챌린지를 찾을 수 없어요.",
            )

        challenge, membership = result

        if membership.status != ParticipantStatus.JOINED:
            raise HTTPException(
                status_code=400,
                detail="참여 중인 챌린지만 체크를 취소할 수 있어요.",
            )

        if challenge.status != ChallengeStatus.ACTIVE:
            raise HTTPException(
                status_code=400,
                detail="진행 중인 챌린지만 체크를 취소할 수 있어요.",
            )

        await ChallengeRepository().delete_check(
            challenge_id=challenge_id,
            user_id=user.id,
            checked_on=checked_on,
        )
