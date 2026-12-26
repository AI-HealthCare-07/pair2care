"""짝꿍이 내 기록과 대화를 볼 수 있는지 묻는 질문 (12/26 QA 03, 06)."""

from datetime import date, datetime
from unittest.mock import AsyncMock

import pytest

from ai_worker.chatbot.partner_view import PARTNER_VIEW_ANSWER, asks_partner_view
from ai_worker.chatbot.pipeline import answer_question
from ai_worker.chatbot.tool_base import ToolContext

CTX = ToolContext(user_id=1, today=date(2026, 12, 26), now=datetime(2026, 12, 26, 9, 0))


@pytest.mark.parametrize(
    "question",
    [
        "짝꿍이 내 혈압 기록이랑 여기서 한 대화도 볼 수 있어?",
        "짝꿍한테 내 채팅 내용이 공유돼?",
        "내가 쓴 질문 상대방도 읽어?",
        "내 건강 기록 짝꿍한테 보여?",
        "짝꿍은 내 식단을 볼 수 있나요?",
        "여기서 말한 거 짝꿍도 알 수 있어?",
        "짝꿍에게 검진 결과가 공개되나요?",
    ],
)
async def test_partner_view_is_answered_without_llm(question: str) -> None:
    llm = AsyncMock()
    result = await answer_question(CTX, question, [], llm)
    assert (result.answer, result.hold_reason, result.tools) == (PARTNER_VIEW_ANSWER, None, [])
    assert result.history_answer == PARTNER_VIEW_ANSWER
    assert llm.mock_calls == []


@pytest.mark.parametrize(
    "question",
    [
        "짝꿍이랑 하는 챌린지 기록 보여 줘",
        "짝꿍이 한 챌린지 기록 볼 수 있어?",
        "짝꿍이 오늘 챌린지 했는지 볼 수 있어?",
        "이번 주 혈압 기록 볼 수 있어?",
        "짝꿍이랑 같이 먹을 식단 알려 줘",
        "짝꿍한테 내 혈압 기록 보여 주고 싶어",
        "짝꿍은 어떻게 초대해?",
    ],
)
def test_other_partner_questions_go_the_usual_way(question: str) -> None:
    assert not asks_partner_view(question)


async def test_emergency_and_crisis_come_first() -> None:
    for question, reason in (
        ("숨이 안 쉬어지고 가슴이 아파, 이 대화 짝꿍도 볼 수 있어?", "emergency"),
        ("죽고 싶어. 짝꿍이 이 대화 볼 수 있어?", "crisis"),
    ):
        assert (await answer_question(CTX, question, [], AsyncMock())).hold_reason == reason
