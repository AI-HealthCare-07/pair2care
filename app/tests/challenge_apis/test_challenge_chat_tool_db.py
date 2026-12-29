"""챌린지 Tool을 실제 DB로 돌림 (ai_worker/chatbot/tools/challenge_progress.py). 기존 7-3 조회를 그대로 쓰는지 확인.

참여 시각은 서비스처럼 KST aware 값으로 넣음 (DB는 Asia/Seoul 벽시계로 저장해서 UTC로 넣으면 9시간 밀림).
"""

from datetime import date, datetime

from tortoise.contrib.test import TestCase

from ai_worker.chatbot.tool_base import ToolContext, ToolResult
from ai_worker.chatbot.tools.challenge_progress import ChallengeProgressArgs, ChallengeProgressTool
from app.models.challenge_checks import ChallengeCheck
from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.challenges import Challenge, ChallengeStatus
from app.models.users import Gender, User
from app.services.challenge_chat_rules import NOT_COUNTED_JOINED_AFTER, NOT_COUNTED_JOINED_UNKNOWN
from app.services.dashboard import DashboardService
from app.services.health_log_rules import KST

TODAY = date(2026, 12, 9)  # 수요일, 이번 주 12/7~12/13, 지난주 11/30~12/6
THIS_MONDAY = date(2026, 12, 7)
OLD_JOIN = datetime(2026, 11, 20, 9, tzinfo=KST)


def ctx(user: User) -> ToolContext:
    return ToolContext(user_id=user.id, today=TODAY, now=datetime(2026, 12, 9, 12, tzinfo=KST))


class TestChallengeProgressToolDB(TestCase):
    async def make_user(self, email: str) -> User:
        return await User.create(
            email=email,
            hashed_password="not-a-real-hash",
            nickname="챌린지",
            gender=Gender.FEMALE,
            birthday=date(1990, 1, 1),
        )

    async def make_challenge(
        self,
        owner: User,
        target: int,
        *,
        starts_on: date = date(2026, 11, 20),
        status: ChallengeStatus = ChallengeStatus.ACTIVE,
    ) -> Challenge:
        return await Challenge.create(
            created_by=owner, title="10분 걷기", times_per_week=target, starts_on=starts_on, status=status
        )

    async def join(
        self,
        challenge: Challenge,
        user: User,
        *,
        joined_at: datetime | None = OLD_JOIN,
        status: ParticipantStatus = ParticipantStatus.JOINED,
        my_target: int | None = None,
    ) -> None:
        await ChallengeParticipant.create(
            challenge=challenge, user=user, status=status, joined_at=joined_at, times_per_week=my_target
        )

    async def check(self, challenge: Challenge, user: User, *days: tuple[int, int]) -> None:
        for month, day in days:
            await ChallengeCheck.create(challenge=challenge, user=user, checked_on=date(2026, month, day))

    async def run_tool(self, user: User, period: str = "this_week") -> ToolResult:
        return await ChallengeProgressTool().run(ctx(user), ChallengeProgressArgs.model_validate({"period": period}))

    async def test_counts_only_my_checks_and_target_in_shared_challenge(self) -> None:
        # CH-20: 같은 챌린지의 짝꿍 체크·짝꿍 개인 목표, 다른 사람 챌린지는 섞이지 않음
        me = await self.make_user("chat-me@example.com")
        partner = await self.make_user("chat-partner@example.com")
        stranger = await self.make_user("chat-stranger@example.com")
        shared = await self.make_challenge(me, 3)
        await self.join(shared, me, my_target=4)
        await self.join(shared, partner, my_target=6)
        await self.check(shared, me, (12, 7))
        await self.check(shared, partner, (12, 7), (12, 8))
        other = await self.make_challenge(stranger, 2)
        await self.join(other, stranger)
        await self.check(other, stranger, (12, 7), (12, 8))

        result = await self.run_tool(me)

        assert result.facts == {
            "period": "this_week",
            "checked_count": 1,
            "counted_checks": 1,
            "target_checks": 4,
            "achievement_percent": 25,
            "remaining_checks": 3,
            "result": "IN_PROGRESS",
            "has_multiple_challenges": False,
        }

    async def test_excludes_ended_completed_left_and_invited(self) -> None:
        # CH-15: 지금 ACTIVE이고 내가 JOINED인 챌린지만 (7-3과 같음)
        me = await self.make_user("chat-status@example.com")
        walk = await self.make_challenge(me, 3)
        await self.join(walk, me)
        await self.check(walk, me, (12, 8))
        for challenge_status, participant_status in (
            (ChallengeStatus.ENDED, ParticipantStatus.JOINED),
            (ChallengeStatus.COMPLETED, ParticipantStatus.JOINED),
            (ChallengeStatus.ACTIVE, ParticipantStatus.LEFT),
            (ChallengeStatus.ACTIVE, ParticipantStatus.INVITED),
        ):
            hidden = await self.make_challenge(me, 2, status=challenge_status)
            await self.join(hidden, me, status=participant_status)
            await self.check(hidden, me, (12, 7), (12, 8))

        result = await self.run_tool(me)

        assert (result.facts["checked_count"], result.facts["target_checks"]) == (1, 3)

    async def test_this_week_matches_dashboard_card(self) -> None:
        # 7-3 challenge와 같은 함수라 같은 값. 시작 전 챌린지(12/14)도 대시보드처럼 목표에 들어감 (12/10 임시 기준, CH-19)
        me = await self.make_user("chat-dashboard@example.com")
        walk = await self.make_challenge(me, 2)
        water = await self.make_challenge(me, 4)
        later = await self.make_challenge(me, 3, starts_on=date(2026, 12, 14))
        for challenge in (walk, water):
            await self.join(challenge, me)
        await self.join(later, me, joined_at=datetime(2026, 12, 9, 9, tzinfo=KST))
        await self.check(walk, me, (12, 7), (12, 8), (12, 9))
        await self.check(water, me, (12, 7), (12, 9))

        result = await self.run_tool(me)
        card = await DashboardService().week_challenge(me.id, THIS_MONDAY)

        assert card is not None
        assert (result.facts["counted_checks"], result.facts["target_checks"]) == (
            card["achieved_checks"],
            card["target_checks"],
        )
        assert result.facts["achievement_percent"] == round(card["achievement_rate"] * 100)
        assert (result.facts["checked_count"], result.facts["target_checks"], result.facts["remaining_checks"]) == (
            5,
            9,
            5,
        )

    async def test_future_start_only_counts_like_dashboard(self) -> None:
        # CH-19 (임시 기준): 12/14 시작 챌린지만 있으면 이번 주는 체크 0번 ok, 지난주는 참여가 이번 주라 대상 없음
        me = await self.make_user("chat-future@example.com")
        later = await self.make_challenge(me, 3, starts_on=date(2026, 12, 14))
        await self.join(later, me, joined_at=datetime(2026, 12, 9, 9, tzinfo=KST))

        this_week = await self.run_tool(me)
        last_week = await self.run_tool(me, "last_week")

        assert this_week.status == "ok"
        assert (this_week.facts["checked_count"], this_week.facts["target_checks"]) == (0, 3)
        assert this_week.facts["achievement_percent"] == 0
        assert (last_week.status, last_week.reason) == ("no_data", "NO_CHALLENGE_IN_PERIOD")

    async def test_last_week_joined_at_boundary_after_db_round_trip(self) -> None:
        # CH-09: 12/6 23:59:59 KST 참여는 지난주 대상, 12/7 00:00:00 KST 참여는 뺌 (DB에 넣었다 읽어도 같아야 함)
        me = await self.make_user("chat-boundary@example.com")
        before = await self.make_challenge(me, 3, starts_on=date(2026, 12, 6))
        at_monday = await self.make_challenge(me, 2, starts_on=THIS_MONDAY)
        await self.join(before, me, joined_at=datetime(2026, 12, 6, 23, 59, 59, tzinfo=KST))
        await self.join(at_monday, me, joined_at=datetime(2026, 12, 7, 0, 0, 0, tzinfo=KST))
        await self.check(before, me, (12, 6))
        await self.check(at_monday, me, (12, 7))

        result = await self.run_tool(me, "last_week")

        assert result.facts == {
            "period": "last_week",
            "target_basis": "CURRENT_TARGET",
            "checked_count": 1,
            "counted_checks": 1,
            "target_checks": 3,
            "achievement_percent": 33,
            "result": "NOT_MET_BY_CURRENT_TARGET",
            "has_multiple_challenges": False,
            "not_counted": [NOT_COUNTED_JOINED_AFTER],
        }

    async def test_last_week_null_joined_at_is_left_out_with_own_sentence(self) -> None:
        # CH-25, CH-26
        me = await self.make_user("chat-null-join@example.com")
        unknown = await self.make_challenge(me, 3)
        await self.join(unknown, me, joined_at=None)
        await self.check(unknown, me, (12, 2), (12, 3))

        only_unknown = await self.run_tool(me, "last_week")
        water = await self.make_challenge(me, 2)
        await self.join(water, me)
        await self.check(water, me, (12, 4))
        with_known = await self.run_tool(me, "last_week")

        assert (only_unknown.status, only_unknown.reason) == ("no_data", "NO_CHALLENGE_IN_PERIOD")
        assert (with_known.facts["checked_count"], with_known.facts["target_checks"]) == (1, 2)
        assert with_known.facts["achievement_percent"] == 50
        assert with_known.facts["not_counted"] == [NOT_COUNTED_JOINED_UNKNOWN]

    async def test_no_challenge_at_all(self) -> None:
        me = await self.make_user("chat-none@example.com")

        for period in ("this_week", "last_week"):
            result = await self.run_tool(me, period)
            assert (result.status, result.reason, result.facts) == ("no_data", "NO_CHALLENGE", {"period": period})
