"""서비스 개선용 이용 기록 (api.md 2-10, 14-0). 선택 동의 USAGE_ANALYTICS를 켠 회원의 행동 횟수만 날짜별로 셈."""

from datetime import datetime, timedelta
from typing import Any, Final

from tortoise.transactions import in_transaction

from app.dtos.admin import MemberKind
from app.models.usage_counts import UsageStep
from app.models.user_consents import Agreement
from app.repositories.usage_count_repository import UsageCountRepository
from app.repositories.user_consent_repository import UserConsentRepository
from app.services.active_user import is_active_locked
from app.services.admin_members import members_of
from app.services.health_log_rules import KST

SUMMARY_DAYS: Final = 7  # 오늘 포함
KEEP_DAYS: Final = 90  # 약관의 보유 기간과 같음

# 앞에서 뒤로 가는 흐름. 화면(UsageCard)도 이 순서로 보여 줌
FLOWS: Final = (
    (
        UsageStep.CHALLENGE_TAB_OPENED,
        UsageStep.CHALLENGE_OPENED,
        UsageStep.CHALLENGE_HABIT_PICKED,
        UsageStep.CHALLENGE_CREATED,
    ),
    (UsageStep.CHAT_OPENED, UsageStep.CHAT_ASKED),
    (UsageStep.SURVEY_OPENED, UsageStep.SURVEY_COMPLETED),
)


class UsageService:
    def __init__(self) -> None:
        self._counts = UsageCountRepository()
        self._consents = UserConsentRepository()

    async def record(self, user_id: int, step: UsageStep) -> None:
        """동의를 켠 활성 회원만 1을 더함. 아니면 조용히 넘어감."""
        async with in_transaction() as conn:
            # 동의 끄기(2-6), 계정 삭제(14-6)와 같은 users 행을 잠가서, 지운 뒤에 기록이 다시 남지 않게
            if not await is_active_locked(user_id, conn):
                return
            if not await self._consents.is_agreed(user_id, Agreement.USAGE_ANALYTICS, conn):
                return
            await self._counts.add_one(user_id, step, datetime.now(KST).date(), conn)

    async def summary(self) -> dict[str, Any]:
        """14-0 이용 현황. 관리자와 팀 테스트 계정은 뺌 (회원 현황과 같은 대상)."""
        since = datetime.now(KST).date() - timedelta(days=SUMMARY_DAYS - 1)
        member_ids = [member.id for member in await members_of(MemberKind.MEMBER).only("id")]
        agreed_ids = await self._consents.agreed_user_ids(Agreement.USAGE_ANALYTICS)
        members: dict[UsageStep, set[int]] = {step: set() for step in UsageStep}
        uses = dict.fromkeys(UsageStep, 0)
        for step, user_id, use_count in await self._counts.list_since(since, member_ids):
            members[step].add(user_id)
            uses[step] += use_count
        for flow in FLOWS:
            # 뒤 단계를 한 사람은 앞 단계도 한 것으로 셈 (화면 기록이 빠지거나 7일 경계에 걸려도 비율이 100%를 넘지 않게)
            for before, after in reversed(list(zip(flow, flow[1:], strict=False))):
                members[before] |= members[after]
        return {
            "usage": {
                "since": since.isoformat(),
                "agreed_count": len(agreed_ids.intersection(member_ids)),
                "steps": {step: {"member_count": len(members[step]), "use_count": uses[step]} for step in UsageStep},
            }
        }


async def purge_old_usage(now: datetime) -> int:
    """90일 지난 기록을 지우고 지운 수를 돌려줌. 워커가 하루 1번 부름."""
    return await UsageCountRepository().delete_before(now.date() - timedelta(days=KEEP_DAYS))
