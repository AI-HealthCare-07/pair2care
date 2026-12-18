from datetime import datetime

from app.models.push_subscriptions import PushSubscription


class PushSubscriptionRepository:
    async def upsert(self, user_id: int, endpoint: str, p256dh: str, auth: str, user_agent: str | None) -> bool:
        """같은 endpoint가 있으면 주인과 키를 갱신 (다른 계정으로 다시 로그인한 기기). 새로 만들었으면 True."""
        values = {"user_id": user_id, "p256dh": p256dh, "auth": auth, "user_agent": user_agent}
        row, is_created = await PushSubscription.get_or_create(endpoint=endpoint, defaults=values)
        if not is_created:  # 동시에 만들다 부딪혀 남의 행을 받은 경우에도 이 요청 값으로 갱신 (#526 코드래빗)
            await PushSubscription.filter(id=row.id).update(**values)
        return is_created

    async def delete(self, user_id: int, endpoint: str) -> None:
        """내 구독만 지움. 남의 endpoint나 없는 endpoint는 조용히 넘어감."""
        await PushSubscription.filter(user_id=user_id, endpoint=endpoint).delete()

    async def list_for_user(self, user_id: int) -> list[PushSubscription]:
        return await PushSubscription.filter(user_id=user_id)

    async def list_user_ids(self) -> list[int]:
        """푸시를 켠 기기가 하나라도 있는 사용자 (리마인더 대상 후보)."""
        return sorted({row[0] for row in await PushSubscription.all().values_list("user_id")})

    async def touch(self, subscription_id: int, used_at: datetime) -> None:
        await PushSubscription.filter(id=subscription_id).update(last_used_at=used_at)

    async def delete_by_id(self, subscription_id: int) -> None:
        await PushSubscription.filter(id=subscription_id).delete()
