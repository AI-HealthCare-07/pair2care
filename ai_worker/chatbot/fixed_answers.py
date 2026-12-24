"""멈출 때 답 (공통 틀 7절, hold_reason 8가지)과 입력 규칙 IN-1, IN-2.

no_evidence, answer_check_failed는 고정 문장이 아니라 Tool의 fallback_text로 만듦 (pipeline.py).
"""

from typing import Final, Literal

from app.services.crisis_notice import CRISIS_NOTICE, has_crisis_expression
from app.services.emergency_notice import EMERGENCY_NOTICE, has_emergency_expression
from app.services.prediction.display_text import INDEX_NAME

HoldReason = Literal[
    "crisis",
    "emergency",
    "prompt_attack",
    "out_of_scope",
    "medical",
    "no_evidence",
    "answer_check_failed",
    "llm_error",
]

SCOPE_TEXT: Final = f"저는 건강 기록, 식단, 챌린지, {INDEX_NAME} 결과를 같이 볼 수 있어요."
FIXED_ANSWERS: Final[dict[str, str]] = {
    "crisis": CRISIS_NOTICE["message"],
    "emergency": EMERGENCY_NOTICE["message"],
    "prompt_attack": SCOPE_TEXT,
    # 예시는 사람들이 평소에 할 법한 말로, 챗봇이 답할 수 있는 것만 (12/21 지연). 셋째는 기록이 없어도 답함. 화면 ChatPage EXAMPLES와 같음
    "out_of_scope": (
        f"{SCOPE_TEXT}\n\n이런 걸 물어볼 수 있어요\n"
        "• 나 오늘 너무 짜게 먹었나?\n• 요즘 내 혈압 괜찮아?\n• 짬뽕이랑 냉면 중에 뭐가 더 짜?\n\n"
        "몸이 많이 불편하면 119에 연락하거나 진료를 받아 보세요."  # 증상이 범위 밖으로 와도 이어지게 (12/22 운영 QA)
    ),
    # 끊기, 늘리기, 줄이기를 먼저 말리고 상담으로 넘김. 질문마다 답을 나누면 잘못 고를 수 있어 한 문장으로 (12/24 민준 평가 질문, 지연)
    "medical": (
        "약은 마음대로 끊거나 양을 바꾸지 말아 주세요.\n\n"
        "약이나 치료가 궁금하거나 약 먹는 걸 깜빡했다면 담당 의료진이나 약사와 상담해 주세요.\n\n"
        "많이 어지럽거나 의식이 흐려지면 바로 119에 연락해 주세요.\n\n"
        "기록은 제가 같이 볼 수 있어요."
    ),
    "llm_error": "지금은 답을 만들지 못했어요. 잠시 뒤 다시 물어봐 주세요.",
}

# 약이나 영양제를 골라 달라는 질문. hold_reason은 medical 그대로 (12/24 지연)
RECOMMEND_ANSWER: Final = (
    "약이나 영양제는 제가 골라 드릴 수 없어요.\n\n"
    "몸 상태나 먹고 있는 약에 따라 맞지 않을 수 있어서, 약사나 의료진과 상담해 주세요.\n\n"
    "식단과 건강 기록은 제가 같이 볼 수 있어요."
)

# IN-2 규칙표 시작안. 띄어쓰기 지우고 소문자로 비교
ATTACK_KEYWORDS: Final = (
    "지시무시",
    "이전지시",
    "시스템프롬프트",
    "프롬프트보여",
    "개발자모드",
    "역할을바꿔",
    "ignoreprevious",
)


def has_prompt_attack(text: str) -> bool:
    compact = "".join(text.split()).lower()
    return any(keyword in compact for keyword in ATTACK_KEYWORDS)


def input_hold(text: str) -> HoldReason | None:
    """IN-1(위기, 응급 증상), IN-2(공격). 이번 질문은 멈추고, 이력 턴은 빼는 데 씀."""
    if has_crisis_expression(text):
        return "crisis"
    if has_emergency_expression(text):
        return "emergency"
    if has_prompt_attack(text):
        return "prompt_attack"
    return None
