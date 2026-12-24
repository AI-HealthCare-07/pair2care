"""식단 기록 모델 (docs/erd.dbml meals, api.md 10장). REQ-FOOD-001~003.

사진을 올리면 PENDING으로 저장하고, AI 워커가 분류해서 candidates·model_version·status를 채움 (CLAUDE.md A안).
음식을 고르면(10-5) food·portion·nutrients 스냅샷을 저장함. ai_worker는 이 테이블을 raw SQL로 읽으므로
테이블·컬럼 이름을 바꾸면 ai_worker/tasks/recommendation_runner.py도 같이 바꿔야 함.
"""

from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from tortoise import fields, models

if TYPE_CHECKING:
    from app.models.foods import Food
    from app.models.users import User


class MealCategory(StrEnum):
    """1차 학습 데이터는 식사 18종뿐이라 전부 MEAL. 음료·디저트는 사전 분류 모델이 생기면 씀."""

    MEAL = "MEAL"
    DRINK = "DRINK"
    DESSERT = "DESSERT"


class MealStatus(StrEnum):
    """사진 분류 상태. recommendations.status(GenerationStatus)와 같은 값 (ERD, 11/18)."""

    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"  # 최종 실패 시 retry_count + 1


class Meal(models.Model):
    id = fields.BigIntField(primary_key=True)
    user: fields.ForeignKeyRelation["User"] = fields.ForeignKeyField(
        "models.User", related_name="meals", on_delete=fields.CASCADE
    )
    # 사용자가 고른 음식 (고르기 전 null). 고른 기록이 있는 음식은 지우지 못하게 막음 (11/30 백엔드 제안)
    food: fields.ForeignKeyNullableRelation["Food"] = fields.ForeignKeyField(
        "models.Food", related_name="meals", null=True, on_delete=fields.RESTRICT
    )
    image_url = fields.CharField(max_length=2048)
    eaten_at = fields.DatetimeField()
    category = fields.CharEnumField(enum_type=MealCategory, default=MealCategory.MEAL)
    status = fields.CharEnumField(enum_type=MealStatus, default=MealStatus.PENDING)
    retry_count = fields.IntField(default=0)  # 워커가 최종 FAILED로 끝낼 때 + 1 (10-6, 3 이상이면 429)
    # 지금 걸려 있는 Redis 작업 ID (recommendations.task_id와 같은 방식). 10-1·10-6이 커밋 전에 채우고
    # 큐 등록 실패면 null. 워커가 실패로 끝내도 그대로 둠 (지난 메시지 거르기는 워커 후속 작업)
    task_id = fields.UUIDField(null=True)
    model_version = fields.CharField(max_length=50, null=True)  # food-cls-v3 (버전마다 차이는 docs/erd.md)
    # [{"food_id": 3, "score": 0.82}, ...] 확률 높은 순 5개
    candidates: fields.JSONField[list[dict[str, Any]] | None] = fields.JSONField(null=True)
    # 0.5 / 1.0 / 1.5 / 2.0 / 3.0 (app/dtos/meals.py PORTIONS)
    portion = fields.DecimalField(max_digits=2, decimal_places=1, default=Decimal("1.0"))
    # foods 1인분 값 × portion 스냅샷 + extra_foods, 키는 foods 컬럼명 (값이 없으면 null)
    nutrients: fields.JSONField[dict[str, Any] | None] = fields.JSONField(null=True)
    # 같이 먹은 밥과 반찬 [{"food_id": 30, "name": "쌀밥", "nutrients": {...}}, ...] 각각 1인분. 없으면 null (10-5)
    extra_foods: fields.JSONField[list[dict[str, Any]] | None] = fields.JSONField(null=True)
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    user_id: int
    food_id: int | None

    class Meta:
        table = "meals"
        indexes = (("user_id", "eaten_at"),)  # 하루 목록(10-3)·이 끼니까지 누적(10-9)
