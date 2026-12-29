"""LLM 사용량 1행 저장. 그사이 탈퇴한 계정이면 사용자, 추천, 식단 번호 없이 사용량과 비용만 남김 (api.md 14-6)."""

from typing import Any

from tortoise.transactions import in_transaction

from app.models.llm_usage_logs import LlmUsageLog
from app.services.active_user import is_active_locked


async def save_usage_log(
    user_id: int, *, recommendation_id: int | None = None, meal_id: int | None = None, **values: Any
) -> None:
    async with in_transaction(LlmUsageLog._meta.default_connection) as conn:
        links = {"user_id": user_id, "recommendation_id": recommendation_id, "meal_id": meal_id}
        if not await is_active_locked(user_id, conn):
            links = dict.fromkeys(links)
        await LlmUsageLog.create(using_db=conn, **links, **values)
