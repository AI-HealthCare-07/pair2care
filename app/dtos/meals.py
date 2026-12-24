"""10장 식단 요청·응답 (api.md 10-1·10-5)."""

from datetime import datetime
from decimal import Decimal
from typing import Final

from pydantic import BaseModel, field_validator

from app.models.meals import MealStatus

PORTIONS: Final = (Decimal("0.5"), Decimal("1.0"), Decimal("1.5"), Decimal("2.0"), Decimal("3.0"))
PORTION_ERROR: Final = "portion은 0.5, 1.0, 1.5, 2.0, 3.0 중 하나여야 해요."
MAX_EXTRA_FOODS: Final = 6
EXTRA_FOODS_ERROR: Final = f"밥과 반찬은 서로 다른 음식으로 {MAX_EXTRA_FOODS}개까지 고를 수 있어요."


class MealQueued(BaseModel):
    """10-1 202. status는 보통 PENDING, 큐 응답만 잃고 워커가 먼저 가져간 경우에만 지금 상태."""

    meal_id: int
    task_id: str
    status: MealStatus


class MealUpdateRequest(BaseModel):
    """보낸 필드만 바꿈 (model_fields_set 기준). 생략과 명시적 null은 다름.

    portion은 0.5·1.0·1.5·2.0·3.0만 (1.50도 같은 값), 명시적 null 포함 그 외는 422.
    extra_food_ids는 같이 먹은 밥과 반찬. []면 비움, 명시적 null은 422.
    food_id·eaten_at의 명시적 null은 서비스가 400으로 봄 (6-3 건강 기록 PATCH와 같은 방식).
    """

    food_id: int | None = None
    portion: Decimal | None = None
    eaten_at: datetime | None = None
    extra_food_ids: list[int] | None = None

    @field_validator("portion")
    @classmethod
    def check_portion(cls, value: Decimal | None) -> Decimal:
        """보낸 값만 검사 (생략하면 안 돌음). 반올림 전에 허용값인지 봄."""
        if value is None or value not in PORTIONS:
            raise ValueError(PORTION_ERROR)
        return value

    @field_validator("extra_food_ids")
    @classmethod
    def check_extra_food_ids(cls, value: list[int] | None) -> list[int]:
        """보낸 값만 검사 (생략하면 안 돌음)."""
        if value is None or len(value) > MAX_EXTRA_FOODS or len(set(value)) != len(value):
            raise ValueError(EXTRA_FOODS_ERROR)
        return value
