"""웹 푸시 보내기 (api.md 12장 공통 원칙, 12-5). 알림 제목과 본문은 로그에 남기지 않음 (NFR-006).

notifications 표(12-1 알림 목록)는 아직 없어서 푸시만 보냄. 방해 금지 시간이면 그냥 건너뜀.
"""

import asyncio
import json
from datetime import datetime, time, timedelta

import requests
from pywebpush import WebPushException, webpush  # type: ignore[import-untyped]  # 타입 정보 없음

from app.core import config
from app.core.logger import default_logger as logger
from app.dtos.push_subscriptions import is_push_endpoint
from app.models.push_subscriptions import PushSubscription
from app.repositories.push_subscription_repository import PushSubscriptionRepository
from app.repositories.user_repository import UserRepository
from shared.tasks import KST

GONE_STATUSES = (404, 410)  # 푸시 서비스가 "이 구독은 없어졌다"고 하는 코드 → 행 삭제
PUSH_TTL_SEC = 24 * 3600  # 기기가 꺼져 있으면 하루까지 기다렸다 전달


def _no_redirect_session() -> requests.Session:
    """푸시 서비스가 다른 곳으로 돌려보내도 따라가지 않음 (리디렉션이면 예외 → 그 기기는 실패로 셈)."""
    session = requests.Session()
    session.max_redirects = 0
    return session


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
    if not is_push_endpoint(subscription.endpoint):  # 이 검사 전에 저장된 행도 막고 지움
        return 410
    try:
        with _no_redirect_session() as session:  # 보낼 때마다 닫음 (#531 현지 리뷰)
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
                requests_session=session,
            )
    except WebPushException as err:
        return err.response.status_code if err.response is not None else 0
    return None


async def send_push(user_id: int, title: str, body: str | None, url: str) -> int:
    """그 사용자의 모든 기기로 보냄. 보낸 기기 수를 돌려줌. 실패해도 예외를 올리지 않음 (부른 쪽 응답은 이미 끝남).
    DB 오류도 여기서 기록만 하고 넘어감 : 리마인더는 다음 사용자, 체크 알림은 짝꿍 알림을 계속 보내야 해서 (#531 코드래빗)"""
    if not config.VAPID_PUBLIC_KEY or not config.VAPID_PRIVATE_KEY.get_secret_value():
        return 0
    repository = PushSubscriptionRepository()
    try:
        user = await UserRepository().get_user(user_id)
        if user is None or not user.is_active:
            return 0
        if is_quiet(datetime.now(KST).time(), as_time(user.quiet_start), as_time(user.quiet_end)):
            return 0
        subscriptions = await repository.list_for_user(user_id)
    except Exception:
        logger.exception("push lookup error user_id=%s", user_id)
        return 0
    payload = json.dumps({"title": title, "body": body, "url": url}, ensure_ascii=False)
    sent = 0
    for subscription in subscriptions:
        if await _deliver(repository, user_id, subscription, payload):
            sent += 1
    return sent


async def _deliver(
    repository: PushSubscriptionRepository, user_id: int, subscription: PushSubscription, payload: str
) -> bool:
    """한 기기로 보내고 정리. 보냈으면 True. 어떤 오류도 올리지 않음 (다음 기기는 계속)."""
    try:
        failed_status = await asyncio.to_thread(_send_one, subscription, payload)
    except Exception:  # 네트워크 오류, 리디렉션 등
        logger.exception("push send error user_id=%s subscription_id=%s", user_id, subscription.id)
        return False
    try:  # 보낸 뒤 정리가 실패해도 보낸 건 보낸 것
        if failed_status is None:
            await repository.touch(subscription.id, datetime.now(KST))
        elif failed_status in GONE_STATUSES:
            await repository.delete_by_id(subscription.id)
        else:
            logger.warning("push rejected user_id=%s status=%s", user_id, failed_status)
    except Exception:
        logger.exception("push cleanup error user_id=%s subscription_id=%s", user_id, subscription.id)
    return failed_status is None
