"""웹 푸시 보내기 (api.md 12장 공통 원칙, 12-5). 알림 제목과 본문은 로그에 남기지 않음 (NFR-006).

notifications 표(12-1 알림 목록)는 아직 없어서 푸시만 보냄. 방해 금지 시간이면 그냥 건너뜀.
"""

import asyncio
import json
from datetime import datetime, time, timedelta

from pywebpush import WebPushException, webpush  # type: ignore[import-untyped]  # 타입 정보 없음

from app.core import config
from app.core.logger import default_logger as logger
from app.models.push_subscriptions import PushSubscription
from app.models.users import User
from shared.tasks import KST

GONE_STATUSES = (404, 410)  # 푸시 서비스가 "이 구독은 없어졌다"고 하는 코드 → 행 삭제
PUSH_TTL_SEC = 24 * 3600  # 기기가 꺼져 있으면 하루까지 기다렸다 전달


def is_quiet(now: time, quiet_start: time | None, quiet_end: time | None) -> bool:
    """방해 금지 시간인지. 시작이 끝보다 늦으면 다음 날까지 (22:00~07:00). 둘 중 하나라도 없으면 안 씀."""
    if quiet_start is None or quiet_end is None or quiet_start == quiet_end:
        return False
    if quiet_start < quiet_end:
        return quiet_start <= now < quiet_end
    return now >= quiet_start or now < quiet_end


def as_time(value: time | timedelta | None) -> time | None:
    """MySQL TIME 컬럼은 드라이버(asyncmy)가 timedelta로 돌려줌 → time으로 맞춤."""
    if isinstance(value, timedelta):
        return (datetime.min + value).time()
    return value


def _send_one(subscription: PushSubscription, payload: str) -> int | None:
    """한 기기로 보냄 (pywebpush는 동기라 스레드에서 부름). 성공이면 None, 실패면 푸시 서비스 상태 코드."""
    try:
        webpush(
            subscription_info={
                "endpoint": subscription.endpoint,
                "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth},
            },
            data=payload,
            vapid_private_key=config.VAPID_PRIVATE_KEY.get_secret_value(),
            vapid_claims={"sub": config.VAPID_SUBJECT},
            ttl=PUSH_TTL_SEC,
            timeout=10,
        )
    except WebPushException as err:
        return err.response.status_code if err.response is not None else 0
    return None


async def send_push(user_id: int, title: str, body: str | None, url: str) -> int:
    """그 사용자의 모든 기기로 보냄. 보낸 기기 수를 돌려줌. 실패해도 예외를 올리지 않음 (부른 쪽 응답은 이미 끝남)."""
    if not config.VAPID_PUBLIC_KEY or not config.VAPID_PRIVATE_KEY.get_secret_value():
        return 0
    user = await User.get_or_none(id=user_id)
    if user is None or not user.is_active:
        return 0
    if is_quiet(datetime.now(KST).time(), as_time(user.quiet_start), as_time(user.quiet_end)):
        return 0
    subscriptions = await PushSubscription.filter(user_id=user_id)
    payload = json.dumps({"title": title, "body": body, "url": url}, ensure_ascii=False)
    sent = 0
    for subscription in subscriptions:
        try:
            failed_status = await asyncio.to_thread(_send_one, subscription, payload)
        except Exception:  # 네트워크 오류 등. 다음 기기는 계속 보냄
            logger.exception("push send error user_id=%s subscription_id=%s", user_id, subscription.id)
            continue
        if failed_status is None:
            sent += 1
            await PushSubscription.filter(id=subscription.id).update(last_used_at=datetime.now(KST))
        elif failed_status in GONE_STATUSES:
            await PushSubscription.filter(id=subscription.id).delete()
        else:
            logger.warning("push rejected user_id=%s status=%s", user_id, failed_status)
    return sent
