from app.models.push_subscriptions import PushSubscription


class PushSubscriptionRepository:
    async def upsert(self, user_id: int, endpoint: str, p256dh: str, auth: str, user_agent: str | None) -> bool:
        """같은 endpoint가 있으면 주인과 키를 갱신 (다른 계정으로 다시 로그인한 기기). 새로 만들었으면 True."""
        _, is_created = await PushSubscription.update_or_create(
            endpoint=endpoint,
            defaults={"user_id": user_id, "p256dh": p256dh, "auth": auth, "user_agent": user_agent},
        )
        return is_created

    async def delete(self, user_id: int, endpoint: str) -> None:
        """내 구독만 지움. 남의 endpoint나 없는 endpoint는 조용히 넘어감."""
        await PushSubscription.filter(user_id=user_id, endpoint=endpoint).delete()
