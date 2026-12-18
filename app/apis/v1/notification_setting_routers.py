"""12-2 알림 설정."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.dependencies.security import get_request_user
from app.dtos.notification_settings import (
    NotificationSettingsResponse,
    NotificationSettingsUpdateRequest,
    NotificationSettingsUpdateResponse,
)
from app.models.users import User
from app.services.notification_settings import NotificationSettingService

notification_setting_router = APIRouter(prefix="/notification-settings", tags=["notifications"])


@notification_setting_router.get("", response_model=NotificationSettingsResponse)
async def get_notification_settings(
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[NotificationSettingService, Depends(NotificationSettingService)],
) -> NotificationSettingsResponse:
    return await service.get(user)


@notification_setting_router.put("", response_model=NotificationSettingsUpdateResponse)
async def put_notification_settings(
    data: NotificationSettingsUpdateRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[NotificationSettingService, Depends(NotificationSettingService)],
) -> NotificationSettingsUpdateResponse:
    return await service.update(user, data)
