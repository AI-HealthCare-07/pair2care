from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.dependencies.security import get_request_user
from app.dtos.usage import UsageEventRequest
from app.models.users import User
from app.services.usage import UsageService

usage_router = APIRouter(prefix="/usage-events", tags=["usage"])


@usage_router.post("", status_code=status.HTTP_204_NO_CONTENT)
async def record_usage_event(
    data: UsageEventRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[UsageService, Depends(UsageService)],
) -> None:
    """2-10 화면을 열거나 고른 것을 셈. 동의하지 않았어도 204 (저장만 안 함)."""
    await service.record(user.id, data.step)
