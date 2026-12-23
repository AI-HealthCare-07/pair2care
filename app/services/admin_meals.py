"""14장 백오피스 식단 사진 라벨링 (api.md 14-1, 14-2). 멘토링 12/16 "휴먼 인 더 루프".

12/17 결정 : 데모 전에는 팀 테스트 계정(이메일 `@example.com`) 사진만 보여 주고 라벨을 받음.
가입 동의 문구가 "설문과 검진"까지라 실제 회원의 식단 사진은 동의 범위 밖임 (현지 지적). 동의 개편 뒤 다시 정함.
응답에 회원 id, 닉네임, 이메일은 넣지 않음 (사진과 식단 id만).
"""

from typing import Any, Final

from fastapi import HTTPException, status
from starlette.concurrency import run_in_threadpool
from tortoise.expressions import Subquery
from tortoise.queryset import QuerySet

from app.dtos.admin import LabeledFilter, MealLabelRequest
from app.models.foods import Food
from app.models.meal_labels import MealLabel
from app.models.meals import Meal, MealStatus
from app.models.users import User
from app.repositories.food_repository import FoodRepository
from app.services.meals import MEAL_NOT_FOUND_DETAIL, is_food_suspect, photo_urls

PAGE_SIZE: Final = 30
TOP_CANDIDATES: Final = 3  # 카드에 보여 줄 모델 후보 수
# 분류가 끝난 사진만 (PENDING, PROCESSING은 아직 모델 답이 없음. FAILED는 모델이 못 맞힌 사진이라 같이 봄)
LABELABLE_STATUSES: Final = (MealStatus.COMPLETED, MealStatus.FAILED)
# scripts/export_feedback.py의 is_test_account와 같은 기준 (팀원 개인 메일로 만든 계정은 안 보임)
TEST_EMAIL_DOMAIN: Final = "@example.com"


class AdminMealService:
    def __init__(self) -> None:
        self._foods = FoodRepository()

    async def list_meals(self, labeled: LabeledFilter, before_id: int | None) -> dict[str, Any]:
        """14-1 최신 식단부터 PAGE_SIZE개. 다음 쪽은 next_before_id를 before_id로."""
        query = labelable_meals()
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

    async def summary(self) -> dict[str, int]:
        """14-0 숫자 카드용 개수 (14-1과 같은 대상)."""
        labeled_ids = Subquery(MealLabel.all().values("meal_id"))
        unlabeled = await labelable_meals().filter(id__not_in=labeled_ids).values("food_id", "status", "candidates")
        # shortcut: 라벨 안 단 사진을 다 읽어 파이썬에서 셈, 테스트 계정 사진만이라 적음. 실제 회원 사진을 넣으면 DB에서 세기
        mismatch = sum(is_mismatch(row["status"], row["candidates"], row["food_id"]) for row in unlabeled)
        return {
            "unlabeled_meals": len(unlabeled),
            "mismatch_meals": mismatch,
            "labeled_meals": await labelable_meals().filter(id__in=labeled_ids).count(),
        }

    async def put_label(self, meal_id: int, data: MealLabelRequest, admin: User) -> dict[str, Any]:
        """14-2 라벨을 달거나 고침 (사진 하나에 라벨 하나). 테스트 계정 사진이 아니면 없는 식단처럼 404."""
        meal = await labelable_meals().get_or_none(id=meal_id)
        if meal is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=MEAL_NOT_FOUND_DETAIL)
        # 이름이 18종과 같으면 그 음식 (서버가 정해서 이름과 음식이 어긋나게 저장되지 않음)
        food = await self._foods.get_by_model_label(data.name)
        # 두 사람이 동시에 달아도 한 행 (update_or_create가 잠그고 고름)
        label, _ = await MealLabel.update_or_create(
            defaults={"name": data.name, "food_id": food.id if food else None, "labeled_by_id": admin.id},
            meal_id=meal_id,
        )
        return label_body(label, food)


def labelable_meals() -> QuerySet[Meal]:
    """라벨링 대상 : 테스트 계정의 분석 끝난 식단. 사진 없는 행(데모 시드 등)은 볼 게 없어서 뺌."""
    return Meal.filter(user__email__iendswith=TEST_EMAIL_DOMAIN, status__in=LABELABLE_STATUSES).exclude(image_url="")


def top_candidates(meal: Meal) -> list[dict[str, Any]]:
    """모델 후보 앞 3개 (COMPLETED만 후보가 있음, 저장된 순서 = 확률 높은 순)."""
    if meal.status != MealStatus.COMPLETED or not meal.candidates:
        return []
    return list(meal.candidates[:TOP_CANDIDATES])


def is_mismatch(meal_status: MealStatus, candidates: list[dict[str, Any]] | None, food_id: int | None) -> bool:
    """사용자가 고른 음식이 모델 답과 다름 → 모델이 틀렸을 가능성이 큰 사진 (14-0 개수, 14-1 배지).

    음식이 아닌 것 같다고 거른 사진에 음식을 골랐으면 잘못 거른 것이라 같이 셈 (#612 리뷰)
    """
    if food_id is None or meal_status != MealStatus.COMPLETED:
        return False
    if not candidates:
        return is_food_suspect(meal_status, candidates)
    return bool(candidates[0]["food_id"] != food_id)


def meal_item(meal: Meal, image_url: str, foods: dict[int, Food], label: MealLabel | None) -> dict[str, Any]:
    candidates = [
        {"food_id": c["food_id"], "name": foods[c["food_id"]].display_name, "score": c["score"]}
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
        "is_food_suspect": is_food_suspect(meal.status, meal.candidates),
        "chosen_food": None if chosen is None else {"id": chosen.id, "name": chosen.display_name},
        "mismatch": is_mismatch(meal.status, meal.candidates, meal.food_id),
        "label": None if label is None else label_body(label, foods.get(label.food_id) if label.food_id else None),
    }


def label_body(label: MealLabel, food: Food | None) -> dict[str, Any]:
    return {
        "name": label.name,
        "food": None if food is None else {"id": food.id, "name": food.display_name},
        "labeled_at": label.updated_at,
    }
