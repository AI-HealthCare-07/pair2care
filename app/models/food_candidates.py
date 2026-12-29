"""새 음식 후보 (백오피스, api.md 14-3, 14-4). 12/17 결정 "영양 정보는 사진마다가 아니라 음식마다 한 번, 식약처 코드로".

사진 라벨(meal_labels) 중 18종 밖 이름("쫀득이")이 쌓이면 이름마다 한 줄. 운영자가 식약처 식품코드와
1인분 영양값(식약처 통합식품영양성분DB에서 옮겨 적음)을 넣어 둠. 18종(foods)에 실제로 넣는 건 분류 모델을
다시 학습할 때 seed_foods.py 흐름으로 (여현지 확인). 그 전까지 서비스 화면에는 쓰지 않음.
"""

from typing import TYPE_CHECKING

from tortoise import fields, models

from app.models.foods import ServingUnit

if TYPE_CHECKING:
    from app.models.users import User


class FoodCandidate(models.Model):
    id = fields.BigIntField(primary_key=True)
    name = fields.CharField(max_length=50, unique=True)  # meal_labels.name과 같은 글자
    mfds_code = fields.CharField(max_length=100)  # 식약처 식품코드 (출처, foods.mfds_code와 같은 의미)
    serving_size = fields.DecimalField(max_digits=10, decimal_places=2)  # 1인분 양
    serving_unit = fields.CharEnumField(enum_type=ServingUnit)
    # 1인분 영양값. 식약처 값이 없으면 null (foods와 같음)
    kcal = fields.DecimalField(max_digits=10, decimal_places=2, null=True)
    carbs_g = fields.DecimalField(max_digits=10, decimal_places=2, null=True)
    sugar_g = fields.DecimalField(max_digits=10, decimal_places=2, null=True)
    sodium_mg = fields.DecimalField(max_digits=10, decimal_places=2, null=True)
    protein_g = fields.DecimalField(max_digits=10, decimal_places=2, null=True)
    fat_g = fields.DecimalField(max_digits=10, decimal_places=2, null=True)
    updated_by: fields.ForeignKeyNullableRelation["User"] = fields.ForeignKeyField(
        "models.User", related_name="food_candidates", null=True, on_delete=fields.SET_NULL
    )
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    updated_by_id: int | None

    class Meta:
        table = "food_candidates"
