"""10장 식단 API (10-1 사진 올리기, 10-3 하루 목록, 10-4 상세, 10-5 음식·인분 고르기, 10-7 지우기)."""

from datetime import date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status

from app.dependencies.security import get_request_user
from app.dtos.meals import MealUpdateRequest
from app.models.meals import Meal
from app.models.users import User
from app.repositories.meal_repository import MealRepository
from app.services.meal_upload import MealUploadService
from app.services.meals import MEAL_NOT_FOUND_DETAIL, MealService

meal_router = APIRouter(prefix="/meals", tags=["meals"])


@meal_router.post("", status_code=status.HTTP_202_ACCEPTED)
async def upload_meal(
    image: Annotated[UploadFile, File()],
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[MealUploadService, Depends(MealUploadService)],
    eaten_at: Annotated[datetime | None, Form()] = None,
) -> dict[str, Any]:
    """10-1 사진 올리기. 202 {meal_id, task_id, status}, 큐 등록 실패 503 (api.md 10-1)."""
    return await service.upload(user.id, image, eaten_at)


@meal_router.get("")
async def list_meals(
    day: Annotated[date, Query(alias="date")],
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[MealService, Depends(MealService)],
) -> dict[str, Any]:
    """10-3 하루 식단 목록 (KST 그날, eaten_at 순, 커서 없음). date는 필수, 없거나 날짜가 아니면 422."""
    return await service.list_day(user.id, day)


async def get_owned_meal(meal_id: int, user: Annotated[User, Depends(get_request_user)]) -> Meal:
    """내 식단만 통과. 없거나 남의 식단이면 404 (남의 식단이 있는지도 알 수 없게 같은 응답)."""
    meal = await MealRepository().get_owned(meal_id, user.id)
    if meal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=MEAL_NOT_FOUND_DETAIL)
    return meal


@meal_router.get("/{meal_id}")
async def get_meal(
    meal: Annotated[Meal, Depends(get_owned_meal)],
    service: Annotated[MealService, Depends(MealService)],
) -> dict[str, Any]:
    """10-4 식단 한 건."""
    return await service.get_detail(meal)


@meal_router.patch("/{meal_id}")
async def update_meal(
    data: MealUpdateRequest,
    meal: Annotated[Meal, Depends(get_owned_meal)],
    service: Annotated[MealService, Depends(MealService)],
) -> dict[str, Any]:
    """10-5 음식·인분 고르기."""
    return await service.update(meal, data)


@meal_router.delete("/{meal_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_meal(
    meal: Annotated[Meal, Depends(get_owned_meal)],
    service: Annotated[MealService, Depends(MealService)],
) -> Response:
    """10-7 지우기."""
    await service.delete(meal)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
