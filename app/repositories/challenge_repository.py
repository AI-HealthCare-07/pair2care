"""챌린지 DB 조회 (docs/api.md 8-9)."""

from collections import defaultdict
from datetime import date, datetime, timedelta

from tortoise import BaseDBAsyncClient
from tortoise.transactions import in_transaction

from app.models.challenge_checks import ChallengeCheck
from app.models.challenge_participants import (
    ChallengeParticipant,
    ParticipantStatus,
)
from app.models.challenges import Challenge, ChallengeStatus

VISIBLE_STATUSES = (
    ParticipantStatus.INVITED,
    ParticipantStatus.JOINED,
)


class ChallengeRepository:
    async def list_for_user(
        self,
        user_id: int,
        status: str | None = None,
    ) -> list[Challenge]:
        """내가 초대받았거나 참여 중인 챌린지 조회."""
        memberships = await ChallengeParticipant.filter(
            user_id=user_id,
            status__in=VISIBLE_STATUSES,
        )

        challenge_ids = [item.challenge_id for item in memberships]
        if not challenge_ids:
            return []

        query = Challenge.filter(id__in=challenge_ids)

        if status is not None:
            query = query.filter(status=status)

        return await query.order_by("-created_at", "-id")

    async def get_for_user(
        self,
        challenge_id: int,
        user_id: int,
    ):
        """접근 권한이 있는 챌린지만 반환."""
        membership = await ChallengeParticipant.get_or_none(
            challenge_id=challenge_id,
            user_id=user_id,
            status__in=VISIBLE_STATUSES,
        )

        if membership is None:
            return None

        challenge = await Challenge.get_or_none(id=challenge_id)
        if challenge is None:
            return None

        return challenge, membership

    async def get_participants(self, challenge_id: int):
        return (
            await ChallengeParticipant.filter(
                challenge_id=challenge_id,
            )
            .prefetch_related("user")
            .order_by("id")
        )

    async def get_my_checks(
        self,
        challenge_id: int,
        user_id: int,
    ):
        return await ChallengeCheck.filter(
            challenge_id=challenge_id,
            user_id=user_id,
        ).order_by("checked_on")

    async def list_participants_by_challenge(self, challenge_ids: list[int]) -> dict[int, list[ChallengeParticipant]]:
        """8-9 목록용. 여러 챌린지의 참여자를 한 번에 (챌린지마다 따로 부르지 않게, #235). 닉네임은 안 씀."""
        grouped: dict[int, list[ChallengeParticipant]] = defaultdict(list)
        if not challenge_ids:
            return grouped
        for participant in await ChallengeParticipant.filter(challenge_id__in=challenge_ids).order_by("id"):
            grouped[participant.challenge_id].append(participant)
        return grouped

    async def list_my_checked_days(self, challenge_ids: list[int], user_id: int) -> dict[int, list[date]]:
        """8-9 목록용. 여러 챌린지의 내 체크 날짜를 한 번에 (날짜 오름차순, #235)."""
        grouped: dict[int, list[date]] = defaultdict(list)
        if not challenge_ids:
            return grouped
        rows = (
            await ChallengeCheck.filter(challenge_id__in=challenge_ids, user_id=user_id)
            .order_by("checked_on")
            .values_list("challenge_id", "checked_on")
        )
        for challenge_id, checked_on in rows:
            grouped[challenge_id].append(checked_on)
        return grouped

    async def create_solo(
        self,
        *,
        user_id: int,
        template_id: int | None,
        title: str,
        times_per_week: int,
        starts_on: date,
        ends_on: date | None,
        joined_at: datetime,
    ) -> Challenge:
        """챌린지와 참여자를 하나의 트랜잭션으로 생성한다."""

        async with in_transaction() as conn:
            challenge = await Challenge.create(
                created_by_id=user_id,
                challenge_template_id=template_id,
                pair_id=None,
                title=title,
                times_per_week=times_per_week,
                starts_on=starts_on,
                ends_on=ends_on,
                status=ChallengeStatus.ACTIVE,
                using_db=conn,
            )

            await ChallengeParticipant.create(
                challenge_id=challenge.id,
                user_id=user_id,
                status=ParticipantStatus.JOINED,
                joined_at=joined_at,
                using_db=conn,
            )

        return challenge

    async def get_or_create_check(
        self,
        challenge_id: int,
        user_id: int,
        checked_on: date,
        using_db: BaseDBAsyncClient | None = None,
    ) -> tuple[ChallengeCheck, bool]:
        """완료 체크를 생성하고, 이미 있으면 기존 기록을 반환한다 (챌린지 행을 잠근 트랜잭션 안에서 부름)."""
        return await ChallengeCheck.get_or_create(
            challenge_id=challenge_id,
            user_id=user_id,
            checked_on=checked_on,
            using_db=using_db,
        )

    async def count_checks_for_week(
        self,
        challenge_id: int,
        user_id: int,
        week_start: date,
        using_db: BaseDBAsyncClient | None = None,
    ) -> int:
        """해당 주의 완료 체크 횟수를 조회한다."""
        return (
            await ChallengeCheck.filter(
                challenge_id=challenge_id,
                user_id=user_id,
                checked_on__gte=week_start,
                checked_on__lt=week_start + timedelta(days=7),
            )
            .using_db(using_db)
            .count()
        )

    async def delete_check(
        self,
        challenge_id: int,
        user_id: int,
        checked_on: date,
        using_db: BaseDBAsyncClient | None = None,
    ) -> int:
        """특정 날짜의 완료 체크 기록을 삭제한다."""
        return (
            await ChallengeCheck.filter(
                challenge_id=challenge_id,
                user_id=user_id,
                checked_on=checked_on,
            )
            .using_db(using_db)
            .delete()
        )

    async def lock_challenge(self, challenge_id: int, using_db: BaseDBAsyncClient) -> Challenge | None:
        """챌린지 행 잠금 (SELECT … FOR UPDATE). 종료(8-8)·체크(8-10) 같은 챌린지 쓰기의 첫 문장 → 서로 한 줄로 섬.

        후속 join·leave·continue-solo도 이 잠금을 먼저 (잠금 순서 : challenges 행 → 참여·체크). 없으면 None
        """
        return await Challenge.filter(id=challenge_id).using_db(using_db).select_for_update().first()

    async def get_visible_membership(
        self, challenge_id: int, user_id: int, using_db: BaseDBAsyncClient
    ) -> ChallengeParticipant | None:
        """내 참여 행 (INVITED·JOINED만, LEFT면 None → 404). 챌린지 행을 잠근 뒤 같은 트랜잭션에서 읽음."""
        return (
            await ChallengeParticipant.filter(challenge_id=challenge_id, user_id=user_id, status__in=VISIBLE_STATUSES)
            .using_db(using_db)
            .first()
        )

    async def list_joined_user_ids(self, challenge_id: int, using_db: BaseDBAsyncClient) -> list[int]:
        """지금 JOINED인 참여자 user_id (8-8 end "JOINED가 나 혼자일 때만" 판단용)."""
        rows = (
            await ChallengeParticipant.filter(challenge_id=challenge_id, status=ParticipantStatus.JOINED)
            .using_db(using_db)
            .values_list("user_id")
        )
        return [row[0] for row in rows]

    async def end_challenge(self, challenge_id: int, ended_at: datetime, using_db: BaseDBAsyncClient) -> None:
        """8-8 end : ENDED와 끝낸 시각. ends_on·참여·체크는 그대로 (기록 보존). update()는 auto_now가 안 돌아 직접 넣음."""
        await (
            Challenge.filter(id=challenge_id)
            .using_db(using_db)
            .update(status=ChallengeStatus.ENDED, ended_at=ended_at, updated_at=ended_at)
        )

    async def list_active_joined(self, user_id: int) -> list[tuple[Challenge, ChallengeParticipant]]:
        """7-3 요약 카드: 내가 JOINED인 ACTIVE 챌린지와 내 참여 행 (개인 목표를 보려고 같이)."""
        memberships = await ChallengeParticipant.filter(user_id=user_id, status=ParticipantStatus.JOINED)
        by_challenge = {item.challenge_id: item for item in memberships}
        if not by_challenge:
            return []
        challenges = await Challenge.filter(id__in=list(by_challenge), status=ChallengeStatus.ACTIVE).order_by("id")
        return [(challenge, by_challenge[challenge.id]) for challenge in challenges]

    async def checked_dates_by_challenge(
        self, user_id: int, challenge_ids: list[int], week_start: date
    ) -> dict[int, list[date]]:
        """그 주(월~일) 내 체크 날짜를 챌린지별로 (7-3, 한 번에 조회)."""
        rows = await ChallengeCheck.filter(
            user_id=user_id,
            challenge_id__in=challenge_ids,
            checked_on__gte=week_start,
            checked_on__lt=week_start + timedelta(days=7),
        ).values_list("challenge_id", "checked_on")
        dates: dict[int, list[date]] = {}
        for challenge_id, checked_on in rows:
            dates.setdefault(challenge_id, []).append(checked_on)
        return dates

    async def list_joined_members(self, challenge_id: int) -> list[dict]:
        """8-11 JOINED 참여자의 user_id·닉네임·개인 목표·수락 시각 (닉네임까지 한 번에, 사람마다 따로 읽지 않음)."""
        return await (
            ChallengeParticipant.filter(challenge_id=challenge_id, status=ParticipantStatus.JOINED)
            .order_by("id")
            .values("user_id", "times_per_week", "joined_at", nickname="user__nickname")
        )

    async def checked_dates_by_user(self, challenge_id: int, week_start: date, week_end: date) -> dict[int, list[date]]:
        """8-11 그 주 [week_start, week_end) 이 챌린지의 체크를 사람별로 (한 번에 조회)."""
        rows = (
            await ChallengeCheck.filter(challenge_id=challenge_id, checked_on__gte=week_start, checked_on__lt=week_end)
            .order_by("checked_on")
            .values_list("user_id", "checked_on")
        )
        dates: dict[int, list[date]] = defaultdict(list)
        for user_id, checked_on in rows:
            dates[user_id].append(checked_on)
        return dates
