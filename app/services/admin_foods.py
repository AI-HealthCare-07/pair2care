"""14장 백오피스 새 음식 후보 (api.md 14-3, 14-4). 12/17 결정 "영양 정보는 음식마다 한 번, 식약처 코드로".

사진 라벨 중 사진으로 알아보는 음식(foods.model_label)에 없는 이름을 이름마다 모아 사진 수와 같이 보여 주고, 식약처 식품코드와 1인분 영양값을 받음.
개수만 내보내므로 회원 정보는 없음.
"""

from decimal import Decimal
from typing import Any, Final

from fastapi import HTTPException, status
from tortoise.functions import Count

from app.dtos.admin import FoodCandidateRequest
from app.models.food_candidates import FoodCandidate
from app.models.foods import Food
from app.models.meal_labels import MealLabel
from app.models.users import User
from app.services.meals import to_number

NUTRIENT_KEYS: Final = ("kcal", "carbs_g", "sugar_g", "sodium_mg", "protein_g", "fat_g")
IN_FOODS_DETAIL: Final = "이미 사진으로 알아보는 음식이에요."
NO_LABEL_DETAIL: Final = "이 이름으로 단 사진 라벨이 없어요."


class AdminFoodService:
    async def list_candidates(self) -> dict[str, Any]:
        """14-3 사진으로 알아보는 음식 밖 라벨 이름마다 사진 수와 영양 정보(없으면 null). 사진 많은 순, 같으면 이름 순."""
        rows = (
            await MealLabel.filter(food_id__isnull=True)
            .annotate(photo_count=Count("id"))
            .group_by("name")
            .values("name", "photo_count")
        )
        counts: dict[str, int] = {row["name"]: row["photo_count"] for row in rows}
        candidates = {c.name: c for c in await FoodCandidate.all()}
        labeled_foods = Food.filter(model_label__isnull=False)  # 검색용 음식(null)은 사진으로 알아보는 음식이 아님
        known = {str(label) for label in await labeled_foods.values_list("model_label", flat=True)}
        names = (set(counts) | set(candidates)) - known  # 분류 음식 이름은 후보가 아님 (라벨 food_id만 빠진 경우)
        ordered = sorted(names, key=lambda name: (-counts.get(name, 0), name))
        items = [
            {
                "name": name,
                "photo_count": counts.get(name, 0),
                "nutrition": nutrition_body(candidates[name]) if name in candidates else None,
            }
            for name in ordered
        ]
        return {"items": items}

    async def summary(self) -> dict[str, int]:
        """14-0 숫자 카드용 : 14-3 목록 개수와 그중 영양 정보가 없는 것."""
        items = (await self.list_candidates())["items"]
        return {
            "food_candidates": len(items),
            "candidates_without_nutrition": sum(1 for item in items if item["nutrition"] is None),
        }

    async def put_candidate(self, name: str, data: FoodCandidateRequest, admin: User) -> dict[str, Any]:
        """14-4 영양 정보 넣기, 고치기 (덮어씀). 분류 음식 이름이면 409, 그 이름의 라벨도 후보도 없으면 404."""
        name = name.strip()
        if await Food.exists(model_label=name):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=IN_FOODS_DETAIL)
        if not await MealLabel.exists(name=name, food_id__isnull=True) and not await FoodCandidate.exists(name=name):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NO_LABEL_DETAIL)
        candidate, _ = await FoodCandidate.update_or_create(
            defaults={**data.model_dump(), "updated_by_id": admin.id}, name=name
        )
        return nutrition_body(candidate)


def nutrition_body(candidate: FoodCandidate) -> dict[str, Any]:
    values: dict[str, Decimal | None] = {key: getattr(candidate, key) for key in NUTRIENT_KEYS}
    return {
        "mfds_code": candidate.mfds_code,
        "serving_size": to_number(candidate.serving_size),
        "serving_unit": candidate.serving_unit,
        **{key: to_number(value) for key, value in values.items()},
        "updated_at": candidate.updated_at,
    }
