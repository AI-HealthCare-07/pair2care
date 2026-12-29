"""음식 영양 모델 (docs/erd.dbml foods, api.md 10장). REQ-FOOD-002.

식약처 식품영양성분DB에서 1인분 값으로 환산해 미리 넣어 둔 행 (한 음식에 한 행).
사진 분류 모델 클래스와 1:1인 18종은 model_label이 있고, 검색으로만 고르는 음식은 model_label이 null (12/17).
식단 기록(meals.nutrients)은 이 값 × portion 스냅샷이라, 여기 값이 바뀌어도 과거 기록은 그대로.
"""

from enum import StrEnum

from tortoise import fields, models


class ServingUnit(StrEnum):
    """1인분 단위 (식약처 기준량 단위 그대로, 분류 모델 18종 중 10종이 ML)."""

    G = "G"
    ML = "ML"


class Food(models.Model):
    id = fields.BigIntField(primary_key=True)
    name = fields.CharField(max_length=150)
    serving_size = fields.DecimalField(max_digits=10, decimal_places=2, null=True)  # 1인분 양
    serving_unit = fields.CharEnumField(enum_type=ServingUnit, null=True)
    mfds_code = fields.CharField(max_length=100, unique=True)  # 식약처 식품코드 (출처)
    # 분류 모델 클래스명 (label_map.json과 같음). 검색용 음식은 null, name과 달라도 됨 (예: 콤비네이션피자 → 피자)
    model_label = fields.CharField(max_length=100, unique=True, null=True)
    # 1인분 영양값. 식약처 값이 없으면 null (예: 닭개장 탄수화물·지방 → 화면 "정보 없음")
    kcal = fields.DecimalField(max_digits=10, decimal_places=2, null=True)
    carbs_g = fields.DecimalField(max_digits=10, decimal_places=2, null=True)
    sugar_g = fields.DecimalField(max_digits=10, decimal_places=2, null=True)
    sodium_mg = fields.DecimalField(max_digits=10, decimal_places=2, null=True)
    protein_g = fields.DecimalField(max_digits=10, decimal_places=2, null=True)
    fat_g = fields.DecimalField(max_digits=10, decimal_places=2, null=True)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "foods"

    @property
    def display_name(self) -> str:
        """화면 이름. 분류 모델 이름이 있으면 그것, 없으면(검색용 음식) name."""
        return self.model_label or self.name
