"""14장 백오피스 요청 (api.md 14장)."""

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, Field, StringConstraints, model_validator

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


class MemberKind(StrEnum):
    """14-7 계정 구분: 일반 회원(기본), 팀 테스트 계정(`@example.com`)."""

    MEMBER = "MEMBER"
    TEST = "TEST"


# 달력에 없는 먼 날짜는 하루를 더할 때 넘쳐서 막음
JoinedDate = Annotated[date, Field(ge=date(2000, 1, 1), le=date(2100, 12, 31))]


class MemberListQuery(BaseModel):
    """14-7 회원 목록 조건. 가입일은 한국 날짜로 양 끝을 포함함."""

    kind: MemberKind = MemberKind.MEMBER
    joined_from: JoinedDate | None = None
    joined_to: JoinedDate | None = None
    cursor: Annotated[int, Field(ge=1)] | None = None

    @model_validator(mode="after")
    def check_joined_range(self) -> Self:
        if self.joined_from and self.joined_to and self.joined_from > self.joined_to:
            raise ValueError("가입 기간의 시작이 끝보다 늦어요.")
        return self


class MemberSearchRequest(MemberListQuery):
    """14-8 회원 검색. 회원 번호(정확히 일치)와 닉네임(부분 일치) 중 하나만."""

    member_id: Annotated[int, Field(ge=1)] | None = None
    nickname: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)] | None = None

    @model_validator(mode="after")
    def check_one_condition(self) -> Self:
        if (self.member_id is None) == (self.nickname is None):
            raise ValueError("회원 번호와 닉네임 중 하나만 보내 주세요.")
        return self
