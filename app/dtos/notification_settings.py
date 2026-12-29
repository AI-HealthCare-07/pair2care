from datetime import time

from pydantic import BaseModel, field_serializer, field_validator, model_validator

from app.models.notification_settings import NotificationType

SCHEDULED_TYPES = (NotificationType.CHALLENGE_REMINDER, NotificationType.WEEKLY_REPORT)


def hhmm(value: time | None) -> str | None:
    return value.strftime("%H:%M") if value is not None else None


class NotificationSettingItem(BaseModel):
    noti_type: NotificationType
    is_enabled: bool
    notify_at: time | None

    @field_serializer("notify_at")
    def serialize_notify_at(self, value: time | None) -> str | None:
        return hhmm(value)


class NotificationSettingsResponse(BaseModel):
    settings: list[NotificationSettingItem]
    quiet_start: time | None
    quiet_end: time | None

    @field_serializer("quiet_start", "quiet_end")
    def serialize_quiet(self, value: time | None) -> str | None:
        return hhmm(value)


class NotificationSettingsUpdateResponse(NotificationSettingsResponse):
    warnings: list[str]  # notify_at이 방해 금지 시간 안이면 안내 (저장은 함)


class NotificationSettingUpdate(BaseModel):
    noti_type: NotificationType
    is_enabled: bool | None = None  # 안 보내면 그대로, null은 422 (#531 코드래빗)
    notify_at: time | None = None

    @field_validator("is_enabled")
    @classmethod
    def reject_null_enabled(cls, value: bool | None) -> bool:
        if value is None:
            raise ValueError("is_enabled는 true나 false로 보내 주세요.")
        return value

    @model_validator(mode="after")
    def check_notify_at(self) -> "NotificationSettingUpdate":
        if self.notify_at is None:
            return self
        if self.noti_type not in SCHEDULED_TYPES:
            raise ValueError("시각은 챌린지 리마인더와 주간 리포트만 정할 수 있어요.")
        if self.notify_at.minute % 10 or self.notify_at.second or self.notify_at.microsecond:
            raise ValueError("시각은 10분 단위로 골라 주세요.")
        return self


class NotificationSettingsUpdateRequest(BaseModel):
    """보낸 것만 바꿈 (api.md 12-2 PUT). quiet_start, quiet_end는 둘 다 보내야 함."""

    settings: list[NotificationSettingUpdate] = []
    quiet_start: time | None = None
    quiet_end: time | None = None

    @model_validator(mode="after")
    def check_quiet_pair(self) -> "NotificationSettingsUpdateRequest":
        sent = {"quiet_start", "quiet_end"} & self.model_fields_set
        if sent and (len(sent) == 1 or (self.quiet_start is None) != (self.quiet_end is None)):
            raise ValueError("방해 금지 시작과 끝은 둘 다 정하거나 둘 다 비워 주세요.")
        return self
