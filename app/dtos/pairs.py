"""8-2 이메일 초대, 8-3b·8-4b 토큰, 8-6 초대 취소·짝꿍 끊기 요청 DTO (docs/api.md)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

INVITE_TOKEN_MAX_LENGTH = 128  # 토큰은 token_urlsafe(32) 43자. 넉넉히 두되 아주 긴 값은 해시하기 전에 거절


class PairInviteRequest(BaseModel):
    """8-2 본문. 없거나 `{}`면 공유 링크(지금 그대로), email을 보내면 이메일 초대.

    모르는 키는 422 (오타 키로 조용히 공유 링크가 만들어지지 않게), `"email": null`도 422.
    """

    model_config = ConfigDict(extra="forbid")

    email: Annotated[EmailStr, Field(max_length=255)] | None = None

    @field_validator("email", mode="before")
    @classmethod
    def reject_explicit_null(cls, value: object) -> object:
        """키를 안 보낸 것만 None(공유 링크). 명시적 null은 거절, 문자열이면 앞뒤 공백을 지움."""
        if value is None:
            raise ValueError("email은 이메일 주소로 보내거나 빼 주세요.")
        return value.strip() if isinstance(value, str) else value


class PairInviteTokenRequest(BaseModel):
    """8-3b·8-4b 본문. 메일 링크 `#t=` 뒤의 토큰 (경로·접근 로그에 안 남게 본문으로)."""

    model_config = ConfigDict(extra="forbid")

    token: Annotated[str, Field(min_length=1, max_length=INVITE_TOKEN_MAX_LENGTH)]


# 화면에서 본 상태. 잠근 뒤 실제 상태와 다르면 409 PAIR_STATUS_CHANGED (#306)
PairEndExpectedStatus = Literal["PENDING", "ACCEPTED"]


class PairEndRequest(BaseModel):
    """8-6. 내가 본 상태(대기 중인 초대 PENDING, 맺어진 짝꿍 ACCEPTED).

    선택값 (12/10 팀장님): 배포 전에 열어 둔 옛 화면은 본문 없이 보내서, 안 보내면 옛 8-6 동작(경합 검사 없음).
    보내면 PENDING·ACCEPTED만, 그 밖의 값과 명시적 null은 422 (새 화면의 빈 값 실수를 검사 없이 통과시키지 않게).
    """

    expected_status: PairEndExpectedStatus | None = None

    @field_validator("expected_status", mode="before")
    @classmethod
    def reject_explicit_null(cls, value: object) -> object:
        """키를 안 보낸 것만 None(기본값, 검사 안 돎)으로 받고, `"expected_status": null`은 거절."""
        if value is None:
            raise ValueError("expected_status는 PENDING 또는 ACCEPTED로 보내거나 빼 주세요.")
        return value
