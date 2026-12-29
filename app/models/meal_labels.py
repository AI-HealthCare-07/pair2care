"""식단 사진 정답 라벨 (백오피스, api.md 14장). 멘토링 12/16 "휴먼 인 더 루프".

모델이 틀린 사진에 운영자가 "이건 쫀득이"처럼 정답을 달아 둠 → 모아서 평가, 재학습에 씀.
18종에 없는 음식도 쌓이도록 이름은 글자로, 18종 이름(foods.model_label)과 같으면 food도 같이 저장.
사진 하나에 라벨 하나 (다시 달면 덮어씀).
"""

from typing import TYPE_CHECKING

from tortoise import fields, models

if TYPE_CHECKING:
    from app.models.foods import Food
    from app.models.meals import Meal
    from app.models.users import User


class MealLabel(models.Model):
    id = fields.BigIntField(primary_key=True)
    # 식단이 지워지면(탈퇴 삭제 요청) 라벨도 같이 지움
    meal: fields.OneToOneRelation["Meal"] = fields.OneToOneField(
        "models.Meal", related_name="label", on_delete=fields.CASCADE
    )
    name = fields.CharField(max_length=50)  # 정답 음식 이름 (18종에 없어도 됨)
    food: fields.ForeignKeyNullableRelation["Food"] = fields.ForeignKeyField(
        "models.Food", related_name="meal_labels", null=True, on_delete=fields.SET_NULL
    )
    # 마지막으로 단 관리자. 그 계정이 지워져도 라벨은 남김
    labeled_by: fields.ForeignKeyNullableRelation["User"] = fields.ForeignKeyField(
        "models.User", related_name="meal_labels", null=True, on_delete=fields.SET_NULL
    )
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    meal_id: int
    food_id: int | None
    labeled_by_id: int | None

    class Meta:
        table = "meal_labels"
