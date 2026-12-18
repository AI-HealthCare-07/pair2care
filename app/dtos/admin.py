"""14장 백오피스 요청 (api.md 14-1, 14-2)."""

from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.models.foods import ServingUnit


class LabeledFilter(StrEnum):
    """14-1 목록 거르기: 라벨 안 단 것(기본), 단 것, 전부."""

    UNLABELED = "unlabeled"
    LABELED = "labeled"
    ALL = "all"


class MealLabelRequest(BaseModel):
    """14-2 정답 라벨. name은 앞뒤 공백을 빼고 1~50자, `/` 없이 (14-4 주소에 이름이 들어감).

    18종 음식(food_id)은 서버가 name으로 정함 (이름과 food_id를 따로 받으면 서로 다르게 저장될 수 있음, #484 CodeRabbit).
    """

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50, pattern=r"^[^/]+$")]


# foods와 같은 칸 (decimal 10,2). 음수는 받지 않음
Amount = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]


class FoodCandidateRequest(BaseModel):
    """14-4 새 음식 후보 영양 정보. 식약처 식품코드는 필수(출처), 1인분 값은 식약처 DB에서 옮겨 적음.

    영양값 6개는 식약처에 값이 없으면 null (foods와 같음). 보내지 않은 칸도 null로 저장 (덮어쓰기).
    """

    mfds_code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    serving_size: Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]
    serving_unit: ServingUnit
    kcal: Amount | None = None
    carbs_g: Amount | None = None
    sugar_g: Amount | None = None
    sodium_mg: Amount | None = None
    protein_g: Amount | None = None
    fat_g: Amount | None = None
