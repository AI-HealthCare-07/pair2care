"""14장 백오피스 식단 사진 라벨링 (api.md 14-1, 14-2). 멘토링 12/16 "휴먼 인 더 루프".

학습에 쓸 정답을 모으는 화면이라 모델 개선(MODEL_IMPROVEMENT)에 지금 동의한 사람의 사진만 보여 주고 라벨을 받음.
동의를 끄면 다음 조회부터 목록에서 빠지고 라벨도 못 닮 (이미 단 라벨은 남지만 내보낼 때 다시 동의를 확인할 것).
응답에 회원 id, 닉네임, 이메일은 넣지 않음 (사진과 식단 id만).
"""

from typing import Any, Final

from fastapi import HTTPException, status
from starlette.concurrency import run_in_threadpool
from tortoise.expressions import Subquery

from app.dtos.admin import LabeledFilter, MealLabelRequest
from app.models.foods import Food
from app.models.meal_labels import MealLabel
from app.models.meals import Meal, MealStatus
from app.models.user_consents import Agreement
from app.models.users import User
from app.repositories.food_repository import FoodRepository
from app.repositories.user_consent_repository import UserConsentRepository
from app.services.meals import FOOD_NOT_FOUND_DETAIL, MEAL_NOT_FOUND_DETAIL, photo_urls

PAGE_SIZE: Final = 30
TOP_CANDIDATES: Final = 3  # 카드에 보여 줄 모델 후보 수
# 분류가 끝난 사진만 (PENDING, PROCESSING은 아직 모델 답이 없음. FAILED는 모델이 못 맞힌 사진이라 같이 봄)
LABELABLE_STATUSES: Final = (MealStatus.COMPLETED, MealStatus.FAILED)


class AdminMealService:
    def __init__(self) -> None:
        self._foods = FoodRepository()
        self._consents = UserConsentRepository()

    async def list_meals(self, labeled: LabeledFilter, before_id: int | None) -> dict[str, Any]:
        """14-1 최신 식단부터 PAGE_SIZE개. 다음 쪽은 next_before_id를 before_id로."""
        query = Meal.filter(user_id__in=await self._agreed_user_ids(), status__in=LABELABLE_STATUSES)
        labeled_ids = Subquery(MealLabel.all().values("meal_id"))
        if labeled == LabeledFilter.UNLABELED:
            query = query.filter(id__not_in=labeled_ids)
        elif labeled == LabeledFilter.LABELED:
            query = query.filter(id__in=labeled_ids)
        if before_id is not None:
            query = query.filter(id__lt=before_id)
        meals = await query.order_by("-id").limit(PAGE_SIZE + 1)
        has_next = len(meals) > PAGE_SIZE
        meals = meals[:PAGE_SIZE]

        labels = {label.meal_id: label for label in await MealLabel.filter(meal_id__in=[m.id for m in meals])}
        food_ids = [c["food_id"] for m in meals for c in top_candidates(m)]
        food_ids += [m.food_id for m in meals if m.food_id is not None]
        food_ids += [label.food_id for label in labels.values() if label.food_id is not None]
        foods = await self._foods.get_many(food_ids)
        urls = await run_in_threadpool(photo_urls, [(m.id, m.image_url) for m in meals])
        return {
            "items": [meal_item(m, url, foods, labels.get(m.id)) for m, url in zip(meals, urls, strict=True)],
            "next_before_id": meals[-1].id if has_next else None,
        }

    async def put_label(self, meal_id: int, data: MealLabelRequest, admin: User) -> dict[str, Any]:
        """14-2 라벨을 달거나 고침 (사진 하나에 라벨 하나). 동의 안 한 사람 사진이면 없는 식단처럼 404."""
        meal = await Meal.get_or_none(id=meal_id, status__in=LABELABLE_STATUSES)
        if meal is None or meal.user_id not in await self._agreed_user_ids():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=MEAL_NOT_FOUND_DETAIL)
        food = None
        if data.food_id is not None:
            food = await self._foods.get(data.food_id)
            if food is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=FOOD_NOT_FOUND_DETAIL)
        # 두 사람이 동시에 달아도 한 행 (update_or_create가 잠그고 고름)
        label, _ = await MealLabel.update_or_create(
            defaults={"name": data.name, "food_id": data.food_id, "labeled_by_id": admin.id}, meal_id=meal_id
        )
        return label_body(label, food)

    async def _agreed_user_ids(self) -> set[int]:
        return await self._consents.agreed_user_ids(Agreement.MODEL_IMPROVEMENT)


def top_candidates(meal: Meal) -> list[dict[str, Any]]:
    """모델 후보 앞 3개 (COMPLETED만 후보가 있음, 저장된 순서 = 확률 높은 순)."""
    if meal.status != MealStatus.COMPLETED or not meal.candidates:
        return []
    return list(meal.candidates[:TOP_CANDIDATES])


def meal_item(meal: Meal, image_url: str, foods: dict[int, Food], label: MealLabel | None) -> dict[str, Any]:
    candidates = [
        {"food_id": c["food_id"], "name": foods[c["food_id"]].model_label, "score": c["score"]}
        for c in top_candidates(meal)
        if c["food_id"] in foods  # foods에서 빠진 후보는 건너뜀 (10-4와 같음)
    ]
    chosen = foods.get(meal.food_id) if meal.food_id is not None else None
    return {
        "meal_id": meal.id,
        "image_url": image_url,
        "eaten_at": meal.eaten_at,
        "status": meal.status,
        "model_version": meal.model_version,
        "candidates": candidates,
        "chosen_food": None if chosen is None else {"id": chosen.id, "name": chosen.model_label},
        # 사용자가 고른 음식이 모델 1위와 다르면 모델이 틀렸을 가능성이 큼 → 먼저 볼 사진
        "mismatch": chosen is not None and bool(candidates) and candidates[0]["food_id"] != chosen.id,
        "label": None if label is None else label_body(label, foods.get(label.food_id) if label.food_id else None),
    }


def label_body(label: MealLabel, food: Food | None) -> dict[str, Any]:
    return {
        "name": label.name,
        "food": None if food is None else {"id": food.id, "name": food.model_label},
        "labeled_at": label.updated_at,
    }
