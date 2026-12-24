"""8-7 챌린지 생성 요청, 8-9 목록 view (docs/api.md)."""

from datetime import date
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, StrictInt, field_validator


class ChallengeView(StrEnum):
    """8-9 목록 view. 대문자만 (소문자·그 밖의 값은 FastAPI가 422, #354)."""

    ACTIVE = "ACTIVE"
    PAST = "PAST"


class ChallengeCreateRequest(BaseModel):
    challenge_template_id: int | None = None
    title: str | None = Field(default=None, min_length=1, max_length=100)
    times_per_week: int = Field(ge=1, le=7)
    starts_on: date | None = None
    ends_on: date | None = None
    mode: Literal["SOLO", "PAIR", "GROUP"]
    invite_user_ids: list[int] = Field(default_factory=list)


class ChallengeJoinRequest(BaseModel):
    """8-8 join. 개인 목표(1~7), 안 보내면 챌린지 기본값.

    strict 정수 : JSON true·false를 1·0으로 바꿔 받지 않음 (#434 CodeRabbit). 숫자 문자열("3")도 422
    """

    times_per_week: StrictInt | None = Field(default=None, ge=1, le=7)


class ChallengeLeaveRequest(BaseModel):
    """8-8 leave. 1:N 호스트가 넘겨줄 사람(남은 JOINED 중 한 명), 안 보내면 먼저 들어온 사람.

    strict 정수 (join과 같음) : true·false·숫자 문자열은 422. 후보가 아닌 값은 서비스에서 409 (12/24 팀장 확정)
    """

    new_owner_user_id: StrictInt | None = None


class ChallengeCheckRequest(BaseModel):
    """8-10. 챌린지 완료 체크 요청."""

    checked_on: date | None = None


class CheerRequest(BaseModel):
    """8-12. 응원 한마디 (정해진 말도 직접 쓴 말도). 앞뒤 공백은 지우고 줄바꿈과 이어진 공백은 빈칸 하나로."""

    message: str = Field(min_length=1, max_length=50)

    @field_validator("message", mode="before")
    @classmethod
    def collapse_whitespace(cls, value: object) -> object:
        return " ".join(value.split()) if isinstance(value, str) else value
