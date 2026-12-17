"""14장 백오피스 요청 (api.md 14-1, 14-2)."""

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, StringConstraints


class LabeledFilter(StrEnum):
    """14-1 목록 거르기: 라벨 안 단 것(기본), 단 것, 전부."""

    UNLABELED = "unlabeled"
    LABELED = "labeled"
    ALL = "all"


class MealLabelRequest(BaseModel):
    """14-2 정답 라벨. name은 앞뒤 공백을 빼고 1~50자, food_id는 18종에 있을 때만 (없으면 null)."""

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
    food_id: int | None = None
