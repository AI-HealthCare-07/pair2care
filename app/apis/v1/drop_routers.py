"""8-16 물방울 잔액과 이력 (api.md 8-16). 쓰기 API는 김지연 담당으로 같은 자원 아래(`/drops/...`)에 붙일 예정."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.dependencies.security import get_request_user
from app.dtos.drops import DropsResponse
from app.models.users import User
from app.services.drops import DropService

drop_router = APIRouter(prefix="/drops", tags=["drops"])


@drop_router.get("", response_model=DropsResponse)
async def get_drops(
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[DropService, Depends(DropService)],
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> DropsResponse:
    return await service.get(user, limit)
