"""14장 백오피스 API (api.md 14-1, 14-2). 관리자(users.is_admin)만, 아니면 403."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from app.dependencies.security import get_admin_user
from app.dtos.admin import LabeledFilter, MealLabelRequest
from app.models.users import User
from app.services.admin_meals import AdminMealService

admin_router = APIRouter(prefix="/admin", tags=["admin"])


@admin_router.get("/meals")
async def list_meals(
    _admin: Annotated[User, Depends(get_admin_user)],
    service: Annotated[AdminMealService, Depends(AdminMealService)],
    labeled: Annotated[LabeledFilter, Query()] = LabeledFilter.UNLABELED,
    before_id: Annotated[int | None, Query(ge=1)] = None,
) -> dict[str, Any]:
    """14-1 라벨링할 식단 사진 목록 (모델 개선 동의자만, 최신부터 30개)."""
    return await service.list_meals(labeled, before_id)


@admin_router.put("/meals/{meal_id}/label")
async def put_meal_label(
    meal_id: int,
    data: MealLabelRequest,
    admin: Annotated[User, Depends(get_admin_user)],
    service: Annotated[AdminMealService, Depends(AdminMealService)],
) -> dict[str, Any]:
    """14-2 정답 라벨 달기, 고치기."""
    return await service.put_label(meal_id, data, admin)
