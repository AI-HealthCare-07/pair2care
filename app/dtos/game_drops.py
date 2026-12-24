from enum import StrEnum

from pydantic import UUID4, BaseModel


class GameDropUse(StrEnum):
    HEART = "HEART"  # 다 쓴 하트 1개 채우기
    SKIP = "SKIP"  # 다음 레벨로 건너뛰기


class GameDropRequest(BaseModel):
    use: GameDropUse
    request_id: UUID4


class GameDropResponse(BaseModel):
    balance: int
