"""물방울 보상 모델(challenge_checks.reward_mode, drop_rewards)이 ERD(docs/erd.dbml)와 같고 DB 제약이 실제로 동작하는지 확인.

api.md 8-14, erd.md "물방울 보상 결정". 테스트 전용 DB(pair2care_test)에서만 돔. 모든 데이터는 가상 값.
"""

from datetime import date, datetime
from typing import Any

from tortoise.contrib.test import TestCase
from tortoise.exceptions import IntegrityError
from tortoise.functions import Sum

from app.models.challenge_checks import ChallengeCheck, RewardMode
from app.models.challenges import Challenge
from app.models.drop_rewards import DropReward
from app.models.users import Gender, User
from app.services.health_log_rules import KST

REWARD_DATE = date(2026, 12, 21)
GRANTED_AT = datetime(2026, 12, 23, 0, 10, tzinfo=KST)


async def make_user(email: str) -> User:
    return await User.create(
        email=email,
        hashed_password="not-a-real-hash",
        nickname="물방울테스터",
        gender=Gender.FEMALE,
        birthday=date(1990, 1, 1),
    )


async def make_challenge(user: User, title: str = "가짜 걷기") -> Challenge:
    return await Challenge.create(created_by=user, title=title, times_per_week=3, starts_on=date(2026, 12, 14))


async def grant(user: User, challenge: Challenge | None, **overrides: Any) -> DropReward:
    values: dict[str, Any] = {
        "user": user,
        "challenge": challenge,
        "reward_date": REWARD_DATE,
        "reward_mode": RewardMode.SOLO,
        "amount": 1,
        "created_at": GRANTED_AT,
    }
    values.update(overrides)
    return await DropReward.create(**values)


async def balance_of(user: User) -> int:
    row = await DropReward.filter(user=user).annotate(total=Sum("amount")).first().values("total")
    return int(row["total"] or 0) if row else 0


class TestChallengeCheckRewardMode(TestCase):
    async def test_reward_mode_is_null_when_not_given(self) -> None:
        """배포 전 체크처럼 유형 없이 만든 행도 그대로 저장됨 (null = 소급 지급 안 함)."""
        user = await make_user("drop-null@example.com")
        challenge = await make_challenge(user)

        check = await ChallengeCheck.create(challenge=challenge, user=user, checked_on=REWARD_DATE)

        saved = await ChallengeCheck.get(id=check.id)
        self.assertIsNone(saved.reward_mode)

    async def test_reward_mode_is_saved(self) -> None:
        user = await make_user("drop-mode@example.com")
        challenge = await make_challenge(user)

        check = await ChallengeCheck.create(
            challenge=challenge, user=user, checked_on=REWARD_DATE, reward_mode=RewardMode.PAIR
        )

        saved = await ChallengeCheck.get(id=check.id)
        self.assertEqual(saved.reward_mode, RewardMode.PAIR)


class TestDropRewardConstraints(TestCase):
    async def test_same_user_challenge_date_is_rejected(self) -> None:
        """중복 지급은 DB 유니크 (user_id, challenge_id, reward_date)가 막음."""
        user = await make_user("drop-dup@example.com")
        challenge = await make_challenge(user)
        await grant(user, challenge)

        with self.assertRaises(IntegrityError):
            await grant(user, challenge, reward_mode=RewardMode.PAIR, amount=2)

    async def test_other_challenge_or_date_or_user_is_allowed(self) -> None:
        """같은 날 여러 챌린지는 각각, 다른 날·다른 사람은 따로 받음."""
        user = await make_user("drop-each@example.com")
        partner = await make_user("drop-each-partner@example.com")
        challenge = await make_challenge(user)
        other_challenge = await make_challenge(user, "가짜 물 마시기")
        await grant(user, challenge)

        await grant(user, other_challenge)
        await grant(user, challenge, reward_date=date(2026, 12, 22))
        await grant(partner, challenge)

        self.assertEqual(await DropReward.filter(user=user).count(), 3)
        self.assertEqual(await DropReward.filter(user=partner).count(), 1)


class TestDropRewardDeletePolicy(TestCase):
    async def test_challenge_delete_keeps_history_and_balance(self) -> None:
        """챌린지 행이 지워져도 지급 이력과 잔액은 남고 challenge_id만 null (ON DELETE SET NULL, 12/23 결정)."""
        user = await make_user("drop-keep@example.com")
        challenge = await make_challenge(user)
        kept = await make_challenge(user, "가짜 스트레칭")
        await ChallengeCheck.create(challenge=challenge, user=user, checked_on=REWARD_DATE, reward_mode=RewardMode.PAIR)
        deleted_reward = await grant(user, challenge, reward_mode=RewardMode.PAIR, amount=2)
        await grant(user, kept)
        self.assertEqual(await balance_of(user), 3)

        await challenge.delete()

        saved = await DropReward.get(id=deleted_reward.id)
        self.assertIsNone(saved.challenge_id)
        self.assertEqual((saved.reward_mode, saved.amount, saved.reward_date), (RewardMode.PAIR, 2, REWARD_DATE))
        self.assertEqual(await balance_of(user), 3)
        # 체크 행은 지금처럼 CASCADE로 같이 지워져 다시 줄 대상이 없음
        self.assertFalse(await ChallengeCheck.filter(user=user, checked_on=REWARD_DATE).exists())

    async def test_null_challenge_rows_do_not_block_each_other(self) -> None:
        """MySQL 유니크는 NULL끼리 겹친다고 보지 않음 → 지워진 챌린지 둘의 같은 날 이력이 함께 남음."""
        user = await make_user("drop-null-unique@example.com")
        first = await make_challenge(user)
        second = await make_challenge(user, "가짜 절주")
        await grant(user, first)
        await grant(user, second)

        await first.delete()
        await second.delete()

        self.assertEqual(await DropReward.filter(user=user, challenge_id=None).count(), 2)
        self.assertEqual(await balance_of(user), 2)

    async def test_user_delete_cascades_rewards(self) -> None:
        """user_id는 CASCADE 유지. 실제 계정 삭제(14-6)는 users 행을 남겨서 삭제 처리에서 따로 지움 (11번 항목)."""
        user = await make_user("drop-user-cascade@example.com")
        other = await make_user("drop-user-other@example.com")
        challenge = await make_challenge(other)
        await grant(user, challenge)
        await grant(other, challenge)

        await user.delete()

        self.assertEqual(await DropReward.filter(user_id=user.id).count(), 0)
        self.assertEqual(await DropReward.filter(user=other).count(), 1)
