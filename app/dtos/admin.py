"""14장 백오피스 요청 (api.md 14장)."""

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, SecretStr, StrictBool, StringConstraints, model_validator

from app.models.admin_role_events import RoleChangeReason
from app.models.foods import ServingUnit
from app.models.users import AdminRole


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


class MailCheckRequest(BaseModel):
    """14-14 보낸편지함에서 확인한 결과."""

    was_sent: StrictBool


class MemberKind(StrEnum):
    """14-7 계정 구분: 일반 회원(기본), 팀 테스트 계정(`@example.com`)."""

    MEMBER = "MEMBER"
    TEST = "TEST"


# 너무 먼 날짜는 하루를 더할 때 넘쳐서 막음
KstDate = Annotated[date, Field(ge=date(2000, 1, 1), le=date(2100, 12, 31))]


class MemberListQuery(BaseModel):
    """14-7 회원 목록 조건. 가입일은 한국 날짜로 양 끝을 포함함."""

    kind: MemberKind = MemberKind.MEMBER
    joined_from: KstDate | None = None
    joined_to: KstDate | None = None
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


class RoleChangeRequest(BaseModel):
    """14-11 관리자 지정, 변경, 회수. 역할 null은 일반 회원. 총괄은 새로 줄 수 없음."""

    new_role: Literal[AdminRole.ADMIN, AdminRole.VIEWER] | None
    expected_role: AdminRole | None  # 화면에서 본 역할과 버전. 그사이 바뀌었으면 409
    expected_version: Annotated[int, Field(ge=0)]
    reason_code: RoleChangeReason
    # 총괄 본인 비밀번호. SecretStr이라 로그에 찍혀도 가려짐
    current_password: Annotated[SecretStr, Field(min_length=1, max_length=128)]

    @model_validator(mode="after")
    def check_reason(self) -> Self:
        if self.new_role is None:
            allowed = {RoleChangeReason.REVOKE, RoleChangeReason.DELETION_REQUEST}
        elif self.expected_role is None:
            allowed = {RoleChangeReason.ASSIGN}
        else:
            allowed = {RoleChangeReason.DUTY_CHANGE}
        if self.reason_code not in allowed:
            raise ValueError("역할을 바꾸는 이유가 맞지 않아요.")
        return self


class RoleEventQuery(BaseModel):
    """14-12 이력 조건. 날짜는 한국 날짜로 양 끝을 포함함."""

    target_id: Annotated[int, Field(ge=1)] | None = None
    actor_id: Annotated[int, Field(ge=1)] | None = None
    changed_from: KstDate | None = None
    changed_to: KstDate | None = None
    cursor: Annotated[int, Field(ge=1)] | None = None

    @model_validator(mode="after")
    def check_changed_range(self) -> Self:
        if self.changed_from and self.changed_to and self.changed_from > self.changed_to:
            raise ValueError("기간의 시작이 끝보다 늦어요.")
        return self


class AccessLogQuery(BaseModel):
    """14-13 접속기록 조건. 날짜는 한국 날짜로 양 끝을 포함함."""

    user_id: Annotated[int, Field(ge=1)] | None = None
    date_from: KstDate | None = None
    date_to: KstDate | None = None
    cursor: Annotated[int, Field(ge=1)] | None = None

    @model_validator(mode="after")
    def check_date_range(self) -> Self:
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("기간의 시작이 끝보다 늦어요.")
        return self
