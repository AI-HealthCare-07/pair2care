"""물방울 자동 지급 (api.md 8-16, REQ-CHAL-005). AI 워커가 10분 슬롯마다 부름.

- 빠진 가입 보상 채우기 : 배포 중 옛 앱으로 가입한 활성 계정에 SIGNUP 10개 (같은 키 `signup`)
- 챌린지 보상 : 완료 날짜의 다다음 날 00:10(KST) 뒤 최종 체크마다 SOLO 1, PAIR·GROUP 2
같은 일을 여러 번 해도 결과가 같음 (원장 키 유니크). 사용자마다 짧은 트랜잭션에서 users 행을 공유 잠금으로 잡고
활성인지 다시 확인한 뒤 넣음 → 계정 삭제와 순서가 정해져 지운 계정에 행이 다시 생기지 않음.
"""

from collections import defaultdict
from datetime import date, datetime

from tortoise.transactions import in_transaction

from app.core.logger import default_logger as logger
from app.models.drop_transactions import DropSource
from app.repositories.drop_transaction_repository import DropTransactionRepository, UnsettledCheck
from app.services.drop_reward_rules import (
    DAILY_CHALLENGE_CAP,
    SIGNUP_BONUS,
    SIGNUP_KEY,
    allocate_day,
    challenge_key,
    final_reward_date,
    reward_amount,
)
from app.services.meal_feedback_rules import as_kst


def _stored_now(now: datetime) -> datetime:
    """원장 created_at으로 넣을 값 : KST 시각 (시간대 없이 저장하는 앱 방식과 같음, databases.py timezone)."""
    return as_kst(now).replace(tzinfo=None)


async def backfill_signup_bonus(now: datetime) -> int:
    """활성인데 가입 보상 행이 없는 계정에 10개. 새로 넣은 행 수."""
    repo = DropTransactionRepository()
    added = 0
    for user_id in await repo.list_missing_signup_user_ids(SIGNUP_KEY):
        try:
            async with in_transaction() as conn:
                if not await repo.lock_user_if_active(user_id, conn):
                    continue
                if await repo.insert_ignore(
                    conn,
                    user_id=user_id,
                    source=DropSource.SIGNUP,
                    amount=SIGNUP_BONUS,
                    idempotency_key=SIGNUP_KEY,
                    created_at=_stored_now(now),
                ):
                    added += 1
        except Exception:  # 한 사람이 실패해도(교착 등) 나머지는 채움, 다음 슬롯에 다시
            logger.exception("가입 보상 채우기 실패 user_id=%s", user_id)
    return added


async def settle_challenge_rewards(now: datetime) -> int:
    """확정된 체크의 챌린지 보상을 사용자마다 넣음. 새로 넣은 행 수 (0개 행 포함)."""
    repo = DropTransactionRepository()
    final_date = final_reward_date(now)
    added = 0
    for user_id in await repo.list_unsettled_user_ids(final_date):
        try:
            added += await _settle_user(repo, user_id, final_date, now)
        except Exception:  # 교착·FK 오류 등은 그 사용자만 롤백, 다음 슬롯에 다시
            logger.exception("챌린지 보상 정산 실패 user_id=%s", user_id)
    return added


async def _settle_user(repo: DropTransactionRepository, user_id: int, final_date: date, now: datetime) -> int:
    async with in_transaction() as conn:
        # 공유 잠금을 먼저 잡고 활성 확인 → 그 뒤 읽기는 삭제가 끝난(또는 시작 전) 상태만 봄
        if not await repo.lock_user_if_active(user_id, conn):
            return 0
        checks = await repo.list_unsettled_checks(user_id, final_date, conn)
        if not checks:
            return 0
        granted = await repo.challenge_granted_by_date(user_id, final_date, conn)
        by_day: dict[date, list[UnsettledCheck]] = defaultdict(list)
        for check in checks:  # 체크 id 순서를 날짜 안에서도 유지
            by_day[check.checked_on].append(check)
        added = 0
        for day, day_checks in by_day.items():
            # 하루 한도 : 그날 이미 받은 합을 뺀 남은 만큼 체크 id 순으로, 다 차면 0개 행 (정할 것 38번 ④)
            amounts = allocate_day(
                DAILY_CHALLENGE_CAP - granted.get(day, 0), [reward_amount(c.reward_mode) for c in day_checks]
            )
            for check, amount in zip(day_checks, amounts, strict=True):
                if await repo.insert_ignore(
                    conn,
                    user_id=user_id,
                    source=DropSource.CHALLENGE,
                    amount=amount,
                    idempotency_key=challenge_key(check.challenge_id, check.checked_on),
                    created_at=_stored_now(now),
                    challenge_id=check.challenge_id,
                    reward_date=check.checked_on,
                    reward_mode=check.reward_mode,
                ):
                    added += 1
        return added
