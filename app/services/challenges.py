"""챌린지 서비스 (docs/api.md 8-7)."""

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from fastapi.exceptions import RequestValidationError
from tortoise import BaseDBAsyncClient
from tortoise.transactions import in_transaction

from app.core import default_logger as logger
from app.core.exceptions import AppError, ErrorCode
from app.dtos.challenges import ChallengeCreateRequest, ChallengeView
from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.challenges import Challenge, ChallengeStatus
from app.models.users import User
from app.repositories.challenge_repository import ChallengeRepository
from app.repositories.challenge_template_repository import ChallengeTemplateRepository
from app.services.challenge_progress import MemberWeek, is_week_start, team_progress, week_progress
from app.services.challenge_rules import (
    active_week_counts,
    actual_end_date,
    challenge_view,
    end_rejection,
    kst_iso,
    my_started_on,
    past_end_type,
    past_sort_key,
    past_week_counts,
)
from app.services.crisis_notice import crisis_notice_for

KST = ZoneInfo("Asia/Seoul")
# 함께하는 챌린지 제목은 짝꿍에게 보여서 위기 표현이면 만들지 않음 (REQ-NFR-015, 12/4 지연 결정: 거절처럼 안 들리게)
CRISIS_TITLE_SHARED_DETAIL = (
    "함께하는 챌린지 이름은 짝꿍에게 보여서 이 표현은 쓸 수 없어요. 혼자 하기로 만들거나 이름을 바꿔 주세요."
)


def week_range_end(week_start: date) -> date:
    """8-11 week_start 검사 → 다음 주 월요일. 월요일이 아니거나 다음 주를 만들 수 없는 끝 날짜(9999-12-27)는
    날짜 형식 오류와 같은 FastAPI 기본 422 (값만 봐도 틀린 요청이라 권한 404보다 먼저)."""
    try:
        if not is_week_start(week_start):
            raise ValueError("월요일이 아님")
        return week_start + timedelta(days=7)
    except (ValueError, OverflowError) as error:
        raise RequestValidationError(
            [
                {
                    "type": "value_error",
                    "loc": ("query", "week_start"),
                    "msg": "주의 시작인 월요일 날짜를 보내 주세요.",
                    "input": week_start.isoformat(),
                }
            ]
        ) from error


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

    async def team_progress(self, user: User, challenge_id: int, week_start: date) -> dict:
        """8-11 함께 채운 칸. **내가 JOINED일 때만** (12/16 팀장 확정). 수락 전 INVITED·LEFT·남의 챌린지는 같은 404.

        상세(8-9)는 INVITED도 볼 수 있어서 공통 get_for_user는 그대로 두고 여기서만 JOINED를 다시 봄.
        칸에는 JOINED만 (INVITED·LEFT는 빼고, 나간 사람의 체크 행은 지우지 않음). 쿼리 수는 참여자 수와 상관없이 고정
        """
        week_end = week_range_end(week_start)
        repo = ChallengeRepository()
        result = await repo.get_for_user(challenge_id, user.id)
        if result is None or result[1].status != ParticipantStatus.JOINED:
            raise HTTPException(status_code=404, detail="챌린지를 찾을 수 없어요.")
        challenge, _ = result
        joined = await repo.list_joined_members(challenge_id)
        dates = await repo.checked_dates_by_user(challenge_id, week_start, week_end)
        members = [
            MemberWeek(
                user_id=row["user_id"],
                nickname=row["nickname"],
                target=row["times_per_week"] if row["times_per_week"] is not None else challenge.times_per_week,
                joined_at=row["joined_at"],
                checked_dates=dates.get(row["user_id"], []),
            )
            for row in joined
        ]
        return team_progress(week_start, user.id, members)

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
            "ended_at": kst_iso(challenge.ended_at),  # 8-8 end로 일찍 끝낸 시각만 (기간 만료는 null)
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
            # 실제로 끝난 날(8-8 ended_at 날짜, 없으면 ends_on) 늦은 순. 둘 다 없는 ENDED는 맨 뒤.
            # 정렬은 안정 정렬이라 같은 날은 기존 순서(최근 만든 순) 그대로
            challenges.sort(key=lambda challenge: past_sort_key(challenge.ends_on, challenge.ended_at))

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
                # 끝난 주까지 (끝난 날 = ended_at 날짜, ended_at 없는 ENDED·기간 만료는 ends_on)
                total_weeks, achieved_weeks = past_week_counts(
                    checked_dates, started_on, actual_end_date(challenge.ends_on, challenge.ended_at), target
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
                    "ended_at": kst_iso(challenge.ended_at),  # 8-8 end로 일찍 끝낸 시각만 (기간 만료는 null)
                    "end_type": past_end_type(challenge.status),
                    "this_week": None,
                    "checked_today": False,
                }
            items.append(item)

        return {"items": items}

    @staticmethod
    async def _lock_with_membership(
        repo: ChallengeRepository, challenge_id: int, user_id: int, conn: BaseDBAsyncClient
    ) -> tuple[Challenge, ChallengeParticipant]:
        """챌린지 쓰기(8-8 end, 8-10 체크·취소)의 첫 단계 : 챌린지 행 잠금 → 내 참여 행(INVITED·JOINED). 없으면 404.

        잠금 순서는 늘 challenges 행 먼저 (후속 join·leave·continue-solo도 같게)
        """
        challenge = await repo.lock_challenge(challenge_id, conn)
        membership = None if challenge is None else await repo.get_visible_membership(challenge_id, user_id, conn)
        if challenge is None or membership is None:
            raise HTTPException(status_code=404, detail="챌린지를 찾을 수 없어요.")
        return challenge, membership

    async def end(self, user: User, challenge_id: int) -> dict:
        """8-8 end (SOLO 먼저, 정할 것 35) : ACTIVE → ENDED, ended_at = 지금. ends_on·체크 기록은 그대로.

        챌린지 행을 잠근 뒤 상태·참여자를 다시 읽고 판단 → 동시에 두 번 눌러도 하나만 성공, 체크와도 한 줄로 섬.
        성공하면 상세(8-9)와 같은 본문 (구현 제안)
        """
        repo = ChallengeRepository()
        async with in_transaction() as conn:
            challenge, _ = await self._lock_with_membership(repo, challenge_id, user.id, conn)
            # 지금 시각은 잠금을 얻은 뒤에 : 잠금을 기다리는 동안 시간이 흐르거나 자정을 넘을 수 있음
            # (종료 가능 날짜 판정과 ended_at이 실제로 끝낸 시각 기준이 되게)
            now = datetime.now(KST)
            rejection = end_rejection(
                challenge_status=challenge.status,
                ends_on=challenge.ends_on,
                created_by_id=challenge.created_by_id,
                user_id=user.id,
                joined_user_ids=await repo.list_joined_user_ids(challenge_id, conn),
                today=now.date(),
            )
            if rejection is not None:
                status_code, detail = rejection
                raise HTTPException(status_code=status_code, detail=detail)
            await repo.end_challenge(challenge_id, now, conn)
        return await self.get_detail(user, challenge_id)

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

        repo = ChallengeRepository()
        # 챌린지 행을 잠근 트랜잭션 안에서 검사·저장 → 8-8 end와 한 줄로 섬 (종료 뒤엔 ACTIVE 아님으로 거절)
        async with in_transaction() as conn:
            challenge, membership = await self._lock_with_membership(repo, challenge_id, user.id, conn)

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

            record, created = await repo.get_or_create_check(
                challenge_id=challenge_id,
                user_id=user.id,
                checked_on=target_day,
                using_db=conn,
            )

            week_start = target_day - timedelta(days=target_day.weekday())
            count = await repo.count_checks_for_week(
                challenge_id=challenge_id,
                user_id=user.id,
                week_start=week_start,
                using_db=conn,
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

        repo = ChallengeRepository()
        # 체크와 같은 챌린지 행 잠금 (8-8 end와 한 줄로 섬)
        async with in_transaction() as conn:
            challenge, membership = await self._lock_with_membership(repo, challenge_id, user.id, conn)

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

            await repo.delete_check(
                challenge_id=challenge_id,
                user_id=user.id,
                checked_on=checked_on,
                using_db=conn,
            )
