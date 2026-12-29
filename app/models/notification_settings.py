from enum import StrEnum
from typing import TYPE_CHECKING

from tortoise import fields, models

if TYPE_CHECKING:
    from app.models.users import User


class NotificationType(StrEnum):
    """알림 종류 (api.md 12-0)."""

    CHALLENGE_REMINDER = "CHALLENGE_REMINDER"
    PARTNER_ACTIVITY = "PARTNER_ACTIVITY"
    STREAK_ACHIEVED = "STREAK_ACHIEVED"
    WEEKLY_REPORT = "WEEKLY_REPORT"
    CUSTOM_REMINDER = "CUSTOM_REMINDER"


class NotificationSetting(models.Model):
    """알림 종류별 켜기와 시각 (api.md 12-2). 행이 없으면 기본값. 요일 없이 시각 하나 (12/18 결정)."""

    id = fields.BigIntField(primary_key=True)
    user: fields.ForeignKeyRelation["User"] = fields.ForeignKeyField(
        "models.User", related_name="notification_settings", on_delete=fields.CASCADE
    )
    noti_type = fields.CharEnumField(enum_type=NotificationType, max_length=30)
    is_enabled = fields.BooleanField(default=True)
    notify_at = fields.TimeField(null=True)  # 스케줄형(CHALLENGE_REMINDER, WEEKLY_REPORT)만, 10분 단위
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "notification_settings"
        unique_together = (("user", "noti_type"),)
