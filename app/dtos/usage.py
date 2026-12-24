from enum import IntEnum
from typing import Literal

from pydantic import BaseModel

from app.models.usage_counts import UsageStep


class UsagePeriod(IntEnum):
    """14-15 볼 기간 (오늘 포함한 날 수). 90일보다 오래된 기록은 지워서 없음."""

    WEEK = 7
    MONTH = 30
    QUARTER = 90


class UsageEventRequest(BaseModel):
    """2-10 화면이 보내는 행동. 만들기, 질문, 설문 완료는 서버가 직접 세므로 받지 않음."""

    step: Literal[
        UsageStep.CHALLENGE_TAB_OPENED,
        UsageStep.CHALLENGE_OPENED,
        UsageStep.CHALLENGE_HABIT_PICKED,
        UsageStep.CHAT_OPENED,
        UsageStep.SURVEY_OPENED,
    ]
