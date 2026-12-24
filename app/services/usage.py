"""서비스 개선용 이용 기록 (api.md 2-10, 14-0, 14-15). 선택 동의 USAGE_ANALYTICS를 켠 회원의 행동 횟수만 날짜별로 셈."""

from collections.abc import Iterable
from datetime import date, datetime, timedelta
from typing import Any, Final

from tortoise.transactions import in_transaction

from app.dtos.admin import MemberKind
from app.dtos.usage import UsagePeriod
from app.models.usage_counts import UsageStep
from app.models.user_consents import Agreement
from app.repositories.usage_count_repository import UsageCountRepository
from app.repositories.user_consent_repository import UserConsentRepository
from app.services.active_user import is_active_locked
from app.services.admin_members import members_of
from app.services.health_log_rules import KST

KEEP_DAYS: Final = 90  # 약관의 보유 기간과 같음

UsageRow = tuple[UsageStep, int, date, int]  # 단계, 회원, 한국 날짜, 횟수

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
        """14-0 이용 현황 카드. 최근 7일."""
        totals, _ = await self._period(UsagePeriod.WEEK)
        return {"usage": totals}

    async def detail(self, days: UsagePeriod) -> dict[str, Any]:
        """14-15 기간 전체와 날짜별 숫자. 기록이 없는 날도 0으로 채워서 오래된 날부터 줌."""
        totals, rows = await self._period(days)
        by_day: dict[date, list[UsageRow]] = {}
        for row in rows:
            by_day.setdefault(row[2], []).append(row)
        since = date.fromisoformat(totals["since"])
        dates = [since + timedelta(days=n) for n in range(days)]
        return {
            **totals,
            "daily": [{"date": day.isoformat(), "steps": count_steps(by_day.get(day, []))} for day in dates],
        }

    async def _period(self, days: int) -> tuple[dict[str, Any], list[UsageRow]]:
        """오늘을 포함한 기간의 합계와 행. 관리자와 팀 테스트 계정은 뺌 (회원 현황과 같은 대상)."""
        since = datetime.now(KST).date() - timedelta(days=days - 1)
        member_ids = [member.id for member in await members_of(MemberKind.MEMBER).only("id")]
        agreed_ids = await self._consents.agreed_user_ids(Agreement.USAGE_ANALYTICS)
        rows = await self._counts.list_since(since, member_ids)
        totals = {
            "since": since.isoformat(),
            "agreed_count": len(agreed_ids.intersection(member_ids)),
            "steps": count_steps(rows),
        }
        return totals, rows


def count_steps(rows: Iterable[UsageRow]) -> dict[UsageStep, dict[str, int]]:
    """단계마다 한 사람을 한 번만 센 인원과 횟수 합. 0이어도 모든 단계를 줌."""
    members: dict[UsageStep, set[int]] = {step: set() for step in UsageStep}
    uses = dict.fromkeys(UsageStep, 0)
    for step, user_id, _, use_count in rows:
        members[step].add(user_id)
        uses[step] += use_count
    for flow in FLOWS:
        # 뒤 단계를 한 사람은 앞 단계도 한 것으로 셈 (화면 기록이 빠지거나 기간 경계에 걸려도 비율이 100%를 넘지 않게)
        for before, after in reversed(list(zip(flow, flow[1:], strict=False))):
            members[before] |= members[after]
    return {step: {"member_count": len(members[step]), "use_count": uses[step]} for step in UsageStep}


async def purge_old_usage(now: datetime) -> int:
    """90일 지난 기록을 지우고 지운 수를 돌려줌. 워커가 하루 1번 부름."""
    return await UsageCountRepository().delete_before(now.date() - timedelta(days=KEEP_DAYS))
