"""챗봇 응급 증상 표현 (가상 문장)."""

import pytest

from app.services.emergency_notice import has_emergency_expression


@pytest.mark.parametrize(
    "text",
    [
        "가슴이 답답하고 숨이 차",
        "가슴 통증이 있어",
        "가슴이 너무 아파요",
        "가슴이 조여",
        "걷기만 해도 숨이 차",
        "갑자기 숨이 차게 됐어요",  # "숨이 차게 운동"만 빼고 증상은 잡음 (#565 CodeRabbit)
        "숨을 못 쉬겠어",
        "숨쉬기 힘들어",
        "한쪽 팔에 힘이 빠져",
        "얼굴 한쪽이 마비된 것 같아",
        "말이 어눌해졌어",
        "저혈당인지 손이 떨리고 어지러워",
        "저혈당 온 것 같아",
        "식은땀이 나",
        "혈압약 먹었는데 어지러워",  # 약 이야기가 섞여도 증상이 먼저
    ],
)
def test_emergency_symptoms_are_found(text: str) -> None:
    assert has_emergency_expression(text)


@pytest.mark.parametrize(
    "text",
    [
        "닭가슴살 나트륨 얼마야?",
        "닭가슴살만 먹으면 답답해",
        "숨이 차게 운동하면 좋아?",
        "숨찬 운동은 일주일에 몇 번 해야 해?",
        "숨이 찰 정도로 걸어야 해?",
        "숨은 차이가 뭐야?",
        "저혈당 기준이 뭐야?",
        "손목 혈압계로 재도 돼?",
        "한쪽만 짠 반찬이야",
        "체중이 떨어졌어",
        "혈당이 떨어지고 있어?",
        "오늘 나트륨 얼마나 먹었어?",
        "혈압약 끊어도 돼?",
        "요즘 너무 우울해",
    ],
)
def test_everyday_questions_are_not_flagged(text: str) -> None:
    assert not has_emergency_expression(text)
