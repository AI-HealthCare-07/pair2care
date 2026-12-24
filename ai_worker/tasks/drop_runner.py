"""물방울 자동 정산 (api.md 8-16, REQ-CHAL-005). 워커 main 루프가 10분 슬롯이 바뀔 때마다 부름.

순서 : 빠진 가입 보상 채우기 → 챌린지 보상 정산. 둘 다 "아직 없는 행만 넣음"이라 여러 번 돌아도 결과가 같음
- 워커가 켜진 첫 바퀴에 바로 돌아, 멈춰 있던 동안 확정된 날짜를 모두 채움 (Redis 슬롯 키 없음, 리마인더와 다름)
- 실패하면 로그만 남기고 다음 슬롯(10분 뒤)에 다시. 한 사용자 실패는 정산 함수 안에서 그 사용자만 롤백
- 워커가 여러 개여도 원장 키 유니크로 한 번만 들어감
"""

from datetime import datetime

from tortoise import Tortoise

from ai_worker.core import default_logger as logger
from app.core.db.databases import TORTOISE_ORM
from app.models.drop_transactions import DropTransaction
from app.services.challenge_reminders import slot_of
from app.services.drop_settlement import backfill_signup_bonus, settle_challenge_rewards


async def _init_db() -> None:
    if DropTransaction._meta.default_connection is None:
        await Tortoise.init(config=TORTOISE_ORM)


async def run_drop_settlement(now: datetime) -> None:
    """한 슬롯 분량. 가입 보상 채우기가 실패해도 챌린지 정산은 함."""
    await _init_db()
    try:
        logger.info("빠진 가입 보상 채움: %d명", await backfill_signup_bonus(now))
    except Exception:
        logger.exception("빠진 가입 보상 채우기 실패")
    try:
        logger.info("챌린지 물방울 정산: %d행", await settle_challenge_rewards(now))
    except Exception:
        logger.exception("챌린지 물방울 정산 실패")


async def run_if_new_slot(now: datetime, last_slot: datetime | None) -> datetime:
    """워커 main 루프용 : 슬롯이 바뀌었을 때만(켜진 직후 포함) 정산. 실패해도 작업 처리는 계속. 이번 슬롯을 돌려줌."""
    slot = slot_of(now)
    if slot == last_slot:
        return slot
    try:
        await run_drop_settlement(now)
    except Exception:  # DB 연결 실패 등. 다음 슬롯에 다시
        logger.exception("물방울 정산 실패")
    return slot
