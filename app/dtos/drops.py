"""8-16 물방울 잔액과 이력 응답 (api.md 8-16)."""

from datetime import date, datetime

from pydantic import BaseModel

from app.models.challenge_checks import RewardMode
from app.models.drop_transactions import DropSource


class DropHistoryItem(BaseModel):
    source: DropSource
    amount: int  # 받은 것 0 이상, 쓴 것 음수. CHALLENGE의 0은 하루 한도가 차서 0개로 정산한 기록
    # 아래는 CHALLENGE에서만 값이 있음. 챌린지가 지워지면 challenge_id·challenge_title은 null
    reward_date: date | None
    challenge_id: int | None
    challenge_title: str | None
    reward_mode: RewardMode | None
    created_at: datetime


class DropsResponse(BaseModel):
    balance: int  # 본인 원장 amount 전체 합 (history가 limit으로 잘려도 전체)
    history: list[DropHistoryItem]
