"""정한 시각 챌린지 리마인더 (api.md 12-3, 정할 것 28번 12/18 : AI 워커 안 주기 작업).

워커 main 루프가 슬롯(10분)이 바뀔 때마다 부름. 워커가 여러 개여도 Redis 키로 한 번만 보냄
- 슬롯 키 `reminder:slot:{YYYYmmddHHMM}` : 먼저 잡은 워커만 이 슬롯을 처리
- 사용자 키 `reminder:sent:{user_id}:{YYYY-mm-dd}` : 같은 날 두 번 안 감 (시각을 바꿔도)
워커가 꺼져 있던 슬롯은 건너뜀. 슬롯 안에서 켜지면(19:05) 그 슬롯(19:00)은 보냄, 그 앞 슬롯은 안 보냄.
"""

from datetime import datetime

from redis.asyncio import Redis
from tortoise import Tortoise

from ai_worker.core import default_logger as logger
from app.core.db.databases import TORTOISE_ORM
from app.models.push_subscriptions import PushSubscription
from app.services.challenge_reminders import (
    REMINDER_BODY,
    REMINDER_TITLE,
    REMINDER_URL,
    due_user_ids,
    has_unchecked_today,
    slot_of,
)
from app.services.push import send_push

SLOT_KEY_TTL_SEC = 3600
SENT_KEY_TTL_SEC = 2 * 24 * 3600


async def _init_db() -> None:
    if PushSubscription._meta.default_connection is None:
        await Tortoise.init(config=TORTOISE_ORM)


async def send_due_reminders(redis: Redis, now: datetime) -> int:
    """이번 슬롯에 보낼 사람에게 보냄. 보낸 사람 수 (다른 워커가 이미 잡았으면 0)."""
    slot = slot_of(now)
    if not await redis.set(f"reminder:slot:{slot:%Y%m%d%H%M}", "1", nx=True, ex=SLOT_KEY_TTL_SEC):
        return 0
    await _init_db()
    sent = 0
    for user_id in await due_user_ids(slot.time()):
        sent_key = f"reminder:sent:{user_id}:{slot:%Y-%m-%d}"
        try:
            if not await has_unchecked_today(user_id, slot.date()):
                continue
            if not await redis.set(sent_key, "1", nx=True, ex=SENT_KEY_TTL_SEC):
                continue
            if await send_push(user_id, REMINDER_TITLE, REMINDER_BODY, REMINDER_URL):
                sent += 1
            else:
                await redis.delete(sent_key)  # 한 기기도 못 받았으면 오늘 다른 시각으로 바꿨을 때 다시 보낼 수 있게
        except Exception:  # 한 사람이 실패해도 나머지는 보냄
            logger.exception("챌린지 리마인더 실패 user_id=%s", user_id)
    return sent


async def run_if_new_slot(redis: Redis, now: datetime, last_slot: datetime | None) -> datetime:
    """워커 main 루프용 : 슬롯이 바뀌었을 때만 보냄. 실패해도 작업 처리는 계속. 이번 슬롯을 돌려줌."""
    slot = slot_of(now)
    if slot == last_slot:
        return slot
    try:
        logger.info("챌린지 리마인더 보냄: %d명", await send_due_reminders(redis, now))
    except Exception:
        logger.exception("챌린지 리마인더 실패")
    return slot
