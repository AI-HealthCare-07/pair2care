"""챌린지 DB 조회 (docs/api.md 8-9)."""

from collections import defaultdict
from datetime import date, datetime, timedelta

from tortoise import BaseDBAsyncClient
from tortoise.expressions import Q
from tortoise.transactions import in_transaction

from app.models.challenge_checks import ChallengeCheck, RewardMode
from app.models.challenge_participants import (
    ChallengeParticipant,
    ParticipantStatus,
)
from app.models.challenges import Challenge, ChallengeStatus
from app.models.pairs import Pair, PairStatus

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

        query = Challenge.filter(id__in=challenge_ids).select_related("challenge_template")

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

        challenge = await self.get_challenge(challenge_id)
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
        """8-9 목록용. 여러 챌린지의 참여자와 닉네임을 한 번에 (챌린지마다 따로 부르지 않게, #235)."""
        grouped: dict[int, list[ChallengeParticipant]] = defaultdict(list)
        if not challenge_ids:
            return grouped
        rows = await ChallengeParticipant.filter(challenge_id__in=challenge_ids).select_related("user").order_by("id")
        for participant in rows:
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
        reward_mode: RewardMode | None = None,
    ) -> tuple[ChallengeCheck, bool]:
        """완료 체크를 생성하고, 이미 있으면 기존 기록을 반환한다 (챌린지 행을 잠근 트랜잭션 안에서 부름).

        reward_mode는 새로 만들 때만 들어감 (defaults). 이미 있는 행은 처음 기록한 유형 그대로 (api.md 8-10·8-16)
        """
        return await ChallengeCheck.get_or_create(
            defaults={"reward_mode": reward_mode},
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

    async def list_open_targets(self, user_id: int, today: date) -> dict[int, int]:
        """오늘 기간 안의 진행 중 챌린지(JOINED)와 주간 목표 횟수 {challenge_id: target} (리마인더용)."""
        rows = await ChallengeParticipant.filter(
            Q(challenge__ends_on__isnull=True) | Q(challenge__ends_on__gte=today),
            user_id=user_id,
            status=ParticipantStatus.JOINED,
            challenge__status=ChallengeStatus.ACTIVE,
            challenge__starts_on__lte=today,
        ).values_list("challenge_id", "times_per_week", "challenge__times_per_week")
        return {cid: (mine if mine is not None else base) for cid, mine, base in rows}

    async def list_checked_since(self, user_id: int, challenge_ids: list[int], since: date) -> list[tuple[int, date]]:
        """since 이후 체크 (challenge_id, checked_on). 오늘 체크와 이번 주 횟수를 같이 보려고."""
        rows = await ChallengeCheck.filter(
            user_id=user_id, challenge_id__in=challenge_ids, checked_on__gte=since
        ).values_list("challenge_id", "checked_on")
        return [(cid, day) for cid, day in rows]

    async def get_challenge(self, challenge_id: int) -> Challenge | None:
        return await Challenge.filter(id=challenge_id).select_related("challenge_template").first()

    async def lock_challenge(self, challenge_id: int, using_db: BaseDBAsyncClient) -> Challenge | None:
        """챌린지 행 잠금 (SELECT … FOR UPDATE). 종료(8-8)·체크(8-10) 같은 챌린지 쓰기의 첫 문장 → 서로 한 줄로 섬.

        join·decline·continue-solo도 이 잠금을 먼저 (잠금 순서 : challenges 행 → 참여·체크). 없으면 None.
        8-6 끊기만 짝꿍 행을 먼저 잠근 뒤 이 행을 잠금 (pairs → challenges, 거꾸로 잡는 흐름 없음)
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

    async def list_joined_user_ids(self, challenge_id: int, using_db: BaseDBAsyncClient | None = None) -> list[int]:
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

    async def lock_accepted_pairs(self, pair_keys: list[str], using_db: BaseDBAsyncClient) -> dict[str, int]:
        """8-7 초대 대상과의 ACCEPTED 짝꿍 행 잠금 → {pair_key: pairs.id}. 없는 키는 빠짐 (짝꿍 아님).

        id 순으로 잠가서 8-6 끊기(같은 pairs 행 잠금)와 한 줄로 섬 → 만드는 도중 끊긴 짝꿍을 초대하지 않음
        """
        pairs = (
            await Pair.filter(pair_key__in=pair_keys, status=PairStatus.ACCEPTED)
            .using_db(using_db)
            .select_for_update()
            .order_by("id")
        )
        return {pair.pair_key: pair.id for pair in pairs if pair.pair_key is not None}

    async def create_shared(
        self,
        *,
        user_id: int,
        template_id: int | None,
        title: str,
        times_per_week: int,
        starts_on: date,
        ends_on: date | None,
        joined_at: datetime,
        pair_id: int | None,
        invite_user_ids: list[int],
        using_db: BaseDBAsyncClient,
    ) -> Challenge:
        """8-7 PAIR·GROUP : 챌린지 + 호스트 JOINED + 초대 대상 INVITED (짝꿍 행을 잠근 트랜잭션 안에서 부름)."""
        challenge = await Challenge.create(
            created_by_id=user_id,
            challenge_template_id=template_id,
            pair_id=pair_id,
            title=title,
            times_per_week=times_per_week,
            starts_on=starts_on,
            ends_on=ends_on,
            status=ChallengeStatus.ACTIVE,
            using_db=using_db,
        )
        await ChallengeParticipant.create(
            challenge_id=challenge.id,
            user_id=user_id,
            status=ParticipantStatus.JOINED,
            joined_at=joined_at,
            using_db=using_db,
        )
        await ChallengeParticipant.bulk_create(
            [
                ChallengeParticipant(challenge_id=challenge.id, user_id=invited_id, status=ParticipantStatus.INVITED)
                for invited_id in invite_user_ids
            ],
            using_db=using_db,
        )
        return challenge

    async def join_challenge(
        self, participant_id: int, times_per_week: int | None, joined_at: datetime, using_db: BaseDBAsyncClient
    ) -> None:
        """8-8 join : INVITED → JOINED, 수락 시각, 개인 목표(null이면 챌린지 기본값). update()는 auto_now가 안 돌아 직접 넣음."""
        await (
            ChallengeParticipant.filter(id=participant_id)
            .using_db(using_db)
            .update(
                status=ParticipantStatus.JOINED,
                joined_at=joined_at,
                times_per_week=times_per_week,
                updated_at=joined_at,
            )
        )

    async def decline_invite(self, participant_id: int, declined_at: datetime, using_db: BaseDBAsyncClient) -> None:
        """8-8 decline : INVITED → LEFT (행은 남김)."""
        await (
            ChallengeParticipant.filter(id=participant_id)
            .using_db(using_db)
            .update(status=ParticipantStatus.LEFT, updated_at=declined_at)
        )

    async def get_pair_statuses(
        self, pair_ids: list[int], using_db: BaseDBAsyncClient | None = None
    ) -> dict[int, PairStatus]:
        """짝꿍 관계 상태를 한 번에 (8-9 decision_required, 8-8 join·체크). 잠그지 않는 일반 조회.

        챌린지 쪽 흐름은 짝꿍 행을 잠그지 않음 → 잠금 순서가 늘 pairs → challenges 한 방향 (8-6 끊기만 둘 다 잠금)
        """
        if not pair_ids:
            return {}
        rows = await Pair.filter(id__in=pair_ids).using_db(using_db).values_list("id", "status")
        return {pair_id: PairStatus(pair_status) for pair_id, pair_status in rows}

    async def list_participant_statuses(
        self, challenge_id: int, using_db: BaseDBAsyncClient
    ) -> dict[int, ParticipantStatus]:
        """{user_id: 참여 상태}. 챌린지 행을 잠근 뒤 같은 트랜잭션에서 읽음 (decision_required 판단)."""
        rows = (
            await ChallengeParticipant.filter(challenge_id=challenge_id)
            .using_db(using_db)
            .values_list("user_id", "status")
        )
        return {user_id: ParticipantStatus(participant_status) for user_id, participant_status in rows}

    async def lock_running_pair_challenges(
        self, pair_id: int, today: date, using_db: BaseDBAsyncClient
    ) -> list[Challenge]:
        """8-6 끊기 : 이 짝꿍 관계로 묶인 진행 중(ACTIVE, 종료일 안 지남) 1:1 챌린지 행을 id 순으로 잠금 → 잠근 행.

        짝꿍 행을 잠근 뒤 부름 (잠금 순서 pairs → challenges → 참여 행). id 순이라 여러 챌린지를 잠가도 순서가 같음.
        잠금을 기다리는 동안 자정을 넘을 수 있어서, 부르는 쪽이 잠금 뒤 날짜로 status·ends_on을 다시 봄
        """
        challenges = (
            await Challenge.filter(pair_id=pair_id, status=ChallengeStatus.ACTIVE)
            .filter(Q(ends_on__isnull=True) | Q(ends_on__gte=today))
            .using_db(using_db)
            .select_for_update()
            .order_by("id")
        )
        return list(challenges)

    async def lock_participants(self, challenge_id: int, using_db: BaseDBAsyncClient) -> list[ChallengeParticipant]:
        """참여 행을 잠그고 최신 값으로 읽음 (FOR UPDATE는 트랜잭션 시작 때 본 옛 값이 아니라 커밋된 최신 행을 봄)."""
        return (
            await ChallengeParticipant.filter(challenge_id=challenge_id)
            .using_db(using_db)
            .select_for_update()
            .order_by("id")
        )

    async def mark_left(self, participant_id: int, left_at: datetime, using_db: BaseDBAsyncClient) -> None:
        """8-6 끊기로 빠짐, 8-8 continue-solo로 남은 초대를 닫음 : → LEFT. 참여 행·체크는 지우지 않음 (기록 보존)."""
        await (
            ChallengeParticipant.filter(id=participant_id)
            .using_db(using_db)
            .update(status=ParticipantStatus.LEFT, updated_at=left_at)
        )

    async def continue_solo(
        self, challenge_id: int, owner_id: int, title: str, updated_at: datetime, using_db: BaseDBAsyncClient
    ) -> None:
        """8-8 continue-solo : pair_id를 비워 혼자 챌린지로, 고른 사람이 호스트 (12/15 결정 ④). 참여·체크는 그대로.

        title은 고른 사람에게 보이던 제목 (호스트가 바뀌어도 앞 호스트가 쓴 물의 양이 드러나지 않게)
        """
        await (
            Challenge.filter(id=challenge_id)
            .using_db(using_db)
            .update(pair_id=None, created_by_id=owner_id, title=title, updated_at=updated_at)
        )

    async def load_template(self, challenge: Challenge, using_db: BaseDBAsyncClient) -> None:
        """잠근 챌린지에 템플릿을 채움. 호스트를 바꾸기 전에 title_for로 새 호스트에게 보이던 제목을 구할 때 씀."""
        await challenge.fetch_related("challenge_template", using_db=using_db)

    async def transfer_owner(
        self, challenge_id: int, owner_id: int, title: str, updated_at: datetime, using_db: BaseDBAsyncClient
    ) -> None:
        """8-8 1:N 호스트 넘기기 : created_by(현재 호스트)와 제목만 바꿈. 챌린지 행을 잠근 트랜잭션에서 부름.

        title은 새 호스트에게 보이던 제목 (continue_solo와 같은 이유)
        """
        await (
            Challenge.filter(id=challenge_id)
            .using_db(using_db)
            .update(created_by_id=owner_id, title=title, updated_at=updated_at)
        )

    async def lock_running_shared_group_challenges(
        self, user_id: int, other_user_id: int, today: date, using_db: BaseDBAsyncClient
    ) -> list[Challenge]:
        """8-6 끊기 1:N 연동 : 두 사람 모두 참여 행이 남아 있는(INVITED·JOINED) 진행 중 1:N 챌린지 행을 id 순으로 잠금.

        짝꿍 행과 1:1 챌린지 행을 잠근 뒤 부름 (잠금 순서 pairs → challenges → 참여 행). 후보는 잠금 없이 고르고,
        부르는 쪽이 잠근 뒤 참여 행을 FOR UPDATE로 다시 읽고 잠금 뒤 날짜로 진행 중인지 다시 봄
        """
        visible = (ParticipantStatus.INVITED, ParticipantStatus.JOINED)
        mine = set(
            await ChallengeParticipant.filter(user_id=user_id, status__in=visible)
            .using_db(using_db)
            .values_list("challenge_id", flat=True)
        )
        theirs = set(
            await ChallengeParticipant.filter(user_id=other_user_id, status__in=visible)
            .using_db(using_db)
            .values_list("challenge_id", flat=True)
        )
        shared_ids = mine & theirs
        if not shared_ids:
            return []
        challenges = (
            await Challenge.filter(id__in=list(shared_ids), pair_id__isnull=True, status=ChallengeStatus.ACTIVE)
            .filter(Q(ends_on__isnull=True) | Q(ends_on__gte=today))
            .using_db(using_db)
            .select_for_update()
            .order_by("id")
        )
        return list(challenges)

    async def has_accepted_pair(self, pair_key: str, using_db: BaseDBAsyncClient) -> bool:
        """8-8 1:N join : 두 사람 사이에 ACCEPTED 짝꿍 관계가 있는지. 잠그지 않는 일반 조회 (get_pair_statuses와 같은 이유)."""
        return await Pair.filter(pair_key=pair_key, status=PairStatus.ACCEPTED).using_db(using_db).exists()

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

    async def list_running_by_pairs(self, pair_ids: list[int], today: date) -> list[Challenge]:
        """8-5c 이 짝꿍 관계들의 진행 중(ACTIVE, 종료일 안 지남) 1:1 챌린지. 최근에 만든 것 먼저."""
        return await (
            Challenge.filter(pair_id__in=pair_ids, status=ChallengeStatus.ACTIVE)
            .filter(Q(ends_on__isnull=True) | Q(ends_on__gte=today))
            .select_related("challenge_template")  # 제목에 물의 양을 뺄지 볼 때 씀 (title_for)
            .order_by("-created_at", "-id")
        )

    async def checked_dates_by_member(
        self, challenge_ids: list[int], week_start: date, week_end: date
    ) -> dict[tuple[int, int], list[date]]:
        """8-5c 그 주 [week_start, week_end) 체크를 {(challenge_id, user_id): 날짜들}로 (한 번에 조회)."""
        rows = await ChallengeCheck.filter(
            challenge_id__in=challenge_ids, checked_on__gte=week_start, checked_on__lt=week_end
        ).values_list("challenge_id", "user_id", "checked_on")
        dates: dict[tuple[int, int], list[date]] = defaultdict(list)
        for challenge_id, user_id, checked_on in rows:
            dates[(challenge_id, user_id)].append(checked_on)
        return dates
