"""10장 식단 요청 (api.md 10-5)."""

from datetime import datetime
from decimal import Decimal
from typing import Final

from pydantic import BaseModel, field_validator

PORTIONS: Final = (Decimal("0.5"), Decimal("1.0"), Decimal("1.5"))


class MealUpdateRequest(BaseModel):
    """보낸 필드만 바꿈 (model_fields_set 기준). 생략과 명시적 null은 다름.

    portion은 0.5·1.0·1.5만 (1.50도 같은 값), 명시적 null 포함 그 외는 422.
    food_id·eaten_at의 명시적 null은 서비스가 400으로 봄 (6-3 건강 기록 PATCH와 같은 방식).
    """

    food_id: int | None = None
    portion: Decimal | None = None
    eaten_at: datetime | None = None

    @field_validator("portion")
    @classmethod
    def check_portion(cls, value: Decimal | None) -> Decimal:
        """보낸 값만 검사 (생략하면 안 돌음). 반올림 전에 허용값인지 봄."""
        if value is None or value not in PORTIONS:
            raise ValueError("portion은 0.5, 1.0, 1.5 중 하나여야 해요.")
        return value
