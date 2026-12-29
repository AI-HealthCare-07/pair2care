from datetime import datetime

from app.models.chat_messages import ChatMessage


class ChatMessageRepository:
    def __init__(self) -> None:
        self._model = ChatMessage

    async def list_page(self, user_id: int, since: datetime, limit: int, cursor: int | None) -> list[ChatMessage]:
        """내 대화를 최신부터. cursor id보다 앞선(오래된) 것부터."""
        query = self._model.filter(user_id=user_id, created_at__gte=since)
        if cursor is not None:
            query = query.filter(id__lt=cursor)
        return await query.order_by("-id").limit(limit)

    async def delete_all(self, user_id: int) -> None:
        await self._model.filter(user_id=user_id).delete()
