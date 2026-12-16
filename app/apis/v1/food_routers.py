"""10-8 음식 목록·검색 API."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from app.dependencies.security import get_request_user
from app.models.users import User
from app.services.foods import FoodService

food_router = APIRouter(prefix="/foods", tags=["foods"])


@food_router.get("")
async def list_foods(
    _user: Annotated[User, Depends(get_request_user)],
    service: Annotated[FoodService, Depends(FoodService)],
    q: Annotated[str | None, Query()] = None,
) -> dict[str, Any]:
    """10-8 q 없으면 전부, 있으면 name·model_label 부분 일치 (id 순, 커서 없음). 로그인 필요."""
    return await service.list_foods(q)
