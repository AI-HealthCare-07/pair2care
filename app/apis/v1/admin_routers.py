"""14장 백오피스 API (api.md 14-0~14-6). 14-0 요약은 세 역할 모두, 삭제 요청은 총괄만, 나머지는 총괄, 운영 관리자만 (일반 회원은 403)."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query

from app.dependencies.security import get_any_admin, get_operator, get_super_admin
from app.dtos.admin import FoodCandidateRequest, LabeledFilter, MealLabelRequest
from app.models.users import User
from app.services.account_deletion import AccountDeletionService
from app.services.admin_foods import AdminFoodService
from app.services.admin_meals import AdminMealService

admin_router = APIRouter(prefix="/admin", tags=["admin"])


@admin_router.get("/summary")
async def get_summary(
    _admin: Annotated[User, Depends(get_any_admin)],
    meals: Annotated[AdminMealService, Depends(AdminMealService)],
    foods: Annotated[AdminFoodService, Depends(AdminFoodService)],
    deletions: Annotated[AccountDeletionService, Depends(AccountDeletionService)],
) -> dict[str, int]:
    """14-0 어드민 메인 숫자 카드. 개수만이라 조회 관리자도 봄."""
    return {**await meals.summary(), **await foods.summary(), **await deletions.summary()}


@admin_router.get("/meals")
async def list_meals(
    _admin: Annotated[User, Depends(get_operator)],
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
    admin: Annotated[User, Depends(get_operator)],
    service: Annotated[AdminMealService, Depends(AdminMealService)],
) -> dict[str, Any]:
    """14-2 정답 라벨 달기, 고치기."""
    return await service.put_label(meal_id, data, admin)


@admin_router.get("/food-candidates")
async def list_food_candidates(
    _admin: Annotated[User, Depends(get_operator)],
    service: Annotated[AdminFoodService, Depends(AdminFoodService)],
) -> dict[str, Any]:
    """14-3 18종 밖 라벨 이름마다 사진 수와 영양 정보."""
    return await service.list_candidates()


@admin_router.put("/food-candidates/{name}")
async def put_food_candidate(
    name: Annotated[str, Path(min_length=1, max_length=50)],
    data: FoodCandidateRequest,
    admin: Annotated[User, Depends(get_operator)],
    service: Annotated[AdminFoodService, Depends(AdminFoodService)],
) -> dict[str, Any]:
    """14-4 새 음식 후보의 식약처 식품코드와 1인분 영양값 넣기, 고치기."""
    return await service.put_candidate(name, data, admin)


@admin_router.get("/deletion-requests")
async def list_deletion_requests(
    _admin: Annotated[User, Depends(get_super_admin)],
    service: Annotated[AccountDeletionService, Depends(AccountDeletionService)],
) -> dict[str, Any]:
    """14-5 계정 삭제 요청 목록."""
    return await service.list_requests()


@admin_router.post("/deletion-requests/{request_id}/process")
async def process_deletion_request(
    request_id: int,
    admin: Annotated[User, Depends(get_super_admin)],
    service: Annotated[AccountDeletionService, Depends(AccountDeletionService)],
) -> dict[str, Any]:
    """14-6 계정과 건강 기록, 사진을 지우고 완료 메일을 보냄. 되돌릴 수 없음."""
    return await service.process(request_id, admin)
