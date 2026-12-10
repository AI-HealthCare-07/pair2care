"""8-6 초대 취소·짝꿍 끊기 요청 DTO (docs/api.md)."""

from typing import Literal

from pydantic import BaseModel, field_validator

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
