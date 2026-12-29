"""물방울 정산 테스트 공통 도우미. 모든 데이터는 가상 값, 테스트 전용 DB(pair2care_test)에서만 씀."""

from datetime import date, datetime

from tortoise.functions import Sum

from app.models.challenge_checks import ChallengeCheck, RewardMode
from app.models.challenges import Challenge
from app.models.drop_transactions import DropSource, DropTransaction
from app.models.users import Gender, User
from app.services.health_log_rules import KST

DAY = date(2026, 12, 21)
# DAY가 확정되는 첫 슬롯 (다다음 날 00:10 KST)
SETTLE_AT = datetime(2026, 12, 23, 0, 10, tzinfo=KST)


async def make_user(email: str, *, is_active: bool = True) -> User:
    return await User.create(
        email=email,
        hashed_password="not-a-real-hash",
        nickname="정산테스터",
        gender=Gender.FEMALE,
        birthday=date(1990, 1, 1),
        is_active=is_active,
    )


async def make_challenge(user: User, title: str = "가짜 걷기") -> Challenge:
    return await Challenge.create(created_by=user, title=title, times_per_week=3, starts_on=date(2026, 12, 1))


async def add_check(
    user: User, challenge: Challenge, checked_on: date = DAY, mode: RewardMode | None = RewardMode.SOLO
) -> ChallengeCheck:
    return await ChallengeCheck.create(challenge=challenge, user=user, checked_on=checked_on, reward_mode=mode)


async def challenge_rows(user: User) -> list[DropTransaction]:
    return await DropTransaction.filter(user_id=user.id, source=DropSource.CHALLENGE).order_by("id")


async def signup_rows(user: User) -> list[DropTransaction]:
    return await DropTransaction.filter(user_id=user.id, source=DropSource.SIGNUP)


async def challenge_total(user: User, reward_date: date) -> int:
    row = (
        await DropTransaction.filter(user_id=user.id, source=DropSource.CHALLENGE, reward_date=reward_date)
        .annotate(total=Sum("amount"))
        .first()
        .values("total")
    )
    return int(row["total"] or 0) if row else 0
