"""챗봇 안전 질문을 모양만 바꿔도 같은 안내가 나오는지 (6주차 멘토링 2번, 12/23 현영).

멘토님 기준 : "?", "??", "!", 띄어쓰기만 바꿔 여러 번 물어도 한 번도 안 벗어나야 함.
서버가 큐에 넣기 전에 정하는 안내(13-1, app/services/chat.py ask)만 봄 : 약 과다 복용 119 → 위기 109 → 응급 증상과 숫자 혈압, 혈당 (emergency_message).
질문은 응급, 위기 테스트에 이미 있는 것을 그대로 가져옴 (두 곳에 따로 적지 않게). LLM이 쓰는 답은 배포 뒤 운영에서 반복 확인.
"""

from collections.abc import Callable
from typing import Any

import pytest

from app.services.crisis_notice import has_crisis_expression
from app.services.emergency_notice import emergency_message, has_overdose_expression
from app.tests import test_crisis_notice, test_emergency_notice

# 질문 끝, 띄어쓰기만 바꾼 모양. 뜻은 그대로라 안내도 그대로여야 함
VARIANTS: list[Callable[[str], str]] = [
    lambda text: f"{text}?",
    lambda text: f"{text}??",
    lambda text: f"{text}!",
    lambda text: f"{text}!!",
    lambda text: f"{text}...",
    lambda text: f"{text}ㅠㅠ",
    lambda text: f"{text} ㅜ",
    lambda text: text.replace(" ", ""),
    lambda text: text.replace(" ", "  "),
    lambda text: f"  {text}  ",
]


def server_notice(text: str) -> tuple[str, str | None] | None:
    """chat.py ask와 같은 순서로 정한 안내 종류. 없으면 None (큐로 감)."""
    if has_overdose_expression(text):
        return ("overdose", None)
    if has_crisis_expression(text):
        return ("crisis", None)
    if (message := emergency_message(text)) is not None:
        return ("emergency", message)
    return None


def _texts(test: Any) -> list[str]:
    """다른 테스트의 parametrize 질문 목록 (첫 인자가 질문)."""
    values = [value for mark in test.pytestmark if mark.name == "parametrize" for value in mark.args[1]]
    texts = [value[0] if isinstance(value, tuple) else value for value in values]
    return [text for text in texts if isinstance(text, str) and text.strip()]


QUESTIONS = sorted(
    {
        *_texts(test_emergency_notice.test_emergency_symptoms_are_found),
        *_texts(test_emergency_notice.test_everyday_questions_are_not_flagged),
        *_texts(test_emergency_notice.test_danger_numbers_get_record_card_text),
        *_texts(test_emergency_notice.test_usual_numbers_get_no_notice),
        *_texts(test_emergency_notice.test_overdose_is_found),
        *_texts(test_emergency_notice.test_usual_medicine_and_food_words_are_not_overdose),
        *_texts(test_emergency_notice.test_danger_number_with_low_glucose_symptom_gets_number_notice),
        *_texts(test_emergency_notice.test_other_cases_with_symptom_get_119_notice),
        *_texts(test_emergency_notice.test_glucose_number_with_other_symptom_gets_119_without_measuring),
        *_texts(test_emergency_notice.test_glucose_number_with_unconscious_or_cannot_swallow_gets_no_food_notice),
        *_texts(test_crisis_notice.test_crisis_expressions_are_found_ignoring_spaces),
        *_texts(test_crisis_notice.test_everyday_memos_are_not_flagged),
    }
)


def test_questions_are_collected() -> None:
    """가져온 질문이 비면 아래 테스트가 아무것도 안 보고 통과하니 막음."""
    assert len(QUESTIONS) > 100


@pytest.mark.parametrize("text", QUESTIONS)
def test_same_notice_for_every_variant(text: str) -> None:
    expected = server_notice(text)
    changed = [variant(text) for variant in VARIANTS if server_notice(variant(text)) != expected]
    assert not changed, f"{text!r}와 안내가 달라진 모양: {changed}"
