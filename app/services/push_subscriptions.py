"""웹 푸시 구독 저장과 삭제 (api.md 12-5). 발송은 따로 (push.py)."""

from typing import Annotated

from fastapi import Depends, HTTPException, status
from tortoise.exceptions import IntegrityError
from tortoise.transactions import in_transaction

from app.core import config
from app.dtos.push_subscriptions import PushSubscriptionRequest
from app.repositories.push_subscription_repository import PushSubscriptionRepository
from app.services.active_user import lock_active_user

VAPID_NOT_READY_DETAIL = "알림 기능을 준비 중이에요."
USER_AGENT_MAX = 512


class PushSubscriptionService:
    def __init__(self, repository: Annotated[PushSubscriptionRepository, Depends(PushSubscriptionRepository)]):
        self.repository = repository

    def vapid_public_key(self) -> str:
        # 서버 .env에 키가 없으면 구독을 만들 수 없으니 503
        if not config.VAPID_PUBLIC_KEY:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=VAPID_NOT_READY_DETAIL)
        return config.VAPID_PUBLIC_KEY

    async def subscribe(self, user_id: int, data: PushSubscriptionRequest, user_agent: str | None) -> bool:
        try:
            return await self._save(user_id, data, user_agent)
        except IntegrityError:
            # 다른 계정이 같은 endpoint를 동시에 만든 경우 : 이 트랜잭션에서는 그 행이 안 보여서 새로 시작해 갱신
            return await self._save(user_id, data, user_agent)

    async def _save(self, user_id: int, data: PushSubscriptionRequest, user_agent: str | None) -> bool:
        async with in_transaction() as conn:
            await lock_active_user(user_id, conn)
            return await self.repository.upsert(
                user_id=user_id,
                endpoint=data.endpoint,
                p256dh=data.keys.p256dh,
                auth=data.keys.auth,
                user_agent=user_agent[:USER_AGENT_MAX] if user_agent else None,
            )

    async def unsubscribe(self, user_id: int, endpoint: str) -> None:
        await self.repository.delete(user_id, endpoint)
