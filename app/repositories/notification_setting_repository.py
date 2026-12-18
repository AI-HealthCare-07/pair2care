from datetime import time

from app.models.notification_settings import NotificationSetting, NotificationType
from app.models.users import User


class NotificationSettingRepository:
    async def list_for_user(self, user_id: int) -> list[NotificationSetting]:
        return await NotificationSetting.filter(user_id=user_id)

    async def upsert(self, user_id: int, noti_type: NotificationType, values: dict) -> None:
        row, is_created = await NotificationSetting.get_or_create(user_id=user_id, noti_type=noti_type, defaults=values)
        if not is_created and values:
            await NotificationSetting.filter(id=row.id).update(**values)

    async def update_quiet(self, user_id: int, quiet_start: time | None, quiet_end: time | None) -> None:
        await User.filter(id=user_id).update(quiet_start=quiet_start, quiet_end=quiet_end)

    async def list_reminder_rows(self, user_ids: list[int]) -> list[NotificationSetting]:
        return await NotificationSetting.filter(user_id__in=user_ids, noti_type=NotificationType.CHALLENGE_REMINDER)
