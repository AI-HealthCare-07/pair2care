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
from app.models.pairs import PairStatus
from app.models.users import User
from app.repositories.challenge_repository import ChallengeRepository
from app.repositories.challenge_template_repository import ChallengeTemplateRepository
from app.services.active_user import lock_active_user
from app.services.challenge_progress import MemberWeek, is_week_start, team_progress, week_progress
from app.services.challenge_rules import (
    ALREADY_JOINED_DETAIL,
    DECIDE_FIRST_DETAIL,
    NOT_PAIR_DETAIL,
    active_week_counts,
    actual_end_date,
    challenge_view,
    continue_solo_rejection,
    decision_required,
    default_next_host,
    end_rejection,
    invite_rejection,
    is_next_host_candidate,
    join_rejection,
    kst_iso,
    leave_rejection,
    my_started_on,
    next_host_candidates,
    past_end_type,
    past_sort_key,
    past_week_counts,
)
from app.services.challenge_title_rules import is_harmful_goal, title_for
from app.services.crisis_notice import crisis_notice_for
from app.services.drop_reward_rules import reward_mode_of
from app.services.pairs import make_pair_key

KST = ZoneInfo("Asia/Seoul")
# 함께하는 챌린지 제목은 짝꿍에게 보여서 위기 표현이면 만들지 않음 (REQ-NFR-015, 12/4 지연 결정: 거절처럼 안 들리게)
CRISIS_TITLE_SHARED_DETAIL = (
    "함께하는 챌린지 이름은 짝꿍에게 보여서 이 표현은 쓸 수 없어요. 혼자 하기로 만들거나 이름을 바꿔 주세요."
)


HARMFUL_GOAL_DETAIL = "건강에 해로울 수 있는 목표라 만들 수 없어요. 식사량이나 약은 의사와 상의해 주세요."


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


def is_deciding(
    challenge: Challenge,
    user_id: int,
    statuses: dict[int, ParticipantStatus],
    pair_statuses: dict[int, PairStatus],
    today: date,
) -> bool:
    """이 챌린지에서 내가 "종료 / 혼자 계속"을 골라야 하는지 (decision_required에 읽은 값을 넘김, 8-8)."""
    return decision_required(
        pair_id=challenge.pair_id,
        pair_status=pair_statuses.get(challenge.pair_id) if challenge.pair_id is not None else None,
        my_status=statuses[user_id],
        other_statuses=[participant_status for uid, participant_status in statuses.items() if uid != user_id],
        challenge_status=challenge.status,
        ends_on=challenge.ends_on,
        today=today,
    )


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


def check_title(data: ChallengeCreateRequest) -> dict[str, str] | None:
    """8-7 직접 쓴 제목 검사. 위기 표현이면 SOLO는 안내를 돌려주고(만들기는 계속) 함께하는 챌린지는 422, 해로운 목표는 400.

    REQ-NFR-015: 함께하는 챌린지는 짝꿍에게 보여서 만들지 않음 (템플릿 제목은 우리가 쓴 글이라 검사하지 않음).
    SOLO 제한보다 먼저 봐서 PAIR·GROUP에도 안내가 나가게. 위기 표현이 있으면 109 안내가 해로운 목표보다 우선.
    """
    crisis_notice = crisis_notice_for(data.title)
    if crisis_notice is not None:
        logger.info("위기 표현 안내 1건 (챌린지 제목)")  # 내용은 남기지 않음
        if data.mode != "SOLO":
            raise AppError(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,  # 보낸 제목만 봐도 아는 거절 (api.md 1장 12/10)
                detail=CRISIS_TITLE_SHARED_DETAIL,
                code=ErrorCode.CRISIS_TITLE_SHARED,
                extra={"crisis_notice": crisis_notice},
            )
        return crisis_notice
    # 12/16 직접 만들기 : 굶기, 약 끊기 같은 목표는 만들지 않음 (api.md 8-7)
    if is_harmful_goal(data.title):
        logger.info("해로운 목표 1건 (챌린지 제목)")  # 내용은 남기지 않음
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=HARMFUL_GOAL_DETAIL)
    return None


class ChallengeService:
    async def create(self, user: User, data: ChallengeCreateRequest) -> dict:
        """8-7. SOLO 챌린지 생성."""
        crisis_notice = check_title(data)

        # 8-7 초대 인원(SOLO 0, PAIR 1, GROUP 1~3)·중복·본인은 보낸 값만 봐도 알아서 422.
        # 짝꿍인지는 DB를 봐야 해서 저장 트랜잭션에서 잠그고 확인 (409)
        invite_detail = invite_rejection(data.mode, data.invite_user_ids, user.id)
        if invite_detail is not None:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=invite_detail)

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

        if data.mode != "SOLO":
            challenge_id = await self._create_shared(
                user, data, template_id=template.id if template else None, title=title, starts_on=starts_on
            )
            # 응답 = 8-9 상세 + crisis_notice (함께하는 챌린지는 위기 표현이면 위에서 이미 막아서 늘 null)
            return {**await self.get_detail(user, challenge_id), "crisis_notice": None}

        # 챌린지와 참여자를 Repository에서 함께 생성
        async with in_transaction() as conn:
            await lock_active_user(user.id, conn)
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
        pair_statuses = await repo.get_pair_statuses([challenge.pair_id] if challenge.pair_id is not None else [])
        deciding = is_deciding(
            challenge, user.id, {p.user_id: p.status for p in participants}, pair_statuses, datetime.now(KST).date()
        )

        return {
            "id": challenge.id,
            "title": title_for(challenge, user.id),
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
            "is_owner": challenge.created_by_id == user.id,  # 목록과 같은 값
            # 8-8 1:1에서 짝꿍이 빠져 "종료 / 혼자 계속"을 골라야 함 (목록과 같은 값, 명세 "목록·상세 응답에")
            "decision_required": deciding,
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
        pair_statuses = await repo.get_pair_statuses(
            [challenge.pair_id for challenge in challenges if challenge.pair_id is not None]
        )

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
                "title": title_for(challenge, user.id),
                # 어느 기본 습관(8-1)으로 만들었는지. S-13이 진행 중인 습관을 "해 볼 수 있는 챌린지"에서 뺄 때 씀 (12/4)
                "challenge_template_id": challenge.challenge_template_id,
                "mode": challenge_mode(challenge, participants),
                # 카드에 누구와 하는지 보여 줌 (12/30). 나를 뺀 참여 중, 초대 중인 사람만 (나간 사람은 뺌)
                "partners": [
                    {"nickname": p.user.nickname, "status": str(p.status)}
                    for p in participants
                    if p.user_id != user.id and p.status in (ParticipantStatus.INVITED, ParticipantStatus.JOINED)
                ],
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
                "decision_required": is_deciding(
                    challenge, user.id, {p.user_id: p.status for p in participants}, pair_statuses, today
                ),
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

    @staticmethod
    async def _is_deciding_locked(
        repo: ChallengeRepository, challenge: Challenge, user_id: int, today: date, conn: BaseDBAsyncClient
    ) -> bool:
        """챌린지 행을 잠근 트랜잭션 안에서 decision_required. 1:1(pair_id 있음)이 아니면 조회 없이 False.

        짝꿍 행은 잠그지 않고 읽기만 (잠금 순서는 8-6 끊기의 pairs → challenges 한 방향).
        끊기가 커밋된 뒤 이 잠금을 얻었으면 ENDED·LEFT를 보고, 끊기보다 먼저 잠금을 얻었으면 끊기 전 상태로 처리됨
        """
        if challenge.pair_id is None:
            return False
        statuses = await repo.list_participant_statuses(challenge.id, conn)
        pair_statuses = await repo.get_pair_statuses([challenge.pair_id], conn)
        return is_deciding(challenge, user_id, statuses, pair_statuses, today)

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
                # 1:1에서 짝꿍이 빠져 남은 사람이 "종료"를 고르면 호스트가 아니어도 허용 (8-8)
                is_deciding=await self._is_deciding_locked(repo, challenge, user.id, now.date(), conn),
            )
            if rejection is not None:
                status_code, detail = rejection
                raise HTTPException(status_code=status_code, detail=detail)
            await repo.end_challenge(challenge_id, now, conn)
        return await self.get_detail(user, challenge_id)

    @staticmethod
    async def _create_shared(
        user: User, data: ChallengeCreateRequest, *, template_id: int | None, title: str, starts_on: date
    ) -> int:
        """8-7 PAIR·GROUP 저장 (한 트랜잭션) : 초대 대상과의 ACCEPTED 짝꿍 행 잠금 → 하나라도 없으면 409 →
        챌린지(PAIR면 pair_id) + 호스트 JOINED + 초대 대상 INVITED. 초대 알림은 라우터가 응답 뒤에 보냄 (challenge_notifications.py, 1:1만)
        """
        repo = ChallengeRepository()
        pair_keys = [make_pair_key(user.id, invited_id) for invited_id in data.invite_user_ids]
        async with in_transaction() as conn:
            pair_ids = await repo.lock_accepted_pairs(pair_keys, conn)
            if len(pair_ids) != len(pair_keys):
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=NOT_PAIR_DETAIL)
            # 잠금을 얻은 뒤의 시각 (잠금을 기다리는 동안 흐른 시간까지)
            now = datetime.now(KST)
            challenge = await repo.create_shared(
                user_id=user.id,
                template_id=template_id,
                title=title,
                times_per_week=data.times_per_week,
                starts_on=starts_on,
                ends_on=data.ends_on,
                joined_at=now,
                pair_id=pair_ids[pair_keys[0]] if data.mode == "PAIR" else None,
                invite_user_ids=data.invite_user_ids,
                using_db=conn,
            )
        return challenge.id

    async def _lock_invitation(
        self, repo: ChallengeRepository, challenge_id: int, user_id: int, conn: BaseDBAsyncClient
    ) -> tuple[Challenge, ChallengeParticipant]:
        """8-8 join·decline 첫 단계 : end·체크와 같은 챌린지 행 잠금 → 내 행. 초대받지 않았거나 LEFT면 404, 이미 JOINED면 409."""
        challenge, membership = await self._lock_with_membership(repo, challenge_id, user_id, conn)
        if membership.status == ParticipantStatus.JOINED:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=ALREADY_JOINED_DETAIL)
        return challenge, membership

    async def join(self, user: User, challenge_id: int, times_per_week: int | None) -> dict:
        """8-8 join : INVITED → JOINED, joined_at = 지금(잠금 뒤), 개인 목표(없으면 챌린지 기본값). 200 상세(8-9).

        챌린지 행을 먼저 잠가서 end와 한 줄로 섬 : end가 먼저면 ENDED를 보고 409, join이 먼저면 end가 JOINED 2명을 보고 409
        """
        repo = ChallengeRepository()
        async with in_transaction() as conn:
            challenge, membership = await self._lock_invitation(repo, challenge_id, user.id, conn)
            now = datetime.now(KST)
            # 짝꿍 관계를 다시 봄 (짝꿍 행은 잠그지 않고 읽기만). 1:1은 그 챌린지의 짝꿍 관계,
            # 1:N은 처음 초대한 사람이 아니라 현재 호스트(created_by)와의 ACCEPTED 관계 (8-8, 12/24 팀장 확정)
            if challenge.pair_id is not None:
                pair_statuses = await repo.get_pair_statuses([challenge.pair_id], conn)
                is_pair_ended = pair_statuses.get(challenge.pair_id) != PairStatus.ACCEPTED
            else:
                is_pair_ended = challenge.created_by_id != user.id and not await repo.has_accepted_pair(
                    make_pair_key(user.id, challenge.created_by_id), conn
                )
            rejection = join_rejection(
                participant_status=membership.status,
                challenge_status=challenge.status,
                ends_on=challenge.ends_on,
                today=now.date(),
                is_pair_ended=is_pair_ended,
            )
            if rejection is not None:
                status_code, detail = rejection
                raise HTTPException(status_code=status_code, detail=detail)
            await repo.join_challenge(membership.id, times_per_week, now, conn)
        return await self.get_detail(user, challenge_id)

    async def decline(self, user: User, challenge_id: int) -> None:
        """8-8 decline : INVITED → LEFT. 끝난 챌린지의 초대도 거절할 수 있음 (참여가 아니라 정리라서)."""
        repo = ChallengeRepository()
        async with in_transaction() as conn:
            _, membership = await self._lock_invitation(repo, challenge_id, user.id, conn)
            await repo.decline_invite(membership.id, datetime.now(KST), conn)

    async def leave(self, user: User, challenge_id: int, new_owner_user_id: int | None) -> None:
        """8-8 leave : JOINED → LEFT (체크 기록은 남김). 1:N 호스트면 새 호스트에게 넘김, 1:1이면 남은 사람이 고름.

        잠금 순서는 다른 챌린지 쓰기와 같이 챌린지 행 → 참여 행 FOR UPDATE (그사이 커밋된 나가기·수락·호스트 넘기기를
        다시 읽고 판단). new_owner_user_id는 1:N 호스트만 씀 (1:1·호스트가 아닌 사람은 무시). 거절이면 DB는 그대로
        """
        repo = ChallengeRepository()
        async with in_transaction() as conn:
            challenge, _ = await self._lock_with_membership(repo, challenge_id, user.id, conn)
            now = datetime.now(KST)  # 잠금을 얻은 뒤의 시각 (끝난 챌린지 판단과 LEFT 시각)
            participants = await repo.lock_participants(challenge_id, conn)
            mine = next(p for p in participants if p.user_id == user.id)
            candidates = next_host_candidates(participants, user.id)
            hands_over = challenge.pair_id is None and challenge.created_by_id == user.id
            rejection = leave_rejection(
                my_status=mine.status,
                challenge_status=challenge.status,
                ends_on=challenge.ends_on,
                today=now.date(),
                has_candidates=bool(candidates),
                is_new_owner_invalid=hands_over
                and new_owner_user_id is not None
                and not is_next_host_candidate(new_owner_user_id, candidates),
            )
            if rejection is not None:
                status_code, detail = rejection
                raise HTTPException(status_code=status_code, detail=detail)
            await repo.mark_left(mine.id, now, conn)
            if hands_over:
                heir_id = new_owner_user_id if new_owner_user_id is not None else default_next_host(candidates)
                if heir_id is not None:  # 후보가 있어야 여기까지 옴
                    await repo.load_template(challenge, conn)
                    await repo.transfer_owner(challenge_id, heir_id, title_for(challenge, heir_id), now, conn)

    async def continue_solo(self, user: User, challenge_id: int) -> dict:
        """8-8 continue-solo : 1:1에서 짝꿍이 빠진 뒤 남은 사람이 "혼자 계속"을 고름 → pair_id = null (SOLO로 보임).

        고른 사람이 호스트가 아니면 호스트를 넘김 (12/15 결정 ④, 혼자 남은 챌린지를 나중에 끝낼 수 있게).
        아직 수락하지 않은 초대(INVITED)는 같은 트랜잭션에서 LEFT로 닫음 : pair_id가 비면 join이 짝꿍 관계를 다시
        보지 않아서 뒤늦게 수락할 수 있었고, 응답 mode도 SOLO가 아니라 GROUP이 됐음 (#434 CodeRabbit).
        참여 행·체크·나간 사람 기록은 그대로. 잠금 순서는 챌린지 행 → 참여 행 (end·체크·join과 같음). 200 상세(8-9)
        """
        repo = ChallengeRepository()
        async with in_transaction() as conn:
            challenge, _ = await self._lock_with_membership(repo, challenge_id, user.id, conn)
            now = datetime.now(KST)
            rejection = continue_solo_rejection(
                challenge_status=challenge.status,
                ends_on=challenge.ends_on,
                today=now.date(),
                is_deciding=await self._is_deciding_locked(repo, challenge, user.id, now.date(), conn),
            )
            if rejection is not None:
                status_code, detail = rejection
                raise HTTPException(status_code=status_code, detail=detail)
            for participant in await repo.lock_participants(challenge_id, conn):
                if participant.status == ParticipantStatus.INVITED:
                    await repo.mark_left(participant.id, now, conn)
            await repo.load_template(challenge, conn)
            await repo.continue_solo(challenge_id, user.id, title_for(challenge, user.id), now, conn)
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

            # 8-8 1:1에서 짝꿍이 빠졌으면 "종료 / 혼자 계속"을 고르기 전엔 새 체크를 막음 (자동으로 계속되지 않게).
            # 체크 취소는 막지 않음 (12/15 결정 ⑥)
            if await self._is_deciding_locked(repo, challenge, user.id, today, conn):
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=DECIDE_FIRST_DETAIL)

            if target_day < challenge.starts_on or (challenge.ends_on is not None and target_day > challenge.ends_on):
                raise HTTPException(
                    status_code=400,
                    detail="챌린지 진행 기간이 아니에요.",
                )

            # 물방울 보상 유형 (8-16) : 같은 잠금 안에서 나 말고 JOINED 수를 셈 (나는 위에서 JOINED 확인)
            joined_user_ids = await repo.list_joined_user_ids(challenge_id, using_db=conn)
            reward_mode = reward_mode_of(pair_id=challenge.pair_id, other_joined_count=len(joined_user_ids) - 1)
            record, created = await repo.get_or_create_check(
                challenge_id=challenge_id,
                user_id=user.id,
                checked_on=target_day,
                using_db=conn,
                reward_mode=reward_mode,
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
