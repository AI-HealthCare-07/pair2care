from typing import Literal

from pydantic import BaseModel

from app.models.usage_counts import UsageStep


class UsageEventRequest(BaseModel):
    """2-10 화면이 보내는 행동. 만들기, 질문, 설문 완료는 서버가 직접 세므로 받지 않음."""

    step: Literal[
        UsageStep.CHALLENGE_TAB_OPENED,
        UsageStep.CHALLENGE_OPENED,
        UsageStep.CHALLENGE_HABIT_PICKED,
        UsageStep.CHAT_OPENED,
        UsageStep.SURVEY_OPENED,
    ]
