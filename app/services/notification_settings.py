"""알림 설정 (api.md 12-2). 행이 없는 종류는 기본값으로 채워서 5종을 늘 다 줌. 요일은 없음 (12/18 결정)."""

from datetime import time
from typing import Annotated

from fastapi import Depends
from tortoise.transactions import in_transaction

from app.dtos.notification_settings import (
    NotificationSettingItem,
    NotificationSettingsResponse,
    NotificationSettingsUpdateRequest,
    NotificationSettingsUpdateResponse,
)
from app.models.notification_settings import NotificationSetting, NotificationType
from app.models.users import User
from app.repositories.notification_setting_repository import NotificationSettingRepository
from app.services.active_user import lock_active_user
from app.services.push import as_time, is_quiet

# 행이 없을 때 (정할 것 27번 + 12/18 결정). 챌린지 리마인더는 매일 19:00
DEFAULT_NOTIFY_AT: dict[NotificationType, time | None] = {
    NotificationType.CHALLENGE_REMINDER: time(19, 0),
    NotificationType.PARTNER_ACTIVITY: None,
    NotificationType.STREAK_ACHIEVED: None,
    NotificationType.WEEKLY_REPORT: time(20, 0),
    NotificationType.CUSTOM_REMINDER: None,
}
QUIET_WARNING = "방해 금지 시간이라 이 시각엔 푸시가 가지 않아요."


def effective_settings(rows: list[NotificationSetting]) -> list[NotificationSettingItem]:
    """저장된 행 위에 기본값을 채운 5종 (12-0 순서)."""
    by_type = {row.noti_type: row for row in rows}
    items = []
    for noti_type, default_at in DEFAULT_NOTIFY_AT.items():
        row = by_type.get(noti_type)
        notify_at = as_time(row.notify_at) if row and row.notify_at is not None else default_at
        items.append(
            NotificationSettingItem(
                noti_type=noti_type, is_enabled=row.is_enabled if row else True, notify_at=notify_at
            )
        )
    return items


class NotificationSettingService:
    def __init__(
        self, repository: Annotated[NotificationSettingRepository, Depends(NotificationSettingRepository)]
    ) -> None:
        self.repository = repository

    async def get(self, user: User) -> NotificationSettingsResponse:
        return NotificationSettingsResponse(
            settings=effective_settings(await self.repository.list_for_user(user.id)),
            quiet_start=as_time(user.quiet_start),
            quiet_end=as_time(user.quiet_end),
        )

    async def update(self, user: User, data: NotificationSettingsUpdateRequest) -> NotificationSettingsUpdateResponse:
        async with in_transaction() as conn:  # 여러 줄과 방해 금지 시간은 다 되거나 다 안 되게 (#531 코드래빗)
            await lock_active_user(user.id, conn)
            for item in data.settings:
                values = item.model_dump(include=item.model_fields_set - {"noti_type"})
                await self.repository.upsert(user.id, item.noti_type, values)
            if "quiet_start" in data.model_fields_set:
                await self.repository.update_quiet(user.id, data.quiet_start, data.quiet_end)
        if "quiet_start" in data.model_fields_set:
            await user.refresh_from_db(fields=["quiet_start", "quiet_end"])
        current = await self.get(user)
        is_any_quiet = any(
            item.is_enabled
            and item.notify_at is not None
            and is_quiet(item.notify_at, current.quiet_start, current.quiet_end)
            for item in current.settings
        )
        return NotificationSettingsUpdateResponse(
            **current.model_dump(), warnings=[QUIET_WARNING] if is_any_quiet else []
        )
