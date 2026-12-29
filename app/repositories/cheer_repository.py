"""짝꿍 응원 저장소 (api.md 8-5c, 8-12)."""

from datetime import date

from tortoise import BaseDBAsyncClient

from app.models.cheers import Cheer


class CheerRepository:
    async def list_on(self, challenge_ids: list[int], days: list[date]) -> dict[tuple[int, int, date], str]:
        """그 날짜들에 보낸 응원 {(challenge_id, 보낸 사람 id, 보낸 날): 글}."""
        rows = await Cheer.filter(challenge_id__in=challenge_ids, sent_on__in=days).values_list(
            "challenge_id", "from_user_id", "sent_on", "message"
        )
        return {(challenge_id, from_user_id, sent_on): message for challenge_id, from_user_id, sent_on, message in rows}

    async def has_sent(self, challenge_id: int, from_user_id: int, sent_on: date, using_db: BaseDBAsyncClient) -> bool:
        return (
            await Cheer.filter(challenge_id=challenge_id, from_user_id=from_user_id, sent_on=sent_on)
            .using_db(using_db)
            .exists()
        )

    async def create(
        self,
        *,
        challenge_id: int,
        from_user_id: int,
        to_user_id: int,
        message: str,
        sent_on: date,
        using_db: BaseDBAsyncClient,
    ) -> None:
        await Cheer.create(
            challenge_id=challenge_id,
            from_user_id=from_user_id,
            to_user_id=to_user_id,
            message=message,
            sent_on=sent_on,
            using_db=using_db,
        )
