"""물방울 자동 지급 (api.md 8-15, REQ-CHAL-005). AI 워커가 10분 슬롯마다 부름.

- 빠진 가입 보상 채우기 : 배포 중 옛 앱으로 가입한 활성 계정에 SIGNUP 10개 (같은 키 `signup`)
같은 일을 여러 번 해도 결과가 같음 (원장 키 유니크). 사용자마다 짧은 트랜잭션에서 users 행을 공유 잠금으로 잡고
활성인지 다시 확인한 뒤 넣음 → 계정 삭제와 순서가 정해져 지운 계정에 행이 다시 생기지 않음.
"""

from datetime import datetime

from tortoise.transactions import in_transaction

from app.core.logger import default_logger as logger
from app.models.drop_transactions import DropSource
from app.repositories.drop_transaction_repository import DropTransactionRepository
from app.services.drop_reward_rules import SIGNUP_BONUS, SIGNUP_KEY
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
